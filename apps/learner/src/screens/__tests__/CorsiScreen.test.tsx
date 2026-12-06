import React from 'react';
import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Alert, Platform, Text } from 'react-native';
import { CorsiScreen } from '../CorsiScreen';
import { deleteAccountCourse, getAccountCourses } from '../../api/account';
import { recoverDraft } from '../../api/generation';
import { Button } from '../../components/ui';

jest.mock('../../api/account', () => ({
  getAccountCourses: jest.fn(),
  deleteAccountCourse: jest.fn(),
}));

jest.mock('../../api/generation', () => ({
  recoverDraft: jest.fn(),
}));

const mockGetCourses = getAccountCourses as jest.MockedFunction<typeof getAccountCourses>;
const mockDeleteCourse = deleteAccountCourse as jest.MockedFunction<typeof deleteAccountCourse>;
const mockRecoverDraft = recoverDraft as jest.MockedFunction<typeof recoverDraft>;

function readAllText(tree: ReactTestRenderer.ReactTestRenderer): string {
  return tree.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('CorsiScreen - Elenco «I tuoi corsi» (Ordine 19 Blocco A)', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('stato vuoto onesto quando l utente non ha corsi, con rimando ai Materiali', async () => {
    mockGetCourses.mockResolvedValueOnce([]);
    const onNavigateMaterials = jest.fn();

    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(
        <CorsiScreen onOpenCourse={jest.fn()} onNavigateMaterials={onNavigateMaterials} />,
      );
    });

    const text = readAllText(tree);
    expect(text).toContain('Non hai ancora corsi: carica un documento dalla sezione Materiali.');

    const matBtn = tree.root
      .findAllByType(Button)
      .find((b) => b.props.label === 'Vai ai Materiali');
    expect(matBtn).toBeDefined();
    act(() => {
      matBtn?.props.onPress();
    });
    expect(onNavigateMaterials).toHaveBeenCalledTimes(1);
  });

  it('elenco popolato mostra titolo, data creazione, moduli/domande e rigenerazioni e apre il corso', async () => {
    mockGetCourses.mockResolvedValueOnce([
      {
        extractionId: 'corso-1',
        title: 'Costituzione e tutela della persona',
        status: 'attivo',
        createdAt: '2026-12-01T10:00:00Z',
        modulesCount: 2,
        questionsCount: 4,
        rigenerazioniUsate: 1,
        maxRigenerazioni: 3,
        rigenerazioniRimanenti: 2,
      },
    ]);
    const fakeDraft = { id: 'corso-1', status: 'published' as const, course: { id: 'c1' } as any };
    mockRecoverDraft.mockResolvedValueOnce(fakeDraft);
    const onOpenCourse = jest.fn();

    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(<CorsiScreen onOpenCourse={onOpenCourse} />);
    });

    const text = readAllText(tree);
    expect(text).toContain('Costituzione e tutela della persona');
    expect(text).toContain('Creato il 01/12/2026');
    expect(text).toContain('2 moduli');
    expect(text).toContain('4 domande');
    expect(text).toContain('Rigenerazioni: 1 usate · 2 rimanenti');

    const openBtn = tree.root.findAllByType(Button).find((b) => b.props.label === 'Apri corso →');
    expect(openBtn).toBeDefined();
    await act(async () => {
      await openBtn?.props.onPress();
    });

    expect(mockRecoverDraft).toHaveBeenCalledWith('corso-1');
    expect(onOpenCourse).toHaveBeenCalledWith(fakeDraft);
  });

  it('eliminazione corso: su nativo seleziona -> cestino -> conferma rimuove il corso dall elenco', async () => {
    mockGetCourses.mockResolvedValueOnce([
      {
        extractionId: 'corso-del-1',
        title: 'Corso Da Eliminare',
        status: 'attivo',
        createdAt: '2026-12-01T10:00:00Z',
        rigenerazioniUsate: 0,
        rigenerazioniRimanenti: 3,
      },
    ]);
    mockDeleteCourse.mockResolvedValueOnce(undefined);

    const alertSpy = jest.spyOn(Alert, 'alert').mockImplementation((_t, _m, buttons) => {
      const confirmBtn = buttons?.find((b) => b.text === 'Elimina');
      confirmBtn?.onPress?.();
    });

    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(<CorsiScreen onOpenCourse={jest.fn()} />);
    });

    const isNative = Platform.OS === 'ios' || Platform.OS === 'android';
    if (isNative) {
      const selectCard = tree.root.findByProps({
        accessibilityLabel: 'Seleziona corso Corso Da Eliminare',
      });
      act(() => {
        selectCard.props.onPress();
      });
    }

    const delBtn = tree.root.findByProps({
      accessibilityLabel: 'Elimina corso Corso Da Eliminare',
    });
    await act(async () => {
      delBtn.props.onPress();
    });

    expect(mockDeleteCourse).toHaveBeenCalledWith('corso-del-1');
    expect(readAllText(tree)).toContain(
      'Non hai ancora corsi: carica un documento dalla sezione Materiali.',
    );
    alertSpy.mockRestore();
  });

  it('mostra badge "Bozza da revisionare" sui corsi in bozza e apre la revisione (M-03)', async () => {
    mockGetCourses.mockResolvedValueOnce([
      {
        extractionId: 'bozza-1',
        title: 'Procedura Antincendio',
        status: 'draft',
        createdAt: '2026-12-01T10:00:00Z',
        modulesCount: 1,
        questionsCount: 2,
      },
    ]);
    const fakeDraft = { id: 'bozza-1', status: 'draft' as const, course: { id: 'c1' } as any };
    mockRecoverDraft.mockResolvedValueOnce(fakeDraft);
    const onOpenCourse = jest.fn();

    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(<CorsiScreen onOpenCourse={onOpenCourse} />);
    });

    const text = readAllText(tree);
    expect(text).toContain('Bozza da revisionare');
    const openBtn = tree.root
      .findAllByType(Button)
      .find((b) => b.props.label === 'Revisiona bozza →');
    expect(openBtn).toBeDefined();

    await act(async () => {
      await openBtn?.props.onPress();
    });
    expect(onOpenCourse).toHaveBeenCalledWith(fakeDraft);
  });

  it('M-09: annulla non elimina il corso; conferma su web usa window.confirm, blocca doppio tocco e gestisce errore', async () => {
    const origOS = Platform.OS;
    const origWindow = (global as any).window;
    Object.defineProperty(Platform, 'OS', { value: 'web', configurable: true });
    const confirmMock = jest.fn(() => false);
    (global as any).window = { confirm: confirmMock };

    try {
      mockGetCourses.mockResolvedValueOnce([
        {
          extractionId: 'corso-m09',
          title: 'Corso Privacy GDPR',
          status: 'published',
          createdAt: '2026-12-01T10:00:00Z',
        },
      ]);

      let tree!: ReactTestRenderer.ReactTestRenderer;
      await act(async () => {
        tree = ReactTestRenderer.create(<CorsiScreen onOpenCourse={jest.fn()} />);
      });

      const delBtn = tree.root.findByProps({
        accessibilityLabel: 'Elimina corso Corso Privacy GDPR',
      });

      // 1. Annulla -> nessuna chiamata DELETE
      await act(async () => {
        delBtn.props.onPress();
      });
      expect(confirmMock).toHaveBeenCalledWith(
        'Eliminare “Corso Privacy GDPR”? Il corso e la bozza vengono cancellati e non si può annullare.',
      );
      expect(mockDeleteCourse).not.toHaveBeenCalled();
      expect(readAllText(tree)).toContain('Corso Privacy GDPR');

      // 2. Conferma con errore -> mostra messaggio e lascia il corso in elenco
      confirmMock.mockReturnValue(true);
      mockDeleteCourse.mockRejectedValueOnce(new Error('Errore server 500'));
      await act(async () => {
        delBtn.props.onPress();
      });
      expect(mockDeleteCourse).toHaveBeenCalledTimes(1);
      expect(readAllText(tree)).toContain('Errore server 500');
      expect(readAllText(tree)).toContain('Corso Privacy GDPR');

      // 3. Conferma con doppio tocco durante richiesta in corso -> una sola chiamata DELETE
      let resolveDel!: () => void;
      mockDeleteCourse.mockImplementationOnce(
        () =>
          new Promise<void>((resolve) => {
            resolveDel = resolve;
          }),
      );
      await act(async () => {
        delBtn.props.onPress();
        delBtn.props.onPress();
      });
      expect(mockDeleteCourse).toHaveBeenCalledTimes(2);
      await act(async () => {
        resolveDel();
      });
      expect(readAllText(tree)).not.toContain('Corso Privacy GDPR');
    } finally {
      Object.defineProperty(Platform, 'OS', { value: origOS, configurable: true });
      (global as any).window = origWindow;
    }
  });
});
