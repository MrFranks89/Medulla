import { onAuthLogout } from '../api/account';

export type TrackedJobKind = 'course' | 'concept_tree';

const trackedJobIds = new Map<string, string>();
const deliveredJobIds = new Set<string>();

function keyOf(extractionId: string, jobKind: TrackedJobKind): string {
  return `${extractionId}:${jobKind}`;
}

export function trackGenerationJob(
  extractionId: string,
  jobKind: TrackedJobKind,
  jobId: string,
): void {
  if (!extractionId || !jobId) return;
  trackedJobIds.set(keyOf(extractionId, jobKind), jobId);
}

export function getTrackedGenerationJob(
  extractionId: string,
  jobKind: TrackedJobKind,
): string | null {
  return trackedJobIds.get(keyOf(extractionId, jobKind)) ?? null;
}

export function untrackGenerationJob(
  extractionId: string,
  jobKind: TrackedJobKind,
  expectedJobId?: string,
): void {
  const k = keyOf(extractionId, jobKind);
  if (expectedJobId && trackedJobIds.get(k) !== expectedJobId) return;
  trackedJobIds.delete(k);
}

export function isGenerationJobDelivered(jobId: string): boolean {
  return deliveredJobIds.has(jobId);
}

export function markGenerationJobDelivered(jobId: string): void {
  if (!jobId) return;
  deliveredJobIds.add(jobId);
}

export function clearAllTrackedGenerationJobs(): void {
  trackedJobIds.clear();
  deliveredJobIds.clear();
}

if (typeof onAuthLogout === 'function') {
  onAuthLogout(() => {
    clearAllTrackedGenerationJobs();
  });
}
