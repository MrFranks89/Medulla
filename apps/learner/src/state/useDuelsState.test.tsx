import React from 'react';
import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { mapCoursesForDuels, useDuelsState } from './useDuelsState';
import * as accountApi from '../api/account';
import * as duelsApi from '../api/duels';
import type { DuelloVista } from '@formazione/contracts';

jest.mock('../api/account', () => ({
  getAccountCourses: jest.fn(),
}));

jest.mock('../api/duels', () => {
  const actual = jest.requireActual('../api/duels') as Record<string, unknown>;
  return {
    ...actual,
    getDuelInvite: jest.fn(),
    acceptDuel: jest.fn(),
    startDuel: jest.fn(),
    submitDuel: jest.fn(),
    getDuelResult: jest.fn(),
    cancelDuel: jest.fn(),
  };
});

const mockGetCourses = accountApi.getAccountCourses as jest.MockedFunction<typeof accountApi.getAccountCourses>;
const mockGetInvite = duelsApi.getDuelInvite as jest.MockedFunction<typeof duelsApi.getDuelInvite>;
const mockStartDuel = duelsApi.startDuel as jest.MockedFunction<typeof duelsApi.startDuel>;
const mockSubmitDuel = duelsApi.submitDuel as jest.MockedFunction<typeof duelsApi.submitDuel>;
const mockCancelDuel = duelsApi.cancelDuel as jest.MockedFunction<typeof duelsApi.cancelDuel>;

function Harness({
  isAuthenticated = true,
  isPro = true,
  onRefreshDuels,
  onReady,
}: {
  isAuthenticated?: boolean;
  isPro?: boolean;
  onRefreshDuels: () => Promise<void>;
  onReady: (s: ReturnType<typeof useDuelsState>) => void;
}) {
  const state = useDuelsState({ isAuthenticated, isPro, onRefreshDuels });
  onReady(state);
  return <Text>{state.inviteError || state.playError || state.hubError || 'ok'}</Text>;
}

const SAMPLE_DUEL: DuelloVista = {
  duello_id: 'd-err-1',
  stato: 'aperto',
  titolo_corso: 'Diritto',
  n_domande: 5,
  scade_il: '2026-12-31T12:00:00Z',
  ruolo: 'creatore',
  la_mia_giocata: 'non_iniziata',
  giocata_altro: 'non_iniziata',
  codice_invito: 'DUE-11223344',
  avversario_nome: 'Anna',
  creatore_nome: 'Marco',
};

describe('useDuelsState — modulo stato dedicato ai duelli (2.1)', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockGetCourses.mockResolvedValue([]);
  });

  it('mapCoursesForDuels converte extractionId e questionsCount ignorando voci invalide', () => {
    expect(
      mapCoursesForDuels([
        {
          extractionId: 'ext-1',
          title: 'Corso A',
          status: 'published',
          createdAt: '',
          updatedAt: '',
          modulesCount: 2,
          questionsCount: 14,
          rigenerazioniUsate: 0,
          maxRigenerazioni: 3,
          rigenerazioniRimanenti: 3,
        },
        {
          extractionId: '',
          title: 'Vuoto',
          status: 'draft',
          createdAt: '',
          updatedAt: '',
          modulesCount: null,
          questionsCount: null,
          rigenerazioniUsate: 0,
          maxRigenerazioni: 3,
          rigenerazioniRimanenti: 3,
        },
      ]),
    ).toEqual([{ extraction_id: 'ext-1', title: 'Corso A', questionCount: 14, eligibleQuestionCount: 14 }]);
  });

  it('espone messaggi chiari per invito scaduto, tempo scaduto, doppia consegna e annullamento negato', async () => {
    const onRefresh = jest.fn(async () => {});
    let state!: ReturnType<typeof useDuelsState>;
    await act(async () => {
      ReactTestRenderer.create(<Harness onRefreshDuels={onRefresh} onReady={(s) => (state = s)} />);
    });

    // 1) Invito scaduto
    mockGetInvite.mockRejectedValueOnce(new Error('Invito scaduto.'));
    await act(async () => {
      state.openInviteModal();
    });
    await act(async () => {
      await state.lookupInvite('DUE-EXPIRED1');
    });
    expect(state.inviteError).toContain('Invito scaduto');

    // 2) Avvio fallito (duello già consegnato / scaduto)
    mockStartDuel.mockRejectedValueOnce(new Error('Hai già consegnato questa prova.'));
    await act(async () => {
      await state.openDuel(SAMPLE_DUEL);
    });
    expect(state.playError).toContain('già consegnato');

    // 3) Consegna fallita (tempo esaurito) propaga errore alla modale
    mockSubmitDuel.mockRejectedValueOnce(new Error('Tempo massimo di giocata superato.'));
    await expect(
      state.submitActiveDuel('d-err-1', [{ domanda_id: 'q1', scelta: 0, ms: 5000 }]),
    ).rejects.toThrow('Tempo massimo di giocata superato.');

    // 4) Annullamento non consentito mostra errore nell'hub
    mockCancelDuel.mockRejectedValueOnce(new Error('Impossibile annullare una sfida già accettata.'));
    await act(async () => {
      await state.cancelExistingDuel('d-err-1');
    });
    expect(state.hubError).toContain('già accettata');
  });
});
