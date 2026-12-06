import React from 'react';
import { describe, expect, jest, test, beforeEach, afterEach } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Pressable, Text } from 'react-native';
import { SafeAreaProvider, initialWindowMetrics } from 'react-native-safe-area-context';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { Shell } from '../../App';
import {
  setAuthToken,
  signInWithEmail,
  signUpWithEmail,
  requestPasswordReset,
} from '../../api/account';

function readAllText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

function mockFetchWithAuthConfig(authConfigHandler: () => Promise<Response>) {
  return jest.fn(async (url: unknown) => {
    const urlStr = String(url);
    if (urlStr.endsWith('/auth/config')) {
      return authConfigHandler();
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({
        configured: true,
        activeProvider: null,
        activeModel: null,
        providers: [],
      }),
    } as Response;
  }) as unknown as typeof global.fetch;
}

describe('Flusso autenticazione all avvio (M-01)', () => {
  let renderer: ReactTestRenderer.ReactTestRenderer | null = null;
  const originalFetch = global.fetch;
  const origSupabaseUrl = process.env.EXPO_PUBLIC_SUPABASE_URL;
  const origSupabaseKey = process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;

  beforeEach(async () => {
    await setAuthToken(null);
    delete process.env.EXPO_PUBLIC_SUPABASE_URL;
    delete process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;
  });

  afterEach(() => {
    if (renderer) {
      act(() => {
        renderer?.unmount();
      });
      renderer = null;
    }
    global.fetch = originalFetch;
    if (origSupabaseUrl !== undefined) process.env.EXPO_PUBLIC_SUPABASE_URL = origSupabaseUrl;
    else delete process.env.EXPO_PUBLIC_SUPABASE_URL;
    if (origSupabaseKey !== undefined) process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = origSupabaseKey;
    else delete process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;
    jest.clearAllMocks();
  });

  async function renderShell() {
    await act(async () => {
      renderer = ReactTestRenderer.create(
        <SafeAreaProvider initialMetrics={initialWindowMetrics}>
          <ThemeProvider>
            <Shell />
          </ThemeProvider>
        </SafeAreaProvider>,
      );
    });
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
  }

  test('auth_required: false -> entra direttamente nella home senza schermata di accesso', async () => {
    const fetchMock = mockFetchWithAuthConfig(
      async () =>
        ({
          ok: true,
          status: 200,
          json: async () => ({ auth_required: false, supabase_url: null }),
        }) as Response,
    );
    global.fetch = fetchMock;

    await renderShell();

    const text = readAllText(renderer!);
    expect(text).toContain('Riprendi un corso salvato');
    expect(text).toContain('Materiali');
    expect(text).not.toContain('Studia, ovunque tu sia');
    expect(text).not.toContain('Server non raggiungibile');

    const calledUrls = (fetchMock as unknown as jest.Mock).mock.calls.map((c) => String(c[0]));
    expect(calledUrls.some((u) => u.includes('demo.supabase.co'))).toBe(false);
  });

  test('auth_required: true senza token -> mostra AuthScreen', async () => {
    global.fetch = mockFetchWithAuthConfig(
      async () =>
        ({
          ok: true,
          status: 200,
          json: async () => ({ auth_required: true, supabase_url: 'https://auth.example.test' }),
        }) as Response,
    );

    await renderShell();

    const text = readAllText(renderer!);
    expect(text).toContain('Studia, ovunque tu sia');
    expect(text).toContain('Accedi');
    expect(text).toContain('Crea un account');
    expect(text).not.toContain('Riprendi un corso salvato');
    expect(text).not.toContain('Server non raggiungibile');
  });

  test('auth_required: true con token valido -> mostra la home operativa', async () => {
    await setAuthToken('token-autenticato-valido');
    global.fetch = mockFetchWithAuthConfig(
      async () =>
        ({
          ok: true,
          status: 200,
          json: async () => ({ auth_required: true, supabase_url: 'https://auth.example.test' }),
        }) as Response,
    );

    await renderShell();

    const text = readAllText(renderer!);
    expect(text).toContain('Riprendi un corso salvato');
    expect(text).toContain('Materiali');
    expect(text).not.toContain('Studia, ovunque tu sia');
  });

  test('/auth/config in errore -> mostra "Server non raggiungibile" con Riprova e mai AuthScreen', async () => {
    let fail = true;
    global.fetch = mockFetchWithAuthConfig(async () => {
      if (fail) {
        throw new Error('Network error');
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({ auth_required: false, supabase_url: null }),
      } as Response;
    });

    await renderShell();

    const textErr = readAllText(renderer!);
    expect(textErr).toContain('Server non raggiungibile');
    expect(textErr).toContain('Riprova');
    expect(textErr).not.toContain('Studia, ovunque tu sia');

    // Cliccando Riprova quando il server torna su, entra nella home
    fail = false;
    const retryBtn = renderer!.root
      .findAll((node) => typeof node.props?.onPress === 'function')
      .find(
        (p) =>
          p.props.label === 'Riprova' ||
          p.props.accessibilityLabel === 'Riprova' ||
          readAllText({ root: p } as any).includes('Riprova'),
      );
    expect(retryBtn).toBeDefined();

    await act(async () => {
      retryBtn!.props.onPress();
      await Promise.resolve();
      await Promise.resolve();
    });

    const textRecovered = readAllText(renderer!);
    expect(textRecovered).toContain('Materiali');
    expect(textRecovered).not.toContain('Server non raggiungibile');
  });

  test('nessuna richiesta parte verso demo.supabase.co se Supabase non è configurato', async () => {
    const fetchMock = jest.fn();
    global.fetch = fetchMock as unknown as typeof global.fetch;

    await expect(signInWithEmail('a@b.it', 'secret123')).rejects.toThrow(
      'Accesso con account non configurato',
    );
    await expect(signUpWithEmail('a@b.it', 'secret123')).rejects.toThrow(
      'Accesso con account non configurato',
    );
    await expect(requestPasswordReset('a@b.it')).rejects.toThrow(
      'Accesso con account non configurato',
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
