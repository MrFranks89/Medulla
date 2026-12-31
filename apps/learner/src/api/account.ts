import AsyncStorage from '@react-native-async-storage/async-storage';
import {
  type UtenteVista,
  UtenteVistaSchema,
  type PatchMeRichiesta,
  PatchMeRichiestaSchema,
} from '@formazione/contracts';
import { apiUrl } from './documents';
import { apiErrorCode, apiErrorMessage } from './errors';
import { buildAuthRedirectUrl } from './accountRecovery';
import { classifySupabaseAuthError, networkAuthError } from './authErrors';

const TOKEN_KEY = '@civis_auth_token';
const REFRESH_TOKEN_KEY = '@civis_refresh_token';
const DEVICE_ID_KEY = '@civis_device_id';

const getSupabaseUrl = () => (process.env.EXPO_PUBLIC_SUPABASE_URL || '').trim().replace(/\/$/, '');
const getSupabaseAnonKey = () => (process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY || '').trim();
function requireSupabaseConfig(): { url: string; anonKey: string } {
  const url = getSupabaseUrl();
  if (!url) throw new Error('Accesso con account non configurato');
  return { url, anonKey: getSupabaseAnonKey() };
}

let cachedToken: string | null = null;
let cachedRefreshToken: string | null = null;
let cachedDeviceId: string | null = null;

type LogoutListener = () => void;
const logoutListeners = new Set<LogoutListener>();

export function onAuthLogout(cb: LogoutListener): () => void {
  logoutListeners.add(cb);
  return () => logoutListeners.delete(cb);
}

export function notifyAuthLogout(): void {
  for (const cb of logoutListeners) {
    try {
      cb();
    } catch {
      // ignore errors in listeners
    }
  }
}

export async function getDeviceId(): Promise<string> {
  if (cachedDeviceId) return cachedDeviceId;
  try {
    const stored = await AsyncStorage.getItem(DEVICE_ID_KEY);
    if (stored) {
      cachedDeviceId = stored;
      return stored;
    }
    const fresh = 'dev_' + Math.random().toString(36).substring(2, 15) + Date.now().toString(36);
    await AsyncStorage.setItem(DEVICE_ID_KEY, fresh);
    cachedDeviceId = fresh;
    return fresh;
  } catch {
    return 'dev_fallback_ephemeral';
  }
}

export async function getAuthToken(): Promise<string | null> {
  if (cachedToken) return cachedToken;
  try {
    const token = await AsyncStorage.getItem(TOKEN_KEY);
    cachedToken = token;
    return token;
  } catch {
    return null;
  }
}

export async function setAuthToken(token: string | null): Promise<void> {
  cachedToken = token;
  try {
    if (token) {
      await AsyncStorage.setItem(TOKEN_KEY, token);
    } else {
      await AsyncStorage.removeItem(TOKEN_KEY);
    }
  } catch {
    // Ignore storage errors in test / ephemeral environments
  }
}

export async function getRefreshToken(): Promise<string | null> {
  if (cachedRefreshToken) return cachedRefreshToken;
  try {
    const token = await AsyncStorage.getItem(REFRESH_TOKEN_KEY);
    cachedRefreshToken = token;
    return token;
  } catch {
    return null;
  }
}

export async function setRefreshToken(token: string | null): Promise<void> {
  cachedRefreshToken = token;
  try {
    if (token) {
      await AsyncStorage.setItem(REFRESH_TOKEN_KEY, token);
    } else {
      await AsyncStorage.removeItem(REFRESH_TOKEN_KEY);
    }
  } catch {
    // Ignore storage errors in test / ephemeral environments
  }
}

export async function signOut(): Promise<void> {
  await setAuthToken(null);
  await setRefreshToken(null);
  notifyAuthLogout();
}

export async function refreshSession(): Promise<string | null> {
  const currentRefreshToken = await getRefreshToken();
  const url = getSupabaseUrl();
  if (!currentRefreshToken || !url) {
    await signOut();
    return null;
  }

  try {
    const r = await fetch(`${url}/auth/v1/token?grant_type=refresh_token`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        apikey: getSupabaseAnonKey(),
      },
      body: JSON.stringify({ refresh_token: currentRefreshToken }),
    });

    if (!r.ok) {
      await signOut();
      return null;
    }

    const data = await r.json();
    if (data.access_token) {
      await setAuthToken(data.access_token);
      if (data.refresh_token) {
        await setRefreshToken(data.refresh_token);
      }
      return data.access_token;
    } else {
      await signOut();
      return null;
    }
  } catch {
    await signOut();
    return null;
  }
}

