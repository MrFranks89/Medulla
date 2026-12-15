// Recupero password via Supabase, estratto da account.ts per la regola delle
// 400 righe. account.ts lo re-esporta: gli import esistenti non cambiano.
import { apiErrorMessage } from './errors';

export async function requestPasswordReset(email: string): Promise<void> {
  const url = (process.env.EXPO_PUBLIC_SUPABASE_URL || '').trim().replace(/\/$/, '');
  const anonKey = (process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY || '').trim();
  if (!url) throw new Error('Accesso con account non configurato');
  // Come per la registrazione: il link di ripristino torna alla pagina corrente.
  const redirectTo =
    typeof window !== 'undefined' && window.location
      ? `${window.location.origin}${window.location.pathname}`
      : undefined;
  const r = await fetch(`${url}/auth/v1/recover`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      apikey: anonKey,
    },
    body: JSON.stringify({ email, ...(redirectTo ? { redirect_to: redirectTo } : {}) }),
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile inviare il link di ripristino.'));
  }
}
