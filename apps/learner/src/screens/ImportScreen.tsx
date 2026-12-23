import React, { useState, useReducer, useMemo, useEffect, useRef } from 'react';
import { Text, View, Platform, Pressable } from 'react-native';
import * as Picker from 'expo-document-picker';
import { parsePageSelection, selectedPages, mergeIntervals, type PageSelection, type Course, type UtenteVista } from '@formazione/contracts';
import { uploadDocument, deleteDocument } from '../api/documents';
import { FORMATI_AMMESSI, tipiSelettore } from '../api/formats';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { Button, Card, Notice, colors, useUiStyles } from '../components/ui';
import { importReducer, initialImport } from '../state/import';
import { PagePreviewPanel } from '../components/PagePreviewPanel';
import { ReadingMethodSelector, OCR_UNAVAILABLE_TEXT } from '../components/ReadingMethodSelector';
import { useAuthConfig } from '../state/AuthConfigContext';
import { ChaptersSelector } from '../components/ChaptersSelector';
import { PageRangeCard } from '../components/PageRangeCard';
import { ExtractionProgressCard } from '../components/ExtractionProgressCard';
import { StudyConfigCard } from '../components/StudyConfigCard';
import { StudyExperienceView } from '../components/StudyExperienceView';
import { UploadedDocCard } from '../components/UploadedDocCard';
import { FotoPicker, type PickedAsset } from '../components/FotoPicker';
import { AudioPicker } from '../components/AudioPicker';
import { CourseLimitBanner } from '../components/account';
import { getMe } from '../api/account';
import { useScrollPannello } from '../components/Guscio';
import { useOperazioneInterrompibile } from '../components/operazioni/OperazioneInterrompibile';
import { estrazioneInterrompibile } from '../state/estrazioneInterrompibile';
import { localStyles } from './ImportScreenStyles';
import type { Draft } from '../api/generation';

