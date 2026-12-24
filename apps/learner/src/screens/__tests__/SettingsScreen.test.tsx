import React from 'react';
import { beforeEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, TextInput } from 'react-native';
import { SettingsScreen } from '../SettingsScreen';
import { Btn } from '@formazione/civis-ui/src/comune/Btn';
import { leggiConfigAi } from '../../api/settings';
import { getMe } from '../../api/account';

jest.mock('../../api/settings', () => ({
  leggiConfigAi: jest.fn(),
}));

jest.mock('../../api/account', () => ({
  getMe: jest.fn(),
}));

const mockLeggiConfigAi = leggiConfigAi as jest.MockedFunction<typeof leggiConfigAi>;
const mockGetMe = getMe as jest.MockedFunction<typeof getMe>;

function readAllText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('SettingsScreen - Annotazione 2 (Fornitore AI solo amministratore)', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test.each(['base', 'pro', 'ultra'] as const)(
    'nasconde Fornitore AI, Provider e Modello per utente non admin (%s)',
    async (piano) => {
      mockGetMe.mockResolvedValueOnce({
        user_id: 'u-1',
        email: `${piano}@medulla.test`,
        nome_visualizzato: 'Studente',
        piano_effettivo: piano,
        is_admin: false,
        limite_base: piano === 'base' ? 1 : piano === 'pro' ? 2 : null,
        corsi_extra_referral: 0,
        limite_effettivo: piano === 'base' ? 1 : piano === 'pro' ? 2 : null,
        corsi_usati: 0,
        auth_required: true,
      });

      let renderer!: ReactTestRenderer.ReactTestRenderer;
      await act(async () => {
        renderer = ReactTestRenderer.create(<SettingsScreen onChiudi={jest.fn()} />);
      });

      const text = readAllText(renderer);
      expect(text).toContain('Impostazioni');
      expect(text).not.toContain('Fornitore AI');
      expect(text).not.toContain('Provider');
      expect(text).not.toContain('Modello');
      expect(mockLeggiConfigAi).not.toHaveBeenCalled();
    },
  );

  test('mostra sezione Fornitore AI in sola lettura per amministratore senza campi per chiavi', async () => {
    mockGetMe.mockResolvedValueOnce({
      user_id: 'u-admin',
      email: 'admin@medulla.test',
      nome_visualizzato: 'Admin',
      piano_effettivo: 'base',
      is_admin: true,
      limite_base: null,
      corsi_extra_referral: 0,
      limite_effettivo: null,
      corsi_usati: 0,
      auth_required: true,
    });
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

  test('mostra stato Non configurato per amministratore quando AI non configurata', async () => {
    mockLeggiConfigAi.mockResolvedValueOnce({
      provider: 'groq',
      model: null,
      configured: false,
    });
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      renderer = ReactTestRenderer.create(
        <SettingsScreen onChiudi={jest.fn()} isAdminOverride={true} />,
      );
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
