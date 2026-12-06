import React from 'react';
import { describe, expect, jest, test, beforeEach, afterEach } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { GamificationCard } from './GamificationCard';
import { DEFAULT_QUESTIONS, DEFAULT_FLASHCARDS } from './gamification/defaults';
import { getFlashcards, getGamificationState, postGamificationEvent } from '../api/gamification';
import { fetchConceptTree } from '../api/generation';

jest.mock('../api/gamification', () => ({
  generateEventId: jest.fn(() => 'ev-test-12345'),
  getClientTodayDate: jest.fn(() => '2026-12-01'),
  mappaLivelloFascia: jest.fn((l: number) => (l <= 1 ? 'Bronzo' : l <= 4 ? 'Argento' : 'Oro')),
  getGamificationState: jest.fn(),
  postGamificationEvent: jest.fn(),
  getFlashcards: jest.fn(),
}));

jest.mock('../api/generation', () => ({
  fetchConceptTree: jest.fn(),
}));

const mockGetState = getGamificationState as jest.MockedFunction<typeof getGamificationState>;
const mockPostEvent = postGamificationEvent as jest.MockedFunction<typeof postGamificationEvent>;
const mockGetFlashcards = getFlashcards as jest.MockedFunction<typeof getFlashcards>;
const mockFetchConceptTree = fetchConceptTree as jest.MockedFunction<typeof fetchConceptTree>;

function readAllText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => t.props.children)
    .flat()
    .join(' ');
}

