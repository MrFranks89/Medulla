import { erroreSogliaMinima, sogliaMinima } from '@formazione/contracts';
import type { GenerationConfig, GenerationEstimate } from '../api/generation';
import type { BlocchiSalvati } from '../api/errors';

/** Testo della configurazione del servizio di generazione. */
export function messaggioConfigurazione(config: GenerationConfig | null): string {
  if (config?.configured) {
    return 'Il servizio di generazione è attivo.';
  }
  if (!config) {
    return 'Il servizio di generazione non è ancora pronto: attendi qualche istante.';
  }
  return 'Il servizio di generazione non è attivo: contatta l’amministratore.';
}

const CODICI_DIMENSIONE_ECCESSIVA = new Set([
  'document_too_large',
  'over_course_limit',
  'budget_exceeded',
]);

export const MESSAGGIO_DOCUMENTO_TROPPO_GRANDE =
  'Il documento è troppo grande per una generazione unica: seleziona un capitolo o un intervallo di pagine più piccolo.';

function eRifiutoPerDimensione(stima: GenerationEstimate): boolean {
  const code = stima.refusal?.code;
  const reason = stima.refusal?.reason;
  return (
    (typeof code === 'string' && CODICI_DIMENSIONE_ECCESSIVA.has(code)) ||
    reason === 'document_too_large'
  );
}

/** Riga informativa del preventivo sopra la generazione; `bloccante` se il server rifiuta la richiesta. */
export function testoPreventivo(stima: GenerationEstimate | null): {
  testo: string;
  bloccante: boolean;
} {
  if (!stima) return { testo: 'Preparazione in corso…', bloccante: true };
  if ((!stima.available || !stima.allowed) && eRifiutoPerDimensione(stima)) {
    return {
      testo: MESSAGGIO_DOCUMENTO_TROPPO_GRANDE,
      bloccante: true,
    };
  }
  if (!stima.available) {
    return {
      testo: 'La generazione non è disponibile al momento: riprova più tardi.',
      bloccante: true,
    };
  }
  if (!stima.allowed) {
    return {
      testo: 'La generazione non è disponibile al momento: riprova più tardi.',
      bloccante: true,
    };
  }
  return { testo: `Elaborazione pronta (${blocchiStima(stima)}).`, bloccante: false };
}

/** [1,3] → «pagine 1 e 3». */
export function elencoPagine(pagine: number[]): string {
  const t = [...pagine].sort((a, b) => a - b).map(String);
  return t.length === 1
    ? `pagina ${t[0]}`
    : `pagine ${t.slice(0, -1).join(', ')} e ${t[t.length - 1]}`;
}

/** Avviso per le pagine non lette che il server segnala nel preventivo (`unreadPages`). */
export function testoPagineNonLette(pagine: number[]): string {
  return `Pagine non lette: ${elencoPagine(pagine)} (scansioni senza testo o OCR senza testo utile). Il corso non si genera finché restano: estrai di nuovo con l’OCR, cambia intervallo oppure escludile.`;
}

export function testoEsclusione(pagine: number[]): string {
  return `Escluse dal corso su richiesta: ${elencoPagine(pagine)}. Non saranno elaborate e l’esclusione resterà annotata nel corso.`;
}

/** Preventivo sulle stesse pagine che la generazione manderebbe: le escluse non contano. */
export function percorsoPreventivo(id: string, escluse: number[]): string {
  const query = escluse.map((p) => `excludePages=${p}`).join('&');
  return `/extractions/${id}/generation-estimate${query ? `?${query}` : ''}`;
}

export type ExamRulesPayload = {
  examMode?: 'auto' | 'practice' | 'gate';
  passingScoreCheck?: number;
  passingScoreGate?: number | null;
  maxAttempts?: number | null;
};

/** Valida coerenza delle soglie rispetto a `questionsPerCheck` (minimo 60%, massimo N). */
export function erroreRegoleVerifica(
  questionsPerCheck: number,
  passingScoreCheck?: number,
  passingScoreGate?: number | null,
): string | null {
  const min = sogliaMinima(questionsPerCheck);
  if (passingScoreCheck !== undefined) {
    if (!Number.isInteger(passingScoreCheck) || passingScoreCheck > questionsPerCheck) {
      return `Test di controllo: la soglia (${passingScoreCheck}) non può superare le domande per verifica (${questionsPerCheck}).`;
    }
    const err = erroreSogliaMinima(passingScoreCheck, questionsPerCheck);
    if (err) return `Test di controllo: ${err} (scegli tra ${min} e ${questionsPerCheck}).`;
  }
  if (passingScoreGate !== undefined && passingScoreGate !== null) {
    if (!Number.isInteger(passingScoreGate) || passingScoreGate > questionsPerCheck) {
      return `Esame di sbarramento: la soglia (${passingScoreGate}) non può superare le domande per verifica (${questionsPerCheck}).`;
    }
    const err = erroreSogliaMinima(passingScoreGate, questionsPerCheck);
    if (err) return `Esame di sbarramento: ${err} (scegli tra ${min} e ${questionsPerCheck}).`;
  }
  return null;
}

