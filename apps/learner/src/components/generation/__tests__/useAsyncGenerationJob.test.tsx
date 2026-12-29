import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { useAsyncGenerationJob } from '../useAsyncGenerationJob';
import { GenerationPanel } from '../../GenerationPanel';
import { TemaIniziale } from '../../TemaIniziale';
import * as generationApi from '../../../api/generation';

jest.mock('../../../api/generation', () => {
  const actual = jest.requireActual('../../../api/generation') as typeof import('../../../api/generation');
  return {
    ...actual,
    generationConfig: jest.fn(),
    generationEstimate: jest.fn(),
    getActiveGenerationJob: jest.fn(),
    getGenerationJob: jest.fn(),
    startGenerationJob: jest.fn(),
    startConceptTreeJob: jest.fn(),
    cancelGenerationJob: jest.fn(),
    recoverDraft: jest.fn(),
  };
});

const mockGenConfig = generationApi.generationConfig as jest.MockedFunction<
  typeof generationApi.generationConfig
>;
const mockGenEstimate = generationApi.generationEstimate as jest.MockedFunction<
  typeof generationApi.generationEstimate
>;

const mockGetActive = generationApi.getActiveGenerationJob as jest.MockedFunction<
  typeof generationApi.getActiveGenerationJob
>;
const mockGetJob = generationApi.getGenerationJob as jest.MockedFunction<
  typeof generationApi.getGenerationJob
>;
const mockStartJob = generationApi.startGenerationJob as jest.MockedFunction<
  typeof generationApi.startGenerationJob
>;

function Harness({
  onCompleted,
  onStopped,
  onReady,
}: {
  onCompleted?: (draft: generationApi.Draft) => void;
  onStopped: (job: generationApi.GenerationJobStatus) => void;
  onReady: (api: ReturnType<typeof useAsyncGenerationJob>) => void;
}) {
  const hook = useAsyncGenerationJob({
    extractionId: 'ext-1',
    onCompleted,
    onStopped,
  });
  onReady(hook);
  return <Text>{hook.activeJob ? hook.activeJob.status : 'idle'}</Text>;
}

