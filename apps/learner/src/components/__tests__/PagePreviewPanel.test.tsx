import React from 'react';
import { describe, expect, it, jest, beforeEach, afterAll } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Image, Platform, Text } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { PagePreviewPanel } from '../PagePreviewPanel';

const mockAuthedFetch = jest.fn<any>();

jest.mock('../../api/account', () => ({
  authedFetch: (...args: unknown[]) => mockAuthedFetch(...args),
}));

function makePngResponse(bytes = [137, 80, 78, 71], contentType = 'image/png') {
  const buf = new Uint8Array(bytes).buffer;
  return {
    ok: true,
    status: 200,
    headers: { get: (k: string) => (k.toLowerCase() === 'content-type' ? contentType : null) },
    blob: async () => new Blob([buf], { type: contentType }),
    arrayBuffer: async () => buf,
  };
}

function makeErrorResponse(status: number, body?: unknown, contentType = 'application/json') {
  return {
    ok: false,
    status,
    headers: { get: (k: string) => (k.toLowerCase() === 'content-type' ? contentType : null) },
    json: async () => body ?? {},
  };
}

function allText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

describe('PagePreviewPanel (Blocco B1)', () => {
  const origOS = Platform.OS;
  const origCreateObjectURL = URL.createObjectURL;
  const origRevokeObjectURL = URL.revokeObjectURL;
  let createUrlMock: jest.Mock<any>;
  let revokeUrlMock: jest.Mock<any>;
  let urlCounter = 0;

  beforeEach(() => {
    mockAuthedFetch.mockReset();
    urlCounter = 0;
    createUrlMock = jest.fn(() => `blob:medulla/preview-${++urlCounter}`);
    revokeUrlMock = jest.fn();
    (URL as any).createObjectURL = createUrlMock;
    (URL as any).revokeObjectURL = revokeUrlMock;
    (Platform as any).OS = 'web';
  });

  afterAll(() => {
    (Platform as any).OS = origOS;
    (URL as any).createObjectURL = origCreateObjectURL;
    (URL as any).revokeObjectURL = origRevokeObjectURL;
  });

  function mount(props: Partial<React.ComponentProps<typeof PagePreviewPanel>> = {}) {
    const merged: React.ComponentProps<typeof PagePreviewPanel> = {
      documentId: 'doc-123',
      pages: [1, 2, 3],
      safeIndex: 0,
      currentPage: 1,
      isValidRange: true,
      onSelectIndex: jest.fn(),
      onClose: jest.fn(),
      ...props,
    };
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <PagePreviewPanel {...merged} />
        </ThemeProvider>,
      );
    });
    return { renderer, merged };
  }

  it('carica PNG 200 tramite authedFetch con blob URL su web e cleanup su smontaggio', async () => {
    mockAuthedFetch.mockResolvedValueOnce(makePngResponse());

    const { renderer } = mount();
    expect(allText(renderer)).toContain('Caricamento anteprima pagina 1');

    await flush();
    const img = renderer.root.findByType(Image);
    expect(img.props.source.uri).toBe('blob:medulla/preview-1');
    expect(mockAuthedFetch).toHaveBeenCalledWith(
      '/documents/doc-123/pages/1/preview',
      expect.objectContaining({ method: 'GET', headers: { Accept: 'image/png, image/*' } }),
    );

    act(() => renderer.unmount());
    expect(revokeUrlMock).toHaveBeenCalledWith('blob:medulla/preview-1');
  });

  it('su nativo usa data URI base64 locale senza token nell URI', async () => {
    (Platform as any).OS = 'ios';
    mockAuthedFetch.mockResolvedValueOnce(makePngResponse([137, 80, 78, 71]));

    const { renderer } = mount();
    await flush();
    expect(renderer.root.findByType(Image).props.source.uri).toBe('data:image/png;base64,iVBORw==');
    expect(createUrlMock).not.toHaveBeenCalled();
    act(() => renderer.unmount());
  });

  it('mostra errore leggibile su 401 definitivo e consente il retry', async () => {
    mockAuthedFetch
      .mockResolvedValueOnce(makeErrorResponse(401, { detail: 'Non autorizzato' }))
      .mockResolvedValueOnce(makePngResponse());

    const { renderer } = mount();
    await flush();
    expect(allText(renderer)).toContain('Sessione scaduta o non autorizzata');

    const retryBtn = renderer.root.findAllByProps({
      accessibilityLabel: 'Riprova caricamento anteprima',
    })[0];
    expect(retryBtn).toBeTruthy();
    await act(async () => {
      retryBtn.props.onPress();
    });
    await flush();
    expect(renderer.root.findByType(Image).props.source.uri).toBe('blob:medulla/preview-1');
    expect(mockAuthedFetch).toHaveBeenCalledTimes(2);
    act(() => renderer.unmount());
  });

  it('gestisce 404, 422 e risposta HTML 200 senza riquadro vuoto', async () => {
    mockAuthedFetch.mockResolvedValueOnce(makeErrorResponse(404));
    const r404 = mount().renderer;
    await flush();
    expect(allText(r404)).toContain('Anteprima non trovata');
    act(() => r404.unmount());

    mockAuthedFetch.mockResolvedValueOnce(
      makeErrorResponse(422, { detail: 'Anteprima disponibile solo per pagine PDF valide.' }),
    );
    const r422 = mount().renderer;
    await flush();
    expect(allText(r422)).toContain('Anteprima disponibile solo per pagine PDF valide.');
    act(() => r422.unmount());

    mockAuthedFetch.mockResolvedValueOnce({
      ok: true,
      status: 200,
      headers: { get: () => 'text/html; charset=utf-8' },
      blob: async () => new Blob(['<html>errore</html>'], { type: 'text/html' }),
    });
    const rHtml = mount().renderer;
    await flush();
    expect(allText(rHtml)).toContain('anteprima immagine non disponibile');
    act(() => rHtml.unmount());
  });

  it('evita race condition nel cambio pagina rapido e revoca object URL obsoleti', async () => {
    let resolvePage1!: (val: unknown) => void;
    let resolvePage2!: (val: unknown) => void;
    mockAuthedFetch
      .mockImplementationOnce(() => new Promise((r) => { resolvePage1 = r; }))
      .mockImplementationOnce(() => new Promise((r) => { resolvePage2 = r; }));

    const { renderer } = mount({ currentPage: 1, safeIndex: 0 });

    act(() => {
      renderer.update(
        <ThemeProvider>
          <PagePreviewPanel
            documentId="doc-123"
            pages={[1, 2, 3]}
            safeIndex={1}
            currentPage={2}
            isValidRange
            onSelectIndex={jest.fn()}
            onClose={jest.fn()}
          />
        </ThemeProvider>,
      );
    });

    await act(async () => {
      resolvePage2(makePngResponse([1, 2, 3]));
    });
    await flush();
    expect(renderer.root.findByType(Image).props.source.uri).toBe('blob:medulla/preview-1');

    await act(async () => {
      resolvePage1(makePngResponse([9, 9, 9]));
    });
    await flush();

    expect(renderer.root.findByType(Image).props.source.uri).toBe('blob:medulla/preview-1');
    expect(revokeUrlMock).toHaveBeenCalledWith('blob:medulla/preview-2');
    act(() => renderer.unmount());
  });

  it('revoca object URL alla chiusura tramite pulsante Chiudi', async () => {
    mockAuthedFetch.mockResolvedValueOnce(makePngResponse());
    const onClose = jest.fn();
    const { renderer } = mount({ onClose });
    await flush();

    const closeBtn = renderer.root.findAllByProps({ accessibilityLabel: 'Chiudi anteprima' })[0];
    act(() => {
      closeBtn.props.onPress();
    });
    expect(revokeUrlMock).toHaveBeenCalledWith('blob:medulla/preview-1');
    expect(onClose).toHaveBeenCalled();
    act(() => renderer.unmount());
  });
});
