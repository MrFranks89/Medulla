import React from 'react';
import { beforeEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Switch, Text } from 'react-native';
import sample from '../../../../../packages/contracts/fixtures/sample-course.json';
import { CourseSchema } from '@formazione/contracts';
import { draftRequest as mockDraftRequest, type Draft } from '../../api/generation';
import { Button, Notice } from '../../components/ui';
import { EditorScreen } from '../EditorScreen';

const corso = CourseSchema.parse(sample);

jest.mock('../../api/generation', () => ({
  draftRequest: jest.fn(),
}));

const draftRequest = mockDraftRequest as jest.MockedFunction<typeof mockDraftRequest>;

function renderEditor(draft: Draft) {
  const onChange = jest.fn();
  const onPreview = jest.fn();
  const onPublished = jest.fn();
  let tree!: ReactTestRenderer.ReactTestRenderer;
  act(() => {
    tree = ReactTestRenderer.create(
      <EditorScreen
        draft={draft}
        onChange={onChange}
        onPreview={onPreview}
        onPublished={onPublished}
      />,
    );
  });
  const texts = () => tree.root.findAllByType(Text).map((t) => [t.props.children].flat().join(''));
  const btn = (label: string) => tree.root.findAllByType(Button).find((b) => b.props.label === label)!;
  const errorNotices = () =>
    tree.root
      .findAllByType(Notice)
      .filter((n) => n.props.error)
      .map((n) => n.props.text as string);
  return { tree, texts, btn, errorNotices, onChange, onPreview, onPublished };
}

describe('EditorScreen — D1 gate di finalizzazione su esito server e rifiuto 422', () => {
  beforeEach(() => {
    draftRequest.mockReset();
  });

  test('bozza con publishable=false / qualityIssues dal server disabilita Finalizza corso, mostra motivo e non mostra ✓ Salvato', () => {
    const draft = {
      id: 'draft-corrotta-1',
      status: 'draft' as const,
      revision: 1,
      course: corso,
      publishable: false,
      qualityIssues: [
        'slide s1 (heading) contiene segnaposto («Titolo slide 1.1.1»)',
        'domanda q1 (prompt) contiene segnaposto («Domanda 1»)',
      ],
    } as Draft;

    const ui = renderEditor(draft);
    const allText = ui.texts().join(' ');
    expect(ui.texts()).not.toContain('✓ Salvato');
    expect(allText).toContain('Titolo slide 1.1.1');
    expect(ui.tree.root.findByType(Switch).props.disabled).toBe(true);
    expect(ui.btn('Finalizza corso').props.disabled).toBe(true);
    act(() => ui.tree.unmount());
  });

  test('rifiuto 422 dal server su publish mostra errore leggibile, azzera conferma e non apre il corso', async () => {
    const draft: Draft = {
      id: 'draft-422-1',
      status: 'draft',
      revision: 2,
      course: corso,
    };
    const ui = renderEditor(draft);
    act(() => ui.tree.root.findByType(Switch).props.onValueChange(true));
    expect(ui.btn('Finalizza corso').props.disabled).toBe(false);

    draftRequest.mockRejectedValueOnce(
      new Error('Impossibile pubblicare: rilevati contenuti segnaposto o incompleti (slide s1).'),
    );
    await act(async () => {
      await ui.btn('Finalizza corso').props.onPress();
    });

    expect(ui.errorNotices().join(' ')).toContain('Impossibile pubblicare: rilevati contenuti segnaposto');
    expect(ui.onPublished).not.toHaveBeenCalled();
    expect(ui.onPreview).not.toHaveBeenCalled();
    expect(ui.texts()).not.toContain('✓ Salvato');
    act(() => ui.tree.unmount());
  });
});
