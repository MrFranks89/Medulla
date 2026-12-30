import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { AuthConfigProvider } from '../../state/AuthConfigContext';
import { ProfileNetworkScreen } from '../ProfileNetworkScreen';
import { ProfileCard } from '../../components/account/ProfileCard';
import { setAuthToken, setRefreshToken } from '../../api/account';
import { leggiImpostazioni } from '../../api/settings';

function readAllText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

async function flush() {
  for (let i = 0; i < 4; i++) {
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

describe('D1 — Profilo cloud autenticato mai mostrato come Modalità Locale', () => {
  const originalFetch = global.fetch;

  beforeEach(async () => {
    jest.clearAllMocks();
    await setAuthToken(null);
    await setRefreshToken(null);
  });

  afterEach(async () => {
    global.fetch = originalFetch;
    await setAuthToken(null);
    await setRefreshToken(null);
  });

  it('1) sessione valida + /me utente cloud + /settings 403 local_only: profilo cloud corretto, nessun badge locale né CTA collega', async () => {
    await setAuthToken('jwt-cloud-d1');
    global.fetch = jest.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/settings')) {
        return jsonResp(
          { detail: { code: 'local_only', message: 'Le impostazioni si modificano solo da questo computer.' } },
          403,
        );
      }
      if (url.endsWith('/me')) {
        return jsonResp({
          user_id: '7d1f2a90-1111-4444-8888-abcdef123456',
          email: 'marcas.jvb@libero.it',
          nome_visualizzato: 'Marco Test',
          piano_effettivo: 'base',
          is_admin: false,
          limite_base: 1,
          corsi_extra_referral: 0,
          limite_effettivo: 1,
          corsi_usati: 1,
          auth_required: true,
        });
      }
      if (url.endsWith('/duels')) return jsonResp({ duelli: [], totale: 0 });
      if (url.endsWith('/vouchers/me')) return jsonResp({ vouchers: [] });
      if (url.endsWith('/referral/me')) return jsonResp({ codice: 'REF-D1', registrazioni_accreditate: 0, registrazioni_non_accreditate: 0, corsi_extra_guadagnati: 0, tetto_corsi_extra: 5, ultime_registrazioni: [] });
      return jsonResp({});
    }) as unknown as typeof global.fetch;

    // Anche dopo un 403 local_only su /settings, /settings ritorna null senza toccare la sessione
    expect(await leggiImpostazioni()).toBeNull();

    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={true}>
            <ProfileNetworkScreen initialTab="profile" />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    await flush();

    const text = readAllText(tree);
    expect(text).toContain('marcas.jvb@libero.it');
    expect(text).toContain('Marco Test');
    expect(text).toContain('Piano Base');
    expect(text).not.toContain('Modalità Locale');
    expect(text).not.toContain('Crea o Collega Account');
    expect(text).toContain('Esci dall’account');
    act(() => tree.unmount());
  });

  it('2) utente cloud autenticato con flag server auth_required=false incoerente: resta Profilo cloud, mai Modalità Locale', async () => {
    await setAuthToken('jwt-cloud-incoherent');
    global.fetch = jest.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/me')) {
        return jsonResp({
          user_id: '7d1f2a90-2222-4444-8888-abcdef123456',
          email: 'marcas.jvb@libero.it',
          nome_visualizzato: 'Marco Cloud',
          piano_effettivo: 'base',
          is_admin: true,
          limite_base: 1,
          corsi_extra_referral: 0,
          limite_effettivo: 1,
          corsi_usati: 1,
          auth_required: false,
        });
      }
      if (url.endsWith('/duels')) return jsonResp({ duelli: [], totale: 0 });
      if (url.endsWith('/vouchers/me')) return jsonResp({ vouchers: [] });
      return jsonResp({});
    }) as unknown as typeof global.fetch;

    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={true}>
            <ProfileNetworkScreen initialTab="profile" />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    await flush();

    const text = readAllText(tree);
    expect(text).toContain('marcas.jvb@libero.it');
    expect(text).toContain('Marco Cloud');
    expect(text).toContain('Amministratore');
    expect(text).toContain('Elimina account');
    expect(text).not.toContain('Modalità Locale');
    expect(text).not.toContain('Crea o Collega Account');
    act(() => tree.unmount());
  });

  it('2b) durante il caricamento iniziale di /me con token valido non mostra falso badge Modalità Locale', () => {
    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={true}>
            <ProfileCard utente={null} loading={true} onOpenAuth={jest.fn()} />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    const text = readAllText(tree);
    expect(text).not.toContain('Modalità Locale');
    expect(text).not.toContain('Crea o Collega Account');
    act(() => tree.unmount());
  });

  it('3) nessun token/sessione con authRequired=true: stato non autenticato coerente con CTA di accesso', async () => {
    global.fetch = jest.fn(async () => jsonResp({})) as unknown as typeof global.fetch;
    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={true}>
            <ProfileNetworkScreen initialTab="profile" />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    await flush();

    const text = readAllText(tree);
    expect(text).toContain('Modalità Locale');
    expect(text).toContain('Crea o Collega Account');
    act(() => tree.unmount());
  });

  it('4) /me errore di rete o 502 HTML non-JSON (Unexpected token) con token presente: mostra errore e retry, mai falso logout né stato locale', async () => {
    await setAuthToken('jwt-cloud-neterr');
    global.fetch = jest.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/me')) {
        return {
          ok: false,
          status: 502,
          json: async () => {
            throw new SyntaxError("Unexpected token '<', \"<html>502</html>\" is not valid JSON");
          },
        } as unknown as Response;
      }
      return jsonResp({});
    }) as unknown as typeof global.fetch;

    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={true}>
            <ProfileNetworkScreen initialTab="profile" />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    await flush();

    const text = readAllText(tree);
    expect(text).toContain('Impossibile verificare il tuo account');
    expect(text).toContain('Riprova');
    expect(tree.root.findAllByProps({ accessibilityLabel: 'Riprova caricamento account' }).length).toBeGreaterThan(0);
    expect(text).not.toContain('Modalità Locale');
    expect(text).not.toContain('Crea o Collega Account');
    act(() => tree.unmount());
  });

  it('5) /me 401 con sessione scaduta (senza refresh riuscito): stato non autenticato corretto', async () => {
    await setAuthToken('jwt-expired');
    global.fetch = jest.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/me')) {
        return jsonResp(
          { detail: { code: 'AUTH_TOKEN_EXPIRED', message: 'Token di autenticazione scaduto.' } },
          401,
        );
      }
      return jsonResp({});
    }) as unknown as typeof global.fetch;

    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={true}>
            <ProfileNetworkScreen initialTab="profile" />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    await flush();

    const text = readAllText(tree);
    expect(text).toContain('Modalità Locale');
    expect(text).toContain('Crea o Collega Account');
    act(() => tree.unmount());
  });

  it('6) modalità realmente locale (authRequired=false): comportamento invariato senza CTA di collegamento', async () => {
    global.fetch = jest.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/me')) {
        return jsonResp({
          user_id: 'local',
          email: null,
          nome_visualizzato: 'Utente Locale',
          piano_effettivo: 'base',
          is_admin: true,
          limite_base: null,
          corsi_extra_referral: 0,
          limite_effettivo: null,
          corsi_usati: 0,
          auth_required: false,
        });
      }
      return jsonResp({});
    }) as unknown as typeof global.fetch;

    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={false}>
            <ProfileNetworkScreen initialTab="profile" />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    await flush();

    const text = readAllText(tree);
    expect(text).toContain('Modalità Locale');
    expect(text).not.toContain('Crea o Collega Account');
    expect(text).not.toContain('Elimina account');
    act(() => tree.unmount());
  });
});
