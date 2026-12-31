import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, TextInput } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { AuthScreen } from '../AuthScreen';
import { resetResendCooldownForTests } from '../../api/authErrors';
import { clearPendingInviteParams, getPendingInviteParams, resetInviteParamsCacheForTests } from '../../state/inviteParams';
import { setAuthToken } from '../../api/account';

function allText(tree: ReactTestRenderer.ReactTestRenderer): string {
  return tree.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

async function flush(n = 4) {
  for (let i = 0; i < n; i++) {
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
  }
}

function jsonResp(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response;
}

describe('D2 — Inviti diretti a registrazione, reinvio conferma email e distinzione errori', () => {
  const originalFetch = global.fetch;
  const origSupaUrl = process.env.EXPO_PUBLIC_SUPABASE_URL;
  const origSupaKey = process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;

  beforeEach(async () => {
    jest.clearAllMocks();
    resetResendCooldownForTests();
    await setAuthToken(null);
    await clearPendingInviteParams();
    process.env.EXPO_PUBLIC_SUPABASE_URL = 'https://d2-test.supabase.co';
    process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = 'anon-d2-test';
  });

  afterEach(async () => {
    global.fetch = originalFetch;
    if (origSupaUrl !== undefined) process.env.EXPO_PUBLIC_SUPABASE_URL = origSupaUrl;
    else delete process.env.EXPO_PUBLIC_SUPABASE_URL;
    if (origSupaKey !== undefined) process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = origSupaKey;
    else delete process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;
    await clearPendingInviteParams();
  });

  it('1) apertura link invito da browser pulito: apre direttamente creazione account con codice precompilato', async () => {
    const prevWindow = (globalThis as any).window;
    (globalThis as any).window = {
      location: {
        origin: 'https://www.francas.it',
        pathname: '/provasito/formazione/medulla/app/',
        search: '?ref=REF-AB234567&invite=tok1234567890',
        hash: '',
      },
    };
    try {
      let tree!: ReactTestRenderer.ReactTestRenderer;
      act(() => {
        tree = ReactTestRenderer.create(
          <ThemeProvider>
            <AuthScreen onAuthSuccess={jest.fn()} />
          </ThemeProvider>,
        );
      });
      await flush();

      const text = allText(tree);
      // Apre direttamente Crea un account (NON la schermata welcome "Studia, ovunque tu sia")
      expect(text).toContain('Crea un account');
      expect(text).not.toContain('Studia, ovunque tu sia');

      const refInput = tree.root.findByProps({ accessibilityLabel: 'Campo codice invito referral opzionale' });
      expect(refInput.props.value).toBe('REF-AB234567');
      act(() => tree.unmount());
    } finally {
      (globalThis as any).window = prevWindow;
    }
  });

  it('2) registrazione pendente in attesa conferma: mostra stato chiaro, conserva invito e permette Reinvia email di conferma con rate limit', async () => {
    const prevWindow = (globalThis as any).window;
    (globalThis as any).window = {
      location: {
        origin: 'https://www.francas.it',
        pathname: '/provasito/formazione/medulla/app/',
        search: '?ref=REF-CD345678&invite=tokABCDEF1234',
        hash: '',
      },
    };
    const calls: Array<{ url: string; body?: string }> = [];
    global.fetch = jest.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, body: typeof init?.body === 'string' ? init.body : undefined });
      if (url.includes('/auth/v1/signup')) {
        return jsonResp({ user: { id: 'u-pend-1', email: 'invitato@medulla.test' }, session: null });
      }
      if (url.includes('/auth/v1/resend')) {
        return jsonResp({}, 200);
      }
      return jsonResp({});
    }) as unknown as typeof global.fetch;

    try {
      let tree!: ReactTestRenderer.ReactTestRenderer;
      act(() => {
        tree = ReactTestRenderer.create(
          <ThemeProvider>
            <AuthScreen onAuthSuccess={jest.fn()} />
          </ThemeProvider>,
        );
      });
      await flush();

      act(() => {
        tree.root.findByProps({ accessibilityLabel: 'Campo email registrazione' }).props.onChangeText('invitato@medulla.test');
        tree.root.findByProps({ accessibilityLabel: 'Campo password registrazione' }).props.onChangeText('Segreta123!');
        tree.root.findByProps({ accessibilityLabel: 'Campo conferma password registrazione' }).props.onChangeText('Segreta123!');
      });
      await act(async () => {
        await tree.root.findByProps({ accessibilityLabel: 'Completa registrazione' }).props.onPress();
      });
      await flush();

      const text = allText(tree);
      expect(text).toContain('Registrazione creata, in attesa di conferma email.');

      // L'invito NON deve essere stato cancellato prima della conferma email!
      const saved = await getPendingInviteParams();
      expect(saved.referralCode).toBe('REF-CD345678');
      expect(saved.inviteToken).toBe('tokABCDEF1234');

      // Comando esplicito Reinvia email di conferma
      const resendBtn = tree.root.findByProps({ accessibilityLabel: 'Reinvia email di conferma' });
      await act(async () => {
        await resendBtn.props.onPress();
      });
      await flush();

      const resendCall = calls.find((c) => c.url.includes('/auth/v1/resend'));
      expect(resendCall).toBeTruthy();
      expect(JSON.parse(resendCall!.body || '{}')).toMatchObject({
        type: 'signup',
        email: 'invitato@medulla.test',
      });
      expect(allText(tree)).toContain('nuova email di conferma');

      // Un secondo reinvio immediato viene bloccato dal rate limit client (cooldown)
      await act(async () => {
        await tree.root.findByProps({ accessibilityLabel: 'Reinvia email di conferma' }).props.onPress();
      });
      await flush();
      expect(calls.filter((c) => c.url.includes('/auth/v1/resend')).length).toBe(1);
      act(() => tree.unmount());
    } finally {
      (globalThis as any).window = prevWindow;
    }
  });

  it('3) link scaduto / login con email non confermata / credenziali errate / errore di rete sono chiaramente distinti', async () => {
    let scenario: 'unconfirmed' | 'invalid' | 'network' = 'unconfirmed';
    global.fetch = jest.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/auth/v1/token')) {
        if (scenario === 'unconfirmed') {
          return jsonResp({ error_code: 'email_not_confirmed', msg: 'Email not confirmed' }, 400);
        }
        if (scenario === 'invalid') {
          return jsonResp({ error_code: 'invalid_credentials', msg: 'Invalid login credentials' }, 400);
        }
        throw new TypeError('Failed to fetch');
      }
      if (url.includes('/auth/v1/resend')) return jsonResp({ error_code: 'over_email_send_rate_limit' }, 429);
      return jsonResp({});
    }) as unknown as typeof global.fetch;

    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthScreen initialMode="login" onAuthSuccess={jest.fn()} />
        </ThemeProvider>,
      );
    });
    await flush();

    act(() => {
      tree.root.findByProps({ accessibilityLabel: 'Campo email login' }).props.onChangeText('pend@medulla.test');
      tree.root.findByProps({ accessibilityLabel: 'Campo password login' }).props.onChangeText('Segreta123!');
    });

    // A) Email non confermata -> mostra stato chiaro + comando Reinvia email di conferma
    await act(async () => {
      await tree.root.findByProps({ accessibilityLabel: 'Effettua il login' }).props.onPress();
    });
    await flush();
    expect(allText(tree)).toContain('in attesa di conferma email');
    const resendFromLogin = tree.root.findAllByProps({ accessibilityLabel: 'Reinvia email di conferma' });
    expect(resendFromLogin.length).toBeGreaterThan(0);

    // Rate limit 429 sul reinvio
    await act(async () => {
      await resendFromLogin[0].props.onPress();
    });
    await flush();
    expect(allText(tree)).toMatch(/tropp|attendi/i);

    // B) Credenziali errate -> messaggio distinto
    scenario = 'invalid';
    await act(async () => {
      await tree.root.findByProps({ accessibilityLabel: 'Effettua il login' }).props.onPress();
    });
    await flush();
    expect(allText(tree)).toContain('Email o password non corrette');

    // C) Errore di rete -> messaggio distinto
    scenario = 'network';
    await act(async () => {
      await tree.root.findByProps({ accessibilityLabel: 'Effettua il login' }).props.onPress();
    });
    await flush();
    expect(allText(tree)).toContain('Connessione non disponibile');
    act(() => tree.unmount());
  });

  it('4) link conferma scaduto offre reinvio autonomo e conferma già valida mostra messaggio coerente', async () => {
    const onAuthSuccess = jest.fn();
    global.fetch = jest.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/auth/v1/resend')) return jsonResp({}, 200);
      if (url.includes('/auth/v1/signup')) {
        return jsonResp({
          user: { id: 'u-conf-1', email: 'gia@medulla.test', email_confirmed_at: '2026-12-30T10:00:00Z' },
          session: { access_token: 'tok-ok', refresh_token: 'ref-ok' },
        });
      }
      if (url.endsWith('/me')) {
        return jsonResp({
          user_id: 'u-conf-1', email: 'gia@medulla.test', nome_visualizzato: 'Già',
          piano_effettivo: 'base', limite_base: 1, corsi_extra_referral: 0,
          limite_effettivo: 1, corsi_usati: 0, auth_required: true,
        });
      }
      return jsonResp({});
    }) as unknown as typeof global.fetch;

    // A) Arrivo da link conferma scaduto -> pulsante Reinvia email di conferma subito disponibile
    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthScreen
            initialMode="login"
            initialError="Il link di conferma o ripristino è scaduto. Richiedine uno nuovo oppure accedi manualmente."
            onAuthSuccess={onAuthSuccess}
          />
        </ThemeProvider>,
      );
    });
    await flush();
    expect(tree.root.findAllByProps({ accessibilityLabel: 'Reinvia email di conferma' }).length).toBeGreaterThan(0);
    act(() => tree.unmount());

    // B) Email già confermata con sessione -> messaggio coerente + accesso effettuato
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthScreen initialMode="register" onAuthSuccess={onAuthSuccess} />
        </ThemeProvider>,
      );
    });
    await flush();
    act(() => {
      tree.root.findByProps({ accessibilityLabel: 'Campo email registrazione' }).props.onChangeText('gia@medulla.test');
      tree.root.findByProps({ accessibilityLabel: 'Campo password registrazione' }).props.onChangeText('Segreta123!');
      tree.root.findByProps({ accessibilityLabel: 'Campo conferma password registrazione' }).props.onChangeText('Segreta123!');
    });
    await act(async () => {
      await tree.root.findByProps({ accessibilityLabel: 'Completa registrazione' }).props.onPress();
    });
    await flush();
    expect(allText(tree)).toContain('Email già confermata: accesso effettuato.');
    expect(onAuthSuccess).toHaveBeenCalledTimes(1);
    act(() => tree.unmount());
  });

  it('5) link invito email con alias Gmail +...: precompila email, persiste dopo ricarica e indirizza il reinvio alla stessa email', async () => {
    const prevWindow = (globalThis as any).window;
    (globalThis as any).window = {
      location: {
        origin: 'https://www.francas.it',
        pathname: '/provasito/formazione/medulla/app/',
        search: '?ref=REF-ZX889900&invite=tokEmailAlias1234&email=mario.rossi%2Bcollaudo%40gmail.com',
        hash: '',
      },
    };
    const calls: Array<{ url: string; body?: string }> = [];
    global.fetch = jest.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, body: typeof init?.body === 'string' ? init.body : undefined });
      if (url.includes('/auth/v1/signup')) {
        return jsonResp({ user: { id: 'u-alias-pend', email: 'mario.rossi+collaudo@gmail.com' }, session: null });
      }
      if (url.includes('/auth/v1/resend')) return jsonResp({}, 200);
      return jsonResp({});
    }) as unknown as typeof global.fetch;

    try {
      // A) Prima apertura dal link email: Crea un account aperto direttamente con referral + email alias completa
      let tree!: ReactTestRenderer.ReactTestRenderer;
      act(() => {
        tree = ReactTestRenderer.create(
          <ThemeProvider>
            <AuthScreen onAuthSuccess={jest.fn()} />
          </ThemeProvider>,
        );
      });
      await flush();

      expect(allText(tree)).toContain('Crea un account');
      expect(tree.root.findByProps({ accessibilityLabel: 'Campo codice invito referral opzionale' }).props.value).toBe('REF-ZX889900');
      expect(tree.root.findByProps({ accessibilityLabel: 'Campo email registrazione' }).props.value).toBe('mario.rossi+collaudo@gmail.com');
      act(() => tree.unmount());

      // B) Simulazione ricarica pagina senza query string e cache in-memory svuotata -> ripristina da AsyncStorage
      (globalThis as any).window = {
        location: {
          origin: 'https://www.francas.it',
          pathname: '/provasito/formazione/medulla/app/',
          search: '',
          hash: '',
        },
      };
      resetInviteParamsCacheForTests();

      act(() => {
        tree = ReactTestRenderer.create(
          <ThemeProvider>
            <AuthScreen onAuthSuccess={jest.fn()} />
          </ThemeProvider>,
        );
      });
      await flush();

      expect(allText(tree)).toContain('Crea un account');
      expect(tree.root.findByProps({ accessibilityLabel: 'Campo email registrazione' }).props.value).toBe('mario.rossi+collaudo@gmail.com');
      expect(tree.root.findByProps({ accessibilityLabel: 'Campo codice invito referral opzionale' }).props.value).toBe('REF-ZX889900');

      // C) Registrazione pendente con email precompilata + reinvio conferma verso la stessa email (1 signup, 1 resend)
      act(() => {
        tree.root.findByProps({ accessibilityLabel: 'Campo password registrazione' }).props.onChangeText('Segreta123!');
        tree.root.findByProps({ accessibilityLabel: 'Campo conferma password registrazione' }).props.onChangeText('Segreta123!');
      });
      await act(async () => {
        await tree.root.findByProps({ accessibilityLabel: 'Completa registrazione' }).props.onPress();
      });
      await flush();

      const signupCalls = calls.filter((c) => c.url.includes('/auth/v1/signup'));
      expect(signupCalls).toHaveLength(1);
      expect(JSON.parse(signupCalls[0].body || '{}')).toMatchObject({ email: 'mario.rossi+collaudo@gmail.com' });

      const saved = await getPendingInviteParams();
      expect(saved).toMatchObject({
        referralCode: 'REF-ZX889900',
        inviteToken: 'tokEmailAlias1234',
        email: 'mario.rossi+collaudo@gmail.com',
      });

      await act(async () => {
        await tree.root.findByProps({ accessibilityLabel: 'Reinvia email di conferma' }).props.onPress();
      });
      await flush();

      const resendCalls = calls.filter((c) => c.url.includes('/auth/v1/resend'));
      expect(resendCalls).toHaveLength(1);
      expect(JSON.parse(resendCalls[0].body || '{}')).toMatchObject({
        type: 'signup',
        email: 'mario.rossi+collaudo@gmail.com',
      });
      act(() => tree.unmount());
    } finally {
      (globalThis as any).window = prevWindow;
    }
  });
});
