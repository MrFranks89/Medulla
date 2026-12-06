import React from 'react';
import { afterEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { BackHandler, Platform } from 'react-native';
import { useIndietro } from './useIndietro';

function Harness({ attivo, indietro }: { attivo: boolean; indietro: () => void }) {
  useIndietro(attivo, indietro);
  return null;
}

describe('useIndietro (M-08)', () => {
  const originalOS = Platform.OS;

  afterEach(() => {
    Object.defineProperty(Platform, 'OS', { value: originalOS, configurable: true });
    jest.restoreAllMocks();
  });

  it('su web non invoca BackHandler e non produce errori', () => {
    Object.defineProperty(Platform, 'OS', { value: 'web', configurable: true });
    const spy = jest.spyOn(BackHandler, 'addEventListener').mockImplementation(() => {
      throw new Error('BackHandler is not supported on web');
    });

    let tree!: ReactTestRenderer.ReactTestRenderer;
    expect(() => {
      act(() => {
        tree = ReactTestRenderer.create(<Harness attivo={true} indietro={jest.fn()} />);
      });
    }).not.toThrow();
    expect(spy).not.toHaveBeenCalled();
    act(() => {
      tree.unmount();
    });
  });

  it('su android registra il listener BackHandler e lo rimuove allo smontaggio', () => {
    Object.defineProperty(Platform, 'OS', { value: 'android', configurable: true });
    const remove = jest.fn();
    const spy = jest.spyOn(BackHandler, 'addEventListener').mockReturnValue({ remove } as any);

    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(<Harness attivo={true} indietro={jest.fn()} />);
    });
    expect(spy).toHaveBeenCalledTimes(1);
    act(() => {
      tree.unmount();
    });
    expect(remove).toHaveBeenCalledTimes(1);
  });
});