describe('Punto 1.1: useAsyncGenerationJob polling su 404 vs errori transitori', () => {
  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    mockGetActive.mockResolvedValue(null);
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('ferma il polling su HTTP 404, libera activeJob e notifica onStopped con messaggio chiaro', async () => {
    mockStartJob.mockResolvedValue({
      jobId: 'job-404',
      jobKind: 'course',
      extractionId: 'ext-1',
      status: 'running',
      progress: { completed: 1, total: 4 },
      savedChunks: 1,
    });
    const err404 = Object.assign(new Error('Job di generazione non trovato.'), {
      status: 404,
      code: 'JOB_NOT_FOUND',
    });
    mockGetJob.mockRejectedValue(err404);

    const onStopped = jest.fn();
    let api!: ReturnType<typeof useAsyncGenerationJob>;
    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(<Harness onStopped={onStopped} onReady={(a) => (api = a)} />);
    });

    await act(async () => {
      await api.startLongJob({
        title: 'Corso 404',
        acknowledgeWarnings: false,
        excludePages: [],
        restart: false,
        questionsPerCheck: 2,
      });
    });

    // Primo poll dopo 600ms -> riceve 404 -> deve fermarsi subito
    await act(async () => {
      jest.advanceTimersByTime(700);
      await Promise.resolve();
    });

    expect(mockGetJob).toHaveBeenCalledTimes(1);
    expect(onStopped).toHaveBeenCalledTimes(1);
    const stoppedJob = onStopped.mock.calls[0][0] as generationApi.GenerationJobStatus;
    expect(stoppedJob.status).toBe('failed');
    expect(stoppedJob.error?.code).toBe('JOB_NOT_FOUND');
    expect(tree.root.findByType(Text).props.children).toBe('idle');

    // Avanzare il timer di 30 secondi NON deve scatenare nessun altro poll
    await act(async () => {
      jest.advanceTimersByTime(30_000);
      await Promise.resolve();
    });
    expect(mockGetJob).toHaveBeenCalledTimes(1);
  });

  it('continua a riprovare su errore di rete temporaneo e completa quando il server torna raggiungibile', async () => {
    mockStartJob.mockResolvedValue({
      jobId: 'job-net',
      jobKind: 'course',
      extractionId: 'ext-1',
      status: 'running',
      progress: { completed: 0, total: 2 },
      savedChunks: 0,
    });
    const fakeDraft = { id: 'draft-ok', status: 'draft' as const, course: {} as never };
    mockGetJob
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce({
        jobId: 'job-net',
        jobKind: 'course',
        extractionId: 'ext-1',
        status: 'completed',
        progress: { completed: 2, total: 2 },
        savedChunks: 2,
        draftId: 'draft-ok',
        draft: fakeDraft,
      });

    const onCompleted = jest.fn();
    const onStopped = jest.fn();
    let api!: ReturnType<typeof useAsyncGenerationJob>;
    await act(async () => {
      ReactTestRenderer.create(
        <Harness onCompleted={onCompleted} onStopped={onStopped} onReady={(a) => (api = a)} />,
      );
    });

    await act(async () => {
      await api.startLongJob({
        title: 'Corso Rete',
        acknowledgeWarnings: false,
        excludePages: [],
        restart: false,
        questionsPerCheck: 2,
      });
    });

    await act(async () => {
      jest.advanceTimersByTime(700);
      await Promise.resolve();
    });
    expect(mockGetJob).toHaveBeenCalledTimes(1);
    expect(onStopped).not.toHaveBeenCalled();

    // Dopo POLL_WAITING_MIN_MS (3000ms) ritenta e completa
    await act(async () => {
      jest.advanceTimersByTime(3100);
      await Promise.resolve();
    });
    expect(mockGetJob).toHaveBeenCalledTimes(2);
    expect(onCompleted).toHaveBeenCalledWith(fakeDraft);
    expect(onStopped).not.toHaveBeenCalled();
  });

  it('percorso reale UI (GenerationPanel): su 404 mostra il messaggio e riabilita il pulsante di avvio', async () => {
    mockGenConfig.mockResolvedValue({
      configured: true,
      provider: 'groq',
      missing: [],
    });
    mockGenEstimate.mockResolvedValue({
      available: true,
      allowed: true,
      provider: 'groq',
      model: 'openai/gpt-oss-20b',
      chunks: 6,
      savedChunks: 0,
      totalChunks: 6,
      isLongJob: true,
      maxCalls: 6,
    });
    mockGetActive.mockResolvedValue({
      jobId: 'job-ui-404',
      jobKind: 'course',
      extractionId: 'ext-ui-1',
      status: 'running',
      progress: { completed: 1, total: 6 },
      savedChunks: 1,
    });
    mockGetJob.mockRejectedValue(
      new generationApi.GenerationJobHttpError('Job di generazione non trovato.', 404, 'JOB_NOT_FOUND'),
    );

    let tree!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      tree = ReactTestRenderer.create(
        <TemaIniziale>
          <GenerationPanel
            extraction={{
              id: 'ext-ui-1',
              status: 'ready',
              engine: 'test',
              warnings: [],
              blocks: [{ id: 'b1', page: 1, label: 'P1', text: 'Contenuto di studio' }],
            }}
            defaultTitle="Corso Test 404"
            onDraft={jest.fn()}
          />
        </TemaIniziale>,
      );
    });

    await act(async () => {
      jest.advanceTimersByTime(700);
      await Promise.resolve();
    });

    const renderedText = tree.root
      .findAllByType(Text)
      .map((t) => [t.props.children].flat().join(''))
      .join(' ');
    expect(renderedText).toContain('non è più presente sul server');

    const startButtons = tree.root.findAll(
      (node) =>
        node.props?.accessibilityRole === 'button' &&
        /genera|crea|riprendi/i.test(String(node.props?.accessibilityLabel || '')),
    );
    expect(startButtons.length).toBeGreaterThan(0);
    expect(startButtons.some((b) => !b.props.disabled && !b.props.accessibilityState?.busy)).toBe(true);

    // Verifica che il polling sia davvero fermo
    const callsAfterStop = mockGetJob.mock.calls.length;
    await act(async () => {
      jest.advanceTimersByTime(15_000);
      await Promise.resolve();
    });
    expect(mockGetJob.mock.calls.length).toBe(callsAfterStop);
  });
});
