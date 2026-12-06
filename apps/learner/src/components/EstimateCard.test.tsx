import React from 'react';
import { describe, expect, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { EstimateCard } from './EstimateCard';
import { testoPreventivo } from '../state/generazione';
import type { GenerationConfig, GenerationEstimate } from '../api/generation';

const config: GenerationConfig = {
  configured: true,
  provider: 'groq',
  missing: [],
};

function readText(r: ReactTestRenderer.ReactTestRenderer): string {
  return r.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('EstimateCard messaggi refusal (Ordine 17 Blocco C)', () => {
  test('refusal per dimensione mostra guida chiara ai capitoli senza cifre tecniche', () => {
    const estimate: GenerationEstimate = {
      available: true,
      allowed: false,
      chunks: 30,
      maxCostUsd: '0.95',
      refusal: {
        code: 'over_course_limit',
        reason: 'document_too_large',
        message: 'Costo massimo 0.95 USD oltre il limite per corso di 0.50 USD.',
      },
    };
    const preventivo = testoPreventivo(estimate);
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <EstimateCard config={config} estimate={estimate} preventivo={preventivo} />,
      );
    });
    const text = readText(renderer);
    expect(text).toContain(
      'Il documento è troppo grande per una generazione unica: seleziona un capitolo o un intervallo di pagine più piccolo.',
    );
    expect(text).not.toMatch(/USD|0\.95|0\.50|\$/i);
  });

  test('altro refusal mostra messaggio generico di non disponibilità', () => {
    const estimate: GenerationEstimate = {
      available: true,
      allowed: false,
      chunks: 2,
      maxCostUsd: '0.10',
      refusal: {
        code: 'over_budget',
        message: 'Tetto di spesa raggiunto: già prenotati 4.95 USD su 5.00 USD.',
      },
    };
    const preventivo = testoPreventivo(estimate);
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <EstimateCard config={config} estimate={estimate} preventivo={preventivo} />,
      );
    });
    const text = readText(renderer);
    expect(text).toContain('La generazione non è disponibile al momento: riprova più tardi.');
    expect(text).not.toMatch(/USD|4\.95|5\.00|\$/i);
  });
});
