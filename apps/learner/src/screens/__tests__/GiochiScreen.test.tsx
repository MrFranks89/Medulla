import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { GiochiScreen } from '../GiochiScreen';
import { getAccountCourses } from '../../api/account';
import { recoverDraft } from '../../api/generation';
import { getFlashcards, getGamificationState } from '../../api/gamification';
import { Button } from '../../components/ui';

jest.mock('../../api/account', () => ({
  getAccountCourses: jest.fn(),
}));

jest.mock('../../api/generation', () => ({
  recoverDraft: jest.fn(),
}));

jest.mock('../../api/gamification', () => ({
  generateEventId: jest.fn(() => 'ev-1'),
  getClientTodayDate: jest.fn(() => '2026-12-01'),
  mappaLivelloFascia: jest.fn((l: number) => (l <= 1 ? 'Bronzo' : l <= 4 ? 'Argento' : 'Oro')),
  getGamificationState: jest.fn(),
  postGamificationEvent: jest.fn(),
  getFlashcards: jest.fn(),
}));

const mockGetCourses = getAccountCourses as jest.MockedFunction<typeof getAccountCourses>;
const mockRecoverDraft = recoverDraft as jest.MockedFunction<typeof recoverDraft>;
const mockGetGamification = getGamificationState as jest.MockedFunction<
  typeof getGamificationState
>;
const mockGetFlashcards = getFlashcards as jest.MockedFunction<typeof getFlashcards>;

