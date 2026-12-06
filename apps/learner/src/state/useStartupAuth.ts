import { useCallback, useEffect, useState } from 'react';
import { apiUrl } from '../api/documents';
import { getAuthToken, onAuthLogout } from '../api/account';

export interface StartupAuthState {
  authChecked: boolean;
  authRequired: boolean;
  authError: boolean;
  token: string | null;
  setToken: (tok: string | null) => void;
  retry: () => void;
}

export function useStartupAuth(): StartupAuthState {
  const [token, setToken] = useState<string | null>(null);
  const [authRequired, setAuthRequired] = useState<boolean>(false);
  const [authError, setAuthError] = useState<boolean>(false);
  const [authChecked, setAuthChecked] = useState<boolean>(false);
  const [attempt, setAttempt] = useState(0);

  const retry = useCallback(() => {
    setAuthError(false);
    setAuthChecked(false);
    setAttempt((n) => n + 1);
  }, []);

  useEffect(() => {
    let active = true;
    const loadConfig = fetch(`${apiUrl}/auth/config`)
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then((data) => ({ ok: true as const, required: Boolean(data?.auth_required) }))
      .catch(() => ({ ok: false as const, required: false }));

    Promise.all([loadConfig, getAuthToken()]).then(([cfg, tok]) => {
      if (!active) return;
      setAuthError(!cfg.ok);
      setAuthRequired(cfg.required);
      setToken(tok);
      setAuthChecked(true);
    });
    return () => {
      active = false;
    };
  }, [attempt]);

  useEffect(() => {
    return onAuthLogout(() => setToken(null));
  }, []);

  return { authChecked, authRequired, authError, token, setToken, retry };
}
