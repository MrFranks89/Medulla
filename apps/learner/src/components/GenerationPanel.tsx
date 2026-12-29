import React, { useEffect, useState, useRef } from 'react';
import { View, Text, TextInput, Switch, StyleSheet, Pressable, ActivityIndicator } from 'react-native';
import {
  generationConfig, generationEstimate, generateDraft, cancelGeneration, startGenerationJob,
  type GenerationConfig, type GenerationEstimate, type Draft, type DraftUsage,
} from '../api/generation';
import { ErroreGenerazione, type AttesaRipresa, type BlocchiSalvati } from '../api/errors';
import { eInterruzione, useOperazioneInterrompibile } from './operazioni/OperazioneInterrompibile';
import { GenerationStatusBanner } from './generation/GenerationStatusBanner';
import { SelettoreDomandeVerifica } from './generation/SelettoreDomandeVerifica';
import { useAsyncGenerationJob } from './generation/useAsyncGenerationJob';
import {
  erroreRegoleVerifica, etichettaGenerazione, messaggioConfigurazione,
  secondiAttesaResidui, statoRipresa, testoEsclusione, testoPagineNonLette, testoPreventivo,
} from '../state/generazione';
import { seguiImpostazioni } from '../state/impostazioni';
import { notifyAccountDataChanged } from '../state/accountEvents';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import type { Extraction } from '../api/documents';
import { Button, Notice, useUiStyles, colors } from './ui';
import { EstimateCard } from './EstimateCard';
import { RiquadriSviluppo } from './RiquadriSviluppo';

/** Titolo iniziale del corso: il nome del libro o del file immesso dall'utente, senza estensione.
 * Solo se il nome non è leggibile il campo resta bianco (richiesta del committente del 3 dicembre 2026). */
export function titoloDaNomeFile(nome?: string | null): string {
  if (!nome) return '';
  const base = nome.replace(/\.[A-Za-z0-9]{1,8}$/, '').trim();
  return base;
}

