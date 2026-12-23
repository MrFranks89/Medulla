import { describe, expect, jest, test, beforeEach, afterEach } from '@jest/globals';
import {
  parseAuthCallbackHash,
  readAndClearAuthCallbackHash,
  completeAuthCallback,
} from './authCallback';
import { getAuthToken, getRefreshToken, setAuthToken, setRefreshToken } from './account';
import { updateRecoveredPassword } from './accountRecovery';

const VALID_ME = {
  user_id: 'usr-test-1',
  email: 'test@example.invalid',
  nome_visualizzato: 'Utente Test',
  piano_effettivo: 'base',
  corsi_usati: 0,
  limite_base: 3,
  corsi_extra_referral: 0,
  limite_effettivo: 3,
  auth_required: true,
};

describe('authCallback — parsing, pulizia URL e completamento sessione (Blocco A3)', () => {
  const originalFetch = global.fetch;
  const origWindow = (globalThis as any).window;
  const origSupabaseUrl = process.env.EXPO_PUBLIC_SUPABASE_URL;
  const origSupabaseKey = process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;

  beforeEach(async () => {
    await setAuthToken(null);
    await setRefreshToken(null);
  });

  afterEach(() => {
    global.fetch = originalFetch;
    if (origWindow === undefined) delete (globalThis as any).window;
    else (globalThis as any).window = origWindow;
    if (origSupabaseUrl !== undefined) process.env.EXPO_PUBLIC_SUPABASE_URL = origSupabaseUrl;
    else delete process.env.EXPO_PUBLIC_SUPABASE_URL;
    if (origSupabaseKey !== undefined) process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = origSupabaseKey;
    else delete process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;
    jest.clearAllMocks();
  });

  test('parseAuthCallbackHash ignora hash vuoto o non-auth', () => {
    expect(parseAuthCallbackHash('').hasCallback).toBe(false);
    expect(parseAuthCallbackHash('#sezione-2').hasCallback).toBe(false);
    expect(parseAuthCallbackHash('#foo=bar').hasCallback).toBe(false);
  });

  test('parseAuthCallbackHash riconosce signup, recovery ed errori OAuth', () => {
    const signup = parseAuthCallbackHash(
      '#access_token=tok_signup&refresh_token=ref_1&expires_in=3600&type=signup',
    );
    expect(signup.hasCallback).toBe(true);
    expect(signup.accessToken).toBe('tok_signup');
    expect(signup.refreshToken).toBe('ref_1');
    expect(signup.type).toBe('signup');

    const rec = parseAuthCallbackHash('#access_token=tok_rec&type=recovery');
    expect(rec.type).toBe('recovery');

    const err = parseAuthCallbackHash(
      '#error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid',
    );
    expect(err.hasCallback).toBe(true);
    expect(err.errorCode).toBe('otp_expired');
  });

  test('readAndClearAuthCallbackHash pulisce i token conservando sottopercorso e query', () => {
    const replaceState = jest.fn();
    (globalThis as any).window = {
      location: {
        pathname: '/provasito/formazione/medulla/app/',
        search: '?ref=ABC',
        hash: '#access_token=segreto_test&refresh_token=ref_test&type=signup',
      },
      history: { replaceState },
    };

    const parsed = readAndClearAuthCallbackHash();
    expect(parsed.accessToken).toBe('segreto_test');
    expect(replaceState).toHaveBeenCalledWith(null, '', '/provasito/formazione/medulla/app/?ref=ABC');
  });

  test('completeAuthCallback signup valido salva sessione e valida con getMe()', async () => {
    global.fetch = jest.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => VALID_ME,
    })) as unknown as typeof global.fetch;

    const parsed = parseAuthCallbackHash('#access_token=tok_ok&refresh_token=ref_ok&type=signup');
    const out = await completeAuthCallback(parsed);
    expect(out).toEqual({ kind: 'authenticated', token: 'tok_ok' });
    expect(await getAuthToken()).toBe('tok_ok');
    expect(await getRefreshToken()).toBe('ref_ok');
  });

  test('completeAuthCallback type=recovery restituisce kind recovery dopo validazione getMe()', async () => {
    global.fetch = jest.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => VALID_ME,
    })) as unknown as typeof global.fetch;

    const parsed = parseAuthCallbackHash('#access_token=tok_rec&type=recovery');
    const out = await completeAuthCallback(parsed);
    expect(out).toEqual({ kind: 'recovery', token: 'tok_rec' });
  });

  test('completeAuthCallback gestisce errore OAuth, token mancante e getMe 401 pulendo la sessione', async () => {
    await setAuthToken('vecchio_tok');
    const errOut = await completeAuthCallback(
      parseAuthCallbackHash('#error=access_denied&error_code=otp_expired'),
    );
    expect(errOut.kind).toBe('error');
    expect(await getAuthToken()).toBeNull();

    await setAuthToken('vecchio_tok2');
    const missingTok = await completeAuthCallback(parseAuthCallbackHash('#type=signup'));
    expect(missingTok.kind).toBe('error');
    expect(await getAuthToken()).toBeNull();

    global.fetch = jest.fn(async () => ({
      ok: false,
      status: 401,
      json: async () => ({ detail: 'Token scaduto' }),
    })) as unknown as typeof global.fetch;
    const failedMe = await completeAuthCallback(
      parseAuthCallbackHash('#access_token=tok_bad&type=signup'),
    );
    expect(failedMe.kind).toBe('error');
    expect(await getAuthToken()).toBeNull();
    expect(await getRefreshToken()).toBeNull();
  });

  test('updateRecoveredPassword invia PUT /auth/v1/user con Bearer token', async () => {
    process.env.EXPO_PUBLIC_SUPABASE_URL = 'https://auth.example.test';
    process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = 'anon-test-key';
    const fetchMock = jest.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ id: 'usr-test-1' }),
    }));
    global.fetch = fetchMock as unknown as typeof global.fetch;

    await updateRecoveredPassword('NuovaPass123!', 'tok_recovery_ok');
    expect(fetchMock).toHaveBeenCalledWith(
      'https://auth.example.test/auth/v1/user',
      expect.objectContaining({
        method: 'PUT',
        headers: expect.objectContaining({
          Authorization: 'Bearer tok_recovery_ok',
          apikey: 'anon-test-key',
        }),
      }),
    );
  });
});
