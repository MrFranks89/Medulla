import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import type { Course } from '@formazione/contracts';
import type { Extraction } from '../../api/documents';
import * as generationApi from '../../api/generation';
import { notifyAuthLogout } from '../../api/account';
import { getTrackedGenerationJob, trackGenerationJob } from '../../state/generationJobMemory';
import { StudyExperienceView } from '../StudyExperienceView';
import { TemaIniziale } from '../TemaIniziale';

jest.mock('@react-native-async-storage/async-storage', () =>
  require('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);

jest.mock('../../api/generation', () => {
  const actual = jest.requireActual('../../api/generation') as typeof import('../../api/generation');
  return {
    ...actual,
    generationConfig: jest.fn(),
    generationEstimate: jest.fn(),
    generateDraft: jest.fn(),
    startGenerationJob: jest.fn(),
    getActiveGenerationJob: jest.fn(),
    getGenerationJob: jest.fn(),
    cancelGenerationJob: jest.fn(),
    cancelGeneration: jest.fn(),
    recoverDraft: jest.fn(),
    startConceptTreeJob: jest.fn(),
  };
});

const mockConfig = generationApi.generationConfig as jest.MockedFunction<
  typeof generationApi.generationConfig
>;
const mockEstimate = generationApi.generationEstimate as jest.MockedFunction<
  typeof generationApi.generationEstimate
>;
const mockGenerateDraft = generationApi.generateDraft as jest.MockedFunction<
  typeof generationApi.generateDraft
>;
const mockStartJob = generationApi.startGenerationJob as jest.MockedFunction<
  typeof generationApi.startGenerationJob
>;
const mockGetActive = generationApi.getActiveGenerationJob as jest.MockedFunction<
  typeof generationApi.getActiveGenerationJob
>;
const mockGetJob = generationApi.getGenerationJob as jest.MockedFunction<
  typeof generationApi.getGenerationJob
>;

const fakeExtraction: Extraction = {
  id: 'ext-27-tab-switch',
  status: 'ready',
  engine: 'native',
  warnings: [],
  blocks: [
    { id: 'b1', page: 1, label: 'Pagina 1', text: 'Principi generali di sicurezza sul lavoro.' },
  ],
};

const fakeCourse = {
  schemaVersion: 1, id: 'course-27', title: 'Manuale Breve', language: 'it', sourceSummary: 'Sintesi.',
  modules: [{
    id: 'm1', title: 'Modulo 1', exam: null,
    lessons: [{
      id: 'l1', title: 'Lezione 1', questionIds: ['q1'],
      slides: [{ id: 's1', heading: 'Principi', body: 'Contenuto.', highlight: 'Chiave', sourceRefs: ['Pagina 1'] }],
    }],
  }],
  questions: [{
    id: 'q1', type: 'single_choice', prompt: 'Domanda?', options: ['A', 'B'],
    correctIndex: 0, explanation: 'Spiegazione.', sourceRefs: ['Pagina 1'],
  }],
} as unknown as Course;

const fakeDraft: generationApi.Draft = { id: 'draft-27', revision: 1, status: 'draft', course: fakeCourse };

function renderStudyView(documentName: string, onDraft: (d: generationApi.Draft) => void) {
  return (
    <TemaIniziale>
      <StudyExperienceView
        extraction={fakeExtraction}
        documentName={documentName}
        includeMap
        includeCourse
        includeGamify={false}
        includeVoice={false}
        excludedPages={[]}
        onTogglePage={jest.fn()}
        onExcludedPagesChange={jest.fn()}
        onDraft={onDraft}
        onBackToMaterial={jest.fn()}
        onBackToConfig={jest.fn()}
      />
    </TemaIniziale>
  );
}

async function flushMicrotasks(times = 6) {
  for (let i = 0; i < times; i++) {
    await act(async () => {
      await Promise.resolve();
    });
  }
}

function findButtonByLabel(tree: ReactTestRenderer.ReactTestRenderer, label: string) {
  return tree.root.findAll(
    (node) =>
      node.props?.accessibilityLabel === label &&
      typeof node.props?.onPress === 'function',
  );
}

function getAllText(tree: ReactTestRenderer.ReactTestRenderer): string {
  return tree.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('Punto 2.7: cambio scheda tra Tutti i moduli e Mappa Concettuale durante generazione', () => {
  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    mockConfig.mockResolvedValue({
      configured: true,
      provider: 'groq',
      missing: [],
    });
    mockGetActive.mockResolvedValue(null);
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('generazione breve (isLongJob=false): passando a Mappa Concettuale e tornando a Tutti i moduli dopo il completamento consegna il corso senza perderlo', async () => {
    mockEstimate.mockResolvedValue({
      available: true,
      allowed: true,
      provider: 'groq',
      model: 'openai/gpt-oss-20b',
      chunks: 2,
      savedChunks: 0,
      totalChunks: 2,
      isLongJob: false,
      maxCalls: 2,
    });

    // Se usa il percorso sincrono generateDraft (bug pre-fix), simula risposta che arriva mentre smontato
    let resolveSyncDraft!: (d: generationApi.Draft) => void;
    mockGenerateDraft.mockImplementation(
      () =>
        new Promise<generationApi.Draft>((resolve) => {
          resolveSyncDraft = resolve;
        }),
    );

    // Se usa job persistente (post-fix), simula job avviato e poi completato mentre siamo su Mappa Concettuale
    mockStartJob.mockResolvedValue({
      jobId: 'job-short-completed',
      jobKind: 'course',
      extractionId: fakeExtraction.id,
      status: 'running',
      progress: { completed: 0, total: 2 },
      savedChunks: 0,
    });
    mockGetJob.mockResolvedValue({
      jobId: 'job-short-completed',
      jobKind: 'course',
      extractionId: fakeExtraction.id,
      status: 'completed',
      progress: { completed: 2, total: 2 },
      savedChunks: 2,
      draftId: fakeDraft.id,
      draft: fakeDraft,
    });

    const onDraft = jest.fn();
    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(renderStudyView('Manuale Breve.pdf', onDraft));
    });
    await flushMicrotasks();

    const startBtn = findButtonByLabel(tree, 'Genera il corso');
    expect(startBtn.length).toBeGreaterThan(0);
    await act(async () => {
      startBtn[0].props.onPress();
    });
    await flushMicrotasks();

    // L'utente cambia scheda su Mappa Concettuale mentre la generazione breve è in corso
    const mapTab = findButtonByLabel(tree, '🌳 Mappa Concettuale');
    expect(mapTab.length).toBeGreaterThan(0);
    await act(async () => {
      mapTab[0].props.onPress();
    });
    await flushMicrotasks();

    // La generazione breve termina sul server mentre il pannello è smontato
    if (resolveSyncDraft) {
      await act(async () => {
        resolveSyncDraft(fakeDraft);
      });
    }
    // Sul server non c'è più alcun job attivo perché ormai è completed
    mockGetActive.mockResolvedValue(null);

    // L'utente torna su Tutti i moduli
    const allTab = findButtonByLabel(tree, 'Tutti i moduli');
    expect(allTab.length).toBeGreaterThan(0);
    await act(async () => {
      allTab[0].props.onPress();
    });
    await flushMicrotasks(10);

    expect(mockStartJob).toHaveBeenCalledTimes(1);
    expect(mockGenerateDraft).not.toHaveBeenCalled();
    expect(onDraft).toHaveBeenCalledTimes(1);
    expect(onDraft).toHaveBeenCalledWith(fakeDraft);
  });

  it('generazione breve ancora in corso al ritorno su Tutti i moduli: mostra stato attivo e impedisce un secondo avvio', async () => {
    mockEstimate.mockResolvedValue({
      available: true,
      allowed: true,
      provider: 'groq',
      model: 'openai/gpt-oss-20b',
      chunks: 2,
      savedChunks: 0,
      totalChunks: 2,
      isLongJob: false,
      maxCalls: 2,
    });
    const runningJob: generationApi.GenerationJobStatus = {
      jobId: 'job-short-running',
      jobKind: 'course',
      extractionId: fakeExtraction.id,
      status: 'running',
      progress: { completed: 1, total: 2 },
      savedChunks: 1,
    };
    mockGenerateDraft.mockImplementation(() => new Promise<generationApi.Draft>(() => {}));
    mockStartJob.mockResolvedValue(runningJob);
    mockGetJob.mockResolvedValue(runningJob);

    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(renderStudyView('Manuale Breve.pdf', jest.fn()));
    });
    await flushMicrotasks();

    await act(async () => {
      findButtonByLabel(tree, 'Genera il corso')[0].props.onPress();
    });
    await flushMicrotasks();

    // Passa a Mappa Concettuale
    await act(async () => {
      findButtonByLabel(tree, '🌳 Mappa Concettuale')[0].props.onPress();
    });
    await flushMicrotasks();

    // Il job è ancora in esecuzione sul server
    mockGetActive.mockResolvedValue(runningJob);

    // Torna su Tutti i moduli
    await act(async () => {
      findButtonByLabel(tree, 'Tutti i moduli')[0].props.onPress();
    });
    await flushMicrotasks(8);

    // Il pulsante di avvio NON deve essere riabilitato e non può avviare una seconda generazione
    expect(findButtonByLabel(tree, 'Genera il corso')).toHaveLength(0);
    const busyButtons = findButtonByLabel(tree, 'Generazione in corso…');
    expect(busyButtons.length).toBeGreaterThan(0);
    expect(busyButtons[0].props.disabled).toBe(true);
    expect(getAllText(tree)).toContain('Interrompi');
    expect(mockStartJob).toHaveBeenCalledTimes(1);
  });

  it('job lungo (isLongJob=true) che completa mentre GenerationPanel è smontato su Mappa Concettuale: al ritorno consegna il corso esattamente una volta', async () => {
    mockEstimate.mockResolvedValue({
      available: true,
      allowed: true,
      provider: 'groq',
      model: 'openai/gpt-oss-20b',
      chunks: 8,
      savedChunks: 0,
      totalChunks: 8,
      isLongJob: true,
      maxCalls: 8,
    });
    mockStartJob.mockResolvedValue({
      jobId: 'job-long-completed',
      jobKind: 'course',
      extractionId: fakeExtraction.id,
      status: 'running',
      progress: { completed: 2, total: 8 },
      savedChunks: 2,
    });
    mockGetJob.mockResolvedValue({
      jobId: 'job-long-completed',
      jobKind: 'course',
      extractionId: fakeExtraction.id,
      status: 'completed',
      progress: { completed: 8, total: 8 },
      savedChunks: 8,
      draftId: fakeDraft.id,
      draft: fakeDraft,
    });

    const onDraft = jest.fn();
    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(renderStudyView('Manuale Lungo.pdf', onDraft));
    });
    await flushMicrotasks();

    await act(async () => {
      findButtonByLabel(tree, 'Genera il corso')[0].props.onPress();
    });
    await flushMicrotasks();

    // Passa a Mappa Concettuale mentre il job lungo gira
    await act(async () => {
      findButtonByLabel(tree, '🌳 Mappa Concettuale')[0].props.onPress();
    });
    await flushMicrotasks();

    // Sul server il job lungo completa mentre GenerationPanel è smontato -> active-job risponde null
    mockGetActive.mockResolvedValue(null);

    // Torna su Tutti i moduli
    await act(async () => {
      findButtonByLabel(tree, 'Tutti i moduli')[0].props.onPress();
    });
    await flushMicrotasks(10);

    expect(onDraft).toHaveBeenCalledTimes(1);
    expect(onDraft).toHaveBeenCalledWith(fakeDraft);

    // Un ulteriore passaggio di scheda non deve riconsegnare lo stesso corso una seconda volta
    await act(async () => {
      findButtonByLabel(tree, '🌳 Mappa Concettuale')[0].props.onPress();
    });
    await act(async () => {
      findButtonByLabel(tree, 'Tutti i moduli')[0].props.onPress();
    });
    await flushMicrotasks(8);
    expect(onDraft).toHaveBeenCalledTimes(1);
  });

  it('al logout la memoria dei job tracciati viene svuotata per evitare leak fra account', () => {
    trackGenerationJob('ext-leak-check', 'course', 'job-user-a');
    expect(getTrackedGenerationJob('ext-leak-check', 'course')).toBe('job-user-a');
    notifyAuthLogout();
    expect(getTrackedGenerationJob('ext-leak-check', 'course')).toBeNull();
  });
});
