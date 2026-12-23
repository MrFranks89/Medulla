import React from 'react';
import { beforeEach, afterEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Switch, Text, TextInput } from 'react-native';
import sample from '../../../../packages/contracts/fixtures/sample-course.json';
import { CourseSchema } from '@formazione/contracts';
import { draftRequest as mockDraftRequest, type Draft } from '../api/generation';
import { Button, Notice } from '../components/ui';
import { EditorScreen } from './EditorScreen';

const corso = CourseSchema.parse(sample);

jest.mock('../api/generation', () => ({
  draftRequest: jest.fn(),
}));

const draftRequest = mockDraftRequest as jest.MockedFunction<typeof mockDraftRequest>;

const bozza = (extra: Partial<Draft> = {}): Draft => ({
  id: 'bozza-1',
  status: 'draft',
  revision: 3,
  course: corso,
  ...extra,
});

const alberi: ReactTestRenderer.ReactTestRenderer[] = [];

function disegna(draft: Draft) {
  const onChange = jest.fn();
  const onPreview = jest.fn();
  const onPublished = jest.fn();
  let albero!: ReactTestRenderer.ReactTestRenderer;
  act(() => {
    albero = ReactTestRenderer.create(
      <EditorScreen
        draft={draft}
        onChange={onChange}
        onPreview={onPreview}
        onPublished={onPublished}
      />,
    );
  });
  alberi.push(albero);
  const campo = (label: string) =>
    albero.root.findAllByType(TextInput).find((c) => c.props.accessibilityLabel === label)!;
  const pulsante = (label: string) =>
    albero.root.findAllByType(Button).find((b) => b.props.label === label);
  const testi = () =>
    albero.root.findAllByType(Text).map((t) => [t.props.children].flat().join(''));
  const apriAvanzateEsame = (n: number) => {
    const toggle = albero.root.findAllByProps({
      accessibilityLabel: `Modifica regole esame modulo ${n}`,
    })[0];
    act(() => toggle.props.onPress());
  };

  return {
    onChange,
    onPreview,
    onPublished,
    albero,
    testi,
    apriAvanzateEsame,
    scrivi: (label: string, testo: string) => act(() => campo(label).props.onChangeText(testo)),
    pulsante,
    tocca: async (label: string) => {
      await act(async () => {
        await pulsante(label)!.props.onPress();
      });
    },
    conferma: (valore: boolean) =>
      act(() => albero.root.findByType(Switch).props.onValueChange(valore)),
    errori: () =>
      albero.root
        .findAllByType(Notice)
        .filter((n) => n.props.error)
        .map((n) => n.props.text as string),
  };
}

beforeEach(() => {
  draftRequest.mockReset();
});

afterEach(async () => {
  while (alberi.length > 0) {
    const a = alberi.pop();
    act(() => {
      a?.unmount();
    });
  }
  try {
    jest.clearAllTimers();
  } catch {
    /* noop */
  }
  jest.useRealTimers();
});

describe('salvataggio automatico (autosave con debounce)', () => {
  test('senza modifiche mostra lo stato «✓ Salvato»', () => {
    const s = disegna(bozza());
    expect(s.testi()).toContain('✓ Salvato');
  });

  test('salva automaticamente con debounce di 800ms dopo una modifica', async () => {
    jest.useFakeTimers();
    const s = disegna(bozza());
    const risposta = bozza({ revision: 4, course: { ...corso, title: 'Titolo nuovo' } });
    draftRequest.mockResolvedValue(risposta);

    s.scrivi('Titolo del corso', 'Titolo nuovo');
    expect(s.testi()).toContain('Modifiche non salvate');
    expect(s.testi()).not.toContain('✓ Salvato');
    expect(s.pulsante('Anteprima corso')!.props.disabled).toBe(true);

    await act(async () => {
      jest.advanceTimersByTime(850);
    });

    expect(draftRequest).toHaveBeenCalledWith('/drafts/bozza-1', 'PUT', {
      expectedRevision: 3,
      course: expect.objectContaining({ title: 'Titolo nuovo' }),
    });
    expect(s.onChange).toHaveBeenCalledWith(risposta);
    expect(s.onPreview).not.toHaveBeenCalled();
    expect(s.testi()).toContain('✓ Salvato');
    expect(s.pulsante('Anteprima corso')!.props.disabled).toBe(false);
  });

  test('senza revisione la revisione attesa è 1', async () => {
    jest.useFakeTimers();
    const s = disegna(bozza({ revision: undefined }));
    draftRequest.mockResolvedValue(bozza());

    s.scrivi('Titolo del corso', 'Altro');
    await act(async () => {
      jest.advanceTimersByTime(850);
    });

    expect(draftRequest.mock.calls[0][2]).toMatchObject({ expectedRevision: 1 });
  });

  test('un corso che il contratto rifiuta non parte con autosave', async () => {
    jest.useFakeTimers();
    const s = disegna(bozza());
    s.apriAvanzateEsame(1);
    s.scrivi('Tentativi modulo 1', 'abc');
    await act(async () => {
      jest.advanceTimersByTime(850);
    });

    expect(draftRequest).not.toHaveBeenCalled();
    expect(s.errori().length).toBeGreaterThanOrEqual(1);
  });

  test('errore del server durante il salvataggio automatico non mostra Salvato e disabilita Apri corso', async () => {
    jest.useFakeTimers();
    const s = disegna(bozza());
    draftRequest.mockRejectedValue(new Error('Conflitto di revisione'));

    s.scrivi('Titolo del corso', 'Titolo nuovo');
    await act(async () => {
      jest.advanceTimersByTime(850);
    });

    expect(s.errori()).toEqual(['Conflitto di revisione']);
    expect(s.testi()).toContain('Salvataggio non riuscito');
    expect(s.testi()).not.toContain('✓ Salvato');
    expect(s.pulsante('Anteprima corso')!.props.disabled).toBe(true);
  });

  test('nel percorso ordinario mostra il riepilogo regole esame senza chiederle di nuovo', () => {
    const s = disegna(bozza());
    expect(s.testi().join(' ')).toContain('Regole esame applicate');
    expect(
      s.albero.root.findAllByType(TextInput).find((c) => c.props.accessibilityLabel === 'Soglia modulo 1'),
    ).toBeUndefined();
  });

  test('una soglia sotto il minimo si vede sotto il campo e blocca il salvataggio', () => {
    const s = disegna(bozza());
    s.apriAvanzateEsame(2);
    s.scrivi('Soglia modulo 2', '1');
    expect(s.errori()).toEqual(['La soglia minima è 5 risposte su 8 (60%)']);
  });

  test('un errore di tipo di domanda blocca il salvataggio', () => {
    const s = disegna(bozza());
    const n = corso.questions.findIndex((q) => q.kind === 'scenario') + 1;
    s.scrivi(`Situazione ${n}`, '');
    expect(s.errori().length).toBeGreaterThan(0);
  });

  test('una formula nella spiegazione si vede sotto il campo e blocca il salvataggio', () => {
    const s = disegna(bozza());
    s.scrivi('Spiegazione 1', 'Il testo indica che è la prima.');
    expect(s.errori().join()).toContain('«Il testo indica»');
  });
});

