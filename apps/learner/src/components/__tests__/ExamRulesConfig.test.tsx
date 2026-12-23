import React from 'react';
import { describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { ExamRulesConfig, descriviRegoleEsame } from '../ExamRulesConfig';

function allText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('ExamRulesConfig — soglie valide 60%..N (Ordine 24 Blocco C)', () => {
  it('con 2 domande disabilita 1 risposta (sotto 60%) e 3 risposte (oltre N)', () => {
    const onCheck = jest.fn();
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <ExamRulesConfig
            examMode="auto"
            questionsPerCheck={2}
            passingScoreCheck={2}
            passingScoreGate={null}
            maxAttempts={null}
            onChangePassingScoreCheck={onCheck}
          />
        </ThemeProvider>,
      );
    });

    const btn1 = renderer.root.findAllByProps({ accessibilityLabel: 'Controllo: 1 corrette' })[0];
    const btn2 = renderer.root.findAllByProps({ accessibilityLabel: 'Controllo: 2 corrette' })[0];
    const btn3 = renderer.root.findAllByProps({ accessibilityLabel: 'Controllo: 3 corrette' })[0];

    expect(btn1.props.accessibilityState?.disabled).toBe(true);
    expect(btn2.props.accessibilityState?.disabled).toBe(false);
    expect(btn3.props.accessibilityState?.disabled).toBe(true);

    act(() => {
      btn1.props.onPress?.();
      btn3.props.onPress?.();
    });
    expect(onCheck).not.toHaveBeenCalled();

    // Sbarramento: con 2 domande solo Automatica e 2 sono abilitati (3, 4, 5 disabilitati)
    const g2 = renderer.root.findAllByProps({ accessibilityLabel: 'Sbarramento: 2' })[0];
    const g3 = renderer.root.findAllByProps({ accessibilityLabel: 'Sbarramento: 3' })[0];
    expect(g2.props.accessibilityState?.disabled).toBe(false);
    expect(g3.props.accessibilityState?.disabled).toBe(true);

    act(() => renderer.unmount());
  });

  it('mostra messaggio di coerenza e mai la vecchia dicitura "dopo due sezioni"', () => {
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <ExamRulesConfig
            examMode="auto"
            questionsPerCheck={2}
            passingScoreCheck={1}
            passingScoreGate={null}
            maxAttempts={null}
          />
        </ThemeProvider>,
      );
    });

    const text = allText(renderer);
    expect(text).toContain('soglia minima');
    expect(text.toLowerCase()).not.toContain('dopo due sezioni');
    expect(descriviRegoleEsame('auto', 2, null, null)).toContain('controllo + sbarramento a fine capitolo');
    expect(descriviRegoleEsame('auto', 2, null, null).toLowerCase()).not.toContain('dopo due sezioni');
    act(() => renderer.unmount());
  });
});
