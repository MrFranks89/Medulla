import React, { useState, useEffect, useRef } from 'react';
import { Pressable, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { useAudioRecorder, RecordingPresets, requestRecordingPermissionsAsync } from 'expo-audio';
import { Card, useUiStyles } from './ui';
import type { VoiceMode, VoiceStatus, VoiceRecallReport } from './voice/types';
import { VoiceRecorderBox } from './voice/VoiceRecorderBox';
import { VoiceRecallReportView } from './voice/VoiceRecallReportView';
import { localStyles } from './voice/VoiceRecallCardStyles';
import { postVoiceRecall } from '../api/voiceRecall';

export interface VoiceRecallCardProps {
  topic?: string;
  promptQuestion?: string;
  hint?: string;
  keywords?: string[];
  extractionId?: string;
  branchId?: string;
  nodeId?: string;
  onReportGenerated?: (report: VoiceRecallReport) => void;
  onRecordingComplete?: (audioUri: string) => void;
}

const MAX_RECORDING_SECONDS = 300;

export function VoiceRecallCard({
  topic,
  promptQuestion,
  hint,
  keywords,
  extractionId,
  branchId,
  nodeId,
  onReportGenerated,
  onRecordingComplete,
}: VoiceRecallCardProps) {
  const C = usePalette(),
    { dark } = useTheme(),
    ui = useUiStyles();

  const [mode, setMode] = useState<VoiceMode>('voice');
  const [status, setStatus] = useState<VoiceStatus>('idle');
  const [transcript, setTranscript] = useState('');
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [recordedUri, setRecordedUri] = useState<string | null>(null);
  const [permissionError, setPermissionError] = useState<string | null>(null);
  const [evaluationError, setEvaluationError] = useState<string | null>(null);
  const [report, setReport] = useState<VoiceRecallReport | null>(null);

  const timerRef = useRef<NodeJS.Timeout | null>(null);
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY);

  const activeTopic = topic?.trim() || 'il concetto principale del capitolo';
  const questionText =
    promptQuestion ||
    `Spiega con parole tue ${activeTopic}, evidenziando i passaggi chiave e le relazioni tra i concetti.`;
  const hintText =
    hint ||
    'Suggerimento: cita la definizione principale, il processo operativo e almeno un collegamento pratico.';
  const hasServerTarget = Boolean(extractionId && (nodeId || branchId));

  useEffect(() => {
    return () => {
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
    };
  }, []);

  async function startRecording() {
    setPermissionError(null);
    setEvaluationError(null);
    setReport(null);
    setStatus('recording');
    setElapsedSeconds(0);
    setRecordedUri(null);

    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = setInterval(() => {
      setElapsedSeconds((prev) => {
        const next = prev + 1;
        if (next >= MAX_RECORDING_SECONDS) {
          stopRecording();
        }
        return next;
      });
    }, 1000);

    try {
      const perm = await requestRecordingPermissionsAsync();
      if (!perm?.granted) {
        setPermissionError('Permesso microfono non concesso. Modalità digitazione attiva.');
        setMode('text');
        setStatus('idle');
        if (timerRef.current) {
          clearInterval(timerRef.current);
          timerRef.current = null;
        }
        return;
      }

      if (typeof recorder.prepareToRecordAsync === 'function') {
        await recorder.prepareToRecordAsync();
      }
      recorder.record();
    } catch {
      setPermissionError('Impossibile accedere al microfono. Passaggio a modalità testo.');
      setMode('text');
      setStatus('idle');
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
    }
  }

  async function stopRecording() {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }

    try {
      await recorder.stop();
    } catch {
      // Ignora errori stop
    }

    const uri = recorder.uri || null;
    if (!uri) {
      setStatus('idle');
      setReport(null);
      setEvaluationError(
        'Nessuna registrazione audio disponibile: riprova o passa alla modalità testo.',
      );
      return;
    }

    setRecordedUri(uri);
    onRecordingComplete?.(uri);

    if (!hasServerTarget || !extractionId) {
      setStatus('idle');
      setReport(null);
      setEvaluationError(
        'Valutazione non disponibile: genera prima la mappa concettuale e seleziona un concetto del documento.',
      );
      return;
    }

    setStatus('analyzing');
    setEvaluationError(null);
    try {
      let audioParam: any;
      if (typeof window !== 'undefined' && uri.startsWith('blob:')) {
        const blob = await fetch(uri).then((r) => r.blob());
        audioParam = blob;
      } else {
        audioParam = { uri, name: 'recording.m4a', type: 'audio/m4a' };
      }
      const apiRes = await postVoiceRecall(extractionId, {
        audio: audioParam,
        nodeId,
        branchId,
      });
      const rep: VoiceRecallReport = {
        score: apiRes.score,
        transcript: apiRes.transcript,
        covered: apiRes.covered,
        missing: apiRes.missing,
        advice: apiRes.advice,
      };
      setTranscript(apiRes.transcript);
      setReport(rep);
      setStatus('analyzed');
      onReportGenerated?.(rep);
    } catch (e) {
      setReport(null);
      setStatus('idle');
      setEvaluationError(
        e instanceof Error && e.message
          ? e.message
          : 'Impossibile completare la valutazione sul server. Riprova più tardi.',
      );
    }
  }

  async function handleAnalyzeText() {
    setEvaluationError(null);
    const cleaned = transcript.trim();
    if (!cleaned) {
      setReport(null);
      setEvaluationError('Scrivi la tua esposizione prima di inviare la valutazione.');
      return;
    }

    if (!hasServerTarget || !extractionId) {
      setReport(null);
      setEvaluationError(
        'Valutazione non disponibile: genera prima la mappa concettuale e seleziona un concetto del documento.',
      );
      return;
    }

    setStatus('analyzing');
    try {
      const apiRes = await postVoiceRecall(extractionId, {
        text: cleaned,
        nodeId,
        branchId,
      });
      const rep: VoiceRecallReport = {
        score: apiRes.score,
        transcript: apiRes.transcript,
        covered: apiRes.covered,
        missing: apiRes.missing,
        advice: apiRes.advice,
      };
      setTranscript(apiRes.transcript);
      setReport(rep);
      setStatus('analyzed');
      onReportGenerated?.(rep);
    } catch (e) {
      setReport(null);
      setStatus('idle');
      setEvaluationError(
        e instanceof Error && e.message
          ? e.message
          : 'Impossibile completare la valutazione sul server. Riprova più tardi.',
      );
    }
  }

  function handleRetry() {
    setStatus('idle');
    setTranscript('');
    setReport(null);
    setEvaluationError(null);
    setRecordedUri(null);
    setElapsedSeconds(0);
  }

  return (
    <Card>
      <View style={[localStyles.headerRow, dark && { borderBottomColor: C.border }]}>
        <View style={localStyles.headerLeft}>
          <Text style={localStyles.headerIcon}>🎙️</Text>
          <View style={{ flex: 1 }}>
            <Text style={[localStyles.headerTitle, dark && { color: C.text }]}>
              Simulatore di Esposizione Orale
            </Text>
            <Text style={ui.muted}>
              Ripeti a parole tue con microfono o testo: l'AI valuta completezza e chiarezza
            </Text>
          </View>
        </View>
        <View
          style={[
            localStyles.activePill,
            dark && {
              backgroundColor: 'rgba(225,29,72,0.18)',
              borderColor: 'rgba(251,113,133,0.4)',
            },
          ]}
        >
          <Text style={[localStyles.activePillText, dark && { color: '#fda4af' }]}>
            Valutazione Vocale Attiva
          </Text>
        </View>
      </View>

      <View
        style={[
          localStyles.stimulusBox,
          dark && {
            backgroundColor: 'rgba(225,29,72,0.12)',
            borderColor: 'rgba(251,113,133,0.35)',
          },
        ]}
      >
        <Text style={[localStyles.stimulusEyebrow, dark && { color: '#fda4af' }]}>
          DOMANDA DI VERIFICA ORALE
        </Text>
        <Text style={[localStyles.stimulusQuestion, dark && { color: C.text }]}>
          {`"${questionText}"`}
        </Text>
        <Text style={[localStyles.stimulusHint, dark && { color: C.textMuted }]}>{hintText}</Text>
      </View>

      {status !== 'analyzed' && (
        <View style={localStyles.modeTabs}>
          <Pressable
            accessibilityRole="tab"
            accessibilityLabel="Modalità Microfono"
            onPress={() => setMode('voice')}
            style={[
              localStyles.modeTab,
              mode === 'voice' && localStyles.modeTabActive,
              dark && { borderColor: C.border },
              mode === 'voice' && dark && { backgroundColor: C.surfaceHover },
            ]}
          >
            <Text
              style={[
                localStyles.modeTabText,
                mode === 'voice' && localStyles.modeTabTextActive,
                dark && mode !== 'voice' && { color: C.textMuted },
              ]}
            >
              🎙️ Microfono
            </Text>
          </Pressable>

          <Pressable
            accessibilityRole="tab"
            accessibilityLabel="Modalità Digita esposizione"
            onPress={() => setMode('text')}
            style={[
              localStyles.modeTab,
              mode === 'text' && localStyles.modeTabActive,
              dark && { borderColor: C.border },
              mode === 'text' && dark && { backgroundColor: C.surfaceHover },
            ]}
          >
            <Text
              style={[
                localStyles.modeTabText,
                mode === 'text' && localStyles.modeTabTextActive,
                dark && mode !== 'text' && { color: C.textMuted },
              ]}
            >
              ✍️ Digita esposizione
            </Text>
          </Pressable>
        </View>
      )}

      {!!permissionError && (
        <View
          style={[
            localStyles.alertBox,
            dark && { backgroundColor: 'rgba(239,68,68,0.15)', borderColor: '#ef4444' },
          ]}
        >
          <Text style={[localStyles.alertText, dark && { color: '#fca5a5' }]}>
            ⚠️ {permissionError}
          </Text>
        </View>
      )}

      {!!evaluationError && (
        <View
          style={[
            localStyles.alertBox,
            dark && { backgroundColor: 'rgba(239,68,68,0.15)', borderColor: '#ef4444' },
          ]}
        >
          <Text style={[localStyles.alertText, dark && { color: '#fca5a5' }]}>
            ⚠️ {evaluationError}
          </Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Riprova valutazione"
            onPress={() =>
              mode === 'text' && transcript.trim() ? void handleAnalyzeText() : handleRetry()
            }
            style={[localStyles.retryBtn, dark && { borderColor: '#fca5a5' }]}
          >
            <Text style={[localStyles.retryBtnText, dark && { color: '#fca5a5' }]}>Riprova</Text>
          </Pressable>
        </View>
      )}

      {status !== 'analyzed' ? (
        <VoiceRecorderBox
          mode={mode}
          status={status}
          elapsedSeconds={elapsedSeconds}
          transcript={transcript}
          recordedUri={recordedUri}
          onToggleRecording={status === 'recording' ? stopRecording : startRecording}
          onChangeTranscript={setTranscript}
          onAnalyzeText={handleAnalyzeText}
        />
      ) : (
        report && <VoiceRecallReportView report={report} onRetry={handleRetry} />
      )}
    </Card>
  );
}
