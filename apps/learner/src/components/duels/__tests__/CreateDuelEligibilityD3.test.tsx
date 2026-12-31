import React from 'react';
import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, TouchableOpacity } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { CreateDuelModal } from '../CreateDuelModal';
import * as duelsApi from '../../../api/duels';

jest.mock('../../../api/duels', () => ({
  createDuel: jest.fn(),
}));

const mockCreateDuel = duelsApi.createDuel as jest.MockedFunction<typeof duelsApi.createDuel>;

function allText(tree: ReactTestRenderer.ReactTestRenderer): string {
  return tree.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

function findCountButton(tree: ReactTestRenderer.ReactTestRenderer, n: number) {
  return tree.root.findAllByType(TouchableOpacity).find((b) => {
    const texts = b.findAllByType(Text).map((t) => String(t.props.children));
    return texts.includes(String(n));
  });
}

function findSubmitButton(tree: ReactTestRenderer.ReactTestRenderer) {
  return tree.root.findAllByType(TouchableOpacity).find((b) => {
    const texts = b.findAllByType(Text).map((t) => String(t.props.children));
    return texts.some((txt) => /crea e invita/i.test(txt));
  });
}

describe('D3 — CreateDuelModal: allineamento domande eleggibili (min 5) e disabilitazione opzioni superiori', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('corso con 4 domande eleggibili (anche con 8 totali): creazione non consentita e motivo visibile', () => {
    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <CreateDuelModal
            visible
            courses={[{ extraction_id: 'c-4', title: 'Corso Corto', questionCount: 8, eligibleQuestionCount: 4 }]}
            onClose={jest.fn()}
            onDuelCreated={jest.fn()}
          />
        </ThemeProvider>,
      );
    });

    const txt = allText(tree);
    expect(txt).toContain('4 di 5 domande eleggibili');
    expect(txt).toContain('manca 1 domanda');
    const submitBtn = findSubmitButton(tree);
    expect(submitBtn?.props.disabled).toBe(true);
    expect(findCountButton(tree, 5)?.props.disabled).toBe(true);
    expect(findCountButton(tree, 10)?.props.disabled).toBe(true);
    act(() => tree.unmount());
  });

  it('corso con 5 domande eleggibili: seleziona automaticamente 5, disabilita 10/15/20 e consente creazione', async () => {
    mockCreateDuel.mockResolvedValueOnce({
      duello_id: 'd-5',
      codice_invito: 'DUE-55555555',
      scade_il: '2027-01-03T10:00:00Z',
    });
    const onCreated = jest.fn();

    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <CreateDuelModal
            visible
            courses={[
              { extraction_id: 'c-3', title: 'Troppo Corto', questionCount: 3, eligibleQuestionCount: 3 },
              { extraction_id: 'c-5', title: 'Corso Giusto', questionCount: 7, eligibleQuestionCount: 5 },
            ]}
            onClose={jest.fn()}
            onDuelCreated={onCreated}
          />
        </ThemeProvider>,
      );
    });

    expect(findCountButton(tree, 5)?.props.disabled).toBeFalsy();
    expect(findCountButton(tree, 10)?.props.disabled).toBe(true);
    expect(findCountButton(tree, 15)?.props.disabled).toBe(true);
    expect(findCountButton(tree, 20)?.props.disabled).toBe(true);

    const submitBtn = findSubmitButton(tree);
    expect(submitBtn?.props.disabled).toBeFalsy();
    await act(async () => {
      await submitBtn?.props.onPress();
    });

    expect(mockCreateDuel).toHaveBeenCalledWith({ extraction_id: 'c-5', n_domande: 5 });
    expect(onCreated).toHaveBeenCalledWith('d-5', 'DUE-55555555');
    act(() => tree.unmount());
  });

  it('nessuna regressione per corsi con 10, 15 o 20 domande eleggibili', () => {
    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <CreateDuelModal
            visible
            courses={[{ extraction_id: 'c-15', title: 'Corso Ricco', questionCount: 18, eligibleQuestionCount: 15 }]}
            onClose={jest.fn()}
            onDuelCreated={jest.fn()}
          />
        </ThemeProvider>,
      );
    });

    expect(findCountButton(tree, 5)?.props.disabled).toBeFalsy();
    expect(findCountButton(tree, 10)?.props.disabled).toBeFalsy();
    expect(findCountButton(tree, 15)?.props.disabled).toBeFalsy();
    expect(findCountButton(tree, 20)?.props.disabled).toBe(true);
    act(() => tree.unmount());
  });
});
