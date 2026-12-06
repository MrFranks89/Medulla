import React from 'react';
import { describe, expect, jest, test, beforeEach, afterEach } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import * as expoAudio from 'expo-audio';
import { VoiceRecallCard } from './VoiceRecallCard';
import { postVoiceRecall } from '../api/voiceRecall';

jest.mock('../api/voiceRecall', () => ({
  postVoiceRecall: jest.fn(),
  previewVoiceRecall: jest.fn(),
}));

const mockPostVoiceRecall = postVoiceRecall as jest.MockedFunction<typeof postVoiceRecall>;

function readAllText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('VoiceRecallCard - Coach Orale onesto (Ordine 18 Blocco A)', () => {
  let renderer: ReactTestRenderer.ReactTestRenderer | null = null;

  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
  });

  afterEach(() => {
    if (renderer) {
      act(() => {
        renderer?.unmount();
      });
      renderer = null;
    }
    jest.clearAllTimers();
    jest.useRealTimers();
  });

  test('Modalità microfono con mappa/concetto chiama il server e mostra il report reale', async () => {
    mockPostVoiceRecall.mockResolvedValueOnce({
      transcript: 'La compartimentazione limita la propagazione.',
      score: 82,
      covered: ['compartimentazione'],
      missing: ['evacuazione'],
      advice: 'Ottimo avvio, aggiungi il piano di evacuazione.',
      warnings: [],
    } as any);

    const onReport = jest.fn();
    const onAudio = jest.fn();

    act(() => {
      renderer = ReactTestRenderer.create(
        <VoiceRecallCard
          topic="Prevenzione Incendi"
          extractionId="ext-123"
          nodeId="node-1"
          onReportGenerated={onReport}
          onRecordingComplete={onAudio}
        />,
      );
    });

    const startBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Avvia registrazione vocale' })[0];
    await act(async () => {
      await startBtn.props.onPress();
    });

    expect(readAllText(renderer!)).toContain('● Ascolto in corso... Parla pure');

    act(() => {
      jest.advanceTimersByTime(275000);
    });
    expect(readAllText(renderer!)).toContain('Mancano meno di 30 secondi alla fine della registrazione!');

    const stopBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Ferma registrazione vocale' })[0];
    await act(async () => {
      await stopBtn.props.onPress();
    });

    const text = readAllText(renderer!);
    expect(mockPostVoiceRecall).toHaveBeenCalledTimes(1);
    expect(text).toContain('Esposizione registrata e analizzata');
    expect(text).toContain('Punteggio: 82/100');
    expect(onReport).toHaveBeenCalledTimes(1);
    expect(onAudio).toHaveBeenCalledTimes(1);

    // Premi riprova
    const retryBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Riprova esposizione' })[0];
    act(() => {
      retryBtn.props.onPress();
    });
    expect(readAllText(renderer!)).toContain("Premi per iniziare l'esposizione vocale");
  });

  test('Senza mappa/concetto mostra errore esplicito e nessun voto (mai 100/100 finto)', async () => {
    const onReport = jest.fn();

    act(() => {
      renderer = ReactTestRenderer.create(
        <VoiceRecallCard topic="Prevenzione Incendi" onReportGenerated={onReport} />,
      );
    });

    const startBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Avvia registrazione vocale' })[0];
    await act(async () => {
      await startBtn.props.onPress();
    });

    const stopBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Ferma registrazione vocale' })[0];
    await act(async () => {
      await stopBtn.props.onPress();
    });

    const text = readAllText(renderer!);
    expect(text).toContain('Valutazione non disponibile: genera prima la mappa concettuale');
    expect(text).not.toContain('Punteggio:');
    expect(text).not.toContain('100/100');
    expect(onReport).not.toHaveBeenCalled();
  });

  test('Risposta testuale vuota mostra errore esplicito e nessun punteggio', async () => {
    const onReport = jest.fn();

    act(() => {
      renderer = ReactTestRenderer.create(
        <VoiceRecallCard
          topic="Primo Soccorso"
          extractionId="ext-123"
          nodeId="node-2"
          onReportGenerated={onReport}
        />,
      );
    });

    const textTab = renderer!.root.findAllByProps({ accessibilityLabel: 'Modalità Digita esposizione' })[0];
    act(() => {
      textTab.props.onPress();
    });

    const sendBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Invia per valutazione' })[0];
    await act(async () => {
      await sendBtn.props.onPress();
    });

    const text = readAllText(renderer!);
    expect(text).toContain('Scrivi la tua esposizione prima di inviare la valutazione.');
    expect(text).not.toContain('Punteggio:');
    expect(mockPostVoiceRecall).not.toHaveBeenCalled();
    expect(onReport).not.toHaveBeenCalled();
  });

  test('Fallimento server mostra il messaggio di errore visibile e nessun fallback finto', async () => {
    mockPostVoiceRecall.mockRejectedValueOnce(new Error('Servizio valutazione momentaneamente non raggiungibile.'));
    const onReport = jest.fn();

    act(() => {
      renderer = ReactTestRenderer.create(
        <VoiceRecallCard
          topic="Primo Soccorso"
          extractionId="ext-123"
          nodeId="node-2"
          onReportGenerated={onReport}
        />,
      );
    });

    const textTab = renderer!.root.findAllByProps({ accessibilityLabel: 'Modalità Digita esposizione' })[0];
    act(() => {
      textTab.props.onPress();
    });

    const input = renderer!.root.findAllByProps({ accessibilityLabel: 'Trascrizione esposizione orale' })[0];
    act(() => {
      input.props.onChangeText('Chiamata al 112 e massaggio cardiaco.');
    });

    const sendBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Invia per valutazione' })[0];
    await act(async () => {
      await sendBtn.props.onPress();
    });

    const text = readAllText(renderer!);
    expect(mockPostVoiceRecall).toHaveBeenCalledTimes(1);
    expect(text).toContain('Servizio valutazione momentaneamente non raggiungibile.');
    expect(text).not.toContain('Punteggio:');
    expect(onReport).not.toHaveBeenCalled();
  });

  test('Gestione permesso microfono negato: passaggio automatico a testo', async () => {
    (
      expoAudio.requestRecordingPermissionsAsync as unknown as jest.MockedFunction<
        typeof expoAudio.requestRecordingPermissionsAsync
      >
    ).mockResolvedValueOnce({
      granted: false,
      status: 'denied' as expoAudio.PermissionStatus,
      canAskAgain: false,
      expires: 'never',
    });

    act(() => {
      renderer = ReactTestRenderer.create(<VoiceRecallCard topic="Sicurezza Elettrica" />);
    });

    const startBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Avvia registrazione vocale' })[0];
    await act(async () => {
      await startBtn.props.onPress();
    });

    const text = readAllText(renderer!);
    expect(text).toContain('Permesso microfono non concesso');
    expect(text).toContain('Scrivi la tua esposizione per esteso:');
  });

  test('Blocco B: dopo una registrazione, «Riascolta» avvia la riproduzione reale tramite expo-audio player', async () => {
    const mockPlay = jest.fn();
    const mockPause = jest.fn();
    const mockReplace = jest.fn();
    const mockSeekTo = jest.fn(() => Promise.resolve());
    const playerMock = {
      play: mockPlay,
      pause: mockPause,
      replace: mockReplace,
      seekTo: mockSeekTo,
      remove: jest.fn(),
      playing: false,
      currentTime: 0,
      duration: 5,
    };
    (
      expoAudio.useAudioPlayer as unknown as jest.MockedFunction<typeof expoAudio.useAudioPlayer>
    ).mockReturnValue(playerMock as unknown as ReturnType<typeof expoAudio.useAudioPlayer>);

    act(() => {
      renderer = ReactTestRenderer.create(<VoiceRecallCard topic="Sicurezza" />);
    });

    const startBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Avvia registrazione vocale' })[0];
    await act(async () => {
      await startBtn.props.onPress();
    });

    const stopBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Ferma registrazione vocale' })[0];
    await act(async () => {
      await stopBtn.props.onPress();
    });

    const replayBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Riascolta registrazione' })[0];
    expect(replayBtn).toBeDefined();
    await act(async () => {
      await replayBtn.props.onPress();
    });

    expect(mockReplace).toHaveBeenCalledWith({ uri: 'file:///mock-audio.m4a' });
    expect(mockPlay).toHaveBeenCalledTimes(1);
  });
});
