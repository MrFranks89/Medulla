import React from 'react';
import { describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Pressable, Text } from 'react-native';

import { ErroreGenerazione, attesaRipresa } from '../../api/errors';
import { EstimateCard } from '../../components/EstimateCard';
import { GenerationPanel } from '../../components/GenerationPanel';
import { VouchersCard } from '../../components/account/VouchersCard';
import {
  etichettaGenerazione,
  secondiAttesaResidui,
  testoAttesaRipresa,
  testoLavoroLungo,
  testoPreventivo,
} from '../../state/generazione';
import type { Extraction } from '../../api/documents';
import type { GenerationConfig, GenerationEstimate } from '../../api/generation';

const mockGenerationConfig = jest.fn<(...args: unknown[]) => Promise<GenerationConfig>>();
const mockGenerationEstimate = jest.fn<(...args: unknown[]) => Promise<GenerationEstimate>>();
const mockGenerateDraft = jest.fn<(...args: unknown[]) => Promise<unknown>>();

jest.mock('../../api/generation', () => ({
  generationConfig: (...args: unknown[]) => mockGenerationConfig(...args),
  generationEstimate: (...args: unknown[]) => mockGenerationEstimate(...args),
  generateDraft: (...args: unknown[]) => mockGenerateDraft(...args),
  cancelGeneration: jest.fn(() => Promise.resolve()),
}));

