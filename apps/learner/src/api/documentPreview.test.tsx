import { describe, expect, it, jest, beforeEach, afterAll } from '@jest/globals';
import { Platform } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { setAuthToken, setRefreshToken } from './account';
import { fetchPagePreview } from './documentPreview';

describe('fetchPagePreview con refresh 401 reale (Blocco B1)', () => {
  const origFetch = global.fetch;
  const origOS = Platform.OS;
  const origUrl = process.env.EXPO_PUBLIC_SUPABASE_URL;
  const origKey = process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;

  beforeEach(async () => {
    jest.clearAllMocks();
    await AsyncStorage.clear();
    process.env.EXPO_PUBLIC_SUPABASE_URL = 'https://test-proj.supabase.co';
    process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = 'anon-test-key';
    (Platform as any).OS = 'ios';
    await setAuthToken('expired-jwt-token');
    await setRefreshToken('valid-refresh-token');
  });

  afterAll(() => {
    global.fetch = origFetch;
    (Platform as any).OS = origOS;
    process.env.EXPO_PUBLIC_SUPABASE_URL = origUrl;
    process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = origKey;
  });

  it('invia Authorization + X-Device-Id, aggiorna su 401 e carica il PNG', async () => {
    const pngBytes = new Uint8Array([137, 80, 78, 71]).buffer;
    const fetchMock = jest
      .fn<any>()
      .mockResolvedValueOnce({
        ok: false,
        status: 401,
        headers: { get: () => 'application/json' },
        json: async () => ({ detail: 'Token scaduto' }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          access_token: 'fresh-jwt-token',
          refresh_token: 'fresh-refresh-token',
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        headers: { get: (k: string) => (k.toLowerCase() === 'content-type' ? 'image/png' : null) },
        arrayBuffer: async () => pngBytes,
      });

    global.fetch = fetchMock as any;

    const asset = await fetchPagePreview('doc-42', 2);
    expect(asset.uri).toBe('data:image/png;base64,iVBORw==');
    expect(asset.uri).not.toContain('fresh-jwt-token');
    expect(fetchMock).toHaveBeenCalledTimes(3);

    expect((fetchMock.mock.calls[0][1] as any).headers['Authorization']).toBe(
      'Bearer expired-jwt-token',
    );
    expect((fetchMock.mock.calls[0][1] as any).headers['X-Device-Id']).toBeTruthy();
    expect((fetchMock.mock.calls[2][1] as any).headers['Authorization']).toBe(
      'Bearer fresh-jwt-token',
    );
    expect(String(fetchMock.mock.calls[2][0])).toContain('/documents/doc-42/pages/2/preview');
    expect(String(fetchMock.mock.calls[2][0])).not.toContain('jwt');
  });
});
