import { buildAuthRedirectUrl } from './accountRecovery';
import { apiErrorMessage } from './errors';

export type AuthErrorKind =
  | 'email_not_confirmed'
  | 'link_expired'
  | 'invalid_credentials'
  | 'rate_limited'
  | 'network_error'
  | 'already_registered'
  | 'generic';

export class AuthUiError extends Error {
  readonly kind: AuthErrorKind;
  readonly httpStatus: number | null;
  readonly code: string | null;

  constructor(
    message: string,
    kind: AuthErrorKind,
    httpStatus: number | null = null,
    code: string | null = null,
  ) {
    super(message);
    this.name = 'AuthUiError';
    this.kind = kind;
    this.httpStatus = httpStatus;
    this.code = code;
  }
}

function extractRawCodeAndMsg(data: unknown): { code: string; msg: string } {
  if (!data || typeof data !== 'object') return { code: '', msg: '' };
  const rec = data as Record<string, unknown>;
  const detail = rec.detail && typeof rec.detail === 'object' ? (rec.detail as Record<string, unknown>) : null;
  const code = String(rec.error_code || rec.code || detail?.code || '').trim();
  const msg = String(rec.msg || rec.error_description || rec.message || detail?.message || '').trim();
  return { code, msg };
}

export function classifySupabaseAuthError(
  status: number | null,
  data: unknown,
  fallback: string,
): AuthUiError {
  const { code, msg } = extractRawCodeAndMsg(data);
  const combined = `${code} ${msg}`.toLowerCase();

  if (status === 429 || combined.includes('rate_limit') || combined.includes('too many requests')) {
    return new AuthUiError(
      'Troppi tentativi ravvicinati. Attendi qualche minuto prima di riprovare.',
      'rate_limited',
      status,
      code || 'rate_limited',
    );
  }
  if (combined.includes('email_not_confirmed') || combined.includes('email not confirmed')) {
    return new AuthUiError(
      'Email non confermata: la registrazione è creata, in attesa di conferma email. Apri il link ricevuto oppure usa «Reinvia email di conferma».',
      'email_not_confirmed',
      status,
      code || 'email_not_confirmed',
    );
  }
  if (combined.includes('otp_expired') || combined.includes('expired') || combined.includes('scadut')) {
    return new AuthUiError(
      'Il link di conferma è scaduto o non è più valido. Usa «Reinvia email di conferma» per riceverne uno nuovo.',
      'link_expired',
      status,
      code || 'link_expired',
    );
  }
  if (
    combined.includes('invalid_credentials') ||
    combined.includes('invalid login credentials') ||
    combined.includes('invalid_grant')
  ) {
    return new AuthUiError(
      'Email o password non corrette. Controlla i dati e riprova.',
      'invalid_credentials',
      status,
      code || 'invalid_credentials',
    );
  }
  if (combined.includes('user_already_exists') || combined.includes('already registered')) {
    return new AuthUiError(
      'Esiste già una registrazione per questo indirizzo. Accedi oppure usa «Reinvia email di conferma» se la registrazione è ancora in attesa di conferma.',
      'already_registered',
      status,
      code || 'already_registered',
    );
  }
  if (status !== null && status >= 500) {
    return new AuthUiError(
      'Servizio di autenticazione momentaneamente non disponibile. Riprova tra qualche istante.',
      'network_error',
      status,
      code || `HTTP_${status}`,
    );
  }
  return new AuthUiError(apiErrorMessage(data, msg || fallback), 'generic', status, code || null);
}

export function networkAuthError(): AuthUiError {
  return new AuthUiError(
    'Connessione non disponibile o servizio momentaneamente irraggiungibile. Controlla la rete e riprova.',
    'network_error',
    null,
    'NETWORK_ERROR',
  );
}

const RESEND_COOLDOWN_MS = 60_000;
const lastResendByEmail = new Map<string, number>();

export function resetResendCooldownForTests(): void {
  lastResendByEmail.clear();
}

export async function resendSignupConfirmation(email: string): Promise<{ message: string }> {
  const cleanEmail = email.trim().toLowerCase();
  if (!cleanEmail || !cleanEmail.includes('@')) {
    throw new AuthUiError('Inserisci un indirizzo email valido per reinviare la conferma.', 'generic');
  }
  const url = (process.env.EXPO_PUBLIC_SUPABASE_URL || '').trim().replace(/\/$/, '');
  const anonKey = (process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY || '').trim();
  if (!url) {
    throw new AuthUiError('Accesso con account non configurato.', 'generic');
  }
  const now = Date.now();
  const prev = lastResendByEmail.get(cleanEmail) ?? 0;
  if (now - prev < RESEND_COOLDOWN_MS) {
    const secs = Math.max(1, Math.ceil((RESEND_COOLDOWN_MS - (now - prev)) / 1000));
    throw new AuthUiError(
      `Richiesta già inviata di recente. Attendi ${secs} secondi prima di reinviare l'email di conferma.`,
      'rate_limited',
      429,
      'client_rate_limit',
    );
  }

  let r: Response;
  try {
    r = await fetch(buildAuthRedirectUrl(url, '/auth/v1/resend'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', apikey: anonKey },
      body: JSON.stringify({ type: 'signup', email: cleanEmail }),
    });
  } catch {
    throw networkAuthError();
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) {
    throw classifySupabaseAuthError(r.status, data, 'Impossibile reinviare l’email di conferma.');
  }
  lastResendByEmail.set(cleanEmail, now);
  return {
    message:
      'Se esiste una registrazione in attesa di conferma per questo indirizzo, abbiamo inviato una nuova email di conferma. Controlla posta in arrivo e spam.',
  };
}