/** Corpo di POST /extractions/{id}/generate. Titolo e `acknowledgeWarnings` non entrano nell'impronta
 * dei blocchi salvati (ripresa_generazione.py), le pagine escluse sì: riprovando con lo stesso corpo si
 * riparte dal primo blocco mancante. `restart` solo quando si ricomincia da capo. */
export function corpoGenerazione(
  title: string,
  acknowledgeWarnings: boolean,
  escluse: number[],
  ricomincia = false,
  questionsPerCheck = 2,
  passingScoreCheck?: number,
  passingScoreGate?: number | null,
  examMode?: 'auto' | 'practice' | 'gate',
  maxAttempts?: number | null,
) {
  if (
    maxAttempts !== undefined &&
    maxAttempts !== null &&
    (!Number.isInteger(maxAttempts) || maxAttempts < 1)
  ) {
    throw new Error('I tentativi massimi devono essere un numero intero positivo oppure vuoti.');
  }
  const errSoglia = erroreRegoleVerifica(questionsPerCheck, passingScoreCheck, passingScoreGate);
  if (errSoglia) {
    throw new Error(errSoglia);
  }
  return {
    title,
    acknowledgeWarnings,
    excludePages: escluse,
    questionsPerCheck,
    ...(examMode && examMode !== 'auto' ? { examMode } : {}),
    ...(passingScoreCheck !== undefined ? { passingScoreCheck } : {}),
    ...(passingScoreGate !== undefined && passingScoreGate !== null ? { passingScoreGate } : {}),
    ...(maxAttempts !== undefined && maxAttempts !== null ? { maxAttempts } : {}),
    ...(ricomincia ? { restart: true } : {}),
  };
}

/** Blocchi del preventivo: «4 blocchi», oppure con blocchi salvati («2 blocchi da generare su 4: 2 già salvati»). */
export function blocchiStima(stima: GenerationEstimate): string {
  const n = stima.chunks ?? 0;
  const blocchi = n === 1 ? '1 blocco' : `${n} blocchi`;
  if (!stima.savedChunks || !stima.totalChunks) return blocchi;
  return `${blocchi} da generare su ${stima.totalChunks}: ${stima.savedChunks} già salvati`;
}

/** Blocchi salvati da riprendere. */
export function statoRipresa(
  dallErrore: BlocchiSalvati | null,
  stima: GenerationEstimate | null,
): BlocchiSalvati | null {
  const ripresa =
    stima && typeof stima.savedChunks === 'number' && typeof stima.totalChunks === 'number'
      ? { salvati: stima.savedChunks, totali: stima.totalChunks }
      : dallErrore;
  return ripresa && ripresa.salvati > 0 ? ripresa : null;
}

export function testoRipresa({ salvati, totali }: BlocchiSalvati): string {
  if (salvati >= totali) {
    return `Tutti i ${totali} blocchi sono salvati: riprovando si ricompone il corso.`;
  }
  return `${salvati} di ${totali} blocchi salvati: riprovando si riparte dal blocco ${salvati + 1} per completare il corso.`;
}

export function etichettaGenerazione(
  busy: boolean,
  ripresa: BlocchiSalvati | null,
  secondiAttesa = 0,
): string {
  if (busy) return 'Generazione in corso…';
  if (secondiAttesa > 0) return `In attesa (${secondiAttesa}s)…`;
  return ripresa ? 'Riprendi la generazione' : 'Genera il corso';
}

/** Nota preventiva per documenti ampi (molti blocchi): avvisa sui checkpoint automatici. */
export function testoLavoroLungo(stima: GenerationEstimate | null): string | null {
  if (!stima?.isLongJob) return null;
  return 'Documento ampio: la generazione procede a blocchi con salvataggio automatico dei progressi. In caso di pausa potrai riprendere dal punto raggiunto.';
}

/** Secondi residui fino a `resumeAt` ISO UTC rispetto a `adessoMs`; 0 se assente o già scaduto. */
export function secondiAttesaResidui(resumeAt: string | null | undefined, adessoMs = Date.now()): number {
  if (!resumeAt) return 0;
  const target = Date.parse(resumeAt);
  if (!Number.isFinite(target)) return 0;
  const diff = Math.ceil((target - adessoMs) / 1000);
  return diff > 0 ? diff : 0;
}

/** Formatta l'attesa di ripresa senza inventare mai una durata se il server non ha fornito `resumeAt`. */
export function testoAttesaRipresa(resumeAt: string | null | undefined, secondiResidui: number): string {
  if (resumeAt && secondiResidui > 0) {
    const dt = new Date(resumeAt);
    const orario = Number.isFinite(dt.getTime())
      ? dt.toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
      : null;
    const durata =
      secondiResidui >= 60
        ? `${Math.floor(secondiResidui / 60)} min ${secondiResidui % 60} s`
        : `${secondiResidui} s`;
    return orario
      ? `Ripresa in attesa fino alle ${orario} (${durata} rimanenti). I blocchi completati sono salvati.`
      : `Ripresa in attesa (${durata} rimanenti). I blocchi completati sono salvati.`;
  }
  return 'Servizio temporaneamente occupato. I blocchi completati sono salvati: puoi riprovare tra qualche istante.';
}
