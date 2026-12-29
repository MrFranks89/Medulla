import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import App from '../../App';
import { TestataNav } from '../../components/TestataNav';
import { TemaIniziale } from '../../components/TemaIniziale';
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

describe('Brand Medulla, Indice operativo e navigazione compatta (Ordine 2026-12-28)', () => {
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

  it('mostra Indice operativo, Medulla nero pieno, slogan senza aziendale e barra compatta', async () => {
    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(<App />);
    });

    const texts = tree.root
      .findAllByType(Text)
      .map((t) => [t.props.children].flat().join(''))
      .join(' ');
    expect(texts).toContain('Indice');
    expect(texts).toContain('Medulla');
    expect(texts).toContain('Il sapere, un passo alla volta.');
    expect(texts).not.toContain('Il sapere aziendale');
    expect(texts).not.toContain('Studio Formazione');

    const navLabels = tree.root
      .findAll(
        (node) =>
          node.props?.accessibilityRole === 'button' &&
          typeof node.props?.accessibilityLabel === 'string',
      )
      .map((p) => p.props.accessibilityLabel as string);
    const uniqueOrdered = navLabels.filter((l, i) => i === 0 || l !== navLabels[i - 1]);

    expect(uniqueOrdered).toContain('Indice');
    expect(uniqueOrdered).toContain('Profilo & Rete');
    expect(uniqueOrdered).toContain('Impostazioni');
    expect(uniqueOrdered.some((l) => l.startsWith('Tema:'))).toBe(true);

    const idxMateriali = uniqueOrdered.indexOf('Materiali');
    const idxCorsi = uniqueOrdered.indexOf('I tuoi corsi');
    const idxGiochi = uniqueOrdered.indexOf('Giochi');
    const idxImporta = uniqueOrdered.indexOf('Importa corso JSON');

    expect(idxMateriali).toBeGreaterThanOrEqual(0);
    expect(idxCorsi).toBe(idxMateriali + 1);
    expect(idxGiochi).toBe(idxCorsi + 1);
    expect(uniqueOrdered).not.toContain('Prova il corso');
    expect(idxImporta).toBeGreaterThan(idxGiochi);
  });

  it('non mostra la pillola Prova il corso neanche su viewport mobile stretto (390px)', async () => {
    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(
        <TemaIniziale>
          <TestataNav
            dark={false}
            width={390}
            screen="import"
            selected={null}
            draft={null}
            dispatch={jest.fn()}
            onImportCourse={jest.fn()}
            accountIdentity={{ email: 'utente@medulla.test', displayName: 'Utente Test' }}
          />
        </TemaIniziale>,
      );
    });

    const navLabels = tree.root
      .findAll(
        (node) =>
          node.props?.accessibilityRole === 'button' &&
          typeof node.props?.accessibilityLabel === 'string',
      )
      .map((p) => p.props.accessibilityLabel as string);

    expect(navLabels).not.toContain('Prova il corso');
    expect(navLabels).toContain('Indice');
    expect(navLabels).toContain('Materiali');
    expect(navLabels).toContain('I tuoi corsi');
    expect(navLabels).toContain('Giochi');
    expect(navLabels).toContain('Importa corso JSON');
    expect(navLabels).toContain('Profilo & Rete');
    expect(navLabels).toContain('Impostazioni');
  });
});
