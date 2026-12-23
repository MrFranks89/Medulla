import { Platform } from 'react-native';
import { authedFetch } from './account';
import { apiErrorMessage } from './errors';

export interface PreviewAsset {
  uri: string;
  revoke: () => void;
}

const B64_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

function bytesToBase64(bytes: Uint8Array): string {
  let out = '';
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes[i];
    const b = i + 1 < bytes.length ? bytes[i + 1] : 0;
    const c = i + 2 < bytes.length ? bytes[i + 2] : 0;
    const triple = (a << 16) | (b << 8) | c;
    out += B64_CHARS[(triple >> 18) & 63];
    out += B64_CHARS[(triple >> 12) & 63];
    out += i + 1 < bytes.length ? B64_CHARS[(triple >> 6) & 63] : '=';
    out += i + 2 < bytes.length ? B64_CHARS[triple & 63] : '=';
  }
  return out;
}

async function readErrorMessage(response: Response): Promise<string> {
  if (response.status === 401) {
    return 'Sessione scaduta o non autorizzata. Accedi di nuovo per vedere l’anteprima.';
  }
  if (response.status === 404) {
    return 'Anteprima non trovata: documento o pagina non disponibili.';
  }
  let payload: unknown = null;
  try {
    const ct = (response.headers?.get?.('content-type') || '').toLowerCase();
    if (ct.includes('application/json')) {
      payload = await response.json();
    }
  } catch {
    payload = null;
  }
  const fallback =
    response.status === 422
      ? 'Anteprima non disponibile per la pagina selezionata.'
      : 'Impossibile caricare l’anteprima della pagina.';
  return apiErrorMessage(payload, fallback);
}

/**
 * Carica l'anteprima pagina tramite `authedFetch` (Authorization + X-Device-Id + refresh 401)
 * senza mai inserire token nell'URL.
 * - Web: object URL con funzione `revoke` dedicata.
 * - Nativo: data URI base64 locale in memoria (nessun token nell'URI, nessun file temporaneo).
 */
export async function fetchPagePreview(
  documentId: string,
  page: number,
  signal?: AbortSignal,
): Promise<PreviewAsset> {
  const path = `/documents/${encodeURIComponent(documentId)}/pages/${page}/preview`;
  let response: Response;
  try {
    response = await authedFetch(path, {
      method: 'GET',
      headers: { Accept: 'image/png, image/*' },
      signal,
    });
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') throw err;
    throw new Error('Impossibile contattare il server per caricare l’anteprima.');
  }

  if (!response.ok) {
    throw new Error(await readErrorMessage(response));
  }

  const contentType = (response.headers?.get?.('content-type') || '').toLowerCase().trim();
  if (!contentType.startsWith('image/')) {
    throw new Error('Risposta non valida dal server: anteprima immagine non disponibile.');
  }

  if (
    Platform.OS === 'web' &&
    typeof URL !== 'undefined' &&
    typeof URL.createObjectURL === 'function' &&
    typeof response.blob === 'function'
  ) {
    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    let revoked = false;
    return {
      uri: objectUrl,
      revoke: () => {
        if (revoked) return;
        revoked = true;
        try {
          if (typeof URL.revokeObjectURL === 'function') {
            URL.revokeObjectURL(objectUrl);
          }
        } catch {
          // ignore revoke errors
        }
      },
    };
  }

  const mime = contentType.split(';')[0] || 'image/png';
  let buffer: ArrayBuffer;
  if (typeof response.arrayBuffer === 'function') {
    buffer = await response.arrayBuffer();
  } else if (typeof response.blob === 'function') {
    const blob = await response.blob();
    buffer = await blob.arrayBuffer();
  } else {
    throw new Error('Impossibile decodificare l’anteprima immagine.');
  }
  const base64 = bytesToBase64(new Uint8Array(buffer));
  return {
    uri: `data:${mime};base64,${base64}`,
    revoke: () => {},
  };
}
