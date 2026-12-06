import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { AuthConfigProvider } from '../../state/AuthConfigContext';
import { ProfileCard } from '../../components/account/ProfileCard';
import { ProfileDetails } from '../../components/account/ProfileDetails';
import { GiochiScreen } from '../GiochiScreen';
import { getAccountCourses } from '../../api/account';
import { recoverDraft } from '../../api/generation';
import { getFlashcards, getGamificationState } from '../../api/gamification';

jest.mock('../../api/account', () => ({
  getAccountCourses: jest.fn(),
}));
jest.mock('../../api/generation', () => ({
  recoverDraft: jest.fn(),
}));
jest.mock('../../api/gamification', () => ({
  generateEventId: jest.fn(() => 'ev-1'),
  getClientTodayDate: jest.fn(() => '2026-12-03'),
  mappaLivelloFascia: jest.fn(() => 'Bronzo'),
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

function readText(tree: ReactTestRenderer.ReactTestRenderer): string {
  return tree.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('Visibilita UI in base a auth_required (M-06)', () => {
  let tree: ReactTestRenderer.ReactTestRenderer | null = null;

  beforeEach(() => {
    jest.clearAllMocks();
  });

  afterEach(() => {
    if (tree) {
      act(() => {
        tree?.unmount();
      });
      tree = null;
    }
  });

  it('ProfileCard con auth_required=false mostra Modalita Locale e nasconde Crea o Collega Account', () => {
    act(() => {
      tree = ReactTestRenderer.create(
        <AuthConfigProvider authRequired={false}>
          <ProfileCard
            utente={null}
            onOpenAuth={jest.fn()}
            onDeleteAccount={jest.fn(async () => {})}
          />
        </AuthConfigProvider>,
      );
    });
    const text = readText(tree!);
    expect(text).toContain('Modalità Locale');
    expect(text).not.toContain('Crea o Collega Account');
    expect(text).not.toContain('Elimina account');
  });

  it('ProfileCard con auth_required=true mostra Crea o Collega Account', () => {
    act(() => {
      tree = ReactTestRenderer.create(
        <AuthConfigProvider authRequired={true}>
          <ProfileCard utente={null} onOpenAuth={jest.fn()} />
        </AuthConfigProvider>,
      );
    });
    const text = readText(tree!);
    expect(text).toContain('Modalità Locale');
    expect(text).toContain('Crea o Collega Account');
  });

  it('ProfileDetails nasconde AccountDeletionSection quando auth_required=false e la mostra con true', () => {
    const utente = {
      user_id: 'u-1',
      email: 'utente@esempio.it',
      nome_visualizzato: 'Mario',
      piano_effettivo: 'base' as const,
      limite_base: 3,
      corsi_extra_referral: 0,
      limite_effettivo: 3,
      corsi_usati: 1,
      auth_required: true,
    };
    const fakeC = { text: '#000', textMuted: '#666', surfaceHover: '#eee', border: '#ccc' };

    act(() => {
      tree = ReactTestRenderer.create(
        <AuthConfigProvider authRequired={false}>
          <ProfileDetails
            utente={utente}
            dark={false}
            C={fakeC}
            primaryColor="#4f46e5"
            onDeleteAccount={jest.fn(async () => {})}
          />
        </AuthConfigProvider>,
      );
    });
    expect(readText(tree!)).not.toContain('Elimina account');

    act(() => {
      tree!.unmount();
      tree = ReactTestRenderer.create(
        <AuthConfigProvider authRequired={true}>
          <ProfileDetails
            utente={utente}
            dark={false}
            C={fakeC}
            primaryColor="#4f46e5"
            onDeleteAccount={jest.fn(async () => {})}
          />
        </AuthConfigProvider>,
      );
    });
    expect(readText(tree!)).toContain('Elimina account');
  });

  it('GiochiScreen nasconde Duello Asincrono e Invita un Amico quando auth_required=false e li mostra con true', async () => {
    const setupMocks = () => {
      mockGetCourses.mockResolvedValueOnce([
        { extractionId: 'c1', title: 'Corso Test', status: 'published', questionsCount: 2 },
      ]);
      mockRecoverDraft.mockResolvedValueOnce({
        id: 'c1',
        status: 'published',
        course: {
          schemaVersion: 1,
          id: 'c1',
          version: 1,
          title: 'Corso Test',
          description: 'Desc',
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
      mockGetFlashcards.mockResolvedValueOnce({ extractionId: 'c1', carte: [] } as any);
    };

    setupMocks();
    await act(async () => {
      tree = ReactTestRenderer.create(
        <AuthConfigProvider authRequired={false}>
          <GiochiScreen onNavigateDuels={jest.fn()} onNavigateReferral={jest.fn()} />
        </AuthConfigProvider>,
      );
    });
    const textOff = readText(tree!);
    expect(textOff).not.toContain('Duello Asincrono');
    expect(textOff).not.toContain('Invita un Amico');

    setupMocks();
    await act(async () => {
      tree!.unmount();
      tree = ReactTestRenderer.create(
        <AuthConfigProvider authRequired={true}>
          <GiochiScreen onNavigateDuels={jest.fn()} onNavigateReferral={jest.fn()} />
        </AuthConfigProvider>,
      );
    });
    const textOn = readText(tree!);
    expect(textOn).toContain('Duello Asincrono');
    expect(textOn).toContain('Invita un Amico');
  });
});