export function ImportScreen({
  onDraft, onStartPractice, onNavigateReferral, onNavigateDuels, onNavigateGiochi,
}: {
  onDraft: (draft: Draft) => void;
  onStartPractice?: (course: Course) => void;
  onNavigateReferral?: () => void;
  onNavigateDuels?: () => void;
  onNavigateGiochi?: () => void;
}) {
  const C = usePalette(), { dark } = useTheme(), s = useUiStyles(), { ocrAvailable } = useAuthConfig();
  const [state, dispatch] = useReducer(importReducer, initialImport);
  const { document, range, from, to, engine, result, step, includeMap, includeCourse, includeGamify, includeVoice, examMode, questionsPerCheck, passingScoreCheck, passingScoreGate, maxAttempts } = state;
  const ocrBlocked = !ocrAvailable && (document?.kind === 'image' || engine === 'docling');
  const [utente, setUtente] = useState<UtenteVista | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [showPreview, setShowPreview] = useState(false);
  const [activePageIndex, setActivePageIndex] = useState(0), [lastValidPages, setLastValidPages] = useState<number[]>([]);
  const [excludedPages, setExcludedPages] = useState<number[]>([]), [rangeHighlighted, setRangeHighlighted] = useState(false);
  const [selectedIntervals, setSelectedIntervals] = useState<{ fromPage: number; toPage: number }[]>([]);
  // Interruzione dell'estrazione e conflitto tra operazioni lunghe (21 dicembre 2026).
  const { esegui, elementoConflitto } = useOperazioneInterrompibile();
  const interrompiRef = useRef<(() => void) | null>(null);

  const scrollContext = useScrollPannello();

  useEffect(() => {
    getMe().then(setUtente).catch(() => {});
  }, []);

  useEffect(() => {
    scrollContext?.scrollToTop?.(false);
  }, [step]);

  const setRange = (v: boolean) => { setRangeHighlighted(false); dispatch({ type: 'range', value: v }); };
  const setFrom = (v: string) => { setSelectedIntervals([]); setRangeHighlighted(false); dispatch({ type: 'from', value: v }); };
  const setTo = (v: string) => { setSelectedIntervals([]); setRangeHighlighted(false); dispatch({ type: 'to', value: v }); };

  function handleChaptersChange(intervals: { fromPage: number; toPage: number }[]) {
    setSelectedIntervals(intervals);
    setRangeHighlighted(intervals.length > 0);
    if (intervals.length > 0) {
      const merged = mergeIntervals(intervals);
      dispatch({ type: 'from', value: String(merged[0].fromPage) });
      dispatch({ type: 'to', value: String(merged[merged.length - 1].toPage) });
    }
  }

  function togglePageExclusion(page: number) {
    setExcludedPages((prev) =>
      prev.includes(page) ? prev.filter((p) => p !== page) : [...prev, page].sort((a, b) => a - b),
    );
  }

  const selectionInfo = useMemo(() => {
    if (!document) return { valid: false, pages: [] as number[], count: 0, error: null, sel: { mode: 'all' as const } };
    if (document.kind === 'image' || document.kind === 'audio') return { valid: true, pages: [1], count: 1, error: null, sel: { mode: 'all' as const } };
    if (document.kind !== 'pdf' || !document.pageCount) {
      return { valid: false, pages: [] as number[], count: 0, error: null, sel: { mode: 'all' as const } };
    }
    try {
      let sel: PageSelection;
      if (!range) {
        sel = { mode: 'all' };
      } else if (selectedIntervals.length > 0) {
        const merged = mergeIntervals(selectedIntervals);
        if (merged.length === 1 && merged[0].fromPage === 1 && merged[0].toPage === document.pageCount) {
          sel = { mode: 'all' };
        } else if (merged.length === 1) {
          sel = { mode: 'range', fromPage: merged[0].fromPage, toPage: merged[0].toPage };
        } else {
          sel = { mode: 'ranges', intervals: merged };
        }
      } else {
        sel = parsePageSelection({ mode: 'range', fromPage: from, toPage: to }, document.pageCount);
      }
      const pages = selectedPages(sel, document.pageCount);
      return { valid: true, pages, count: pages.length, error: null, sel };
    } catch {
      return {
        valid: false, pages: [] as number[], count: 0,
        error: `Intervallo non valido: inserisci numeri interi tra 1 e ${document.pageCount}.`,
        sel: { mode: 'all' as const },
      };
    }
  }, [document, range, from, to, selectedIntervals]);

  useEffect(() => {
    if (selectionInfo.valid && selectionInfo.pages.length > 0) {
      setLastValidPages(selectionInfo.pages);
    }
  }, [selectionInfo.valid, selectionInfo.pages]);

  const previewPages = selectionInfo.valid
    ? selectionInfo.pages
    : lastValidPages.length > 0 ? lastValidPages : [];
  const safeIndex = Math.min(activePageIndex, Math.max(0, previewPages.length - 1));
  const currentPage = previewPages[safeIndex] ?? 1;

  async function accetta(asset: Picker.DocumentPickerAsset | PickedAsset) {
    setBusy(true);
    setError('');
    try {
      const value = await uploadDocument(asset as Picker.DocumentPickerAsset);
      dispatch({ type: 'document', value });
      setShowPreview(false);
      setActivePageIndex(0);
      setLastValidPages([]);
      setExcludedPages([]);
      setRangeHighlighted(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Caricamento non riuscito.');
    } finally {
      setBusy(false);
    }
  }

  async function pick() {
    try {
      const res = await Picker.getDocumentAsync({
        type: tipiSelettore(Platform.OS === 'web'),
        copyToCacheDirectory: true,
        multiple: false,
      });
      if (!res.canceled) await accetta(res.assets[0]);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Selezione non riuscita.');
    }
  }

  function extract() {
    if (!document) return;
    estrazioneInterrompibile({
      esegui, document, engine, setBusy, setError,
      sel: range && document.kind === 'pdf' ? selectionInfo.sel : { mode: 'all' as const },
      onRisultato: (value) => { dispatch({ type: 'result', value }); setExcludedPages([]); },
      onInterrompi: (fn) => { interrompiRef.current = fn; },
    });
  }

  function togglePreview() {
    if (showPreview) { setShowPreview(false); return; }
    if (selectionInfo.valid || previewPages.length > 0) {
      setShowPreview(true); setError('');
    } else {
      setError(selectionInfo.error || 'Controlla l’intervallo: servono numeri interi tra 1 e il totale.');
    }
  }

  async function handleDelete() {
    if (!document) return;
    try {
      await deleteDocument(document.id);
      dispatch({ type: 'resetDocument' });
      setShowPreview(false);
      setActivePageIndex(0);
      setLastValidPages([]); setExcludedPages([]); setRangeHighlighted(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Eliminazione non riuscita.');
    }
  }

  return (
    <View style={{ gap: 20 }}>
      <Text style={s.title}>Dal documento alla conoscenza</Text>
      <Text style={s.body}>
        Configura il percorso, scegli il materiale e genera strumenti di studio interattivi
        mantenendo il controllo sulle fonti estratte.
      </Text>

      {utente && utente.limite_effettivo !== null && utente.corsi_usati >= utente.limite_effettivo && (
        <CourseLimitBanner
          corsiUsati={utente.corsi_usati}
          limiteEffettivo={utente.limite_effettivo}
          limiteBase={utente.limite_base}
          corsiExtraReferral={utente.corsi_extra_referral}
          piano={utente.piano_effettivo}
          referralDisponibile={utente.corsi_extra_referral < 5}
          onInviteFriend={onNavigateReferral}
        />
      )}

      {step === 'config' && (
        <StudyConfigCard
          includeMap={includeMap} includeCourse={includeCourse}
          includeGamify={includeGamify} includeVoice={includeVoice}
          examMode={examMode} questionsPerCheck={questionsPerCheck} maxAttempts={maxAttempts}
          passingScoreCheck={passingScoreCheck} passingScoreGate={passingScoreGate}
          onToggleMap={() => dispatch({ type: 'toggleMap' })}
          onToggleCourse={() => dispatch({ type: 'toggleCourse' })}
          onToggleGamify={() => dispatch({ type: 'toggleGamify' })}
          onToggleVoice={() => dispatch({ type: 'toggleVoice' })}
          onChangeExamMode={(v) => dispatch({ type: 'examMode', value: v })}
          onChangePassingScoreCheck={(v) => dispatch({ type: 'passingScoreCheck', value: v })}
          onChangePassingScoreGate={(v) => dispatch({ type: 'passingScoreGate', value: v })}
          onChangeMaxAttempts={(v) => dispatch({ type: 'maxAttempts', value: v })}
          onNext={() => dispatch({ type: 'step', value: result ? 'study' : 'material' })}
          defaultExpanded={false}
        />
      )}

      {step === 'material' && (
        <>
          <View style={localStyles.stepNavRow}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Modifica impostazioni percorso"
              onPress={() => dispatch({ type: 'step', value: 'config' })}
              style={({ pressed }) => [localStyles.backLink, pressed && { opacity: 0.7 }]}
            >
              <Text style={[localStyles.backLinkText, dark && { color: '#60a5fa' }]}>
                ← Modifica impostazioni percorso
              </Text>
            </Pressable>
            <Text style={s.muted}>Passo 2 di 3 · Materiale di studio</Text>
          </View>

          <Card>
            <Text style={s.subtitle}>01 · Carica il materiale</Text>
            <Text style={s.muted}>{FORMATI_AMMESSI} · massimo 25 MB</Text>
            <Button
              label={busy ? 'Operazione in corso…' : document ? 'Scegli un altro documento' : 'Scegli un documento'}
              onPress={pick}
              disabled={busy}
            />
            <FotoPicker onPick={accetta} onError={setError} disabled={busy} />
            <AudioPicker onPick={accetta} onError={setError} disabled={busy} />
            {document && (
              <UploadedDocCard
                document={document}
                onDelete={handleDelete}
                disabled={busy}
              />
            )}
          </Card>

          {document && (
            <Card>
              <Text style={s.subtitle}>
                {document.kind === 'image' ? '02 · Elaborazione immagine' : document.kind === 'audio' ? '02 · Trascrizione audio' : '02 · Scegli cosa analizzare'}
              </Text>
              <Text style={s.muted}>
                {document.kind === 'image'
                  ? ocrAvailable ? 'La foto verrà letta con riconoscimento ottico del testo (OCR).' : OCR_UNAVAILABLE_TEXT
                  : document.kind === 'audio'
                    ? 'Verrà trascritto automaticamente con riconoscimento vocale. Controlla il testo prima di generare: nomi propri e numeri possono essere imprecisi.'
                    : 'Scegli se analizzare l’intero documento o un intervallo di pagine.'}
              </Text>

              {document.kind !== 'image' && document.kind !== 'audio' && (
                <>
                  <View style={s.row}>
                    <Button label="Tutto il volume" disabled={busy} secondary={range} onPress={() => setRange(false)} />
                    <Button label="Da pagina… a pagina…" secondary={!range} disabled={busy || document.kind !== 'pdf'} onPress={() => setRange(true)} />
                  </View>

                  {!range ? (
                    <Text style={s.muted}>Verrà analizzato l'intero documento.</Text>
                  ) : (
                    <>
                      {document.kind !== 'pdf' && (
                        <Text style={s.muted}>
                          La selezione per pagina richiede un PDF. Per gli altri formati si elabora tutto.
                        </Text>
                      )}

                      {document.kind === 'pdf' && document.pageCount !== null && (
                        <PageRangeCard
                          pageCount={document.pageCount} range={range} from={from} to={to}
                          busy={busy} highlighted={rangeHighlighted} valid={selectionInfo.valid}
                          selectedCount={selectionInfo.count} error={selectionInfo.error}
                          onChangeFrom={setFrom} onChangeTo={setTo}
                        />
                      )}

                      {document.chapters && document.chapters.length > 0 && (
                        <ChaptersSelector
                          chapters={document.chapters}
                          range={range}
                          from={from}
                          to={to}
                          disabled={busy}
                          onSelectionChange={handleChaptersChange}
                        />
                      )}
                    </>
                  )}
                </>
              )}

              {(document.kind === 'pdf' || document.kind === 'image') && (
                <>
                  <Button
                    label={
                      showPreview
                        ? document.kind === 'image' ? 'Nascondi anteprima' : 'Nascondi anteprima pagine'
                        : document.kind === 'image' ? 'Controlla la foto caricata' : 'Controlla le pagine selezionate'
                    }
                    secondary={!showPreview}
                    disabled={busy}
                    onPress={togglePreview}
                  />
                  {showPreview && previewPages.length > 0 && (
                    <PagePreviewPanel
                      documentId={document.id}
                      pages={previewPages}
                      safeIndex={safeIndex}
                      currentPage={currentPage}
                      isValidRange={selectionInfo.valid}
                      onSelectIndex={setActivePageIndex}
                      onClose={() => setShowPreview(false)}
                    />
                  )}
                </>
              )}

              {document.kind !== 'image' && document.kind !== 'audio' && (
                <>
                  <Text style={s.subtitle}>03 · Metodo di lettura</Text>
                  <ReadingMethodSelector
                    engine={engine as 'native' | 'docling'}
                    onChange={(value) => dispatch({ type: 'engine', value })}
                    disabled={busy}
                    hasDigitalText={document?.hasDigitalText}
                  />
                </>
              )}

              <View style={s.row}>
                <Button label={busy ? 'Lettura in corso…' : 'Estrai il contenuto'} disabled={busy || ocrBlocked} onPress={extract} />
                {result && (
                  <Button label="Torna all'esperienza di studio →" secondary disabled={busy} onPress={() => dispatch({ type: 'step', value: 'study' })} />
                )}
              </View>
              {busy && (
                <ExtractionProgressCard
                  engine={engine}
                  pageCount={document?.pageCount ?? 1}
                  selectedPagesCount={selectionInfo.count || (document?.pageCount ?? 1)}
                  onInterrompi={() => interrompiRef.current?.()}
                />
              )}
            </Card>
          )}
        </>
      )}

      {!!error && <Notice text={error} error />}
      {elementoConflitto}

      {step === 'study' && result && (
        <StudyExperienceView
          extraction={result} documentName={document?.name}
          includeMap={includeMap} includeCourse={includeCourse}
          includeGamify={includeGamify} includeVoice={includeVoice}
          examMode={examMode} questionsPerCheck={questionsPerCheck} maxAttempts={maxAttempts}
          passingScoreCheck={passingScoreCheck} passingScoreGate={passingScoreGate}
          onChangeQuestionsPerCheck={(v) => dispatch({ type: 'questionsPerCheck', value: v })}
          excludedPages={excludedPages} onTogglePage={togglePageExclusion}
          onExcludedPagesChange={setExcludedPages} onDraft={onDraft} onStartPractice={onStartPractice}
          onBackToMaterial={() => dispatch({ type: 'step', value: 'material' })}
          onBackToConfig={() => dispatch({ type: 'step', value: 'config' })}
          onNavigateDuels={onNavigateDuels} onNavigateReferral={onNavigateReferral}
          onNavigateGiochi={onNavigateGiochi}
        />
      )}
    </View>
  );
}
