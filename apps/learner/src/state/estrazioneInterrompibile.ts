/** Estrazione delle fonti come operazione lunga interrompibile (richiesta del
 * committente del 21 dicembre 2026): logica tenuta fuori da ImportScreen per il
 * limite di righe dei sorgenti. L'interruzione chiude l'attesa locale; il server
 * termina la lettura appena possibile e non salva un'estrazione parziale. */
import type { PageSelection } from '@formazione/contracts';
import { extractDocument, type Document, type Extraction } from '../api/documents';
import {
  eInterruzione,
  type TipoOperazione,
} from '../components/operazioni/OperazioneInterrompibile';

export type EseguiOperazione = (
  tipo: TipoOperazione,
  etichetta: string,
  lavoro: (segnale: AbortSignal, interrompi: () => void) => Promise<void>,
  fermaServer?: () => void,
) => void;

export function estrazioneInterrompibile({
  esegui,
  document,
  sel,
  engine,
  setBusy,
  setError,
  onRisultato,
  onInterrompi,
}: {
  esegui: EseguiOperazione;
  document: Document;
  sel: PageSelection;
  engine: 'native' | 'docling' | 'trascrizione';
  setBusy: (v: boolean) => void;
  setError: (v: string) => void;
  onRisultato: (e: Extraction) => void;
  onInterrompi: (fn: (() => void) | null) => void;
}) {
  esegui('estrazione', `la lettura di «${document.name}»`, async (segnale, interrompi) => {
    onInterrompi(interrompi);
    setBusy(true);
    setError('');
    try {
      onRisultato(await extractDocument(document.id, sel, engine, segnale));
    } catch (e) {
      if (eInterruzione(e, segnale)) setError('Lettura interrotta: puoi riavviarla quando vuoi.');
      else setError(e instanceof Error ? e.message : 'Estrazione non riuscita.');
    } finally {
      onInterrompi(null);
      setBusy(false);
    }
  });
}