function readText(r: ReactTestRenderer.ReactTestRenderer): string {
  return r.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

const configOk: GenerationConfig = {
  configured: true,
  provider: 'groq',
  missing: [],
};

const sampleExtraction: Extraction = {
  id: 'a'.repeat(32),
  status: 'ready',
  warnings: [],
  engine: 'test',
  blocks: [{ id: 'p1-b1', page: 1, label: 'Pagina 1', kind: 'paragraph', text: 'Contenuto di test.' }],
};

describe('Integrazione Errori Beta UI (2026-12-24)', () => {
  test('attesaRipresa parsa retryAfterSeconds/resumeAt validi e non inventa mai se assenti', () => {
    const valid = attesaRipresa({
      detail: { retryAfterSeconds: 90, resumeAt: '2026-12-24T12:05:00+00:00' },
    });
    expect(valid).toEqual({ retryAfterSeconds: 90, resumeAt: '2026-12-24T12:05:00+00:00' });
    expect(attesaRipresa({ detail: { code: 'provider_error' } })).toBeNull();

    const err = new ErroreGenerazione('Occupato', { salvati: 2, totali: 22 }, 'provider_error', valid);
    expect(err.attesa).toEqual(valid);
    expect(err.ripresa).toEqual({ salvati: 2, totali: 22 });
  });

  test('EstimateCard: documento lungo mostra avviso checkpoint; maxCalls visibile solo ad admin', () => {
    const est: GenerationEstimate = {
      available: true,
      allowed: true,
      chunks: 20,
      savedChunks: 2,
      totalChunks: 22,
      isLongJob: true,
      maxCalls: 20,
    };
    let rUser!: ReactTestRenderer.ReactTestRenderer;
    let rAdmin!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      rUser = ReactTestRenderer.create(
        <EstimateCard config={configOk} estimate={est} preventivo={testoPreventivo(est)} isAdmin={false} />,
      );
      rAdmin = ReactTestRenderer.create(
        <EstimateCard config={configOk} estimate={est} preventivo={testoPreventivo(est)} isAdmin={true} />,
      );
    });

    const userText = readText(rUser);
    const adminText = readText(rAdmin);
    expect(userText).toContain('20 blocchi da generare su 22: 2 già salvati');
    expect(userText).toContain('Documento ampio');
    expect(userText).not.toContain('chiamate');
    expect(adminText).toContain('fino a 20 chiamate');
    expect(adminText).toContain('retry o suddivisioni');
  });

  test('GenerationPanel con resumeAt futuro disabilita ripresa e mostra attesa senza polling', async () => {
    const futureIso = new Date(Date.now() + 90_000).toISOString();
    mockGenerationConfig.mockResolvedValue(configOk);
    mockGenerationEstimate.mockResolvedValue({
      available: true,
      allowed: true,
      chunks: 20,
      savedChunks: 2,
      totalChunks: 22,
      isLongJob: true,
      retryAfterSeconds: 90,
      resumeAt: futureIso,
    });

    let r!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      r = ReactTestRenderer.create(
        <GenerationPanel extraction={sampleExtraction} onDraft={jest.fn()} defaultTitle="Manuale" />,
      );
      await Promise.resolve();
      await Promise.resolve();
    });

    try {
      const text = readText(r);
      expect(text).toContain('Ripresa in attesa');
      expect(text).toContain('2 di 22 blocchi salvati');
      const primaryBtn = r.root.findAll(
        (n) =>
          n.props?.accessibilityRole === 'button' &&
          String(n.props?.accessibilityLabel || '').startsWith('In attesa'),
      )[0];
      expect(primaryBtn).toBeDefined();
      expect(primaryBtn?.props.accessibilityState?.disabled ?? primaryBtn?.props.disabled).toBe(true);
    } finally {
      act(() => {
        r.unmount();
      });
    }
  });

  test('testoAttesaRipresa senza resumeAt non inventa mai una durata', () => {
    const msg = testoAttesaRipresa(null, 0);
    expect(msg).toContain('Servizio temporaneamente occupato');
    expect(msg).not.toMatch(/\d+\s*(s|min|secondi|minuti)/i);
    expect(secondiAttesaResidui(null)).toBe(0);
    expect(etichettaGenerazione(false, { salvati: 2, totali: 22 }, 0)).toBe('Riprendi la generazione');
    expect(etichettaGenerazione(false, { salvati: 2, totali: 22 }, 45)).toBe('In attesa (45s)…');
    expect(testoLavoroLungo({ available: true, allowed: true, isLongJob: false })).toBeNull();
  });

  test('VouchersCard mostra titolo e descrizione B2 senza 5,00 € e con opzioni Ultra/Pro', () => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <VouchersCard
          onUpdated={() => {}}
          vouchers={[
            {
              voucher_id: 'vch_u1',
              codice: 'MED-AAAA-BBBB-CCCC',
              proprietario_user_id: 'u1',
              beneficiario_user_id: null,
              origine_transaction_id: 'tx_p1',
              modalita_uso: null,
              origine_etichetta: 'Conversione Pro da invito',
              prossimo_periodo_suggerito: '2027-01',
              valore_centesimi: 500,
              sconto_percentuale: 0,
              stato: 'attivo',
              scade_il: null,
              creato_il: '2026-12-24T10:00:00Z',
              trasferito_il: null,
              riscattato_il: null,
              revocato_il: null,
              ruolo_utente: 'proprietario',
              azioni_disponibili: ['ULTRA_NEXT_MONTH_CREDIT', 'TRANSFER_TO_PRO'],
            },
            {
              voucher_id: 'vch_p1',
              codice: 'MED-DDDD-EEEE-FFFF',
              proprietario_user_id: 'u2',
              beneficiario_user_id: 'u1',
              origine_transaction_id: 'tx_p2',
              modalita_uso: null,
              prossimo_periodo_suggerito: '2027-01',
              valore_centesimi: 500,
              sconto_percentuale: 0,
              stato: 'trasferito',
              scade_il: null,
              creato_il: '2026-12-24T10:05:00Z',
              trasferito_il: '2026-12-24T10:05:00Z',
              riscattato_il: null,
              revocato_il: null,
              ruolo_utente: 'beneficiario',
              azioni_disponibili: ['PRO_FIRST_ACTIVATION_FEE', 'PRO_NEXT_MONTH_CREDIT'],
            },
          ]}
        />,
      );
    });
    const text = readText(r);
    expect(text).toContain('I tuoi voucher');
    expect(text).toContain(
      'Sei un utente Ultra? Invita un tuo amico e hai un voucher che puoi utilizzare o regalare',
    );
    expect(text).not.toContain('5,00 €');
    expect(text).toContain('Usa sul prossimo rinnovo');
    expect(text).toContain('Regala a un utente Pro');
    expect(text).toContain('Idoneo per Fee di entrata Pro al checkout');
    expect(text).toContain('Credito mese successivo');
    expect(text).not.toContain('50%');
  });
});
