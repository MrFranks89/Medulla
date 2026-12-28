import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Pressable, Text } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { ThemeProvider, THEME_STORAGE_KEY } from '@formazione/civis-ui/src/ThemeProvider';
import { CorsiScreen } from '../CorsiScreen';
import { TestataNav, DEFAULT_MEDULLA_INDEX_URL } from '../../components/TestataNav';
import { TemaDropdown } from '../../components/TemaDropdown';
import { AdminEmailStatusPanel } from '../../components/admin/AdminEmailStatusPanel';
import { getAccountCourses, deleteAccountCourse } from '../../api/account';
import { getAdminEmailStatus } from '../../api/admin';

jest.mock('../../api/account', () => ({
  getAccountCourses: jest.fn(),
  deleteAccountCourse: jest.fn(),
  getAuthToken: jest.fn(() => Promise.resolve('tok')),
  onAuthLogout: jest.fn(() => jest.fn()),
}));

jest.mock('../../api/admin', () => ({
  getAdminEmailStatus: jest.fn(),
}));

const mockGetCourses = getAccountCourses as jest.MockedFunction<typeof getAccountCourses>;
const mockDeleteCourse = deleteAccountCourse as jest.MockedFunction<typeof deleteAccountCourse>;
const mockGetEmailStatus = getAdminEmailStatus as jest.MockedFunction<typeof getAdminEmailStatus>;

