import { describe, it, expect, beforeEach, afterEach, jest } from '@jest/globals';
import {
  authedFetch,
  getAuthToken,
  setAuthToken,
  getRefreshToken,
  setRefreshToken,
  onAuthLogout,
} from './account';
import { deleteDocument } from './documents';
import { generationConfig } from './generation';

const risposta = (status: number, corpo: unknown) =>
  ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => corpo,
  }) as Response;

describe('authedFetch e refreshSession', () => {
  const fetchOriginale = global.fetch;
  const origSupabaseUrl = process.env.EXPO_PUBLIC_SUPABASE_URL;
  const origSupabaseKey = process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;

  beforeEach(async () => {
    process.env.EXPO_PUBLIC_SUPABASE_URL = 'https://auth.example.test';
    process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = 'test-anon-key';
    await setAuthToken(null);
    await setRefreshToken(null);
  });

  afterEach(() => {
    global.fetch = fetchOriginale;
    if (origSupabaseUrl !== undefined) process.env.EXPO_PUBLIC_SUPABASE_URL = origSupabaseUrl;
    else delete process.env.EXPO_PUBLIC_SUPABASE_URL;
    if (origSupabaseKey !== undefined) process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = origSupabaseKey;
    else delete process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;
  });

  it('invia sempre X-Device-Id anche senza token', async () => {
    let capturedHeaders: Record<string, string> = {};
    const mockFetch = jest.fn(async (_url: any, init?: any) => {
      capturedHeaders = init?.headers || {};
      return risposta(200, { ok: true });
    });
    global.fetch = mockFetch as unknown as typeof global.fetch;

    await authedFetch('/test-endpoint');
    expect(capturedHeaders['X-Device-Id']).toBeDefined();
    expect(capturedHeaders['Authorization']).toBeUndefined();
  });

  it('include Authorization: Bearer <token> quando presente', async () => {
    await setAuthToken('token-jwt-valido');
    let capturedHeaders: Record<string, string> = {};
    const mockFetch = jest.fn(async (_url: any, init?: any) => {
      capturedHeaders = init?.headers || {};
      return risposta(200, { ok: true });
    });
    global.fetch = mockFetch as unknown as typeof global.fetch;

    await authedFetch('/test-endpoint');
    expect(capturedHeaders['Authorization']).toBe('Bearer token-jwt-valido');
    expect(capturedHeaders['X-Device-Id']).toBeDefined();
  });

  it('su 401 esegue retry automatico con refresh_token valido', async () => {
    await setAuthToken('token-scaduto');
    await setRefreshToken('refresh-token-valido');

    let callCount = 0;
    const mockFetch = jest.fn(async (url: any, init?: any) => {
      const urlStr = String(url);
      if (urlStr.includes('/auth/v1/token?grant_type=refresh_token')) {
        return risposta(200, {
          access_token: 'nuovo-token-rigenerato',
          refresh_token: 'nuovo-refresh-token',
        });
      }
      callCount++;
      if (callCount === 1) {
        expect(init?.headers?.['Authorization']).toBe('Bearer token-scaduto');
        return risposta(401, { detail: 'Token scaduto' });
      }
      expect(init?.headers?.['Authorization']).toBe('Bearer nuovo-token-rigenerato');
      return risposta(200, { successo: true });
    });
    global.fetch = mockFetch as unknown as typeof global.fetch;

    const res = await authedFetch('/risorsa-protetta');
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body.successo).toBe(true);
    expect(await getAuthToken()).toBe('nuovo-token-rigenerato');
    expect(await getRefreshToken()).toBe('nuovo-refresh-token');
  });

  it('su 401 con refresh fallito esegue logout pulito e notifica listener', async () => {
    await setAuthToken('token-scaduto');
    await setRefreshToken('refresh-non-valido');

    let logoutNotified = false;
    const unsub = onAuthLogout(() => {
      logoutNotified = true;
    });

    const mockFetch = jest.fn(async (url: any) => {
      const urlStr = String(url);
      if (urlStr.includes('/auth/v1/token?grant_type=refresh_token')) {
        return risposta(400, { error: 'invalid_grant' });
      }
      return risposta(401, { detail: 'Unauthorized' });
    });
    global.fetch = mockFetch as unknown as typeof global.fetch;

    const res = await authedFetch('/risorsa-protetta');
    expect(res.status).toBe(401);
    expect(await getAuthToken()).toBeNull();
    expect(await getRefreshToken()).toBeNull();
    expect(logoutNotified).toBe(true);
    unsub();
  });

  it('API operative (documents e generation) inviano l header di autorizzazione', async () => {
    await setAuthToken('token-sessione-operativa');

    let docHeader = '';
    let genHeader = '';

    const mockFetch = jest.fn(async (url: any, init?: any) => {
      const urlStr = String(url);
      if (urlStr.includes('/documents/doc123')) {
        docHeader = init?.headers?.['Authorization'] || '';
        return risposta(204, null);
      }
      if (urlStr.includes('/generation/config')) {
        genHeader = init?.headers?.['Authorization'] || '';
        return risposta(200, { configured: true, provider: 'test', missing: [] });
      }
      return risposta(200, {});
    });
    global.fetch = mockFetch as unknown as typeof global.fetch;

    await deleteDocument('doc123');
    expect(docHeader).toBe('Bearer token-sessione-operativa');

    await generationConfig();
    expect(genHeader).toBe('Bearer token-sessione-operativa');
  });
});
