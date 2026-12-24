import React from 'react';
import { beforeEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, TouchableOpacity } from 'react-native';
import { VerifyEmailView } from '../../components/account/AuthViewsSecondary';
import { AdBannerPlaceholder } from '../../components/account/AdBannerPlaceholder';
import { BaseUploadConfirmModal } from '../../components/account/BaseUploadConfirmModal';
import { MaterialsListCard } from '../../components/MaterialsListCard';
import { GenerationPanel } from '../../components/GenerationPanel';
import { GiochiScreen } from '../GiochiScreen';
import { AuthConfigProvider } from '../../state/AuthConfigContext';
import { notifyAccountDataChanged } from '../../state/accountEvents';
import {
  requestPasswordReset,
  setRecoveryDiagnosticSink,
  type RecoveryDiagnosticEvent,
} from '../../api/accountRecovery';
import { getAccountMaterials } from '../../api/materials';
import { getMe } from '../../api/account';
import { generationConfig, generationEstimate } from '../../api/generation';

jest.mock('../../api/materials', () => ({
  getAccountMaterials: jest.fn(),
  getDocumentById: jest.fn(),
  getExtractionById: jest.fn(),
}));

jest.mock('../../api/documents', () => ({
  apiUrl: 'http://localhost:8000',
  deleteDocument: jest.fn(() => Promise.resolve()),
}));

jest.mock('../../api/account', () => ({
  getMe: jest.fn(),
  getAccountCourses: jest.fn(() => Promise.resolve([])),
}));

jest.mock('../../api/generation', () => ({
  generationConfig: jest.fn(),
  generationEstimate: jest.fn(),
  generateDraft: jest.fn(),
  cancelGeneration: jest.fn(),
  recoverDraft: jest.fn(),
}));

const mockGetMaterials = getAccountMaterials as jest.MockedFunction<typeof getAccountMaterials>;
const mockGetMe = getMe as jest.MockedFunction<typeof getMe>;
const mockGenConfig = generationConfig as jest.MockedFunction<typeof generationConfig>;
const mockGenEstimate = generationEstimate as jest.MockedFunction<typeof generationEstimate>;