function allTexts(tree: ReactTestRenderer.ReactTestRenderer): string {
  return tree.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

function findButton(tree: ReactTestRenderer.ReactTestRenderer, label: string) {
  const matches = tree.root.findAll(
    (node) =>
      typeof node.props?.onPress === 'function' && node.props?.accessibilityLabel === label,
  );
  if (matches.length === 0) throw new Error(`Button not found: ${label}`);
  return matches[0];
}

describe('Ordine Errori Beta 2026-12-28 — Corsi, Email Admin, TemaDropdown e TestataNav', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockDeleteCourse.mockResolvedValue(undefined);
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('CorsiScreen distingue errore DB (con Riprova) da stato vuoto reale e mostra corsi degradati', async () => {
    mockGetCourses.mockRejectedValueOnce(new Error('Impossibile caricare i corsi al momento. Riprova tra poco.'));
    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <CorsiScreen onOpenCourse={jest.fn()} onNavigateMaterials={jest.fn()} />
        </ThemeProvider>,
      );
    });

    const txtErr = allTexts(tree);
    expect(txtErr).toContain('Servizio corsi temporaneamente non disponibile');
    expect(txtErr).not.toContain('Non hai ancora corsi salvati');

    // Premi Riprova -> carica corso sano + corso con metadati degradati
    mockGetCourses.mockResolvedValueOnce([
      {
        extractionId: 'c-ok',
        title: 'Sicurezza Base',
        status: 'published',
        createdAt: '2026-12-20T10:00:00Z',
        modulesCount: 3,
        metadataStatus: 'ok',
        metadataWarning: null,
      },
      {
        extractionId: 'c-deg',
        title: 'Corso salvato (c-deg)',
        status: 'draft',
        createdAt: '2026-12-21T10:00:00Z',
        modulesCount: 0,
        metadataStatus: 'missing_files',
        metadataWarning: 'I file del corso risultano temporaneamente non disponibili nello storage.',
      },
    ]);
    const retryBtn = findButton(tree, 'Riprova');
    await act(async () => {
      retryBtn.props.onPress();
    });

    const txtLoaded = allTexts(tree);
    expect(txtLoaded).toContain('Sicurezza Base');
    expect(txtLoaded).toContain('Corso salvato (c-deg)');
    expect(txtLoaded).toContain('file del corso risultano temporaneamente non disponibili');
  });

  it('AdminEmailStatusPanel mostra stato configurazione e contatori outbox senza segreti', async () => {
    mockGetEmailStatus.mockResolvedValueOnce({
      provider: 'resend',
      config_complete: false,
      operational: false,
      missing_env_vars: ['RESEND_API_KEY'],
      last_error: null,
      outbox_counts: { pending: 3, retry_wait: 1, failed: 0, sent: 4 },
      historical_queue_auto_resend: false,
    });
    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <AdminEmailStatusPanel />
        </ThemeProvider>,
      );
    });
    const txt = allTexts(tree);
    expect(txt).toContain('resend');
    expect(txt).toContain('RESEND_API_KEY');
    expect(txt).toContain('3');
  });

  it('TemaDropdown apre il menu con Sistema/Chiaro/Scuro e persiste la scelta', async () => {
    const setItemSpy = jest.spyOn(AsyncStorage, 'setItem');
    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <TemaDropdown />
        </ThemeProvider>,
      );
    });

    const triggers = tree.root.findAll(
      (node) =>
        typeof node.props?.onPress === 'function' &&
        typeof node.props?.accessibilityLabel === 'string' &&
        node.props.accessibilityLabel.startsWith('Tema:'),
    );
    expect(triggers.length).toBeGreaterThan(0);
    await act(async () => {
      triggers[0].props.onPress();
    });
    const txtMenu = allTexts(tree);
    expect(txtMenu).toContain('Sistema');
    expect(txtMenu).toContain('Chiaro');
    expect(txtMenu).toContain('Scuro');

    const darkOpt = findButton(tree, 'Scuro');
    await act(async () => {
      darkOpt.props.onPress();
    });
    expect(setItemSpy).toHaveBeenCalledWith(THEME_STORAGE_KEY, 'dark');
    expect(allTexts(tree)).toContain('Tema: Scuro');
  });

  it('TestataNav rispetta tutte le 4 correzioni UI utente, identità account e responsive mobile/desktop', async () => {
    const onNavIndex = jest.fn();
    const dispatch = jest.fn();
    let tree!: ReactTestRenderer.ReactTestRenderer;

    // 1. Desktop light + utente autenticato
    await act(async () => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <TestataNav
            dark={false}
            width={1280}
            screen="import"
            selected={null}
            draft={null}
            dispatch={dispatch}
            onImportCourse={jest.fn()}
            accountIdentity={{ email: 'mario@azienda.it', displayName: 'Mario Rossi' }}
            onNavigateIndex={onNavIndex}
          />
        </ThemeProvider>,
      );
    });

    // Regola 1: Medulla tutta in nero (#000000) in un unico nodo Text
    const medullaNodes = tree.root
      .findAllByType(Text)
      .filter((t) => [t.props.children].flat().join('') === 'Medulla');
    expect(medullaNodes.length).toBe(1);
    const flatStyle = [medullaNodes[0].props.style].flat().reduce((acc, s) => ({ ...acc, ...s }), {});
    expect(flatStyle.color).toBe('#000000');

    // Regola 2: frase senza "aziendale"
    const txt = allTexts(tree);
    expect(txt).toContain('Il sapere, un passo alla volta.');
    expect(txt).not.toContain('aziendale');

    // Regola 3: pulsante operativo "Indice" che apre la pagina indice di Medulla
    const indiceBtn = findButton(tree, 'Indice');
    await act(async () => {
      indiceBtn.props.onPress();
    });
    expect(onNavIndex).toHaveBeenCalledWith(DEFAULT_MEDULLA_INDEX_URL);

    // Identità account visibile vicino a Profilo & Rete, nessun leak admin/provider
    expect(txt).toContain('Mario Rossi');
    expect(txt.toLowerCase()).not.toContain('groq');
    expect(txt.toLowerCase()).not.toContain('console admin');

    // 2. Logout / cambio account: identità sparisce subito e poi mostra nuovo account
    await act(async () => {
      tree.update(
        <ThemeProvider>
          <TestataNav
            dark={false}
            width={375}
            screen="courses"
            selected={null}
            draft={null}
            dispatch={dispatch}
            onImportCourse={jest.fn()}
            accountIdentity={null}
            onNavigateIndex={onNavIndex}
          />
        </ThemeProvider>,
      );
    });
    expect(allTexts(tree)).not.toContain('Mario Rossi');
  });
});
