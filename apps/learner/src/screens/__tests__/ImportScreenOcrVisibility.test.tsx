import React from 'react';
import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { TemaIniziale } from '../../components/TemaIniziale';
import { AuthConfigProvider } from '../../state/AuthConfigContext';
import { ImportScreen } from '../ImportScreen';
import { FotoPicker } from '../../components/FotoPicker';

jest.mock('../../api/account', () => ({
  getMe: jest.fn(() => Promise.resolve(null)),
  getAccountMaterials: jest.fn(() => Promise.resolve([])),
  getAccountPolicy: jest.fn(() => Promise.resolve(null)),
}));

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

describe('Punto 2.2: ImportScreen nasconde FotoPicker quando ocrAvailable è falso', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  function mountAtMaterialStep(ocrAvailable: boolean) {
    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <TemaIniziale>
          <AuthConfigProvider authRequired={false} ocrAvailable={ocrAvailable} ocrAutoDefault={false}>
            <ImportScreen onDraft={jest.fn()} />
          </AuthConfigProvider>
        </TemaIniziale>,
      );
    });
    return tree;
  }

  async function goToMaterialStep(tree: ReactTestRenderer.ReactTestRenderer) {
    await flush();
    const nextBtn = tree.root.findAll(
      (n) =>
        n.props?.accessibilityRole === 'button' &&
        /avanti|materiale|prosegui|continua/i.test(
          String(n.props?.accessibilityLabel || '') +
            ' ' +
            n
              .findAllByType(Text)
              .map((t) => [t.props.children].flat().join(''))
              .join(' '),
        ),
    )[0];
    expect(nextBtn).toBeTruthy();
    await act(async () => {
      nextBtn.props.onPress();
    });
    await flush();
  }

  it('non mostra FotoPicker quando ocrAvailable è false', async () => {
    const tree = mountAtMaterialStep(false);
    await goToMaterialStep(tree);
    expect(tree.root.findAllByType(FotoPicker)).toHaveLength(0);
    act(() => tree.unmount());
  });

  it('mostra FotoPicker quando ocrAvailable è true', async () => {
    const tree = mountAtMaterialStep(true);
    await goToMaterialStep(tree);
    expect(tree.root.findAllByType(FotoPicker)).toHaveLength(1);
    act(() => tree.unmount());
  });
});
