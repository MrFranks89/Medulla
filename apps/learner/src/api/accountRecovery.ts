// Recupero password via Supabase con diagnostica sanificata (A5).
// Nessuna email, password, token o segreto viene mai scritto nei log diagnostici.
import { apiErrorMessage } from './errors';

export type RecoveryDiagnosticCategory =
  | 'config_error'
  | 'network_or_cors'
  | 'supabase_http_error'
  | 'invalid_response'
  | 'state_error';

export interface RecoveryDiagnosticEvent {
  category: RecoveryDiagnosticCategory;
  endpoint: 'recover' | 'update_user';
  httpStatus?: number;
  errorCode?: string;
}

type DiagnosticSink = (event: RecoveryDiagnosticEvent) => void;
let diagnosticSink: DiagnosticSink | null = null;

export function setRecoveryDiagnosticSink(sink: DiagnosticSink | null): void {
  diagnosticSink = sink;
}

function emitDiagnostic(event: RecoveryDiagnosticEvent): void {
  if (diagnosticSink) {
    try {
      diagnosticSink(event);
    } catch {
      // ignore sink errors
    }
  }
  if (typeof console !== 'undefined' && typeof console.warn === 'function') {
    console.warn('[Medulla][auth-recovery]', JSON.stringify(event));
  }
}

export function buildAuthRedirectUrl(baseUrl: string, path: string): string {
  const target = new URL(`${baseUrl}${path}`);
  if (typeof window !== 'undefined' && window.location) {
    const redirectBase = `${window.location.origin}${window.location.pathname}`;
    const current = new URLSearchParams(window.location.search || '');
    const preserved = new URLSearchParams();
    const ref = current.get('ref');
    const invite = current.get('invite');
    if (ref) preserved.set('ref', ref);
    if (invite) preserved.set('invite', invite);
    const qs = preserved.toString();
    target.searchParams.set('redirect_to', qs ? `${redirectBase}?${qs}` : redirectBase);
  }
  return target.toString();
}

export async function requestPasswordReset(email: string): Promise<void> {
  const url = (process.env.EXPO_PUBLIC_SUPABASE_URL || '').trim().replace(/\/$/, '');
  const anonKey = (process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY || '').trim();
  if (!url) {
    emitDiagnostic({ category: 'config_error', endpoint: 'recover', errorCode: 'MISSING_SUPABASE_URL' });
    throw new Error('Accesso con account non configurato');
  }
  let r: Response;
  try {
    r = await fetch(buildAuthRedirectUrl(url, '/auth/v1/recover'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        apikey: anonKey,
      },
      body: JSON.stringify({ email }),
    });
  } catch (err) {
    emitDiagnostic({
      category: 'network_or_cors',
      endpoint: 'recover',
      errorCode: err instanceof Error ? err.name : 'FETCH_FAILED',
    });
    throw new Error('Impossibile contattare il servizio di ripristino. Controlla la connessione e riprova.');
  }

  let data: Record<string, unknown> = {};
  try {
    data = (await r.json()) as Record<string, unknown>;
  } catch {
    if (!r.ok) {
      emitDiagnostic({ category: 'invalid_response', endpoint: 'recover', httpStatus: r.status });
      throw new Error('Impossibile inviare il link di ripristino. Riprova tra qualche istante.');
    }
    return;
  }

  if (!r.ok) {
    const rawCode =
      typeof data.error_code === 'string'
        ? data.error_code
        : typeof data.code === 'string'
          ? data.code
          : `HTTP_${r.status}`;
    emitDiagnostic({
      category: 'supabase_http_error',
      endpoint: 'recover',
      httpStatus: r.status,
      errorCode: rawCode,
    });
    const fallbackMsg =
      typeof data.msg === 'string' && data.msg.trim()
        ? data.msg.trim()
        : 'Impossibile inviare il link di ripristino.';
    throw new Error(apiErrorMessage(data, fallbackMsg));
  }
}

export async function updateRecoveredPassword(
  newPassword: string,
  accessToken: string,
): Promise<void> {
  const url = (process.env.EXPO_PUBLIC_SUPABASE_URL || '').trim().replace(/\/$/, '');
  const anonKey = (process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY || '').trim();
  if (!url) {
    emitDiagnostic({ category: 'config_error', endpoint: 'update_user', errorCode: 'MISSING_SUPABASE_URL' });
    throw new Error('Accesso con account non configurato');
  }
  if (!accessToken) {
    emitDiagnostic({ category: 'state_error', endpoint: 'update_user', errorCode: 'MISSING_ACCESS_TOKEN' });
    throw new Error('Sessione di ripristino assente o scaduta.');
  }
  let r: Response;
  try {
    r = await fetch(`${url}/auth/v1/user`, {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
        apikey: anonKey,
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ password: newPassword }),
    });
  } catch (err) {
    emitDiagnostic({
      category: 'network_or_cors',
      endpoint: 'update_user',
      errorCode: err instanceof Error ? err.name : 'FETCH_FAILED',
    });
    throw new Error('Connessione non disponibile durante l’aggiornamento password. Riprova.');
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    emitDiagnostic({
      category: 'supabase_http_error',
      endpoint: 'update_user',
      httpStatus: r.status,
      errorCode: typeof (data as any)?.error_code === 'string' ? (data as any).error_code : `HTTP_${r.status}`,
    });
    throw new Error(apiErrorMessage(data, 'Impossibile aggiornare la password.'));
  }
}
