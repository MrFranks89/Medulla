import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import App from '../../App';
import { getAuthToken, onAuthLogout } from '../../api/account';
import { leggiImpostazioni } from '../../api/settings';

jest.mock('../../api/account', () => ({
  getAuthToken: jest.fn(),
  onAuthLogout: jest.fn(() => jest.fn()),
  getMe: jest.fn(() => Promise.resolve(null)),
  getAccountCourses: jest.fn(() => Promise.resolve([])),
  deleteAccountCourse: jest.fn(),
}));

jest.mock('../../api/settings', () => ({
  leggiImpostazioni: jest.fn(),
}));

const mockGetToken = getAuthToken as jest.MockedFunction<typeof getAuthToken>;
const mockLeggiImpostazioni = leggiImpostazioni as jest.MockedFunction<typeof leggiImpostazioni>;
const mockOnAuthLogout = onAuthLogout as jest.MockedFunction<typeof onAuthLogout>;

describe('Rebrand Medulla e posizione pillola «I tuoi corsi» (Ordine 19)', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    jest.clearAllMocks();
    mockOnAuthLogout.mockReturnValue(jest.fn());
    mockGetToken.mockResolvedValue('jwt-token-valido');
    mockLeggiImpostazioni.mockResolvedValue({
      configured: true,
      activeProvider: 'groq',
      activeModel: 'openai/gpt-oss-120b',
      providers: [],
    });
    global.fetch = jest.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ auth_required: false, supabase_url: null }),
    })) as unknown as typeof global.fetch;
  });

  afterEach(() => {
    global.fetch = originalFetch;
  });

  it('mostra il brand Medulla, mantiene il sottotitolo e posiziona «I tuoi corsi» tra «Prova il corso» e «Importa corso JSON»', async () => {
    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(<App />);
    });

    const texts = tree.root
      .findAllByType(Text)
      .map((t) => [t.props.children].flat().join(''))
      .join(' ');
    expect(texts).toContain('Medulla');
    expect(texts).toContain('Il sapere aziendale, un passo alla volta.');
    expect(texts).not.toContain('Studio Formazione');
    expect(texts).not.toContain('studio / formazione');

    const navLabels = tree.root
      .findAll(
        (node) =>
          node.props?.accessibilityRole === 'button' &&
          typeof node.props?.accessibilityLabel === 'string',
      )
      .map((p) => p.props.accessibilityLabel as string);
    // Dedup eventuali nodi wrapper/host con lo stesso accessibilityLabel consecutivi
    const uniqueOrdered = navLabels.filter((l, i) => i === 0 || l !== navLabels[i - 1]);

    const idxProva = uniqueOrdered.indexOf('Prova il corso');
    const idxCorsi = uniqueOrdered.indexOf('I tuoi corsi');
    const idxImporta = uniqueOrdered.indexOf('Importa corso JSON');

    expect(idxProva).toBeGreaterThanOrEqual(0);
    expect(idxCorsi).toBe(idxProva + 1);
    expect(idxImporta).toBe(idxCorsi + 1);
  });
});
