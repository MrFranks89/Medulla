import React, { useState, useReducer, useMemo, useEffect, useRef } from 'react';
import { Text, View, Platform, Pressable } from 'react-native';
import * as Picker from 'expo-document-picker';
import {
  parsePageSelection,
  selectedPages,
  mergeIntervals,
  type PageSelection,
  type Course,
} from '@formazione/contracts';
import { uploadDocument, deleteDocument } from '../api/documents';
import { getDocumentById, getExtractionById, type AccountMaterialItem } from '../api/materials';
import { FORMATI_AMMESSI, tipiSelettore } from '../api/formats';
import { useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { Button, Card, Notice, useUiStyles } from '../components/ui';
import { importReducer, initialImport } from '../state/import';
import { useAuthConfig } from '../state/AuthConfigContext';
import { StudyConfigCard } from '../components/StudyConfigCard';
import { StudyExperienceView } from '../components/StudyExperienceView';
import { UploadedDocCard } from '../components/UploadedDocCard';
import { MaterialsListCard } from '../components/MaterialsListCard';
import { MaterialAnalysisCard } from '../components/MaterialAnalysisCard';
import { FotoPicker, type PickedAsset } from '../components/FotoPicker';
import { AudioPicker } from '../components/AudioPicker';
import {
  AdBannerPlaceholder,
  BaseUploadConfirmModal,
  CourseLimitBanner,
} from '../components/account';
import { useScrollPannello } from '../components/Guscio';
import { useOperazioneInterrompibile } from '../components/operazioni/OperazioneInterrompibile';
import { estrazioneInterrompibile } from '../state/estrazioneInterrompibile';
import { notifyAccountDataChanged } from '../state/accountEvents';
import { useImportAccount } from '../state/useImportAccount';
import { localStyles } from './ImportScreenStyles';
import type { Draft } from '../api/generation';

export function ImportScreen({
  onDraft,
  onStartPractice,
  onNavigateReferral,
  onNavigateDuels,
  onNavigateGiochi,
}: {
  onDraft: (draft: Draft) => void;
  onStartPractice?: (course: Course) => void;
  onNavigateReferral?: () => void;
  onNavigateDuels?: () => void;
  onNavigateGiochi?: () => void;
}) {
  const { dark } = useTheme(),
    s = useUiStyles(),
    { ocrAvailable } = useAuthConfig();
  const [state, dispatch] = useReducer(importReducer, initialImport);
  const {
    document, range, from, to, engine, result, step,
    includeMap, includeCourse, includeGamify, includeVoice,
    examMode, questionsPerCheck, passingScoreCheck, passingScoreGate, maxAttempts,
  } = state;
  const {
    utente, isAdmin, permessi, isQuotaExhausted, requiresBaseUploadConfirm,
    corsiResidui, limiteEffettivo, rinnovoIl, maxAllowedPagesFor,
  } = useImportAccount();

  const ocrBlocked = !ocrAvailable && (document?.kind === 'image' || engine === 'docling');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [showPreview, setShowPreview] = useState(false);
  const [activePageIndex, setActivePageIndex] = useState(0);
  const [lastValidPages, setLastValidPages] = useState<number[]>([]);
  const [excludedPages, setExcludedPages] = useState<number[]>([]);
  const [rangeHighlighted, setRangeHighlighted] = useState(false);
  const [selectedIntervals, setSelectedIntervals] = useState<{ fromPage: number; toPage: number }[]>([]);
  const [pendingAsset, setPendingAsset] = useState<Picker.DocumentPickerAsset | PickedAsset | null>(null);

  const { esegui, elementoConflitto } = useOperazioneInterrompibile();
  const interrompiRef = useRef<(() => void) | null>(null);
  const scrollContext = useScrollPannello();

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
    if (!document)
      return { valid: false, pages: [] as number[], count: 0, error: null, sel: { mode: 'all' as const } };
    if (document.kind === 'image' || document.kind === 'audio')
      return { valid: true, pages: [1], count: 1, error: null, sel: { mode: 'all' as const } };
    if (document.kind !== 'pdf' || !document.pageCount)
      return { valid: false, pages: [] as number[], count: 0, error: null, sel: { mode: 'all' as const } };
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
        valid: false,
        pages: [] as number[],
        count: 0,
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

  const maxAllowedPages = document?.pageCount ? maxAllowedPagesFor(document.pageCount) : null;
  const pageCapApplied = !!document?.pageCount && maxAllowedPages !== null && maxAllowedPages < document.pageCount;
  const selectedExceedsBaseCap = pageCapApplied && selectionInfo.valid && selectionInfo.count > (maxAllowedPages ?? 0);

  const previewPages = selectionInfo.valid ? selectionInfo.pages : lastValidPages;
  const safeIndex = Math.min(activePageIndex, Math.max(0, previewPages.length - 1));
  const currentPage = previewPages[safeIndex] ?? 1;

  async function eseguiUpload(asset: Picker.DocumentPickerAsset | PickedAsset) {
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
      notifyAccountDataChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Caricamento non riuscito.');
    } finally {
      setBusy(false);
    }
  }

  async function accetta(asset: Picker.DocumentPickerAsset | PickedAsset) {
    if (isQuotaExhausted) {
      setError('Hai esaurito la quota mensile disponibile: impossibile avviare il caricamento.');
      return;
    }
    if (requiresBaseUploadConfirm) {
      setPendingAsset(asset);
      return;
    }
    await eseguiUpload(asset);
  }

  async function pick() {
    if (isQuotaExhausted) {
      setError('Hai esaurito la quota mensile disponibile: impossibile avviare il caricamento.');
      return;
    }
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
    if (!document || selectedExceedsBaseCap) return;
    estrazioneInterrompibile({
      esegui,
      document,
      engine,
      setBusy,
      setError,
      sel: range && document.kind === 'pdf' ? selectionInfo.sel : { mode: 'all' as const },
      onRisultato: (value) => {
        dispatch({ type: 'result', value });
        setExcludedPages([]);
        notifyAccountDataChanged();
      },
      onInterrompi: (fn) => { interrompiRef.current = fn; },
    });
  }

  function togglePreview() {
    if (showPreview) { setShowPreview(false); return; }
    if (selectionInfo.valid || previewPages.length > 0) {
      setShowPreview(true);
      setError('');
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
      setLastValidPages([]);
      setExcludedPages([]);
      setRangeHighlighted(false);
      notifyAccountDataChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Eliminazione non riuscita.');
    }
  }

  async function handleReopenMaterial(item: AccountMaterialItem) {
    setError('');
    if (item.documentId) {
      dispatch({ type: 'document', value: await getDocumentById(item.documentId) });
    }
    if (item.extractionId) {
      dispatch({ type: 'result', value: await getExtractionById(item.extractionId) });
    } else {
      dispatch({ type: 'step', value: 'material' });
    }
  }

  const effMap = permessi ? includeMap && permessi.mappa_concettuale : includeMap;
  const effGamify = permessi ? includeGamify && permessi.ripasso_dinamico_sfida : includeGamify;
  const effVoice = permessi ? includeVoice && permessi.ripetizione_voce : includeVoice;

  return (
    <View style={{ gap: 20 }}>
      <Text style={s.title}>Dal documento alla conoscenza</Text>
      <Text style={s.body}>
        Configura il percorso, scegli il materiale e genera strumenti di studio interattivi
        mantenendo il controllo sulle fonti estratte.
      </Text>

      {utente && utente.limite_effettivo !== null && (
        <CourseLimitBanner
          corsiUsati={utente.corsi_usati}
          limiteEffettivo={utente.limite_effettivo}
          limiteBase={utente.limite_base}
          corsiExtraReferral={utente.corsi_extra_referral}
          piano={utente.piano_effettivo}
          referralDisponibile={utente.piano_effettivo === 'base' && utente.corsi_extra_referral < 5}
          rinnovoIl={rinnovoIl}
          onInviteFriend={onNavigateReferral}
        />
      )}

      {utente?.auth_required && (
        <AdBannerPlaceholder piano={utente.piano_effettivo} isAdmin={isAdmin} />
      )}

      <BaseUploadConfirmModal
        visible={pendingAsset !== null}
        fileName={pendingAsset?.name}
        corsiResidui={corsiResidui}
        limiteEffettivo={limiteEffettivo ?? 1}
        rinnovoIl={rinnovoIl ?? undefined}
        onCancel={() => setPendingAsset(null)}
        onConfirm={() => {
          const asset = pendingAsset;
          setPendingAsset(null);
          if (asset) void eseguiUpload(asset);
        }}
      />

      {step === 'config' && (
        <StudyConfigCard
          includeMap={effMap} includeCourse={includeCourse}
          includeGamify={effGamify} includeVoice={effVoice}
          examMode={examMode} questionsPerCheck={questionsPerCheck} maxAttempts={maxAttempts}
          passingScoreCheck={passingScoreCheck} passingScoreGate={passingScoreGate}
          permessi={permessi}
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
              disabled={busy || isQuotaExhausted}
            />
            {ocrAvailable && (
              <FotoPicker onPick={accetta} onError={setError} disabled={busy || isQuotaExhausted} />
            )}
            <AudioPicker onPick={accetta} onError={setError} disabled={busy || isQuotaExhausted} />
            {document && <UploadedDocCard document={document} onDelete={handleDelete} disabled={busy} />}
          </Card>

          {utente?.auth_required && <MaterialsListCard onReopenMaterial={handleReopenMaterial} />}

          {document && (
            <MaterialAnalysisCard
              document={document} result={result} ocrAvailable={ocrAvailable} ocrBlocked={ocrBlocked}
              range={range} from={from} to={to} engine={engine} busy={busy}
              rangeHighlighted={rangeHighlighted} selectionValid={selectionInfo.valid}
              selectedCount={selectionInfo.count} selectionError={selectionInfo.error}
              maxAllowedPages={maxAllowedPages} pageCapApplied={pageCapApplied}
              selectedExceedsBaseCap={selectedExceedsBaseCap}
              showPreview={showPreview} previewPages={previewPages}
              safeIndex={safeIndex} currentPage={currentPage}
              onSetRange={setRange} onSetFrom={setFrom} onSetTo={setTo}
              onChaptersChange={handleChaptersChange} onTogglePreview={togglePreview}
              onSelectPreviewIndex={setActivePageIndex} onClosePreview={() => setShowPreview(false)}
              onChangeEngine={(value) => dispatch({ type: 'engine', value })}
              onExtract={extract} onGoToStudy={() => dispatch({ type: 'step', value: 'study' })}
              onInterrompi={() => interrompiRef.current?.()}
            />
          )}
        </>
      )}

      {!!error && <Notice text={error} error />}
      {elementoConflitto}

      {step === 'study' && result && (
        <StudyExperienceView
          extraction={result} documentName={document?.name}
          includeMap={effMap} includeCourse={includeCourse}
          includeGamify={effGamify} includeVoice={effVoice}
          examMode={examMode} questionsPerCheck={questionsPerCheck} maxAttempts={maxAttempts}
          passingScoreCheck={passingScoreCheck} passingScoreGate={passingScoreGate}
          onChangeQuestionsPerCheck={(v) => dispatch({ type: 'questionsPerCheck', value: v })}
          excludedPages={excludedPages} onTogglePage={togglePageExclusion}
          onExcludedPagesChange={setExcludedPages} onDraft={onDraft} onStartPractice={onStartPractice}
          onBackToMaterial={() => dispatch({ type: 'step', value: 'material' })}
          onBackToConfig={() => dispatch({ type: 'step', value: 'config' })}
          onNavigateDuels={onNavigateDuels} onNavigateReferral={onNavigateReferral}
          onNavigateGiochi={onNavigateGiochi} isAdmin={isAdmin}
        />
      )}
    </View>
  );
}
