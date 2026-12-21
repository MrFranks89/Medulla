import React from 'react';
import { beforeEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import * as Picker from 'expo-document-picker';
import { uploadDocument, extractDocument } from '../api/documents';
import { Button } from '../components/ui';
import { ImportScreen } from './ImportScreen';

jest.mock('expo-document-picker', () => ({
  getDocumentAsync: jest.fn(),
}));

jest.mock('../api/documents', () => ({
  apiUrl: 'http://localhost:8000',
  uploadDocument: jest.fn(),
  extractDocument: jest.fn(),
}));

jest.mock('../api/generation', () => ({
  generationConfig: jest.fn(() => Promise.resolve({ configured: true, provider: 'groq', missing: [] })),
  generationEstimate: jest.fn(() => Promise.resolve({ available: true, allowed: true, chunks: 2, maxCostUsd: '0.00', unreadPages: [] })),
  generateDraft: jest.fn(),
  fetchConceptTree: jest.fn(),
}));

const mockPicker = Picker.getDocumentAsync as jest.MockedFunction<typeof Picker.getDocumentAsync>;
const mockUpload = uploadDocument as jest.MockedFunction<typeof uploadDocument>;
const mockExtract = extractDocument as jest.MockedFunction<typeof extractDocument>;

describe('ImportScreen flusso capitoli multipli su PDF grande (Ordine 17 Blocco B)', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test('seleziona due capitoli non contigui da un PDF di 1739 pagine ed estrae con mode=ranges', async () => {
    const onDraft = jest.fn();
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      renderer = ReactTestRenderer.create(<ImportScreen onDraft={onDraft} />);
    });

    const nextBtn = renderer.root
      .findAllByType(Button)
      .find((b) => b.props.label === 'Avanti: Seleziona Materiale e Capitoli →');
    await act(async () => {
      nextBtn?.props.onPress();
    });

    mockPicker.mockResolvedValueOnce({
      canceled: false,
      assets: [{
        uri: 'file://libro_matematica.pdf',
        name: 'libro_matematica.pdf',
        mimeType: 'application/pdf',
        size: 9217236,
        file: undefined,
        lastModified: 0,
      }],
    });
    mockUpload.mockResolvedValueOnce({
      id: 'doc-big-1',
      name: 'libro_matematica.pdf',
      kind: 'pdf',
      pageCount: 1739,
      hasDigitalText: true,
      chapters: [
        { title: '1 Prerequisiti dalla scuola media', fromPage: 46, toPage: 54, level: 1 },
        { title: '3 Connettivi logici e tavole di verità', fromPage: 65, toPage: 77, level: 1 },
      ],
    });
    mockExtract.mockResolvedValueOnce({
      id: 'ext-big-1',
      status: 'ready',
      engine: 'native',
      warnings: [],
      blocks: [
        { id: 'b1', label: 'Pagina 46', page: 46, text: 'Prerequisiti matematici.' },
        { id: 'b2', label: 'Pagina 65', page: 65, text: 'Connettivi logici.' },
      ],
    });

    const chooseBtn = renderer.root.findAllByType(Button).find((b) => b.props.label === 'Scegli un documento');
    await act(async () => { await chooseBtn?.props.onPress(); });

    const rangeBtn = renderer.root.findAllByType(Button).find((b) => b.props.label === 'Da pagina… a pagina…');
    await act(async () => { rangeBtn?.props.onPress(); });

    const cap1 = renderer.root.findByProps({ accessibilityLabel: 'Seleziona 1 Prerequisiti dalla scuola media · pp. 46–54' });
    const cap3 = renderer.root.findByProps({ accessibilityLabel: 'Seleziona 3 Connettivi logici e tavole di verità · pp. 65–77' });
    await act(async () => { cap1.props.onPress(); });
    await act(async () => { cap3.props.onPress(); });

    const extractBtn = renderer.root.findAllByType(Button).find((b) => b.props.label === 'Estrai il contenuto');
    await act(async () => { await extractBtn?.props.onPress(); });

    expect(mockExtract).toHaveBeenCalledWith(
      'doc-big-1',
      {
        mode: 'ranges',
        intervals: [
          { fromPage: 46, toPage: 54 },
          { fromPage: 65, toPage: 77 },
        ],
      },
      'native',
      expect.anything(), // segnale di interruzione (AbortSignal)
    );
  });
});
