// Recupero password via Supabase, estratto da account.ts per la regola delle
// 400 righe. account.ts lo re-esporta: gli import esistenti non cambiano.
import { apiErrorMessage } from './errors';

export function buildAuthRedirectUrl(baseUrl: string, path: string): string {
  const target = new URL(`${baseUrl}${path}`);
  if (typeof window !== 'undefined' && window.location) {
    const redirectTo = `${window.location.origin}${window.location.pathname}`;
    target.searchParams.set('redirect_to', redirectTo);
  }
  return target.toString();
}

export async function requestPasswordReset(email: string): Promise<void> {
  const url = (process.env.EXPO_PUBLIC_SUPABASE_URL || '').trim().replace(/\/$/, '');
  const anonKey = (process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY || '').trim();
  if (!url) throw new Error('Accesso con account non configurato');
  // Come per la registrazione: redirect_to va nella query REST Supabase (/auth/v1/recover?redirect_to=...).
  const r = await fetch(buildAuthRedirectUrl(url, '/auth/v1/recover'), {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      apikey: anonKey,
    },
    body: JSON.stringify({ email }),
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile inviare il link di ripristino.'));
  }
}

export async function updateRecoveredPassword(
  newPassword: string,
  accessToken: string,
): Promise<void> {
  const url = (process.env.EXPO_PUBLIC_SUPABASE_URL || '').trim().replace(/\/$/, '');
  const anonKey = (process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY || '').trim();
  if (!url) throw new Error('Accesso con account non configurato');
  if (!accessToken) throw new Error('Sessione di ripristino assente o scaduta.');
  const r = await fetch(`${url}/auth/v1/user`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      apikey: anonKey,
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({ password: newPassword }),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile aggiornare la password.'));
  }
}
