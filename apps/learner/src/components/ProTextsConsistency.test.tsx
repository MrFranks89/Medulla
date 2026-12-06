import React from 'react';
import { describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { ProModesCard } from './gamification/ProModesCard';
import { StudyConfigCard } from './StudyConfigCard';
import { StudyExperienceView } from './StudyExperienceView';
import type { Extraction } from '../api/documents';

jest.mock('../api/generation', () => ({
  generationConfig: jest.fn(() => Promise.resolve({ configured: true, provider: 'groq', missing: [] })),
  generationEstimate: jest.fn(() => Promise.resolve({ available: true, allowed: true, chunks: 1, maxCostUsd: '0.00', unreadPages: [] })),
  generateDraft: jest.fn(),
  fetchConceptTree: jest.fn(),
}));

function readText(r: ReactTestRenderer.ReactTestRenderer): string {
  return r.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('Coerenza testi Pro e collegamento Ripasso Dinamico (Ordine 18 Blocco E)', () => {
  test('ProModesCard indica esplicitamente Live Arena e Boss Fight come In arrivo e rimuove il testo incoerente', () => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(<ProModesCard />);
    });
    const text = readText(r);
    expect(text).toContain('Live Arena · In arrivo');
    expect(text).toContain('Boss Fight Cooperativo · In arrivo');
    expect(text).toContain('Duello Asincrono · Attivo');
    expect(text).toContain('Invita un Amico · Attivo');
    expect(text).not.toContain('attive per tutti');
  });

  test('StudyConfigCard riflette lo stato reale delle modalità avanzate (attive vs in arrivo)', () => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <StudyConfigCard
          includeMap={true}
          includeCourse={true}
          includeGamify={true}
          includeVoice={false}
          onToggleMap={jest.fn()}
          onToggleCourse={jest.fn()}
          onToggleGamify={jest.fn()}
          onToggleVoice={jest.fn()}
          onNext={jest.fn()}
          defaultExpanded={true}
        />,
      );
    });
    const text = readText(r);
    expect(text).toContain('Live Arena e Boss Fight');
    expect(text).toContain('in arrivo');
    expect(text).not.toContain('tutte le modalità avanzate sono attive per tutti');
  });

  test('StudyExperienceView collega Ripasso Dinamico attivo alla schermata Giochi e lo nasconde se disattivo', async () => {
    const ext = {
      id: 'ext-e1',
      status: 'ready',
      engine: 'native',
      warnings: [],
      blocks: [{ id: 'b1', label: 'Pagina 1', page: 1, text: 'Contenuto.' }],
    } as unknown as Extraction;
    const onNavigateGiochi = jest.fn();

    let rOn!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      rOn = ReactTestRenderer.create(
        <StudyExperienceView
          extraction={ext}
          includeMap={false}
          includeCourse={false}
          includeGamify={true}
          includeVoice={false}
          excludedPages={[]}
          onTogglePage={jest.fn()}
          onExcludedPagesChange={jest.fn()}
          onDraft={jest.fn()}
          onBackToMaterial={jest.fn()}
          onBackToConfig={jest.fn()}
          onNavigateGiochi={onNavigateGiochi}
        />,
      );
    });
    const textOn = readText(rOn);
    expect(textOn).toContain('Ripasso Dinamico attivo');
    const openBtn = rOn.root.findByProps({ accessibilityLabel: 'Apri Ripasso Dinamico in Giochi' });
    act(() => {
      openBtn.props.onPress();
    });
    expect(onNavigateGiochi).toHaveBeenCalledTimes(1);

    let rOff!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      rOff = ReactTestRenderer.create(
        <StudyExperienceView
          extraction={ext}
          includeMap={false}
          includeCourse={false}
          includeGamify={false}
          includeVoice={false}
          excludedPages={[]}
          onTogglePage={jest.fn()}
          onExcludedPagesChange={jest.fn()}
          onDraft={jest.fn()}
          onBackToMaterial={jest.fn()}
          onBackToConfig={jest.fn()}
          onNavigateGiochi={onNavigateGiochi}
        />,
      );
    });
    expect(readText(rOff)).not.toContain('Ripasso Dinamico attivo');
  });
});
