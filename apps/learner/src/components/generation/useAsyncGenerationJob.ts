import { useCallback, useEffect, useRef, useState } from 'react';
import type { ConceptTree } from '@formazione/contracts';
import {
  cancelGenerationJob,
  GenerationJobHttpError,
  getActiveGenerationJob,
  getGenerationJob,
  recoverDraft,
  startConceptTreeJob,
  startGenerationJob,
  type Draft,
  type GenerationJobStatus,
} from '../../api/generation';
import { secondiAttesaResidui } from '../../state/generazione';
import {
  getTrackedGenerationJob,
  isGenerationJobDelivered,
  markGenerationJobDelivered,
  trackGenerationJob,
  untrackGenerationJob,
} from '../../state/generationJobMemory';

const POLL_RUNNING_MS = 2000;
const POLL_WAITING_MIN_MS = 3000;

export type StartLongJobParams = {
  title: string;
  acknowledgeWarnings: boolean;
  excludePages: number[];
  restart: boolean;
  questionsPerCheck: number;
  passingScoreCheck?: number;
  passingScoreGate?: number | null;
  examMode?: 'auto' | 'practice' | 'gate';
  maxAttempts?: number | null;
};

export function useAsyncGenerationJob({
  extractionId,
  jobKind = 'course',
  onCompleted,
  onConceptTreeCompleted,
  onStopped,
}: {
  extractionId: string;
  jobKind?: 'course' | 'concept_tree';
  onCompleted?: (draft: Draft) => void;
  onConceptTreeCompleted?: (tree: ConceptTree) => void;
  onStopped: (job: GenerationJobStatus) => void;
}) {
  const [activeJob, setActiveJob] = useState<GenerationJobStatus | null>(null);
  const [rehydrating, setRehydrating] = useState<boolean>(() =>
    Boolean(getTrackedGenerationJob(extractionId, jobKind)),
  );
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const aliveRef = useRef(true);
  const onCompletedRef = useRef(onCompleted);
  const onConceptTreeCompletedRef = useRef(onConceptTreeCompleted);
  const onStoppedRef = useRef(onStopped);
  onCompletedRef.current = onCompleted;
  onConceptTreeCompletedRef.current = onConceptTreeCompleted;
  onStoppedRef.current = onStopped;

  const clearTimer = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const deliverCompleted = useCallback(
    async (status: GenerationJobStatus) => {
      untrackGenerationJob(extractionId, jobKind, status.jobId);
      if (isGenerationJobDelivered(status.jobId)) return;
      if (jobKind === 'concept_tree') {
        if (status.conceptTree && onConceptTreeCompletedRef.current) {
          markGenerationJobDelivered(status.jobId);
          onConceptTreeCompletedRef.current(status.conceptTree);
        }
        return;
      }
      const draft = status.draft ?? (status.draftId ? await recoverDraft(status.draftId) : null);
      if (aliveRef.current && draft && onCompletedRef.current && !isGenerationJobDelivered(status.jobId)) {
        markGenerationJobDelivered(status.jobId);
        onCompletedRef.current(draft);
      }
    },
    [extractionId, jobKind],
  );

  const scheduleNextPoll = useCallback(
    (job: GenerationJobStatus, pollFn: (id: string) => Promise<void>) => {
      const waitMs =
        job.status === 'waiting_retry' && job.resumeAt
          ? Math.max(POLL_WAITING_MIN_MS, secondiAttesaResidui(job.resumeAt) * 1000)
          : POLL_RUNNING_MS;
      clearTimer();
      timerRef.current = setTimeout(() => {
        void pollFn(job.jobId);
      }, waitMs);
    },
    [clearTimer],
  );

  const pollJob = useCallback(
    async (jobId: string) => {
      if (!aliveRef.current) return;
      try {
        const status = await getGenerationJob(jobId);
        if (!aliveRef.current) return;
        if (status.status === 'completed') {
          clearTimer();
          setActiveJob(null);
          await deliverCompleted(status);
          return;
        }
        if (status.status === 'failed' || status.status === 'cancelled') {
          clearTimer();
          setActiveJob(null);
          untrackGenerationJob(extractionId, jobKind, jobId);
          onStoppedRef.current(status);
          return;
        }
        trackGenerationJob(extractionId, jobKind, status.jobId);
        setActiveJob(status);
        scheduleNextPoll(status, pollJob);
      } catch (err) {
        if (!aliveRef.current) return;
        const status =
          err instanceof GenerationJobHttpError
            ? err.status
            : typeof (err as { status?: unknown })?.status === 'number'
              ? ((err as { status: number }).status)
              : null;
        if (status === 404) {
          clearTimer();
          setActiveJob(null);
          untrackGenerationJob(extractionId, jobKind, jobId);
          onStoppedRef.current({
            jobId,
            jobKind,
            extractionId,
            status: 'failed',
            progress: { completed: 0, total: 0 },
            savedChunks: 0,
            error: {
              code: 'JOB_NOT_FOUND',
              message:
                'La generazione non è più presente sul server. Puoi avviarla di nuovo dai blocchi salvati.',
            },
          });
          return;
        }
        clearTimer();
        timerRef.current = setTimeout(() => {
          void pollJob(jobId);
        }, POLL_WAITING_MIN_MS);
      }
    },
    [clearTimer, deliverCompleted, extractionId, jobKind, scheduleNextPoll],
  );

  const attachJob = useCallback(
    (job: GenerationJobStatus) => {
      if (job.status === 'completed') {
        setActiveJob(null);
        void deliverCompleted(job);
        return;
      }
      if (job.status === 'failed' || job.status === 'cancelled') {
        setActiveJob(null);
        untrackGenerationJob(extractionId, jobKind, job.jobId);
        onStoppedRef.current(job);
        return;
      }
      trackGenerationJob(extractionId, jobKind, job.jobId);
      setActiveJob(job);
      if (job.status === 'waiting_retry' && job.resumeAt) {
        scheduleNextPoll(job, pollJob);
        return;
      }
      clearTimer();
      timerRef.current = setTimeout(() => {
        void pollJob(job.jobId);
      }, 600);
    },
    [clearTimer, deliverCompleted, extractionId, jobKind, pollJob, scheduleNextPoll],
  );

  const startLongJob = useCallback(
    async (params: StartLongJobParams) => {
      if (typeof startGenerationJob !== 'function') return null;
      const job = await startGenerationJob(
        extractionId,
        params.title,
        params.acknowledgeWarnings,
        params.excludePages,
        params.restart,
        params.questionsPerCheck,
        params.passingScoreCheck,
        params.passingScoreGate,
        params.examMode,
        params.maxAttempts,
      );
      if (job?.jobId) trackGenerationJob(extractionId, jobKind, job.jobId);
      if (aliveRef.current && job) attachJob(job);
      return job;
    },
    [extractionId, jobKind, attachJob],
  );

  const startConceptJob = useCallback(
    async (excludePages: number[] = []) => {
      if (typeof startConceptTreeJob !== 'function') return null;
      const job = await startConceptTreeJob(extractionId, excludePages);
      if (job?.jobId) trackGenerationJob(extractionId, jobKind, job.jobId);
      if (aliveRef.current && job) attachJob(job);
      return job;
    },
    [extractionId, jobKind, attachJob],
  );

  const cancelJob = useCallback(async () => {
    const jid = activeJob?.jobId ?? getTrackedGenerationJob(extractionId, jobKind);
    clearTimer();
    setActiveJob(null);
    untrackGenerationJob(extractionId, jobKind);
    if (jid && typeof cancelGenerationJob === 'function') await cancelGenerationJob(jid);
  }, [activeJob?.jobId, clearTimer, extractionId, jobKind]);

  useEffect(() => {
    aliveRef.current = true;
    const trackedId = getTrackedGenerationJob(extractionId, jobKind);
    setRehydrating(Boolean(trackedId));

    void (async () => {
      try {
        if (typeof getActiveGenerationJob === 'function') {
          const active = await getActiveGenerationJob(extractionId, jobKind);
          if (!aliveRef.current) return;
          if (active) {
            attachJob(active);
            return;
          }
        }
        if (trackedId && !isGenerationJobDelivered(trackedId) && typeof getGenerationJob === 'function') {
          try {
            const status = await getGenerationJob(trackedId);
            if (!aliveRef.current) return;
            attachJob(status);
          } catch (err) {
            const code =
              err instanceof GenerationJobHttpError
                ? err.status
                : typeof (err as { status?: unknown })?.status === 'number'
                  ? ((err as { status: number }).status)
                  : null;
            if (code === 404) untrackGenerationJob(extractionId, jobKind, trackedId);
          }
        }
      } finally {
        if (aliveRef.current) setRehydrating(false);
      }
    })();

    return () => {
      aliveRef.current = false;
      clearTimer();
    };
  }, [extractionId, jobKind, attachJob, clearTimer]);

  return { activeJob, rehydrating, startLongJob, startConceptJob, cancelJob };
}