function readText(r: ReactTestRenderer.ReactTestRenderer): string {
  return r.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('Pacchetto Medulla UI — A2, A4, A5, Parte B, Parte C', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    setRecoveryDiagnosticSink(null);
  });

  test('A4: VerifyEmailView mostra "Vai all’accesso" e mai "Email verificata. Benvenuto!"', () => {
    const onSwitch = jest.fn();
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <VerifyEmailView dark={false} C={{ textMuted: '#666' }} primaryColor="#4f46e5" onSwitchMode={onSwitch} />,
      );
    });
    const text = readText(r);
    expect(text).toContain('Vai all’accesso');
    expect(text).not.toContain('Email verificata');
    const btn = r.root.findByType(TouchableOpacity);
    act(() => {
      btn.props.onPress();
    });
    expect(onSwitch).toHaveBeenCalledWith('login');
  });

  test('A5: requestPasswordReset distingue rete/CORS e risposta Supabase senza loggare email o segreti', async () => {
    process.env.EXPO_PUBLIC_SUPABASE_URL = 'https://demo.supabase.co';
    process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = 'anon_super_secret_key';
    const events: RecoveryDiagnosticEvent[] = [];
    setRecoveryDiagnosticSink((ev) => events.push(ev));

    const origFetch = global.fetch;
    try {
      // 1. Errore di rete / CORS
      global.fetch = jest.fn(() => Promise.reject(new TypeError('Failed to fetch'))) as any;
      await expect(requestPasswordReset('segreta@utente.it')).rejects.toThrow(/connessione/i);
      expect(events[0].category).toBe('network_or_cors');

      // 2. Risposta HTTP errore Supabase
      global.fetch = jest.fn(() =>
        Promise.resolve({
          ok: false,
          status: 429,
          json: () => Promise.resolve({ error_code: 'over_email_send_rate_limit', msg: 'Troppi tentativi' }),
        }),
      ) as any;
      await expect(requestPasswordReset('segreta@utente.it')).rejects.toThrow(/Troppi tentativi/i);
      expect(events[1].category).toBe('supabase_http_error');
      expect(events[1].httpStatus).toBe(429);

      // 3. Flusso riuscito a freddo
      global.fetch = jest.fn(() =>
        Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) }),
      ) as any;
      await expect(requestPasswordReset('segreta@utente.it')).resolves.toBeUndefined();

      // Nessun dato sensibile nei log diagnostici
      const serialized = JSON.stringify(events);
      expect(serialized).not.toContain('segreta@utente.it');
      expect(serialized).not.toContain('anon_super_secret_key');
    } finally {
      global.fetch = origFetch;
      setRecoveryDiagnosticSink(null);
    }
  });

  test('Annotazione 1: GenerationPanel nasconde Contatore token e costi ai non-admin e li mostra all’admin', async () => {
    mockGenConfig.mockResolvedValue({ configured: true, provider: 'groq', missing: [] });
    mockGenEstimate.mockResolvedValue({
      available: true,
      allowed: true,
      chunks: 2,
      tokens: { input: 1000, output: 500, total: 1500 },
      modelCosts: [{ label: 'GPT-5', provider: 'openai', model: 'gpt-5', costUsd: '0.02', free: false }],
    });
    const ext = { id: 'a'.repeat(32), status: 'ready' as const, blocks: [{ id: 'b1', text: 'abc', page: 1, label: 'p.1' }], warnings: [], engine: 'native' };

    let rUser!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      rUser = ReactTestRenderer.create(<GenerationPanel extraction={ext} onDraft={jest.fn()} isAdmin={false} />);
    });
    expect(readText(rUser)).not.toContain('Contatore token');
    expect(readText(rUser)).not.toContain('GPT-5');

    let rAdmin!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      rAdmin = ReactTestRenderer.create(<GenerationPanel extraction={ext} onDraft={jest.fn()} isAdmin={true} />);
    });
    expect(readText(rAdmin)).toContain('Contatore token');
    expect(readText(rAdmin)).toContain('GPT-5');
  });

  test('C3: BaseUploadConfirmModal mostra avviso obbligatorio Base e permette annullamento senza consumo', () => {
    const onCancel = jest.fn();
    const onConfirm = jest.fn();
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <BaseUploadConfirmModal
          visible={true}
          fileName="dispensa.pdf"
          corsiResidui={1}
          limiteEffettivo={1}
          rinnovoIl="2027-01-01T00:00:00Z"
          onCancel={onCancel}
          onConfirm={onConfirm}
        />,
      );
    });
    const text = readText(r);
    expect(text).toContain(
      'Attenzione: ogni caricamento equivale a 1 corso e consuma 1 corso della quota mensile Base.',
    );
    expect(text).toContain('Quota residua questo mese: 1 su 1');

    const buttons = r.root.findAllByType(TouchableOpacity);
    act(() => {
      buttons.find((b) => b.props.accessibilityLabel === 'Annulla caricamento Base')?.props.onPress();
    });
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();

    act(() => {
      buttons.find((b) => b.props.accessibilityLabel === 'Conferma e carica documento')?.props.onPress();
    });
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  test('C4: AdBannerPlaceholder visibile solo su Base, assente su Pro, Ultra e Admin', () => {
    let rBase!: ReactTestRenderer.ReactTestRenderer;
    let rPro!: ReactTestRenderer.ReactTestRenderer;
    let rUltra!: ReactTestRenderer.ReactTestRenderer;
    let rAdmin!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      rBase = ReactTestRenderer.create(<AdBannerPlaceholder piano="base" />);
      rPro = ReactTestRenderer.create(<AdBannerPlaceholder piano="pro" />);
      rUltra = ReactTestRenderer.create(<AdBannerPlaceholder piano="ultra" />);
      rAdmin = ReactTestRenderer.create(<AdBannerPlaceholder piano="base" isAdmin={true} />);
    });
    expect(readText(rBase)).toContain('SPAZIO PROMOZIONALE');
    expect(rPro.toJSON()).toBeNull();
    expect(rUltra.toJSON()).toBeNull();
    expect(rAdmin.toJSON()).toBeNull();
  });

  test('C4: navigazione diretta a GiochiScreen bloccata per Base e Pro', async () => {
    for (const piano of ['base', 'pro'] as const) {
      mockGetMe.mockResolvedValueOnce({
        user_id: `u-${piano}`,
        email: `${piano}@medulla.test`,
        nome_visualizzato: piano,
        piano_effettivo: piano,
        is_admin: false,
        limite_base: piano === 'base' ? 1 : 2,
        corsi_extra_referral: 0,
        limite_effettivo: piano === 'base' ? 1 : 2,
        corsi_usati: 0,
        auth_required: true,
      });
      let r!: ReactTestRenderer.ReactTestRenderer;
      await act(async () => {
        r = ReactTestRenderer.create(
          <AuthConfigProvider authRequired={true}>
            <GiochiScreen />
          </AuthConfigProvider>,
        );
      });
      expect(readText(r)).toContain('Funzioni riservate al piano Ultra');
    }
  });

  test('A2: MaterialsListCard elenca i materiali e si aggiorna automaticamente senza refresh manuale', async () => {
    mockGetMaterials
      .mockResolvedValueOnce({
        materials: [
          {
            documentId: 'd'.repeat(32),
            extractionId: 'e'.repeat(32),
            courseId: null,
            name: 'Manuale Sicurezza.pdf',
            kind: 'pdf',
            pageCount: 12,
            status: 'extracted',
            createdAt: '2026-12-23T10:00:00Z',
            updatedAt: '2026-12-23T10:05:00Z',
            canDelete: true,
            canReopen: true,
          },
        ],
        quota: null,
      })
      .mockResolvedValueOnce({ materials: [], quota: null });

    let r!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      r = ReactTestRenderer.create(<MaterialsListCard onReopenMaterial={() => {}} />);
    });
    expect(readText(r)).toContain('Manuale Sicurezza.pdf');
    expect(readText(r)).toContain('Estratto');

    await act(async () => {
      notifyAccountDataChanged();
    });
    expect(readText(r)).toContain('Nessun materiale salvato');
  });
});
