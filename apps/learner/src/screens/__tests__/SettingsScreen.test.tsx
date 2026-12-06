import React from 'react';
import { beforeEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, TextInput } from 'react-native';
import { SettingsScreen } from '../SettingsScreen';
import { Btn } from '@formazione/civis-ui/src/comune/Btn';
import { leggiConfigAi } from '../../api/settings';

jest.mock('../../api/settings', () => ({
  leggiConfigAi: jest.fn(),
}));

const mockLeggiConfigAi = leggiConfigAi as jest.MockedFunction<typeof leggiConfigAi>;

function readAllText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('SettingsScreen - Stato AI in sola lettura (M-07)', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test('mostra sezione Fornitore AI configurato in sola lettura senza campi per chiavi', async () => {
    mockLeggiConfigAi.mockResolvedValueOnce({
      provider: 'groq',
      model: 'openai/gpt-oss-120b',
      configured: true,
    });
    const onChiudi = jest.fn();
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      renderer = ReactTestRenderer.create(<SettingsScreen onChiudi={onChiudi} />);
    });

    const text = readAllText(renderer);
    expect(text).toContain('Impostazioni');
    expect(text).toContain('Fornitore AI');
    expect(text).toContain('Configurato');
    expect(text).toContain('groq');
    expect(text).toContain('openai/gpt-oss-120b');
    expect(text).not.toContain('services/api/.env');
    expect(renderer.root.findAllByType(TextInput)).toHaveLength(0);

    const backBtn = renderer.root
      .findAllByType(Btn)
      .find((b) => b.props.label === 'Torna ai materiali');
    expect(backBtn).toBeDefined();
    act(() => {
      backBtn?.props.onPress();
    });
    expect(onChiudi).toHaveBeenCalledTimes(1);
  });

  test('mostra stato Non configurato e istruzioni .env server quando AI non configurata', async () => {
    mockLeggiConfigAi.mockResolvedValueOnce({
      provider: 'groq',
      model: null,
      configured: false,
    });
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      renderer = ReactTestRenderer.create(<SettingsScreen onChiudi={jest.fn()} />);
    });

    const text = readAllText(renderer);
    expect(text).toContain('Fornitore AI');
    expect(text).toContain('Non configurato');
    expect(text).toContain(
      "Imposta GENERATION_PROVIDER, il modello e la chiave in services/api/.env sul server, poi riavvia l'API.",
    );
    expect(renderer.root.findAllByType(TextInput)).toHaveLength(0);
  });
});
