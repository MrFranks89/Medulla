import React from 'react';
import { describe, expect, jest, test, beforeEach, afterEach } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, View } from 'react-native';
import { SafeAreaProvider, initialWindowMetrics } from 'react-native-safe-area-context';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { Shell } from '../../App';
import { setAuthToken, setRefreshToken } from '../../api/account';
import { STARTUP_SLOW_MS, STARTUP_TIMEOUT_MS } from '../../state/useStartupAuth';

function readAllText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

const VALID_ME = {
  user_id: 'usr-cb-1',
  email: 'cb@example.invalid',
  nome_visualizzato: 'Test Callback',
  piano_effettivo: 'base',
  corsi_usati: 0,
  limite_base: 3,
  corsi_extra_referral: 0,
  limite_effettivo: 3,
  auth_required: true,
};

describe('Bootstrap visibile, timeout, smontaggio e callback email (Blocco A)', () => {
  let renderer: ReactTestRenderer.ReactTestRenderer | null = null;
  const originalFetch = global.fetch;
  const origWindow = (globalThis as any).window;

  beforeEach(async () => {
    jest.useFakeTimers();
    await setAuthToken(null);
    await setRefreshToken(null);
  });

  afterEach(() => {
    if (renderer) {
      act(() => {
        renderer?.unmount();
      });
      renderer = null;
    }
    jest.useRealTimers();
    global.fetch = originalFetch;
    if (origWindow === undefined) delete (globalThis as any).window;
    else (globalThis as any).window = origWindow;
    jest.clearAllMocks();
  });

  function mountShell() {
    act(() => {
      renderer = ReactTestRenderer.create(
        <SafeAreaProvider initialMetrics={initialWindowMetrics}>
          <ThemeProvider>
            <Shell />
          </ThemeProvider>
        </SafeAreaProvider>,
      );
    });
  }

  test('primo render mostra subito vista di caricamento con ruolo progressbar (mai null)', () => {
    global.fetch = jest.fn(() => new Promise<Response>(() => {})) as unknown as typeof global.fetch;
    mountShell();

    const text = readAllText(renderer!);
    expect(text).toContain('Medulla');
    expect(text).toContain('Apertura di Medulla');
    expect(text).not.toContain('Il server si sta riattivando');

    const progress = renderer!.root.findAllByType(View).find((v) => v.props.accessibilityRole === 'progressbar');
    expect(progress).toBeDefined();
  });

  test('attesa prolungata mostra messaggio riattivazione server e timeout passa a errore con Riprova', async () => {
    let aborted = false;
    global.fetch = jest.fn((_url: unknown, init?: RequestInit) => {
      return new Promise<Response>((_res, rej) => {
        init?.signal?.addEventListener('abort', () => {
          aborted = true;
          rej(new Error('Aborted'));
        });
      });
    }) as unknown as typeof global.fetch;

    mountShell();

    await act(async () => {
      jest.advanceTimersByTime(STARTUP_SLOW_MS + 50);
    });
    expect(readAllText(renderer!)).toContain('Il server si sta riattivando');

    await act(async () => {
      jest.advanceTimersByTime(STARTUP_TIMEOUT_MS);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(aborted).toBe(true);
    expect(readAllText(renderer!)).toContain('Server non raggiungibile');
    expect(readAllText(renderer!)).toContain('Riprova');
  });

  test('risposta HTTP 503 su /auth/config mostra vista errore con Riprova', async () => {
    global.fetch = jest.fn(async () => ({
      ok: false,
      status: 503,
      json: async () => ({ detail: 'Unavailable' }),
    })) as unknown as typeof global.fetch;

    mountShell();
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(readAllText(renderer!)).toContain('Server non raggiungibile');
  });

  test('smontaggio durante fetch pendente abortisce la richiesta senza errori', () => {
    let aborted = false;
    global.fetch = jest.fn((_url: unknown, init?: RequestInit) => {
      return new Promise<Response>(() => {
        init?.signal?.addEventListener('abort', () => {
          aborted = true;
        });
      });
    }) as unknown as typeof global.fetch;

    mountShell();
    act(() => {
      renderer?.unmount();
    });
    renderer = null;
    expect(aborted).toBe(true);
  });

  test('callback signup nell hash URL autentica senza secondo login e ripulisce URL', async () => {
    const replaceState = jest.fn();
    (globalThis as any).window = {
      location: {
        pathname: '/provasito/formazione/medulla/app/',
        search: '',
        hash: '#access_token=tok_cb_valid&refresh_token=ref_cb&type=signup',
      },
      history: { replaceState },
    };

    global.fetch = jest.fn(async (url: unknown) => {
      const u = String(url);
      if (u.endsWith('/auth/config')) {
        return { ok: true, status: 200, json: async () => ({ auth_required: true }) } as Response;
      }
      if (u.endsWith('/me')) {
        return { ok: true, status: 200, json: async () => VALID_ME } as Response;
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({ configured: true, activeProvider: null, activeModel: null, providers: [] }),
      } as Response;
    }) as unknown as typeof global.fetch;

    mountShell();
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(replaceState).toHaveBeenCalledWith(null, '', '/provasito/formazione/medulla/app/');
    const text = readAllText(renderer!);
    expect(text).toContain('Materiali');
    expect(text).not.toContain('Studia, ovunque tu sia');
  });

  test('callback type=recovery apre schermata Imposta nuova password', async () => {
    const replaceState = jest.fn();
    (globalThis as any).window = {
      location: {
        pathname: '/provasito/formazione/medulla/app/',
        search: '',
        hash: '#access_token=tok_rec_valid&type=recovery',
      },
      history: { replaceState },
    };

    global.fetch = jest.fn(async (url: unknown) => {
      const u = String(url);
      if (u.endsWith('/auth/config')) {
        return { ok: true, status: 200, json: async () => ({ auth_required: true }) } as Response;
      }
      if (u.endsWith('/me')) {
        return { ok: true, status: 200, json: async () => VALID_ME } as Response;
      }
      return { ok: true, status: 200, json: async () => ({}) } as Response;
    }) as unknown as typeof global.fetch;

    mountShell();
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    const text = readAllText(renderer!);
    expect(text).toContain('Imposta nuova password');
    expect(text).toContain('Salva nuova password');
  });
});