export async function buildAuthHeaders(
  customToken?: string | null,
): Promise<Record<string, string>> {
  const token = customToken !== undefined ? customToken : await getAuthToken();
  const deviceId = await getDeviceId();
  const headers: Record<string, string> = {
    Accept: 'application/json',
    'X-Device-Id': deviceId,
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

export async function authedFetch(
  urlOrPath: string,
  init: RequestInit = {},
  isRetry = false,
): Promise<Response> {
  const url =
    urlOrPath.startsWith('http://') || urlOrPath.startsWith('https://')
      ? urlOrPath
      : `${apiUrl}${urlOrPath.startsWith('/') ? '' : '/'}${urlOrPath}`;

  const authHeaders = await buildAuthHeaders();

  const initHeaders: Record<string, string> = {};
  if (init.headers) {
    const rawHeaders = init.headers as any;
    if (typeof rawHeaders.forEach === 'function') {
      rawHeaders.forEach((value: string, key: string) => {
        initHeaders[key] = value;
      });
    } else if (Array.isArray(rawHeaders)) {
      for (const [k, v] of rawHeaders) {
        initHeaders[k] = v;
      }
    } else {
      Object.assign(initHeaders, rawHeaders);
    }
  }

  const mergedHeaders: Record<string, string> = {
    ...authHeaders,
    ...initHeaders,
  };

  if (
    init.body instanceof FormData ||
    (typeof FormData !== 'undefined' && init.body && (init.body as any)._parts)
  ) {
    delete mergedHeaders['Content-Type'];
  }

  const response = await fetch(url, {
    ...init,
    headers: mergedHeaders,
  });

  if (response.status === 401) {
    if (!isRetry) {
      const newToken = await refreshSession();
      if (newToken) {
        return authedFetch(urlOrPath, init, true);
      }
    } else {
      await signOut();
    }
  }

  return response;
}

export async function getMe(signal?: AbortSignal): Promise<UtenteVista> {
  const r = await authedFetch('/me', { method: 'GET', signal });
  const data = await r.json().catch(() => null);
  if (!r.ok) {
    const err = new Error(apiErrorMessage(data, 'Impossibile recuperare i dati dell’account.')) as Error & {
      status?: number;
      code?: string | null;
    };
    err.status = r.status;
    err.code = apiErrorCode(data);
    throw err;
  }
  if (!data || typeof data !== 'object') {
    throw new Error('Risposta del profilo non valida. Riprova tra poco.');
  }
  return UtenteVistaSchema.parse(data);
}

export async function patchMe(
  richiesta: PatchMeRichiesta,
  signal?: AbortSignal,
): Promise<{ nome_visualizzato: string }> {
  const parsed = PatchMeRichiestaSchema.parse(richiesta);
  const r = await authedFetch('/me', {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(parsed),
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile aggiornare il profilo.'));
  }
  return data;
}

export interface AuthSessionResponse {
  access_token: string;
  refresh_token?: string;
  expires_in?: number;
  user: {
    id: string;
    email: string;
    user_metadata?: {
      nome_visualizzato?: string;
      referral_code?: string;
    };
  };
}

export async function signUpWithEmail(
  email: string,
  password: string,
  options?: { nome_visualizzato?: string; referral_code?: string; invite_token?: string },
): Promise<{
  user: any;
  session: AuthSessionResponse | null;
  access_token?: string;
  refresh_token?: string;
}> {
  const { url, anonKey } = requireSupabaseConfig();
  // Il link di conferma email usa redirect_to nella query REST Supabase (/auth/v1/signup?redirect_to=...),
  // preservando origine e sottopercorso correnti senza options.email_redirect_to nel body.
  let r: Response;
  try {
    r = await fetch(buildAuthRedirectUrl(url, '/auth/v1/signup'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', apikey: anonKey },
      body: JSON.stringify({
        email,
        password,
        data: {
          nome_visualizzato: options?.nome_visualizzato || undefined,
          referral_code: options?.referral_code || undefined,
          invite_token: options?.invite_token || undefined,
        },
      }),
    });
  } catch {
    throw networkAuthError();
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw classifySupabaseAuthError(r.status, data, 'Registrazione fallita.');
  const accessToken = data?.session?.access_token ?? data?.access_token;
  const refreshToken = data?.session?.refresh_token ?? data?.refresh_token;
  if (accessToken) await setAuthToken(accessToken);
  if (refreshToken) await setRefreshToken(refreshToken);
  return data;
}

export async function signInWithEmail(email: string, password: string): Promise<AuthSessionResponse> {
  const { url, anonKey } = requireSupabaseConfig();
  let r: Response;
  try {
    r = await fetch(`${url}/auth/v1/token?grant_type=password`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', apikey: anonKey },
      body: JSON.stringify({ email, password }),
    });
  } catch {
    throw networkAuthError();
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw classifySupabaseAuthError(r.status, data, 'Credenziali non valide o errore di accesso.');
  if (data?.access_token) await setAuthToken(data.access_token);
  if (data?.refresh_token) await setRefreshToken(data.refresh_token);
  return data;
}

// Recupero password: accountRecovery.ts (re-export, regola 400 righe).
export { requestPasswordReset } from './accountRecovery';

export async function deleteAccount(): Promise<void> {
  const r = await authedFetch('/account/me', { method: 'DELETE' });
  if (!r.ok && r.status !== 204) {
    const err = await r.json().catch(() => ({}));
    throw new Error(apiErrorMessage(err, "Impossibile eliminare l'account."));
  }
  await signOut();
}

export interface AccountCourseItem {
  extractionId: string;
  title: string;
  status: string;
  metadataStatus?: 'ok' | 'unreadable' | 'missing_files';
  metadataWarning?: string | null;
  createdAt?: string;
  updatedAt?: string;
  modulesCount?: number | null;
  questionsCount?: number | null;
  duelEligibleQuestionsCount?: number | null;
  rigenerazioniUsate?: number;
  maxRigenerazioni?: number;
  rigenerazioniRimanenti?: number;
}

export async function getAccountCourses(): Promise<AccountCourseItem[]> {
  const r = await authedFetch('/account/courses', { method: 'GET' });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile caricare i tuoi corsi.'));
  }
  return Array.isArray(data?.courses) ? (data.courses as AccountCourseItem[]) : [];
}

export async function deleteAccountCourse(extractionId: string): Promise<void> {
  const r = await authedFetch(`/account/courses/${encodeURIComponent(extractionId)}`, {
    method: 'DELETE',
  });
  if (!r.ok && r.status !== 204) {
    const err = await r.json().catch(() => ({}));
    throw new Error(apiErrorMessage(err, 'Impossibile eliminare il corso.'));
  }
}
