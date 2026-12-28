import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { ConceptTreeSection } from '../../components/ConceptTreeSection';
import { AdminEmailStatusPanel } from '../../components/admin/AdminEmailStatusPanel';
import { DEFAULT_MEDULLA_INDEX_URL, resolveMedullaIndexUrl } from '../../components/TestataNav';
import {
  cancelGenerationJob,
  fetchConceptTree,
  getActiveGenerationJob,
  getGenerationJob,
  startConceptTreeJob,
} from '../../api/generation';
import { getAdminEmailStatus } from '../../api/admin';

jest.mock('../../api/generation', () => ({
  fetchConceptTree: jest.fn(),
  startConceptTreeJob: jest.fn(),
  getGenerationJob: jest.fn(),
  getActiveGenerationJob: jest.fn(),
  cancelGenerationJob: jest.fn(),
}));

jest.mock('../../api/admin', () => ({
  getAdminEmailStatus: jest.fn(),
}));

const mockFetchSync = fetchConceptTree as jest.MockedFunction<typeof fetchConceptTree>;
const mockStartConceptJob = startConceptTreeJob as jest.MockedFunction<typeof startConceptTreeJob>;
const mockGetJob = getGenerationJob as jest.MockedFunction<typeof getGenerationJob>;
const mockGetActiveJob = getActiveGenerationJob as jest.MockedFunction<typeof getActiveGenerationJob>;
const mockCancelJob = cancelGenerationJob as jest.MockedFunction<typeof cancelGenerationJob>;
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

