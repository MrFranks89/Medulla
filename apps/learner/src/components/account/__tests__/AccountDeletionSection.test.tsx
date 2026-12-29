import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, TextInput } from 'react-native';
import { AccountDeletionSection } from '../AccountDeletionSection';
import { getAuthToken, setAuthToken } from '../../../api/account';

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

describe('Punto 2.5: AccountDeletionSection mostra errore reale su fallimento parziale senza signOut', () => {
  const originalFetch = global.fetch;

  beforeEach(async () => {
    jest.clearAllMocks();
    await setAuthToken('jwt-del-ui');
  });

  afterEach(async () => {
    global.fetch = originalFetch;
    await setAuthToken(null);
  });

  it('su HTTP 502 mostra errore server, mantiene la sessione per riprovare e non dichiara successo', async () => {
    global.fetch = jest.fn(async () => ({
      ok: false,
      status: 502,
      json: async () => ({
        detail: {
          code: 'AUTH_DELETE_NETWORK_ERROR',
          message: 'Supabase Auth temporaneamente non raggiungibile.',
        },
      }),
    })) as unknown as typeof global.fetch;

    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <AccountDeletionSection
          utente={{
            user_id: 'u-del-ui',
            email: 'del@medulla.test',
            nome_visualizzato: 'Test',
            piano_effettivo: 'base',
            limite_base: 1,
            corsi_extra_referral: 0,
            limite_effettivo: 1,
            corsi_usati: 0,
            auth_required: true,
          }}
          dark={false}
          C={{}}
        />,
      );
    });

    // Apri conferma, digita ELIMINA e conferma
    act(() => {
      tree.root.findByProps({ accessibilityLabel: 'Elimina account' }).props.onPress();
    });
    act(() => {
      tree.root.findByType(TextInput).props.onChangeText('ELIMINA');
    });
    await act(async () => {
      await tree.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.onPress();
    });
    await flush();

    const text = tree.root
      .findAllByType(Text)
      .map((t) => [t.props.children].flat().join(''))
      .join(' ');
    expect(text).toContain('Supabase Auth temporaneamente non raggiungibile');
    expect(text).not.toContain('non possono essere eliminate da questa app');
    // Il token NON deve essere stato cancellato: l'utente può riprovare subito
    expect(await getAuthToken()).toBe('jwt-del-ui');
    act(() => tree.unmount());
  });
});
