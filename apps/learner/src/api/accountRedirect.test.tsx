import { describe, expect, it, jest, beforeEach, afterEach } from '@jest/globals';
import { signUpWithEmail, requestPasswordReset } from './account';

describe('Redirect Supabase in query string (Ordine 24 - Blocco A)', () => {
  const originalFetch = global.fetch;
  const origWindow = (globalThis as any).window;
  const origUrl = process.env.EXPO_PUBLIC_SUPABASE_URL;
  const origKey = process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;

  beforeEach(() => {
    process.env.EXPO_PUBLIC_SUPABASE_URL = 'https://progetto-prova.supabase.co';
    process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = 'anon-prova-key';
    jest.clearAllMocks();
  });

  afterEach(() => {
    global.fetch = originalFetch;
    if (origWindow === undefined) delete (globalThis as any).window;
    else (globalThis as any).window = origWindow;
    if (origUrl === undefined) delete process.env.EXPO_PUBLIC_SUPABASE_URL;
    else process.env.EXPO_PUBLIC_SUPABASE_URL = origUrl;
    if (origKey === undefined) delete process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;
    else process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = origKey;
  });

  it('signUpWithEmail invia redirect_to nella query e rimuove options.email_redirect_to dal body', async () => {
    (globalThis as any).window = {
      location: {
        origin: 'https://www.francas.it',
        pathname: '/provasito/formazione/medulla/app/',
      },
    };
    const fetchMock = jest.fn<any>().mockResolvedValueOnce({
      ok: true,
      json: async () => ({ user: { id: 'u1' }, session: null }),
    });
    global.fetch = fetchMock;

    await signUpWithEmail('prova@example.invalid', 'PasswordProva123!', {
      nome_visualizzato: 'Utente Prova',
      referral_code: 'REF-1234',
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [rawUrl, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const parsed = new URL(rawUrl);
    expect(parsed.origin).toBe('https://progetto-prova.supabase.co');
    expect(parsed.pathname).toBe('/auth/v1/signup');
    expect(parsed.searchParams.get('redirect_to')).toBe(
      'https://www.francas.it/provasito/formazione/medulla/app/',
    );
    expect(init.method).toBe('POST');
    expect(init.headers).toEqual({
      'Content-Type': 'application/json',
      apikey: 'anon-prova-key',
    });
    const body = JSON.parse(String(init.body));
    expect(body.email).toBe('prova@example.invalid');
    expect(body.password).toBe('PasswordProva123!');
    expect(body.data).toEqual({
      nome_visualizzato: 'Utente Prova',
      referral_code: 'REF-1234',
    });
    expect(body.options).toBeUndefined();
    expect(String(init.body)).not.toContain('email_redirect_to');
    expect(String(init.body)).not.toContain('redirect_to');
  });

  it('signUpWithEmail codifica correttamente spazi e caratteri speciali in redirect_to', async () => {
    (globalThis as any).window = {
      location: {
        origin: 'https://www.francas.it',
        pathname: '/prova spazio/app & test/',
      },
    };
    const fetchMock = jest.fn<any>().mockResolvedValueOnce({
      ok: true,
      json: async () => ({ user: { id: 'u1' }, session: null }),
    });
    global.fetch = fetchMock;

    await signUpWithEmail('prova@example.invalid', 'PasswordProva123!');

    const [rawUrl] = fetchMock.mock.calls[0] as [string, RequestInit];
    const parsed = new URL(rawUrl);
    expect(rawUrl).toContain('redirect_to=');
    expect(rawUrl).not.toContain(' ');
    expect(parsed.searchParams.get('redirect_to')).toBe(
      'https://www.francas.it/prova spazio/app & test/',
    );
  });

  it('signUpWithEmail su nativo (senza window.location) non inventa redirect_to', async () => {
    delete (globalThis as any).window;
    const fetchMock = jest.fn<any>().mockResolvedValueOnce({
      ok: true,
      json: async () => ({ user: { id: 'u1' }, session: null }),
    });
    global.fetch = fetchMock;

    await signUpWithEmail('prova@example.invalid', 'PasswordProva123!');

    const [rawUrl, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const parsed = new URL(rawUrl);
    expect(parsed.pathname).toBe('/auth/v1/signup');
    expect(parsed.search).toBe('');
    expect(String(init.body)).not.toContain('redirect_to');
    expect(String(init.body)).not.toContain('email_redirect_to');
  });

  it('signUpWithEmail propaga gli errori HTTP invariati', async () => {
    delete (globalThis as any).window;
    const fetchMock = jest.fn<any>().mockResolvedValueOnce({
      ok: false,
      status: 422,
      json: async () => ({ detail: 'Email già registrata' }),
    });
    global.fetch = fetchMock;

    await expect(signUpWithEmail('prova@example.invalid', 'PasswordProva123!')).rejects.toThrow(
      'Email già registrata',
    );
  });

  it('requestPasswordReset invia redirect_to nella query e solo email nel body', async () => {
    (globalThis as any).window = {
      location: {
        origin: 'https://www.francas.it',
        pathname: '/provasito/formazione/medulla/app/',
      },
    };
    const fetchMock = jest.fn<any>().mockResolvedValueOnce({
      ok: true,
      json: async () => ({}),
    });
    global.fetch = fetchMock;

    await requestPasswordReset('utente@example.invalid');

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [rawUrl, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const parsed = new URL(rawUrl);
    expect(parsed.origin).toBe('https://progetto-prova.supabase.co');
    expect(parsed.pathname).toBe('/auth/v1/recover');
    expect(parsed.searchParams.get('redirect_to')).toBe(
      'https://www.francas.it/provasito/formazione/medulla/app/',
    );
    expect(init.method).toBe('POST');
    expect(init.headers).toEqual({
      'Content-Type': 'application/json',
      apikey: 'anon-prova-key',
    });
    const body = JSON.parse(String(init.body));
    expect(body).toEqual({ email: 'utente@example.invalid' });
    expect(String(init.body)).not.toContain('redirect_to');
  });

  it('requestPasswordReset codifica caratteri speciali e omette redirect_to su nativo', async () => {
    (globalThis as any).window = {
      location: {
        origin: 'https://www.francas.it',
        pathname: '/a+b/c d/app/',
      },
    };
    const fetchMock = jest
      .fn<any>()
      .mockResolvedValueOnce({ ok: true, json: async () => ({}) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({}) });
    global.fetch = fetchMock;

    await requestPasswordReset('utente@example.invalid');
    const [webUrl] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(webUrl).not.toContain(' ');
    expect(new URL(webUrl).searchParams.get('redirect_to')).toBe(
      'https://www.francas.it/a+b/c d/app/',
    );

    delete (globalThis as any).window;
    await requestPasswordReset('utente@example.invalid');
    const [nativeUrl, nativeInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(new URL(nativeUrl).search).toBe('');
    expect(JSON.parse(String(nativeInit.body))).toEqual({ email: 'utente@example.invalid' });
  });

  it('requestPasswordReset propaga gli errori HTTP invariati', async () => {
    delete (globalThis as any).window;
    const fetchMock = jest.fn<any>().mockResolvedValueOnce({
      ok: false,
      status: 429,
      json: async () => ({ detail: 'Troppi tentativi' }),
    });
    global.fetch = fetchMock;

    await expect(requestPasswordReset('utente@example.invalid')).rejects.toThrow(
      'Troppi tentativi',
    );
  });
});