describe('Rettifica Kimi 2026-12-28 — Mappa async, Admin email e Indice parametrico', () => {
  const originalEnvUrl = process.env.EXPO_PUBLIC_MEDULLA_INDEX_URL;

  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    mockGetActiveJob.mockResolvedValue(null);
    mockCancelJob.mockResolvedValue(undefined);
    delete process.env.EXPO_PUBLIC_MEDULLA_INDEX_URL;
  });

  afterEach(() => {
    jest.useRealTimers();
    if (originalEnvUrl === undefined) delete process.env.EXPO_PUBLIC_MEDULLA_INDEX_URL;
    else process.env.EXPO_PUBLIC_MEDULLA_INDEX_URL = originalEnvUrl;
  });

  it('ConceptTreeSection avvia /concept-tree-jobs (mai sync), gestisce waiting_retry e completa una volta', async () => {
    const resumeAtFuture = new Date(Date.now() + 20_000).toISOString();
    mockStartConceptJob.mockResolvedValueOnce({
      jobId: 'job-map-1',
      jobKind: 'concept_tree',
      extractionId: 'ext-1',
      status: 'waiting_retry',
      progress: { completed: 1, total: 3 },
      savedChunks: 1,
      retryAfterSeconds: 20,
      resumeAt: resumeAtFuture,
    });
    mockGetJob.mockResolvedValueOnce({
      jobId: 'job-map-1',
      jobKind: 'concept_tree',
      extractionId: 'ext-1',
      status: 'completed',
      progress: { completed: 3, total: 3 },
      savedChunks: 3,
      conceptTree: {
        schemaVersion: 1,
        id: 'tree-ext-1',
        rootTitle: 'Albero Asincrono Test',
        complete: true,
        branches: [
          {
            id: 'branch-1',
            title: 'Ramo Principale',
            nodes: [{ id: 'node-1-1', title: 'Concetto A', summary: 'Sintesi A', sourceRefs: ['p1'] }],
          },
        ],
      },
    });

    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <ConceptTreeSection extractionId="ext-1" excludedPages={[2]} hasBlocks />
        </ThemeProvider>,
      );
    });

    const genBtn = findButton(tree, "Genera Mappa Concettuale con l'AI");
    await act(async () => {
      genBtn.props.onPress();
    });

    // Ha usato la rotta asincrona e MAI quella sincrona
    expect(mockStartConceptJob).toHaveBeenCalledWith('ext-1', [2]);
    expect(mockFetchSync).not.toHaveBeenCalled();

    // Durante waiting_retry con resumeAt futuro: nessuna chiamata anticipata a getGenerationJob (dopo 5s)
    await act(async () => {
      jest.advanceTimersByTime(5_000);
    });
    expect(mockGetJob).not.toHaveBeenCalled();
    expect(allTexts(tree)).toContain('Avanzamento mappa: blocco 1 di 3.');

    // Dopo la scadenza di resumeAt: esegue il polling e mostra la mappa completata
    await act(async () => {
      jest.advanceTimersByTime(16_000);
    });
    expect(mockGetJob).toHaveBeenCalledTimes(1);
    expect(allTexts(tree)).toContain('Albero Asincrono Test');

    await act(async () => {
      tree.unmount();
    });
  });

  it('ConceptTreeSection si riattacca al job attivo al mount/refresh senza avviare un duplicato', async () => {
    mockGetActiveJob.mockResolvedValueOnce({
      jobId: 'job-map-active',
      jobKind: 'concept_tree',
      extractionId: 'ext-2',
      status: 'running',
      progress: { completed: 2, total: 4 },
      savedChunks: 2,
    });

    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(
        <ThemeProvider>
          <ConceptTreeSection extractionId="ext-2" excludedPages={[]} hasBlocks />
        </ThemeProvider>,
      );
    });

    expect(mockGetActiveJob).toHaveBeenCalledWith('ext-2', 'concept_tree');
    expect(allTexts(tree)).toContain('Avanzamento mappa: blocco 2 di 4.');
    expect(mockStartConceptJob).not.toHaveBeenCalled();

    await act(async () => {
      tree.unmount();
    });
  });

  it('AdminEmailStatusPanel distingue Configurazione da Connettività non verificata e mostra coda storica protetta', async () => {
    mockGetEmailStatus.mockResolvedValueOnce({
      provider: 'resend',
      config_complete: true,
      connectivity_verified: false,
      operational: true,
      missing_env_vars: [],
      last_error: null,
      outbox_counts: { pending: 2, retry_wait: 0, failed: 0, sent: 5 },
      historical_blocked_count: 2,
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
    expect(txt).toContain('Configurazione: Completa');
    expect(txt).toContain('Connettività: Non verificata');
    expect(txt).toContain('Coda storica protetta (non reinviata automaticamente): 2');

    await act(async () => {
      tree.unmount();
    });
  });

  it('resolveMedullaIndexUrl è parametrico: env override, derivazione test/produzione e fallback', () => {
    // 1. Default senza env né pathname web
    expect(resolveMedullaIndexUrl({})).toBe(DEFAULT_MEDULLA_INDEX_URL);

    // 2. Derivazione automatica ambiente test (/provasito/formazione/medulla/app/)
    expect(
      resolveMedullaIndexUrl({
        origin: 'https://www.francas.it',
        pathname: '/provasito/formazione/medulla/app/',
      }),
    ).toBe('https://www.francas.it/provasito/formazione/medulla/');

    // 3. Derivazione automatica ambiente operativo (/formazione/medulla/app/)
    expect(
      resolveMedullaIndexUrl({
        origin: 'https://www.francas.it',
        pathname: '/formazione/medulla/app/',
      }),
    ).toBe('https://www.francas.it/formazione/medulla/');

    // 4. Override esplicito tramite EXPO_PUBLIC_MEDULLA_INDEX_URL
    process.env.EXPO_PUBLIC_MEDULLA_INDEX_URL = 'https://www.francas.it/formazione/medulla/';
    expect(
      resolveMedullaIndexUrl({
        origin: 'https://www.francas.it',
        pathname: '/provasito/formazione/medulla/app/',
      }),
    ).toBe('https://www.francas.it/formazione/medulla/');
  });
});