describe('finalizzazione corso', () => {
  test('conferma revisione e finalizza corso aprendo automaticamente il corso pubblicato', async () => {
    const s = disegna(bozza());
    expect(s.pulsante('Finalizza corso')!.props.disabled).toBe(true);
    expect(s.pulsante('Apri anteprima corso')).toBeUndefined();
    expect(s.pulsante('Anteprima corso')).toBeDefined();
    expect(s.pulsante('Apri corso')).toBeUndefined();
    s.conferma(true);
    expect(s.pulsante('Finalizza corso')!.props.disabled).toBe(false);
    const pubblicata = bozza({ status: 'published' });
    draftRequest.mockResolvedValue(pubblicata);
    await s.tocca('Finalizza corso');
    expect(draftRequest).toHaveBeenCalledWith('/drafts/bozza-1/publish', 'POST', {
      expectedRevision: 3,
      confirmReviewed: true,
    });
    expect(s.onChange).toHaveBeenCalledWith(pubblicata);
    expect(s.onPublished).toHaveBeenCalledWith(pubblicata);
  });

  test('apertura manuale con Anteprima corso in bozza funziona quando pulito', async () => {
    const s = disegna(bozza());
    await s.tocca('Anteprima corso');
    expect(s.onPreview).toHaveBeenCalledTimes(1);
  });

  test('una modifica dopo la conferma la annulla e spegne la finalizzazione', () => {
    const s = disegna(bozza());
    s.conferma(true);
    s.scrivi('Titolo del corso', 'Cambiato');
    expect(s.albero.root.findByType(Switch).props.value).toBe(false);
    expect(s.pulsante('Finalizza corso')!.props.disabled).toBe(true);
  });

  test('errore di finalizzazione non apre il corso e mostra messaggio predefinito', async () => {
    const s = disegna(bozza());
    s.conferma(true);
    draftRequest.mockRejectedValue(42);
    await s.tocca('Finalizza corso');
    expect(s.errori()).toEqual(['Pubblicazione non riuscita.']);
    expect(s.onPublished).not.toHaveBeenCalled();
    expect(s.onPreview).not.toHaveBeenCalled();
  });

  test('un corso completato non si modifica né si ripubblica e mostra Apri corso', async () => {
    const s = disegna(bozza({ status: 'published' }));
    expect(s.pulsante('Finalizza corso')).toBeUndefined();
    expect(s.pulsante('Anteprima corso')).toBeUndefined();
    expect(s.pulsante('Apri corso')).toBeDefined();
    expect(s.albero.root.findAllByType(TextInput).some((c) => c.props.editable)).toBe(false);
    await s.tocca('Apri corso');
    expect(s.onPreview).toHaveBeenCalledTimes(1);
  });
});

describe('navigazione a schede', () => {
  test('mostra i tab previsti per panoramica moduli quiz e tutto', () => {
    const s = disegna(bozza());
    const tabs = s.albero.root.findAll(
      (n) => n.props.accessibilityRole === 'tab' && typeof n.props.onPress === 'function',
    );
    const labels = tabs.map((t) => t.props.accessibilityLabel);
    expect(labels).toContain('Scheda Panoramica');
    expect(labels).toContain('Scheda Modulo 1');
    expect(labels).toContain('Scheda Domande & Quiz');
    expect(labels).toContain('Scheda Tutto');
  });

  test('permette di cambiare la scheda attiva selezionandola', () => {
    const s = disegna(bozza());
    const tabPanoramica = s.albero.root.find(
      (n) =>
        n.props.accessibilityRole === 'tab' &&
        n.props.accessibilityLabel === 'Scheda Panoramica' &&
        typeof n.props.onPress === 'function',
    );
    act(() => {
      tabPanoramica.props.onPress();
    });
    expect(tabPanoramica.props.accessibilityState.selected).toBe(true);
  });
});
