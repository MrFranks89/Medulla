import {
  type ReferralStato,
  ReferralStatoSchema,
  type RiscattoRisposta,
  RiscattoRispostaSchema,
  RiscattoRichiestaSchema,
} from '@formazione/contracts';
import { apiErrorMessage } from './errors';
import { authedFetch } from './account';

export const DEFAULT_MEDULLA_PUBLIC_URL =
  'https://www.francas.it/provasito/formazione/medulla/app/';

export function normalizeReferralCode(raw: string): string {
  const trimmed = raw.trim().toUpperCase();
  if (!trimmed) return '';
  if (trimmed.startsWith('REF-')) return trimmed;
  if (trimmed.length === 8) return `REF-${trimmed}`;
  return trimmed;
}

export function getPublicAppBaseUrl(override?: string): string {
  const envUrl = (process.env.EXPO_PUBLIC_APP_PUBLIC_URL || '').trim();
  const explicit = (override || envUrl).trim();
  if (explicit && /^https?:\/\//i.test(explicit)) {
    return explicit.endsWith('/') ? explicit : `${explicit}/`;
  }
  if (typeof window !== 'undefined' && window.location?.origin && /^https?:\/\//i.test(window.location.origin)) {
    const base = `${window.location.origin}${window.location.pathname || '/'}`;
    return base.endsWith('/') ? base : `${base}/`;
  }
  return DEFAULT_MEDULLA_PUBLIC_URL;
}

export function buildReferralShareUrl(
  codice: string,
  inviteToken?: string,
  appBaseUrl?: string,
): string {
  const clean = normalizeReferralCode(codice);
  const base = getPublicAppBaseUrl(appBaseUrl);
  const params = new URLSearchParams();
  params.set('ref', clean);
  if (inviteToken && inviteToken.trim()) {
    params.set('invite', inviteToken.trim());
  }
  return `${base}?${params.toString()}`;
}

export function sanitizeInviterName(nomeVisualizzato?: string | null): string {
  if (!nomeVisualizzato) return 'Un tuo amico';
  const clean = nomeVisualizzato.replace(/[\r\n]+/g, ' ').replace(/\s+/g, ' ').trim();
  if (!clean || clean.includes('@')) return 'Un tuo amico';
  return clean.slice(0, 60);
}

export function buildInviteMessage(
  nomeVisualizzato: string | null | undefined,
  link: string,
): string {
  const nome = sanitizeInviterName(nomeVisualizzato);
  return `${nome} ti invita a iscriverti a Medulla. Ecco un voucher da 5 euro per te\n\n${link}`;
}

export function buildWhatsAppShareUrl(message: string): string {
  return `https://wa.me/?text=${encodeURIComponent(message)}`;
}

export interface PreparedWhatsAppInvite {
  invito_id: string;
  codice: string;
  invite_token: string;
  link: string;
  messaggio: string;
  canale: 'whatsapp';
  stato: 'prepared';
}

export interface EmailInviteResult {
  invito_id: string;
  stato: string;
  email_stato: string;
  duplicato?: boolean;
}

export async function prepareWhatsAppInvite(
  signal?: AbortSignal,
): Promise<PreparedWhatsAppInvite> {
  const r = await authedFetch('/referral/invites/prepare', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ canale: 'whatsapp' }),
    signal,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile preparare il link di invito.'));
  }
  return data as PreparedWhatsAppInvite;
}

export async function sendEmailInvite(
  email: string,
  signal?: AbortSignal,
): Promise<EmailInviteResult> {
  const normalized = email.trim().toLowerCase();
  const r = await authedFetch('/referral/invites/email', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: normalized }),
    signal,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile inviare l’email di invito.'));
  }
  return data as EmailInviteResult;
}

export async function getReferralMe(signal?: AbortSignal): Promise<ReferralStato> {
  const r = await authedFetch('/referral/me', {
    method: 'GET',
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile recuperare lo stato referral.'));
  }
  return ReferralStatoSchema.parse(data);
}

export async function redeemReferralCode(
  rawCode: string,
  signal?: AbortSignal,
): Promise<RiscattoRisposta> {
  const cleanCode = normalizeReferralCode(rawCode);
  const body = RiscattoRichiestaSchema.parse({ codice: cleanCode });
  const r = await authedFetch('/referral/redeem', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile riscattare il codice referral.'));
  }
  return RiscattoRispostaSchema.parse(data);
}