function readAllText(tree: ReactTestRenderer.ReactTestRenderer): string {
  return tree.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('GiochiScreen - Giochi sui corsi reali (Ordine 18 Blocco C)', () => {
  let activeTree: ReactTestRenderer.ReactTestRenderer | null = null;

  beforeEach(() => {
    jest.clearAllMocks();
  });

  afterEach(() => {
    if (activeTree) {
      act(() => {
        activeTree?.unmount();
      });
      activeTree = null;
    }
  });

  it('senza corsi mostra stato vuoto onesto con rimando ai Materiali', async () => {
    mockGetCourses.mockResolvedValueOnce([]);
    const onNavigateMaterials = jest.fn();

    await act(async () => {
      activeTree = ReactTestRenderer.create(
        <GiochiScreen onNavigateMaterials={onNavigateMaterials} />,
      );
    });
    const tree = activeTree!;

    const text = readAllText(tree);
    expect(text).toContain('Genera il tuo primo corso per giocare');
    expect(text).not.toContain('Sopravvivenza');

    const matBtn = tree.root
      .findAllByType(Button)
      .find((b) => b.props.label === 'Vai ai Materiali');
    expect(matBtn).toBeDefined();
    act(() => {
      matBtn?.props.onPress();
    });
    expect(onNavigateMaterials).toHaveBeenCalledTimes(1);
  });

  it('con un corso reale mostra le domande di quel corso e le flashcard reali', async () => {
    mockGetCourses.mockResolvedValueOnce([
      {
        extractionId: 'course-cost-1',
        title: 'Costituzione e Persona',
        status: 'attivo',
        questionsCount: 1,
      },
    ]);
    mockRecoverDraft.mockResolvedValueOnce({
      id: 'course-cost-1',
      status: 'published',
      course: {
        schemaVersion: 1,
        id: 'c-1',
        version: 1,
        title: 'Costituzione e Persona',
        description: 'Corso reale',
        objectives: [],
        sources: [],
        modules: [],
        questions: [
          {
            id: 'q-real-1',
            moduleId: 'm-1',
            lessonId: 'l-1',
            kind: 'single',
            prompt: 'Quale articolo tutela il diritto all immagine nel Codice civile?',
            difficulty: 'base',
            options: [
              { id: 'o1', text: 'Art. 10 c.c.' },
              { id: 'o2', text: 'Art. 99 c.c.' },
            ],
            correctOptionId: 'o1',
            explanation: 'Art. 10 c.c.',
            sourceRefs: ['b1'],
          },
        ],
      } as any,
    });
    mockGetGamification.mockResolvedValueOnce({
      xp: 40,
      livello: 1,
      streak: { days: 1 },
      recordSopravvivenza: 2,
      recordTimeAttack: 30,
      mastery: { default: 25 },
      poteri: { fiftyFifty: 1, salta: 1 },
    } as any);
    mockGetFlashcards.mockResolvedValueOnce({
      extractionId: 'course-cost-1',
      carte: [
        {
          cardId: 'fc-real-1',
          fronte: 'Articolo 10 c.c.',
          retro: 'Tutela contro l abuso dell immagine altrui.',
          box: 1,
        },
      ],
    } as any);

    await act(async () => {
      activeTree = ReactTestRenderer.create(<GiochiScreen />);
    });
    const tree = activeTree!;

    let text = readAllText(tree);
    expect(text).toContain('Costituzione e Persona');
    expect(text).toContain('1 Carte');

    const speedBtn = tree.root.findAllByProps({ accessibilityLabel: 'Avvia Sfida Rapida' })[0];
    act(() => {
      speedBtn.props.onPress();
    });

    text = readAllText(tree);
    expect(text).toContain('Quale articolo tutela il diritto all immagine nel Codice civile?');
    expect(text).toContain('Art. 10 c.c.');
    expect(text).not.toContain('active recall');
  });

  it('seleziona di default il corso piu recente con questionsCount > 0 ignorando corsi vuoti (M-02)', async () => {
    mockGetCourses.mockResolvedValueOnce([
      {
        extractionId: 'empty-newer',
        title: 'Corso di formazione',
        status: 'attivo',
        questionsCount: 0,
      },
      {
        extractionId: 'null-newer',
        title: 'Corso di formazione',
        status: 'attivo',
        questionsCount: null,
      },
      {
        extractionId: 'course-valid',
        title: 'Sicurezza sul Lavoro',
        status: 'attivo',
        questionsCount: 3,
      },
    ]);
    mockRecoverDraft.mockResolvedValueOnce({
      id: 'course-valid',
      status: 'published',
      course: {
        schemaVersion: 1,
        id: 'c-valid',
        version: 1,
        title: 'Sicurezza sul Lavoro',
        description: 'Corso',
        objectives: [],
        sources: [],
        modules: [],
        questions: [],
      } as any,
    });
    mockGetGamification.mockResolvedValueOnce({
      xp: 0,
      livello: 1,
      streak: { days: 0 },
      recordSopravvivenza: 0,
      recordTimeAttack: 0,
      mastery: {},
      poteri: { fiftyFifty: 1, salta: 1 },
    } as any);
    mockGetFlashcards.mockResolvedValueOnce({ extractionId: 'course-valid', carte: [] } as any);

    await act(async () => {
      activeTree = ReactTestRenderer.create(<GiochiScreen />);
    });
    const text = readAllText(activeTree!);
    expect(mockRecoverDraft).toHaveBeenCalledWith('course-valid');
    expect(text).toContain('Sicurezza sul Lavoro');
    expect(text).not.toContain('Spiega con parole tue Corso di formazione');
  });

  it('se tutti i corsi hanno 0 domande mostra messaggio dedicato e non avvia il coach orale vuoto (M-02)', async () => {
    mockGetCourses.mockResolvedValueOnce([
      {
        extractionId: 'empty-1',
        title: 'Corso di formazione',
        status: 'attivo',
        questionsCount: 0,
      },
    ]);

    await act(async () => {
      activeTree = ReactTestRenderer.create(<GiochiScreen />);
    });
    const text = readAllText(activeTree!);
    expect(text).toContain('Nessun corso con domande: genera un corso');
    expect(text).not.toContain('Spiega con parole tue Corso di formazione');
    expect(mockRecoverDraft).not.toHaveBeenCalled();
  });
});
