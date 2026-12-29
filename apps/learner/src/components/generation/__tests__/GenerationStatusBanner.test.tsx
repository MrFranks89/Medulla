import React from 'react';
import { describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { GenerationStatusBanner } from '../GenerationStatusBanner';

describe('Punto 2.3: GenerationStatusBanner mostra stato In coda per job queued', () => {
  it('mostra messaggio esplicito In coda quando jobStatus è queued', () => {
    let tree!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <GenerationStatusBanner
            error=""
            fallitaMessaggio={null}
            resumeAt={null}
            secondiAttesa={0}
            ripresa={null}
            progresso={{ completed: 0, total: 4 }}
            jobStatus="queued"
            conflittoServer={false}
            onTerminateAndStart={jest.fn()}
            onDismissConflict={jest.fn()}
          />
        </ThemeProvider>,
      );
    });
    const text = tree.root
      .findAllByType(Text)
      .map((t) => [t.props.children].flat().join(''))
      .join(' ');
    expect(text).toContain('In coda');
    act(() => tree.unmount());
  });
});
