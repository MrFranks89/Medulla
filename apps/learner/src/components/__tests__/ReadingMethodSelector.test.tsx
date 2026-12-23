import React from 'react';
import { describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { AuthConfigProvider } from '../../state/AuthConfigContext';
import { OCR_UNAVAILABLE_TEXT, ReadingMethodSelector } from '../ReadingMethodSelector';

function allText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('ReadingMethodSelector (Blocco B2)', () => {
  it('disabilita Docling e mostra messaggio utente onesto quando OCR non è disponibile', () => {
    const onChange = jest.fn();
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={false} ocrAvailable={false} ocrAutoDefault={false}>
            <ReadingMethodSelector engine="native" onChange={onChange} hasDigitalText />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });

    const text = allText(renderer);
    expect(text).toContain(OCR_UNAVAILABLE_TEXT);
    expect(text).toContain('Non disponibile');
    expect(text).not.toContain('DOCLING_ARTIFACTS_PATH');

    const doclingBtn = renderer.root.findAllByProps({ accessibilityLabel: 'Docling / OCR' })[0];
    expect(doclingBtn.props.accessibilityState?.disabled).toBe(true);
    act(() => {
      doclingBtn.props.onPress?.();
    });
    expect(onChange).not.toHaveBeenCalled();
    act(() => renderer.unmount());
  });

  it('consente la selezione di Docling quando OCR è disponibile', () => {
    const onChange = jest.fn();
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={false} ocrAvailable={true} ocrAutoDefault={false}>
            <ReadingMethodSelector engine="native" onChange={onChange} hasDigitalText={false} />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });

    const doclingBtn = renderer.root.findAllByProps({ accessibilityLabel: 'Docling / OCR' })[0];
    expect(doclingBtn.props.accessibilityState?.disabled).toBe(false);
    act(() => {
      doclingBtn.props.onPress();
    });
    expect(onChange).toHaveBeenCalledWith('docling');
    act(() => renderer.unmount());
  });
});
