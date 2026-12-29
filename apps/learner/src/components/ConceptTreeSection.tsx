import React, { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import type { ConceptNode, ConceptTree } from '@formazione/contracts';
import { ErroreGenerazione } from '../api/errors';
import { secondiAttesaResidui, testoAttesaRipresa } from '../state/generazione';
import { useAsyncGenerationJob } from './generation/useAsyncGenerationJob';
import { Button, Notice, colors, useUiStyles } from './ui';
import { ConceptTreeViewer } from './ConceptTreeViewer';

export function ConceptTreeSection({
  extractionId,
  excludedPages,
  hasBlocks,
  onPracticeVoice,
  onPracticeQuiz,
}: {
  extractionId: string;
  excludedPages: number[];
  hasBlocks: boolean;
  onPracticeVoice?: (node: ConceptNode) => void;
  onPracticeQuiz?: (node: ConceptNode, branch: { id: string; title: string }, treeHash?: string) => void;
}) {
  const C = usePalette(), { dark } = useTheme(), s = useUiStyles();
  const [conceptTree, setConceptTree] = useState<ConceptTree | null>(null);
  const [starting, setStarting] = useState(false);
  const [conceptError, setConceptError] = useState('');
  const [failedResumeAt, setFailedResumeAt] = useState<string | null>(null);
  const [adessoMs, setAdessoMs] = useState(() => Date.now());

  const { activeJob, rehydrating, startConceptJob, cancelJob } = useAsyncGenerationJob({
    extractionId,
    jobKind: 'concept_tree',
    onConceptTreeCompleted: (tree) => {
      setStarting(false);
      setConceptError('');
      setFailedResumeAt(null);
      setConceptTree(tree);
    },
    onStopped: (job) => {
      setStarting(false);
      setFailedResumeAt(job.resumeAt ?? null);
      if (job.status === 'cancelled') {
        setConceptError(
          'Generazione della mappa interrotta: i blocchi già elaborati restano salvati e puoi riprenderla quando vuoi.',
        );
      } else {
        setConceptError(job.error?.message || 'Mappa concettuale non disponibile.');
      }
    },
  });

  const conceptBusy = starting || rehydrating || !!activeJob;
  const resumeAt = activeJob?.resumeAt ?? failedResumeAt ?? null;
  const secondiAttesa = secondiAttesaResidui(resumeAt, adessoMs);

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

  function generateConceptTree() {
    if (conceptBusy || secondiAttesa > 0) return;
    setStarting(true);
    setConceptError('');
    setFailedResumeAt(null);
    void startConceptJob(excludedPages)
      .then(() => {
        setStarting(false);
      })
      .catch((e) => {
        setStarting(false);
        if (e instanceof ErroreGenerazione && e.attesa?.resumeAt) {
          setFailedResumeAt(e.attesa.resumeAt);
        }
        setConceptError(e instanceof Error ? e.message : 'Mappa concettuale non disponibile.');
      });
  }

  const buttonLabel =
    secondiAttesa > 0
      ? `Attendi ${secondiAttesa}s prima di riprendere`
      : activeJob?.status === 'queued'
        ? 'In coda…'
        : conceptBusy
          ? 'Generazione mappa in corso…'
          : "Genera Mappa Concettuale con l'AI";

  return (
    <View
      style={[
        localStyles.conceptBox,
        dark && { backgroundColor: C.surface, borderColor: C.border },
      ]}
    >
      <Text style={[localStyles.conceptTitle, dark && { color: C.text }]}>
        🌳 Mappa Concettuale
      </Text>
      <Text style={s.muted}>
        Organizza automaticamente i concetti chiave estratti in un albero visivo per temi e
        sotto-concetti. Clicca sui nodi per aprire la scheda di dettaglio.
      </Text>
      <View style={s.row}>
        <Button
          label={buttonLabel}
          disabled={conceptBusy || secondiAttesa > 0 || !hasBlocks}
          onPress={generateConceptTree}
        />
        {conceptBusy && <ActivityIndicator color={dark ? C.teal : colors.teal} size="small" />}
        {conceptBusy && (
          <Button
            label="Interrompi"
            secondary
            onPress={() => {
              setStarting(false);
              void cancelJob();
            }}
          />
        )}
      </View>
      {activeJob?.status === 'queued' && (
        <Notice text="In coda: la mappa concettuale partirà automaticamente appena si libera il posto." />
      )}
      {!!activeJob && activeJob.status !== 'queued' && activeJob.progress.total > 0 && (
        <Notice
          text={`Avanzamento mappa: blocco ${activeJob.progress.completed} di ${activeJob.progress.total}.`}
        />
      )}
      {secondiAttesa > 0 && <Notice text={testoAttesaRipresa(resumeAt, secondiAttesa)} />}
      {!!conceptError && <Notice text={conceptError} error />}
      {conceptTree && conceptTree.complete === false && (
        <View style={localStyles.partialBanner}>
          <Notice text="⚠️ La mappa è parziale: alcuni blocchi non sono stati elaborati." />
          <Button
            label="Riprendi la mappa"
            disabled={conceptBusy || secondiAttesa > 0}
            onPress={generateConceptTree}
          />
        </View>
      )}
      {conceptTree && (
        <ConceptTreeViewer
          tree={conceptTree}
          onPracticeVoice={onPracticeVoice}
          onPracticeQuiz={
            onPracticeQuiz
              ? (node, branch) => onPracticeQuiz(node, branch, conceptTree?.treeHash)
              : undefined
          }
        />
      )}
    </View>
  );
}

const localStyles = StyleSheet.create({
  conceptBox: {
    backgroundColor: '#f8fafc',
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.line,
    padding: 16,
    gap: 12,
  },
  conceptTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: colors.navy,
  },
  partialBanner: {
    gap: 8,
  },
});
