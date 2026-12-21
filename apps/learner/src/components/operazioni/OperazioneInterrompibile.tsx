/**
 * Operazioni lunghe interrompibili (generazione corso, mappa concettuale, estrazione fonti).
 *
 * Richieste del committente del 21 dicembre 2026:
 * 1. un pulsante «Interrompi» per ogni operazione lunga;
 * 2. se si avvia una seconda operazione mentre una è in corso, una finestra chiede se
 *    terminare quella in background o continuare quella in corso.
 *
 * Il registro è uno solo per tutta l'app: in un dato momento c'è al massimo un'operazione
 * lunga. L'interruzione agisce due volte: chiude l'attesa locale (AbortController) e, se
 * prevista, avvisa il server (fermaServer), che ferma il ciclo a blocchi e conserva il
 * lavoro già fatto per una ripresa successiva.
 */
import React, { useCallback, useRef, useState } from 'react';
import { Modal, Text, View } from 'react-native';
import { Button, useUiStyles } from '../ui';

export type TipoOperazione = 'generazione' | 'mappa' | 'estrazione';

export type Operazione = {
  tipo: TipoOperazione;
  etichetta: string;
  controller: AbortController;
  fermaServer?: () => void;
};

let inCorso: Operazione | null = null;

export function operazioneInCorso(): Operazione | null {
  return inCorso;
}

export function interrompiOperazione(op: Operazione): void {
  try {
    op.fermaServer?.();
  } catch {
    // Meglio sforzo: l'abort locale libera comunque l'app.
  }
  op.controller.abort();
}

type Conflitto = { altra: Operazione; prosegui: () => void };

/** Vero se l'errore nasce dall'interruzione richiesta dall'utente, non da un guasto. */
export function eInterruzione(error: unknown, segnale: AbortSignal): boolean {
  return segnale.aborted || (error instanceof Error && error.name === 'AbortError');
}

export function useOperazioneInterrompibile() {
  const [conflitto, setConflitto] = useState<Conflitto | null>(null);
  const mia = useRef<Operazione | null>(null);

  /**
   * Esegue `lavoro` come operazione lunga. Se un'altra operazione è in corso, non parte:
   * apre la finestra di conflitto e parte solo se l'utente sceglie di terminare l'altra.
   * `lavoro` riceve il segnale di interruzione e la funzione «interrompi» del pulsante.
   */
  const esegui = useCallback(
    (
      tipo: TipoOperazione,
      etichetta: string,
      lavoro: (segnale: AbortSignal, interrompi: () => void) => Promise<void>,
      fermaServer?: () => void,
    ) => {
      const avvia = () => {
        const op: Operazione = { tipo, etichetta, controller: new AbortController(), fermaServer };
        inCorso = op;
        mia.current = op;
        void lavoro(op.controller.signal, () => interrompiOperazione(op)).finally(() => {
          if (inCorso === op) inCorso = null;
          if (mia.current === op) mia.current = null;
        });
      };
      const altra = operazioneInCorso();
      if (altra && altra !== mia.current) {
        setConflitto({
          altra,
          prosegui: () => {
            setConflitto(null);
            interrompiOperazione(altra);
            avvia();
          },
        });
        return;
      }
      avvia();
    },
    [],
  );

  const s = useUiStyles();
  const elementoConflitto = (
    <Modal visible={!!conflitto} transparent animationType="fade" onRequestClose={() => setConflitto(null)}>
      <View
        style={{
          flex: 1,
          backgroundColor: 'rgba(0,0,0,0.55)',
          justifyContent: 'center',
          padding: 28,
        }}
      >
        <View
          accessibilityRole="alert"
          style={{
            backgroundColor: 'white',
            borderRadius: 16,
            padding: 22,
            gap: 14,
            maxWidth: 520,
            alignSelf: 'center',
            width: '100%',
          }}
        >
          <Text style={s.subtitle}>C'è già un'operazione in corso</Text>
          <Text style={s.body}>
            {conflitto
              ? `In questo momento è in corso: ${conflitto.altra.etichetta}. Puoi terminarla e avviare la nuova operazione, oppure lasciarla finire.`
              : ''}
          </Text>
          <View style={s.row}>
            <Button
              label="Termina quella in corso e avvia questa"
              onPress={() => conflitto?.prosegui()}
            />
            <Button
              label="Continua quella in corso"
              secondary
              onPress={() => setConflitto(null)}
            />
          </View>
        </View>
      </View>
    </Modal>
  );

  return { esegui, elementoConflitto };
}
