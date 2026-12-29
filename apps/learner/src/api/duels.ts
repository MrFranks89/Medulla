import {
  type DuelloVista,
  DuelloVistaSchema,
  type DuelloCreatoRisposta,
  DuelloCreatoRispostaSchema,
  type CreaDuelloRichiesta,
  CreaDuelloRichiestaSchema,
  type AnteprimaInvitoDuello,
  AnteprimaInvitoDuelloSchema,
  type IniziaGiocataRisposta,
  IniziaGiocataRispostaSchema,
  type ConsegnaRichiesta,
  ConsegnaRichiestaSchema,
  type ConsegnaRisposta,
  ConsegnaRispostaSchema,
  type RisultatoDuelloRisposta,
  RisultatoDuelloRispostaSchema,
} from '@formazione/contracts';
import { apiErrorMessage } from './errors';
import { authedFetch } from './account';

export function normalizeDuelCode(raw: string): string {
  const trimmed = raw.trim().toUpperCase();
  if (!trimmed) return '';
  if (trimmed.startsWith('DUE-')) return trimmed;
  if (trimmed.length === 8) return `DUE-${trimmed}`;
  return trimmed;
}

export async function createDuel(
  req: CreaDuelloRichiesta,
  signal?: AbortSignal,
): Promise<DuelloCreatoRisposta> {
  const parsed = CreaDuelloRichiestaSchema.parse(req);
  const r = await authedFetch('/duels', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(parsed),
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile creare il duello.'));
  }
  return DuelloCreatoRispostaSchema.parse(data);
}

export async function getDuels(
  params?: { limit?: number; cursor?: string },
  signal?: AbortSignal,
): Promise<DuelloVista[]> {
  const query = new URLSearchParams();
  if (params?.limit) query.set('limit', String(params.limit));
  if (params?.cursor) query.set('cursor', params.cursor);
  const qs = query.toString() ? `?${query.toString()}` : '';

  const r = await authedFetch(`/duels${qs}`, {
    method: 'GET',
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile recuperare i duelli.'));
  }
  const items = Array.isArray(data) ? data : (data.duelli || data.items || []);
  return items.map((item: unknown) => DuelloVistaSchema.parse(item));
}

export async function getDuel(duelloId: string, signal?: AbortSignal): Promise<DuelloVista> {
  const r = await authedFetch(`/duels/${duelloId}`, {
    method: 'GET',
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Duello non trovato o inaccessibile.'));
  }
  return DuelloVistaSchema.parse(data);
}

export async function getDuelInvite(
  codice: string,
  signal?: AbortSignal,
): Promise<AnteprimaInvitoDuello> {
  const cleanCode = normalizeDuelCode(codice);
  const r = await authedFetch(`/duels/invite/${cleanCode}`, {
    method: 'GET',
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Invito duello non valido o scaduto.'));
  }
  return AnteprimaInvitoDuelloSchema.parse(data);
}

export async function acceptDuel(
  duelloId: string,
  codice_invito: string,
  signal?: AbortSignal,
): Promise<DuelloVista> {
  const r = await authedFetch(`/duels/${duelloId}/accept`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ codice_invito }),
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile accettare il duello.'));
  }
  return DuelloVistaSchema.parse(data);
}

export async function startDuel(
  duelloId: string,
  signal?: AbortSignal,
): Promise<IniziaGiocataRisposta> {
  const r = await authedFetch(`/duels/${duelloId}/start`, {
    method: 'POST',
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile avviare la giocata.'));
  }
  return IniziaGiocataRispostaSchema.parse(data);
}

export async function submitDuel(
  duelloId: string,
  richiesta: ConsegnaRichiesta,
  signal?: AbortSignal,
): Promise<ConsegnaRisposta> {
  const parsed = ConsegnaRichiestaSchema.parse(richiesta);
  const r = await authedFetch(`/duels/${duelloId}/submit`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(parsed),
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile consegnare le risposte del duello.'));
  }
  return ConsegnaRispostaSchema.parse(data);
}

export async function getDuelResult(
  duelloId: string,
  signal?: AbortSignal,
): Promise<RisultatoDuelloRisposta> {
  const r = await authedFetch(`/duels/${duelloId}/result`, {
    method: 'GET',
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Risultato duello non disponibile.'));
  }
  return RisultatoDuelloRispostaSchema.parse(data);
}

export async function cancelDuel(duelloId: string, signal?: AbortSignal): Promise<void> {
  const r = await authedFetch(`/duels/${duelloId}/cancel`, {
    method: 'POST',
    signal,
  });
  const data = await r.json();
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile annullare il duello.'));
  }
}
