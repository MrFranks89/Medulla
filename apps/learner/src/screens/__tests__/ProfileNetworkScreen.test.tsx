import React from 'react';
import { describe, expect, it, jest, beforeEach } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { AuthConfigProvider } from '../../state/AuthConfigContext';
import { AuthModal } from '../../components/account';
import { ProInfoModal, DuelsHubCard } from '../../components/duels';
import { ProfileNetworkScreen } from '../ProfileNetworkScreen';

const mockGetMe = jest.fn<any>();
const mockGetAuthToken = jest.fn<any>();
const mockPatchMe = jest.fn<any>();
const mockSignOut = jest.fn<any>();
const mockDeleteAccount = jest.fn<any>();
const mockGetReferralMe = jest.fn<any>();
const mockGetDuels = jest.fn<any>();

jest.mock('../../api/account', () => ({
  getMe: () => mockGetMe(),
  getAuthToken: () => mockGetAuthToken(),
  patchMe: (...args: unknown[]) => mockPatchMe(...args),
  signOut: () => mockSignOut(),
  deleteAccount: () => mockDeleteAccount(),
}));

jest.mock('../../api/referral', () => ({
  getReferralMe: () => mockGetReferralMe(),
}));

jest.mock('../../api/duels', () => ({
  getDuels: () => mockGetDuels(),
}));

const BASE_USER = {
  user_id: 'usr-base-1',
  email: 'base@example.invalid',
  nome_visualizzato: 'Utente Base',
  piano_effettivo: 'base' as const,
  limite_base: 3,
  corsi_extra_referral: 0,
  limite_effettivo: 3,
  corsi_usati: 1,
  auth_required: true,
};

const PRO_USER = {
  ...BASE_USER,
  user_id: 'usr-pro-1',
  email: 'pro@example.invalid',
  piano_effettivo: 'pro' as const,
  limite_base: null,
  limite_effettivo: null,
};

function allText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

describe('ProfileNetworkScreen — pulsante Pro senza falso logout (Blocco C)', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockGetReferralMe.mockResolvedValue(null);
    mockGetDuels.mockResolvedValue([]);
  });

  function mountDuels() {
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={true}>
            <ProfileNetworkScreen initialTab="duels" />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    return renderer;
  }

  it('utente base autenticato: clic su Sblocca Pro apre ProInfoModal e MAI AuthModal né attiva Pro', async () => {
    mockGetAuthToken.mockResolvedValue('valid-jwt');
    mockGetMe.mockResolvedValue(BASE_USER);

    const renderer = mountDuels();
    await flush();

    const upgradeBtn = renderer.root.findAllByProps({
      accessibilityLabel: 'Passa alla versione Pro per sbloccare i duelli',
    })[0];
    expect(upgradeBtn).toBeTruthy();

    act(() => {
      upgradeBtn.props.onPress();
    });

    const authModal = renderer.root.findByType(AuthModal);
    const proModal = renderer.root.findByType(ProInfoModal);
    expect(authModal.props.visible).toBe(false);
    expect(proModal.props.visible).toBe(true);
    expect(allText(renderer)).toContain('La versione Pro non è ancora attivabile da qui');
    expect(mockPatchMe).not.toHaveBeenCalled();

    act(() => renderer.unmount());
  });

  it('utente Pro autenticato accede direttamente ai duelli senza guardia', async () => {
    mockGetAuthToken.mockResolvedValue('valid-pro-jwt');
    mockGetMe.mockResolvedValue(PRO_USER);

    const renderer = mountDuels();
    await flush();

    expect(renderer.root.findAllByType(DuelsHubCard).length).toBe(1);
    expect(renderer.root.findByType(AuthModal).props.visible).toBe(false);
    act(() => renderer.unmount());
  });

  it('utente realmente non autenticato (senza token): clic su Sblocca Pro apre AuthModal', async () => {
    mockGetAuthToken.mockResolvedValue(null);

    const renderer = mountDuels();
    await flush();

    const upgradeBtn = renderer.root.findAllByProps({
      accessibilityLabel: 'Passa alla versione Pro per sbloccare i duelli',
    })[0];
    act(() => {
      upgradeBtn.props.onPress();
    });

    expect(renderer.root.findByType(AuthModal).props.visible).toBe(true);
    expect(renderer.root.findByType(ProInfoModal).props.visible).toBe(false);
    expect(mockGetMe).not.toHaveBeenCalled();
    act(() => renderer.unmount());
  });

  it('con getMe pendente mostra stato di caricamento e non mostra AuthModal', async () => {
    mockGetAuthToken.mockResolvedValue('valid-jwt');
    mockGetMe.mockReturnValue(new Promise(() => {}));

    const renderer = mountDuels();
    await flush();

    expect(allText(renderer)).toContain('Verifica dello stato del tuo piano in corso');
    expect(renderer.root.findByType(AuthModal).props.visible).toBe(false);
    act(() => renderer.unmount());
  });

  it('su errore di rete getMe non deduce logout, mostra errore + Riprova e recupera al retry', async () => {
    mockGetAuthToken.mockResolvedValue('valid-jwt');
    mockGetMe
      .mockRejectedValueOnce(new Error('Failed to fetch'))
      .mockResolvedValueOnce(BASE_USER);

    const renderer = mountDuels();
    await flush();

    expect(allText(renderer)).toContain('Impossibile verificare il tuo piano');
    expect(renderer.root.findByType(AuthModal).props.visible).toBe(false);

    const retryBtn = renderer.root.findAllByProps({
      accessibilityLabel: 'Riprova verifica piano',
    })[0];
    await act(async () => {
      retryBtn.props.onPress();
    });
    await flush();

    // Dopo il retry riuscito è autenticato base: clic apre ProInfoModal, non AuthModal
    const upgradeBtn = renderer.root.findAllByProps({
      accessibilityLabel: 'Passa alla versione Pro per sbloccare i duelli',
    })[0];
    act(() => {
      upgradeBtn.props.onPress();
    });
    expect(renderer.root.findByType(ProInfoModal).props.visible).toBe(true);
    expect(renderer.root.findByType(AuthModal).props.visible).toBe(false);
    act(() => renderer.unmount());
  });
});