export function GenerationPanel({
  extraction,
  onDraft,
  excludedPages,
  onExcludedPagesChange,
  examMode,
  questionsPerCheck: controlledQuestionsPerCheck,
  passingScoreCheck,
  passingScoreGate,
  maxAttempts,
  onChangeQuestionsPerCheck,
  defaultTitle,
  isAdmin = false,
}: {
  extraction: Extraction;
  onDraft: (draft: Draft) => void;
  excludedPages?: number[];
  onExcludedPagesChange?: (pages: number[]) => void;
  examMode?: 'auto' | 'practice' | 'gate';
  questionsPerCheck?: 1 | 2 | 3;
  passingScoreCheck?: number;
  passingScoreGate?: number | null;
  maxAttempts?: number | null;
  onChangeQuestionsPerCheck?: (val: 1 | 2 | 3) => void;
  defaultTitle?: string | null;
  isAdmin?: boolean;
}) {
  const C = usePalette(), { dark } = useTheme(), s = useUiStyles();
  const [config, setConfig] = useState<GenerationConfig | null>(null);
  const [error, setError] = useState('');
  const [title, setTitle] = useState(() => titoloDaNomeFile(defaultTitle));
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [internalQpc, setInternalQpc] = useState<1 | 2 | 3>(2);
  const questionsPerCheck = controlledQuestionsPerCheck ?? internalQpc;
  const setQuestionsPerCheck = (v: 1 | 2 | 3) => {
    if (onChangeQuestionsPerCheck) onChangeQuestionsPerCheck(v);
    else setInternalQpc(v);
  };
  const erroreSoglie = erroreRegoleVerifica(
    questionsPerCheck,
    examMode === 'gate' ? undefined : passingScoreCheck,
    examMode === 'practice' ? undefined : passingScoreGate,
  );
  const [estimate, setEstimate] = useState<GenerationEstimate | null>(null);
  const [internalEscluse, setInternalEscluse] = useState<number[]>([]);
  // Token davvero spesi dall'ultima generazione riuscita (contatore del pannello di sviluppo).
  const [spesi, setSpesi] = useState<DraftUsage | null>(null);
  const [fallita, setFallita] = useState<{
    messaggio: string;
    ripresa: BlocchiSalvati | null;
    attesa?: AttesaRipresa | null;
  } | null>(null);
  const [adessoMs, setAdessoMs] = useState(() => Date.now());
  const { esegui, elementoConflitto } = useOperazioneInterrompibile();
  const interrompiRef = useRef<(() => void) | null>(null);
  const [conflittoServer, setConflittoServer] = useState(false);

  const escluse = excludedPages !== undefined ? excludedPages : internalEscluse;
  const escluseRef = useRef<number[]>(escluse);
  escluseRef.current = escluse;

  const nonLette = estimate?.unreadPages ?? [];
  const preventivo = testoPreventivo(estimate);
  const ripresa = statoRipresa(fallita?.ripresa ?? null, estimate);
  const { activeJob, rehydrating, startLongJob, cancelJob } = useAsyncGenerationJob({
    extractionId: extraction.id,
    onCompleted: (draft) => {
      setBusy(false);
      setSpesi(draft.usage ?? null);
      notifyAccountDataChanged();
      onDraft(draft);
    },
    onStopped: (job) => {
      setBusy(false);
      setFallita({
        messaggio: job.error?.message || 'Generazione interrotta: i blocchi completati sono salvati.',
        ripresa: job.savedChunks > 0 ? { salvati: job.savedChunks, totali: job.progress.total } : null,
        attesa: job.resumeAt ? { retryAfterSeconds: job.retryAfterSeconds ?? 0, resumeAt: job.resumeAt } : null,
      });
      void refresh();
    },
  });
  const isBusy = busy || rehydrating || !!activeJob;
  const resumeAt = activeJob?.resumeAt ?? estimate?.resumeAt ?? fallita?.attesa?.resumeAt ?? null;
  const secondiAttesa = secondiAttesaResidui(resumeAt, adessoMs);
  const alive = useRef(true);

  // Countdown locale leggero (nessun polling al server) finché resta un'attesa Retry-After attiva.
  useEffect(() => {
    if (!resumeAt || secondiAttesaResidui(resumeAt) <= 0) return;
    setAdessoMs(Date.now());
    const id = setInterval(() => {
      const now = Date.now();
      setAdessoMs(now);
      if (secondiAttesaResidui(resumeAt, now) <= 0) clearInterval(id);
    }, 1000);
    return () => clearInterval(id);
  }, [resumeAt]);

  async function refresh(targetPages?: number[]) {
    const pages = Array.isArray(targetPages) ? targetPages : escluseRef.current;
    try {
      setConfig(await generationConfig());
      const stima = await generationEstimate(extraction.id, pages);
      if (escluseRef.current === pages) setEstimate(stima);
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Servizio non raggiungibile.');
    }
  }

  useEffect(() => {
    alive.current = true;
    void refresh();
    return () => {
      alive.current = false;
    };
  }, []);

  // Aggiornamento stima al variare delle pagine escluse
  useEffect(() => {
    escluseRef.current = escluse;
    setEstimate(null);
    void refresh(escluse);
  }, [escluse]);

  // Dopo un salvataggio in Impostazioni: nuova configurazione e nuovo preventivo, senza ricaricare.
  useEffect(
    () =>
      seguiImpostazioni(() => {
        void refresh();
      }),
    [],
  );

  function cambiaEsclusione(pagine: number[]) {
    escluseRef.current = pagine;
    setEstimate(null);
    if (onExcludedPagesChange) {
      onExcludedPagesChange(pagine);
    } else {
      setInternalEscluse(pagine);
      void refresh(pagine);
    }
  }

  function generate(ricomincia = false) {
    if (isBusy) return;
    if (typeof startGenerationJob === 'function') {
      setBusy(true); setError(''); setFallita(null); setConflittoServer(false);
      void startLongJob({
        title, acknowledgeWarnings: ack, excludePages: escluseRef.current, restart: ricomincia,
        questionsPerCheck, passingScoreCheck, passingScoreGate, examMode, maxAttempts,
      }).catch((e) => {
        if (!alive.current) return;
        setBusy(false);
        if (e instanceof ErroreGenerazione && e.codice === 'generation_in_progress') setConflittoServer(true);
        else setFallita({
          messaggio: e instanceof Error ? e.message : 'Generazione non riuscita.',
          ripresa: e instanceof ErroreGenerazione ? e.ripresa : null,
          attesa: e instanceof ErroreGenerazione ? e.attesa : null,
        });
        void refresh();
      });
      return;
    }
    esegui(
      'generazione',
      `la generazione del corso «${title}»`,
      async (segnale, interrompi) => {
        interrompiRef.current = interrompi;
        setBusy(true);
        setError('');
        setFallita(null);
        setConflittoServer(false);
        try {
          const draft = await generateDraft(
            extraction.id,
            title,
            ack,
            escluseRef.current,
            ricomincia,
            questionsPerCheck,
            passingScoreCheck,
            passingScoreGate,
            segnale,
            examMode,
            maxAttempts,
          );
          if (alive.current) {
            setSpesi(draft.usage ?? null);
            notifyAccountDataChanged();
            onDraft(draft);
          }
        } catch (e) {
          if (!alive.current) return;
          if (eInterruzione(e, segnale)) {
            setFallita({
              messaggio: 'Generazione interrotta: i blocchi già elaborati restano salvati e puoi riprendere quando vuoi.',
              ripresa: null,
            });
          } else if (e instanceof ErroreGenerazione && e.codice === 'generation_in_progress') {
            setConflittoServer(true);
          } else {
            setFallita({
              messaggio: e instanceof Error ? e.message : 'Generazione non riuscita.',
              ripresa: e instanceof ErroreGenerazione ? e.ripresa : null,
              attesa: e instanceof ErroreGenerazione ? e.attesa : null,
            });
          }
          // Preventivo riletto: dopo un blocco fallito conta solo i blocchi mancanti.
          void refresh();
        } finally {
          interrompiRef.current = null;
          if (alive.current) setBusy(false);
        }
      },
      () => cancelGeneration(extraction.id),
    );
  }

  const disabledGenerate =
    isBusy ||
    secondiAttesa > 0 ||
    extraction.blocks.length === 0 ||
    !config?.configured ||
    preventivo.bloccante ||
    !!erroreSoglie ||
    !title.trim() ||
    (extraction.status === 'needs_review' && !ack);

  return (
    <View style={{ gap: 16 }}>
      <Text style={s.subtitle}>04 · Genera il corso</Text>

      {!config?.configured ? (
        <Notice text={messaggioConfigurazione(config)} />
      ) : (
        <EstimateCard config={config} estimate={estimate} preventivo={preventivo} isAdmin={isAdmin} />
      )}

      {nonLette.length > 0 && (
        <>
          <Notice error text={testoPagineNonLette(nonLette)} />
          <Button
            label="Escludi queste pagine e continua"
            disabled={isBusy}
            onPress={() => cambiaEsclusione([...escluse, ...nonLette])}
          />
        </>
      )}

      {escluse.length > 0 && (
        <>
          <Notice text={testoEsclusione(escluse)} />
          <Button
            label="Annulla esclusione"
            secondary
            disabled={isBusy}
            onPress={() => cambiaEsclusione([])}
          />
        </>
      )}

      <View style={localStyles.inputWrapper}>
        <View style={localStyles.inputLabelRow}>
          <Text style={[localStyles.inputLabel, dark && { color: C.text }]}>
            Titolo del corso da generare
          </Text>
          <Text style={[localStyles.inputHint, dark && { color: C.textMuted }]}>Obbligatorio</Text>
        </View>
        <TextInput
          accessibilityLabel="Titolo del corso"
          style={s.input}
          value={title}
          onChangeText={setTitle}
          editable={!isBusy}
          placeholder="Es. Corso di Formazione Generale"
          placeholderTextColor={dark ? C.textVeryDim : colors.muted}
        />
      </View>

      <View style={s.row}>
        <Switch
          accessibilityLabel="Ho verificato il testo estratto e gli avvisi"
          value={ack}
          onValueChange={setAck}
          disabled={isBusy}
        />
        <Text style={s.body}>Ho verificato il testo estratto e gli avvisi</Text>
      </View>

      <GenerationStatusBanner
        error={error}
        fallitaMessaggio={activeJob?.status === 'waiting_retry' ? null : (fallita?.messaggio ?? null)}
        resumeAt={resumeAt}
        secondiAttesa={secondiAttesa}
        ripresa={ripresa}
        progresso={activeJob?.progress ?? null} jobStatus={activeJob?.status ?? null}
        conflittoServer={conflittoServer}
        onTerminateAndStart={() => { setConflittoServer(false); void cancelGeneration(extraction.id).then(() => generate()); }}
        onDismissConflict={() => setConflittoServer(false)}
      />

      <SelettoreDomandeVerifica value={questionsPerCheck} onChange={setQuestionsPerCheck} disabled={isBusy} />
      {!!erroreSoglie && <Notice text={erroreSoglie} error />}

      <View style={localStyles.actionsRow}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={etichettaGenerazione(isBusy, ripresa, secondiAttesa)}
          accessibilityState={{ disabled: disabledGenerate, busy: isBusy }}
          disabled={disabledGenerate}
          onPress={() => generate()}
          style={({ pressed }) => [
            localStyles.primaryBtn,
            dark && { backgroundColor: '#0e7490' },
            disabledGenerate && localStyles.primaryBtnDisabled,
            pressed && !disabledGenerate && localStyles.primaryBtnPressed,
          ]}
        >
          {isBusy && <ActivityIndicator color="white" size="small" style={{ marginRight: 8 }} />}
          <Text style={localStyles.primaryBtnText}>
            {etichettaGenerazione(isBusy, ripresa, secondiAttesa)}
          </Text>
        </Pressable>
        {isBusy && (
          <Button
            label="Interrompi"
            secondary
            onPress={() => (activeJob ? void cancelJob() : interrompiRef.current?.())}
          />
        )}
        {!!ripresa && (
          <Button
            label="Ricomincia da capo"
            secondary
            disabled={disabledGenerate}
            onPress={() => generate(true)}
          />
        )}
      </View>
      {elementoConflitto}

      {isAdmin && <RiquadriSviluppo estimate={estimate} spesi={spesi} />}

      <Text style={s.muted}>
        La generazione può richiedere alcuni minuti. Il corso sarà salvato nel tuo account.
      </Text>
    </View>
  );
}

const localStyles = StyleSheet.create({
  inputWrapper: { gap: 6 },
  inputLabelRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  inputLabel: { fontSize: 15, fontWeight: '600', color: colors.navy },
  inputHint: { fontSize: 12, color: colors.muted },
  actionsRow: { flexDirection: 'row', gap: 12, flexWrap: 'wrap', alignItems: 'center' },
  primaryBtn: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center',
    backgroundColor: colors.teal, paddingHorizontal: 24, paddingVertical: 14, borderRadius: 12,
  },
  primaryBtnDisabled: { opacity: 0.45 },
  primaryBtnPressed: { opacity: 0.8 },
  primaryBtnText: { color: 'white', fontWeight: '700', fontSize: 15 },
});
