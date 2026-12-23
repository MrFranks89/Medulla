import { useCallback, useEffect, useRef, useState } from 'react';
import { apiUrl } from '../api/documents';
import { getAuthToken, onAuthLogout } from '../api/account';
import {
  completeAuthCallback,
  readAndClearAuthCallbackHash,
  type ParsedAuthCallback,
} from '../api/authCallback';

export const STARTUP_SLOW_MS = 4000;
export const STARTUP_TIMEOUT_MS = 20000;

export interface StartupAuthOptions {
  slowMs?: number;
  timeoutMs?: number;
}

export interface StartupAuthState {
  authChecked: boolean;
  authSlow: boolean;
  authRequired: boolean;
  ocrAvailable: boolean;
  ocrAutoDefault: boolean;
  authError: boolean;
  token: string | null;
  recoveryPending: boolean;
  callbackError: string | null;
  setToken: (tok: string | null) => void;
  completeRecovery: () => void;
  retry: () => void;
}

export function useStartupAuth(options?: StartupAuthOptions): StartupAuthState {
  const slowMs = options?.slowMs ?? STARTUP_SLOW_MS;
  const timeoutMs = options?.timeoutMs ?? STARTUP_TIMEOUT_MS;

  const [token, setToken] = useState<string | null>(null);
  const [authRequired, setAuthRequired] = useState<boolean>(false);
  const [ocrAvailable, setOcrAvailable] = useState<boolean>(true);
  const [ocrAutoDefault, setOcrAutoDefault] = useState<boolean>(false);
  const [authError, setAuthError] = useState<boolean>(false);
  const [authChecked, setAuthChecked] = useState<boolean>(false);
  const [authSlow, setAuthSlow] = useState<boolean>(false);
  const [recoveryPending, setRecoveryPending] = useState<boolean>(false);
  const [callbackError, setCallbackError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const pendingCallbackRef = useRef<ParsedAuthCallback | null>(null);

  const retry = useCallback(() => {
    setAuthError(false);
    setAuthSlow(false);
    setAuthChecked(false);
    setAttempt((n) => n + 1);
  }, []);

  const completeRecovery = useCallback(() => {
    setRecoveryPending(false);
    setCallbackError(null);
  }, []);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    // Estrae e ripulisce subito eventuali token dall'URL senza esporli in barra indirizzi.
    if (pendingCallbackRef.current === null) {
      pendingCallbackRef.current = readAndClearAuthCallbackHash();
    }

    const slowTimer = setTimeout(() => {
      if (active) setAuthSlow(true);
    }, slowMs);

    const timeoutTimer = setTimeout(() => {
      controller.abort();
    }, timeoutMs);

    const loadConfig = fetch(`${apiUrl}/auth/config`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then((data) => ({
        ok: true as const,
        required: Boolean(data?.auth_required),
        ocrAvailable: typeof data?.ocrAvailable === 'boolean' ? data.ocrAvailable : true,
        ocrAutoDefault: Boolean(data?.ocrAutoDefault),
      }))
      .catch(() => ({
        ok: false as const,
        required: false,
        ocrAvailable: false,
        ocrAutoDefault: false,
      }));

    Promise.all([loadConfig, getAuthToken()])
      .then(async ([cfg, existingTok]) => {
        if (!active) return;
        if (!cfg.ok) {
          setAuthError(true);
          setAuthRequired(false);
          setToken(existingTok);
          setAuthChecked(true);
          return;
        }

        let resolvedToken = existingTok;
        let nextRecovery = false;
        let nextCallbackError: string | null = null;

        const cb = pendingCallbackRef.current;
        if (cb?.hasCallback) {
          pendingCallbackRef.current = { ...cb, hasCallback: false };
          const outcome = await completeAuthCallback(cb, controller.signal);
          if (!active) return;
          if (outcome.kind === 'authenticated') {
            resolvedToken = outcome.token;
          } else if (outcome.kind === 'recovery') {
            resolvedToken = outcome.token;
            nextRecovery = true;
          } else if (outcome.kind === 'error') {
            resolvedToken = null;
            nextCallbackError = outcome.message;
          }
        }

        setAuthError(false);
        setAuthRequired(cfg.required);
        setOcrAvailable(cfg.ocrAvailable);
        setOcrAutoDefault(cfg.ocrAutoDefault);
        setToken(resolvedToken);
        setRecoveryPending(nextRecovery);
        setCallbackError(nextCallbackError);
        setAuthChecked(true);
      })
      .catch(() => {
        if (!active) return;
        setAuthError(true);
        setAuthChecked(true);
      })
      .finally(() => {
        clearTimeout(slowTimer);
        clearTimeout(timeoutTimer);
      });

    return () => {
      active = false;
      clearTimeout(slowTimer);
      clearTimeout(timeoutTimer);
      controller.abort();
    };
  }, [attempt, slowMs, timeoutMs]);

  useEffect(() => {
    return onAuthLogout(() => {
      setToken(null);
      setRecoveryPending(false);
    });
  }, []);

  return {
    authChecked,
    authSlow,
    authRequired,
    ocrAvailable,
    ocrAutoDefault,
    authError,
    token,
    recoveryPending,
    callbackError,
    setToken,
    completeRecovery,
    retry,
  };
}
