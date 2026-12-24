export function apiErrorMessage(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== 'object') return fallback;
  const detail = (payload as { detail?: unknown }).detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (detail && typeof detail === 'object') {
    const message = (detail as { message?: unknown }).message;
    if (typeof message === 'string' && message.trim()) return message;
  }
  return fallback;
}

/** Codice macchina dell'errore (`detail.code`), per reagire a casi specifici
 * (es. 'generation_in_progress' per la finestra di conflitto tra due generazioni). */
export function apiErrorCode(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object') return null;
  const detail = (payload as { detail?: unknown }).detail;
  if (!detail || typeof detail !== 'object') return null;
  const code = (detail as { code?: unknown }).code;
  return typeof code === 'string' && code.trim() ? code : null;
}

/** Blocchi salvati di una generazione interrotta (services/api, ripresa_generazione.py). */
export type BlocchiSalvati = { salvati: number; totali: number };

/** Finestra di attesa (Retry-After) restituita dal server in caso di 429 / cooldown. */
export type AttesaRipresa = { retryAfterSeconds: number; resumeAt: string };

/** `detail.savedChunks` e `detail.totalChunks` della risposta d'errore di POST /extractions/{id}/generate,
 * presenti quando fallisce un blocco; null se mancano o non sono coerenti. */
export function blocchiSalvati(payload: unknown): BlocchiSalvati | null {
  if (!payload || typeof payload !== 'object') return null;
  const detail = (payload as { detail?: unknown }).detail;
  if (!detail || typeof detail !== 'object') return null;
  const { savedChunks, totalChunks } = detail as { savedChunks?: unknown; totalChunks?: unknown };
  if (!Number.isInteger(savedChunks) || !Number.isInteger(totalChunks)) return null;
  const salvati = savedChunks as number;
  const totali = totalChunks as number;
  if (salvati < 0 || totali < 1 || salvati > totali) return null;
  return { salvati, totali };
}

/** `detail.retryAfterSeconds` e `detail.resumeAt` della risposta d'errore, solo se presenti e validi. */
export function attesaRipresa(payload: unknown): AttesaRipresa | null {
  if (!payload || typeof payload !== 'object') return null;
  const detail = (payload as { detail?: unknown }).detail;
  if (!detail || typeof detail !== 'object') return null;
  const { retryAfterSeconds, resumeAt } = detail as {
    retryAfterSeconds?: unknown;
    resumeAt?: unknown;
  };
  if (
    typeof retryAfterSeconds !== 'number' ||
    !Number.isFinite(retryAfterSeconds) ||
    retryAfterSeconds <= 0 ||
    typeof resumeAt !== 'string' ||
    !resumeAt.trim()
  ) {
    return null;
  }
  return { retryAfterSeconds: Math.ceil(retryAfterSeconds), resumeAt: resumeAt.trim() };
}

/** Errore della generazione con i blocchi salvati e l'eventuale finestra di attesa indicata dal server. */
export class ErroreGenerazione extends Error {
  readonly ripresa: BlocchiSalvati | null;
  readonly codice: string | null;
  readonly attesa: AttesaRipresa | null;
  constructor(
    message: string,
    ripresa: BlocchiSalvati | null,
    codice: string | null = null,
    attesa: AttesaRipresa | null = null,
  ) {
    super(message);
    this.name = 'ErroreGenerazione';
    this.ripresa = ripresa;
    this.codice = codice;
    this.attesa = attesa;
  }
}
