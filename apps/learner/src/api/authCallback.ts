import { getMe, setAuthToken, setRefreshToken } from './account';

export interface ParsedAuthCallback {
  hasCallback: boolean;
  accessToken: string | null;
  refreshToken: string | null;
  type: string | null;
  error: string | null;
  errorCode: string | null;
  errorDescription: string | null;
}

export type AuthCallbackOutcome =
  | { kind: 'none' }
  | { kind: 'authenticated'; token: string }
  | { kind: 'recovery'; token: string }
  | { kind: 'error'; message: string };

const CALLBACK_KEYS = [
  'access_token',
  'refresh_token',
  'expires_in',
  'token_type',
  'type',
  'error',
  'error_code',
  'error_description',
];

export function parseAuthCallbackHash(hash: string): ParsedAuthCallback {
  const empty: ParsedAuthCallback = {
    hasCallback: false,
    accessToken: null,
    refreshToken: null,
    type: null,
    error: null,
    errorCode: null,
    errorDescription: null,
  };
  if (!hash || typeof hash !== 'string') return empty;
  const cleaned = hash.startsWith('#') ? hash.slice(1) : hash;
  if (!cleaned.includes('=')) return empty;

  let params: URLSearchParams;
  try {
    params = new URLSearchParams(cleaned);
  } catch {
    return { ...empty, hasCallback: true, error: 'malformed_hash' };
  }

  const hasCallback = CALLBACK_KEYS.some((k) => params.has(k));
  if (!hasCallback) return empty;

  const read = (key: string) => {
    const v = params.get(key);
    return v && v.trim() ? v.trim() : null;
  };

  return {
    hasCallback: true,
    accessToken: read('access_token'),
    refreshToken: read('refresh_token'),
    type: read('type')?.toLowerCase() ?? null,
    error: read('error'),
    errorCode: read('error_code'),
    errorDescription: read('error_description'),
  };
}

export function clearAuthHashFromUrl(): void {
  if (typeof window === 'undefined' || !window.location || !window.history?.replaceState) {
    return;
  }
  const cleanUrl = `${window.location.pathname}${window.location.search}`;
  try {
    window.history.replaceState(null, '', cleanUrl);
  } catch {
    // Ambienti restrittivi possono bloccare replaceState
  }
}

export function readAndClearAuthCallbackHash(): ParsedAuthCallback {
  if (typeof window === 'undefined' || !window.location) {
    return parseAuthCallbackHash('');
  }
  const parsed = parseAuthCallbackHash(window.location.hash || '');
  if (parsed.hasCallback) {
    clearAuthHashFromUrl();
  }
  return parsed;
}

function mapCallbackError(parsed: ParsedAuthCallback): string {
  const raw = `${parsed.errorCode || ''} ${parsed.error || ''} ${parsed.errorDescription || ''}`
    .toLowerCase();
  if (raw.includes('expired') || raw.includes('otp_expired')) {
    return 'Il link di conferma o ripristino è scaduto. Richiedine uno nuovo oppure accedi manualmente.';
  }
  if (raw.includes('access_denied')) {
    return 'Link di accesso non valido o già utilizzato. Puoi accedere manualmente con email e password.';
  }
  return 'Impossibile completare l’accesso dal link email. Accedi manualmente con email e password.';
}

async function clearPartialSession(): Promise<void> {
  await setAuthToken(null);
  await setRefreshToken(null);
}

export async function completeAuthCallback(
  parsed: ParsedAuthCallback,
  signal?: AbortSignal,
): Promise<AuthCallbackOutcome> {
  if (!parsed.hasCallback) return { kind: 'none' };

  if (parsed.error || parsed.errorCode) {
    await clearPartialSession();
    return { kind: 'error', message: mapCallbackError(parsed) };
  }

  if (!parsed.accessToken) {
    await clearPartialSession();
    return {
      kind: 'error',
      message: 'Il link email non contiene una sessione valida. Accedi manualmente per continuare.',
    };
  }

  await setAuthToken(parsed.accessToken);
  await setRefreshToken(parsed.refreshToken);

  try {
    await getMe(signal);
  } catch {
    await clearPartialSession();
    return {
      kind: 'error',
      message:
        'Sessione dal link email scaduta o non valida. Accedi manualmente con email e password.',
    };
  }

  if (parsed.type === 'recovery') {
    return { kind: 'recovery', token: parsed.accessToken };
  }
  return { kind: 'authenticated', token: parsed.accessToken };
}
