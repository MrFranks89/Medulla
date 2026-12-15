import { apiUrl } from './documents';
import { apiErrorMessage } from './errors';
import { authedFetch } from './account';

// Forma di GET/PUT /settings (services/api/formazione_api/impostazioni.py, stato()).
export type ModelloImpostazioni = {
  id: string;
  inputUsdPerMTok: string;
  outputUsdPerMTok: string;
  cachedInputUsdPerMTok: string;
};
export type FornitoreImpostazioni = {
  id: string;
  label: string;
  keyConfigured: boolean;
  keyLast4: string | null;
  model: string | null;
  modelPriced: boolean | null;
  models: ModelloImpostazioni[];
  perCallOverheadMeasured: boolean;
  notice: string | null;
  dataNotice: string | null;
};
export type Impostazioni = {
  configured: boolean;
  activeProvider: string | null;
  activeModel: string | null;
  providers: FornitoreImpostazioni[];
};
export type CorpoImpostazioni = {
  provider: string;
  model: string;
  apiKey?: string;
  removeKey?: true;
};

async function richiesta(init?: RequestInit): Promise<Impostazioni> {
  let response: Response;
  try {
    response = await authedFetch('/settings', init);
  } catch {
    throw new Error(`Server non raggiungibile (${apiUrl}). Avvia l’API con «Avvia Medulla».`);
  }
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new Error(apiErrorMessage(result, 'Impostazioni non disponibili.'));
  return result as Impostazioni;
}
export type AiConfigStatus = {
  provider: string | null;
  model: string | null;
  configured: boolean;
};

export async function leggiConfigAi(): Promise<AiConfigStatus> {
  const response = await authedFetch('/config/ai');
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(apiErrorMessage(data, 'Stato configurazione AI non disponibile.'));
  }
  return {
    provider: typeof data?.provider === 'string' ? data.provider : null,
    model: typeof data?.model === 'string' ? data.model : null,
    configured: Boolean(data?.configured),
  };
}

export async function leggiImpostazioni(): Promise<Impostazioni | null> {
  // Fuori dal computer dell'operatore (produzione) /settings risponde 403
  // local_only: è la condizione normale, non un errore da mostrare. Ritorna
  // null e l'app prosegue senza aprire le Impostazioni all'avvio.
  try {
    return await richiesta();
  } catch (e) {
    if (e instanceof Error && e.message.includes('solo da questo computer')) return null;
    throw e;
  }
}
export function salvaImpostazioni(corpo: CorpoImpostazioni) {
  return richiesta({
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(corpo),
  });
}
