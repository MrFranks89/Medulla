import React from 'react';
import { Text, View } from 'react-native';
import type { Document, Extraction } from '../api/documents';
import { Button, Card, Notice, useUiStyles } from './ui';
import { PagePreviewPanel } from './PagePreviewPanel';
import { ReadingMethodSelector, OCR_UNAVAILABLE_TEXT } from './ReadingMethodSelector';
import { ChaptersSelector } from './ChaptersSelector';
import { PageRangeCard } from './PageRangeCard';
import { ExtractionProgressCard } from './ExtractionProgressCard';

export interface MaterialAnalysisCardProps {
  document: Document;
  result: Extraction | null;
  ocrAvailable: boolean;
  ocrBlocked: boolean;
  range: boolean;
  from: string;
  to: string;
  engine: 'native' | 'docling' | 'trascrizione';
  busy: boolean;
  rangeHighlighted: boolean;
  selectionValid: boolean;
  selectedCount: number;
  selectionError: string | null;
  maxAllowedPages: number | null;
  pageCapApplied: boolean;
  selectedExceedsBaseCap: boolean;
  showPreview: boolean;
  previewPages: number[];
  safeIndex: number;
  currentPage: number;
  onSetRange: (v: boolean) => void;
  onSetFrom: (v: string) => void;
  onSetTo: (v: string) => void;
  onChaptersChange: (intervals: { fromPage: number; toPage: number }[]) => void;
  onTogglePreview: () => void;
  onSelectPreviewIndex: (idx: number) => void;
  onClosePreview: () => void;
  onChangeEngine: (val: 'native' | 'docling') => void;
  onExtract: () => void;
  onGoToStudy: () => void;
  onInterrompi: () => void;
}

export function MaterialAnalysisCard(props: MaterialAnalysisCardProps) {
  const s = useUiStyles();
  const {
    document,
    result,
    ocrAvailable,
    ocrBlocked,
    range,
    from,
    to,
    engine,
    busy,
    rangeHighlighted,
    selectionValid,
    selectedCount,
    selectionError,
    maxAllowedPages,
    pageCapApplied,
    selectedExceedsBaseCap,
    showPreview,
    previewPages,
    safeIndex,
    currentPage,
  } = props;

  return (
    <Card>
      <Text style={s.subtitle}>
        {document.kind === 'image'
          ? '02 · Elaborazione immagine'
          : document.kind === 'audio'
            ? '02 · Trascrizione audio'
            : '02 · Scegli cosa analizzare'}
      </Text>
      <Text style={s.muted}>
        {document.kind === 'image'
          ? ocrAvailable
            ? 'La foto verrà letta con riconoscimento ottico del testo (OCR).'
            : OCR_UNAVAILABLE_TEXT
          : document.kind === 'audio'
            ? 'Verrà trascritto automaticamente con riconoscimento vocale. Controlla il testo prima di generare: nomi propri e numeri possono essere imprecisi.'
            : 'Scegli se analizzare l’intero documento o un intervallo di pagine.'}
      </Text>

      {pageCapApplied && maxAllowedPages !== null && (
        <Notice
          error={selectedExceedsBaseCap}
          text={`Piano Base: per documenti da 30 o più pagine puoi sviluppare al massimo ${maxAllowedPages} pagine su ${document.pageCount} (50%). Selezionate: ${selectedCount}.`}
        />
      )}

      {document.kind !== 'image' && document.kind !== 'audio' && (
        <>
          <View style={s.row}>
            <Button
              label="Tutto il volume"
              disabled={busy}
              secondary={range}
              onPress={() => props.onSetRange(false)}
            />
            <Button
              label="Da pagina… a pagina…"
              secondary={!range}
              disabled={busy || document.kind !== 'pdf'}
              onPress={() => props.onSetRange(true)}
            />
          </View>
          {!range ? (
            <Text style={s.muted}>Verrà analizzato l'intero documento.</Text>
          ) : (
            <>
              {document.kind === 'pdf' && document.pageCount !== null && (
                <PageRangeCard
                  pageCount={document.pageCount}
                  range={range}
                  from={from}
                  to={to}
                  busy={busy}
                  highlighted={rangeHighlighted}
                  valid={selectionValid}
                  selectedCount={selectedCount}
                  error={selectionError}
                  onChangeFrom={props.onSetFrom}
                  onChangeTo={props.onSetTo}
                />
              )}
              {document.chapters && document.chapters.length > 0 && (
                <ChaptersSelector
                  chapters={document.chapters}
                  range={range}
                  from={from}
                  to={to}
                  disabled={busy}
                  onSelectionChange={props.onChaptersChange}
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
                ? document.kind === 'image'
                  ? 'Nascondi anteprima'
                  : 'Nascondi anteprima pagine'
                : document.kind === 'image'
                  ? 'Controlla la foto caricata'
                  : 'Controlla le pagine selezionate'
            }
            secondary={!showPreview}
            disabled={busy}
            onPress={props.onTogglePreview}
          />
          {showPreview && previewPages.length > 0 && (
            <PagePreviewPanel
              documentId={document.id}
              pages={previewPages}
              safeIndex={safeIndex}
              currentPage={currentPage}
              isValidRange={selectionValid}
              onSelectIndex={props.onSelectPreviewIndex}
              onClose={props.onClosePreview}
            />
          )}
        </>
      )}

      {document.kind !== 'image' && document.kind !== 'audio' && (
        <>
          <Text style={s.subtitle}>03 · Metodo di lettura</Text>
          <ReadingMethodSelector
            engine={engine as 'native' | 'docling'}
            onChange={props.onChangeEngine}
            disabled={busy}
            hasDigitalText={document?.hasDigitalText}
          />
        </>
      )}

      <View style={s.row}>
        <Button
          label={busy ? 'Lettura in corso…' : 'Estrai il contenuto'}
          disabled={busy || ocrBlocked || selectedExceedsBaseCap}
          onPress={props.onExtract}
        />
        {result && (
          <Button
            label="Torna all'esperienza di studio →"
            secondary
            disabled={busy}
            onPress={props.onGoToStudy}
          />
        )}
      </View>
      {busy && (
        <ExtractionProgressCard
          engine={engine}
          pageCount={document?.pageCount ?? 1}
          selectedPagesCount={selectedCount || (document?.pageCount ?? 1)}
          onInterrompi={props.onInterrompi}
        />
      )}
    </Card>
  );
}