describe('GamificationCard - Modalità di Gioco e Poteri (Fase 1)', () => {
  let renderer: ReactTestRenderer.ReactTestRenderer | null = null;

  beforeEach(() => {
    jest.useFakeTimers();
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

  test('Sopravvivenza: 3 errori portano a game over e schermata finale', () => {
    act(() => {
      renderer = ReactTestRenderer.create(
        <GamificationCard initialXp={500} streakDays={3} questions={DEFAULT_QUESTIONS} />,
      );
    });

    const survivalBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Avvia Sopravvivenza',
    })[0];
    act(() => {
      survivalBtn.props.onPress();
    });

    let text = readAllText(renderer!);
    expect(text).toContain('🛡️ Sopravvivenza');
    expect(text).toContain('❤️ ❤️ ❤️');

    // Rispondi errato 3 volte, premendo "Continua" tra una domanda e l'altra
    for (let i = 0; i < 3; i++) {
      const wrongBtn = renderer!.root
        .findAllByProps({
          accessibilityRole: 'button',
        })
        .find((b) => {
          const label = b.props.accessibilityLabel || '';
          return (
            label === 'Memorizzare passivamente il testo' ||
            label === 'Elimina del tutto la necessità di ripassare' ||
            label === 'Evitare qualsiasi feedback immediato'
          );
        });

      if (wrongBtn) {
        act(() => {
          wrongBtn.props.onPress();
        });
      }

      const continueBtn = renderer!.root.findAllByProps({
        accessibilityLabel: 'Continua',
      })[0];
      if (continueBtn) {
        act(() => {
          continueBtn.props.onPress();
        });
      }
    }

    text = readAllText(renderer!);
    expect(text).toContain('Partita Terminata');
    expect(text).toContain('Hai esaurito le 3 vite');
  });

  test('Corsa contro il tempo: moltiplicatore e bonus tempo alla risposta corretta', () => {
    act(() => {
      renderer = ReactTestRenderer.create(
        <GamificationCard initialXp={700} streakDays={2} questions={DEFAULT_QUESTIONS} />,
      );
    });

    const speedBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Avvia Sfida Rapida',
    })[0];
    act(() => {
      speedBtn.props.onPress();
    });

    let text = readAllText(renderer!);
    expect(text).toContain('Sfida a Tempo attiva');
    expect(text).toContain('60s rimanenti');

    // Trova opzione corretta ("Individuare") e rispondi
    const correctBtn = renderer!.root
      .findAllByProps({
        accessibilityRole: 'button',
      })
      .find((b) => (b.props.accessibilityLabel || '').includes('Individuare definizioni'));

    expect(correctBtn).toBeDefined();
    act(() => {
      correctBtn?.props.onPress();
    });

    text = readAllText(renderer!);
    expect(text).toContain('Punteggio: 10 pt');
    expect(text).toContain('Moltiplicatore: ×1');
  });

  test('Flashcard Spaziata: flip della carta e valutazione memoria', () => {
    act(() => {
      renderer = ReactTestRenderer.create(<GamificationCard flashcards={DEFAULT_FLASHCARDS} />);
    });

    const flashBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Apri Mazzo Flashcard',
    })[0];
    act(() => {
      flashBtn.props.onPress();
    });

    let text = readAllText(renderer!);
    expect(text).toContain('Flashcard Spaziata');
    expect(text).toContain('Gira la carta');

    // Premi flip card
    const flipBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Gira la carta',
    })[0];
    act(() => {
      flipBtn.props.onPress();
    });

    text = readAllText(renderer!);
    expect(text).toContain('RETRO (DEFINIZIONE / RISPOSTA)');
    expect(text).toContain('Facile (+20 XP)');

    // Valuta come Facile
    const easyBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Valuta Facile',
    })[0];
    act(() => {
      easyBtn.props.onPress();
    });

    text = readAllText(renderer!);
    expect(text).toContain('Carta 2 di 3');
  });

  test('Recupero Errori: rimozione dinamica dell errore risolto', () => {
    const sampleError = {
      id: 'err-sample',
      prompt: 'Qual è la funzione del ripasso dinamico ad intervalli crescenti?',
      options: [
        { id: 'o1', text: 'Consolidare la traccia mnestica prima della dimenticanza' },
        { id: 'o2', text: 'Cancellare le risposte sbagliate dall’archivio' },
      ],
      correctOptionId: 'o1',
      explanation: 'Il richiamo temporizzato intercetta la curva dell’oblio.',
    };
    act(() => {
      renderer = ReactTestRenderer.create(<GamificationCard initialErrors={[sampleError]} />);
    });

    const recoveryBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Avvia Recupero Errori',
    })[0];
    act(() => {
      recoveryBtn.props.onPress();
    });

    let text = readAllText(renderer!);
    expect(text).toContain('Recupero Concetti Deboli');
    expect(text).toContain('1 da recuperare');

    // Rispondi correttamente al concetto errato (opzione "Consolidare")
    const correctBtn = renderer!.root
      .findAllByProps({
        accessibilityRole: 'button',
      })
      .find((b) => (b.props.accessibilityLabel || '').includes('Consolidare la traccia'));

    expect(correctBtn).toBeDefined();
    act(() => {
      correctBtn?.props.onPress();
    });

    text = readAllText(renderer!);
    expect(text).toContain('Nessun Errore da Recuperare!');
    expect(text).toContain('+25 XP! Concetto debole recuperato.');
  });

  test('Poteri 50/50 e Salta in Sopravvivenza', () => {
    act(() => {
      renderer = ReactTestRenderer.create(<GamificationCard questions={DEFAULT_QUESTIONS} />);
    });

    const survivalBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Avvia Sopravvivenza',
    })[0];
    act(() => {
      survivalBtn.props.onPress();
    });

    // Usa 50/50
    const fiftyBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Usa potere 50/50',
    })[0];
    act(() => {
      fiftyBtn.props.onPress();
    });

    let text = readAllText(renderer!);
    expect(text).toContain('50/50 (2)');

    // Usa Salta
    const skipBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Usa potere Salta',
    })[0];
    act(() => {
      skipBtn.props.onPress();
    });

    text = readAllText(renderer!);
    expect(text).toContain('Salta (2)');
    expect(text).toContain('Perché la ripetizione spaziata');
  });

  test('Blocco D: senza dati server mostra zeri e stato «Inizia a studiare» (nessun default inventato)', () => {
    act(() => {
      renderer = ReactTestRenderer.create(<GamificationCard />);
    });

    const text = readAllText(renderer!);
    expect(text).toContain('0 XP accumulati');
    expect(text).toContain('0 Giorni di Serie');
    expect(text).toContain('0%');
    expect(text).toContain('Inizia a studiare');
    expect(text).toContain('0 da recuperare');
    expect(text).not.toContain('740 XP');
    expect(text).not.toContain('65%');
  });

  test('Blocco D: dopo evento flashcard aggiorna lo stato reale dal server', async () => {
    jest.useRealTimers();
    mockGetState.mockResolvedValueOnce({
      xp: 0,
      livello: 1,
      streak: { days: 0, lastActivityDate: null },
      recordSopravvivenza: 0,
      recordTimeAttack: 0,
      mastery: {},
      poteri: { fiftyFifty: 3, salta: 3 },
    } as any);
    mockGetFlashcards.mockResolvedValueOnce({
      extractionId: 'ext-real-1',
      carte: [{ cardId: 'card-1', fronte: 'Art. 1', retro: 'Repubblica democratica', box: 1 }],
    } as any);
    mockPostEvent.mockResolvedValueOnce({
      xp: 120,
      livello: 2,
      streak: { days: 1, lastActivityDate: '2026-12-01' },
      recordSopravvivenza: 0,
      recordTimeAttack: 0,
      mastery: { ramo1: 2 },
      poteri: { fiftyFifty: 3, salta: 3 },
    } as any);

    await act(async () => {
      renderer = ReactTestRenderer.create(<GamificationCard extractionId="ext-real-1" />);
    });

    expect(readAllText(renderer!)).toContain('0 XP accumulati');
    expect(readAllText(renderer!)).toContain('Inizia a studiare');

    const flashBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Apri Mazzo Flashcard',
    })[0];
    act(() => {
      flashBtn.props.onPress();
    });
    const flipBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Gira la carta' })[0];
    act(() => {
      flipBtn.props.onPress();
    });
    const easyBtn = renderer!.root.findAllByProps({ accessibilityLabel: 'Valuta Facile' })[0];
    await act(async () => {
      easyBtn.props.onPress();
    });

    expect(mockPostEvent).toHaveBeenCalledWith(
      'ext-real-1',
      expect.objectContaining({
        tipo: 'flashcard_valutata',
        cardId: 'card-1',
        valutazione: 'facile',
      }),
    );
    const updated = readAllText(renderer!);
    expect(updated).toContain('120 XP accumulati');
    expect(updated).toContain('1 Giorni di Serie');
    expect(updated).toContain('67%');
  });

  test('Scheda Pro: mostra le modalità collaborative future', () => {
    act(() => {
      renderer = ReactTestRenderer.create(<GamificationCard />);
    });

    const text = readAllText(renderer!);
    expect(text).toContain('Modalità di Gruppo');
    expect(text).toContain('IN ARRIVO · PRO');
    expect(text).toContain('Live Arena');
    expect(text).toContain('Boss Fight Cooperativo');
  });

  test('M-08: flashcard 409 mostra spiegazione e pulsante Genera mappa concettuale', async () => {
    jest.useRealTimers();
    mockGetState.mockResolvedValueOnce({
      xp: 0,
      livello: 1,
      streak: { days: 0, lastActivityDate: null },
      recordSopravvivenza: 0,
      recordTimeAttack: 0,
      mastery: {},
      poteri: { fiftyFifty: 3, salta: 3 },
    } as any);
    const err409 = Object.assign(new Error('Mappa concettuale non generata'), { status: 409 });
    mockGetFlashcards.mockRejectedValueOnce(err409);

    await act(async () => {
      renderer = ReactTestRenderer.create(<GamificationCard extractionId="ext-no-map" />);
    });

    const text = readAllText(renderer!);
    expect(text).toContain(
      'Le flashcard nascono dalla mappa concettuale del corso. Genera la mappa per averle.',
    );
    expect(text).not.toContain('0 Carte');

    const genBtn = renderer!.root.findAllByProps({
      accessibilityLabel: 'Genera mappa concettuale',
    })[0];
    expect(genBtn).toBeDefined();

    mockFetchConceptTree.mockResolvedValueOnce({
      schemaVersion: 1,
      id: 't1',
      rootTitle: 'Mappa',
      branches: [],
    });
    mockGetFlashcards.mockResolvedValueOnce({
      extractionId: 'ext-no-map',
      carte: [{ cardId: 'c1', fronte: 'Concetto', retro: 'Spiegazione', box: 1 }],
    } as any);

    await act(async () => {
      await genBtn.props.onPress();
    });

    expect(mockFetchConceptTree).toHaveBeenCalledWith('ext-no-map');
    const afterText = readAllText(renderer!);
    expect(afterText).toContain('1 Carte');
  });
});
