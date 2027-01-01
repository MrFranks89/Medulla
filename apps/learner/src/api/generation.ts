import { CourseSchema, type ConceptTree, type Course } from '@formazione/contracts';
import { corsoDaLeggere } from '../state/lettura';
import { apiUrl } from './documents';
import { authedFetch } from './account';
import {
  ErroreGenerazione,
  apiErrorCode,
  apiErrorMessage,
  attesaRipresa,
  blocchiSalvati,
} from './errors';
import { corpoGenerazione, percorsoPreventivo } from '../state/generazione';
export type GenerationConfig = {
  configured: boolean;
  provider: string;
  missing: string[];
  invalid?: string[];
  spending?: {
    maxUsdPerCourse?: string;
    budgetUsd?: string;
    spentUsd: string;
    reservedUsd?: string;
    remainingUsd?: string;
    error?: { code: string; message: string };
  };
};
export type GenerationEstimate = {
  available: boolean;
  allowed: boolean;
  provider?: string;
  model?: string;
  // chunks: blocchi da generare (gli unici nel costo); savedChunks: salvati da una generazione
  // interrotta, riusati senza pagarli; totalChunks: tutti (ripresa_generazione.py).
  chunks?: number;
  savedChunks?: number;
  totalChunks?: number;
  isLongJob?: boolean;
  maxCalls?: number;
  retryAfterSeconds?: number;
  resumeAt?: string;
  maxCostUsd?: string;
  upperBoundUsd?: string;
  // Contatore token e confronto costi del pannello di sviluppo (6 riquadri, spesa_generazione.py).
  tokens?: { input: number; output: number; total: number };
  modelCosts?: { label: string; provider: string; model: string; costUsd: string; free: boolean }[];
  refusal?: { code: string; message: string; reason?: string };
  unreadPages?: number[];
  excludedPages?: number[];
};
// warnings ed excludedPages: avvisi della bozza ed esclusione delle pagine decisa dall'utente (esclusione_pagine.py).
export type DraftUsage = {
  inputTokens: number | null;
  outputTokens: number | null;
  cachedInputTokens?: number | null;
  callCount?: number;
};
// warnings ed excludedPages: avvisi della bozza ed esclusione delle pagine decisa dall'utente (esclusione_pagine.py).
export type Draft = {
  id: string;
  revision?: number;
  status: 'draft' | 'published';
  course: Course;
  warnings?: string[];
  excludedPages?: number[];
  usage?: DraftUsage;
  publishable?: boolean;
  qualityIssues?: string[];
};
export async function generationConfig(): Promise<GenerationConfig> {
  const r = await authedFetch('/generation/config');
  if (!r.ok) throw new Error('Configurazione AI non disponibile.');
  return r.json();
}
export async function generationEstimate(
  id: string,
  escluse: number[] = [],
): Promise<GenerationEstimate> {
  const r = await authedFetch(percorsoPreventivo(id, escluse));
  const result = await r.json();
  if (!r.ok) throw new Error(apiErrorMessage(result, 'Preventivo non disponibile.'));
  return result;
}
export async function generateDraft(
  id: string,
  title: string,
  acknowledgeWarnings: boolean,
  escluse: number[] = [],
  ricomincia = false,
  questionsPerCheck = 2,
  passingScoreCheck?: number,
  passingScoreGate?: number | null,
  signal?: AbortSignal,
  examMode?: 'auto' | 'practice' | 'gate',
  maxAttempts?: number | null,
): Promise<Draft> {
  const response = await authedFetch(`/extractions/${id}/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(
      corpoGenerazione(
        title,
        acknowledgeWarnings,
        escluse,
        ricomincia,
        questionsPerCheck,
        passingScoreCheck,
        passingScoreGate,
        examMode,
        maxAttempts,
      ),
    ),
    signal,
  });
  const result = await response.json();
  // Blocco fallito: il server dice quanti blocchi ha salvato per la ripresa (savedChunks, totalChunks).
  if (!response.ok)
    throw new ErroreGenerazione(
      apiErrorMessage(result, 'Generazione non riuscita.'),
      blocchiSalvati(result),
      apiErrorCode(result),
      attesaRipresa(result),
    );
  // Generazione: la bozza appena scritta dalla pipeline deve rispettare anche le regole di qualità.
  return { ...result, course: CourseSchema.parse(result.course) };
}

export type GenerationJobStatus = {
  jobId: string;
  jobKind?: 'course' | 'concept_tree';
  extractionId: string;
  status: 'queued' | 'running' | 'waiting_retry' | 'completed' | 'failed' | 'cancelled';
  progress: { completed: number; total: number };
  savedChunks: number;
  draftId?: string | null;
  retryAfterSeconds?: number;
  resumeAt?: string;
  error?: { code: string; message: string };
  draft?: Draft;
  conceptTree?: ConceptTree;
};

export async function startGenerationJob(
  id: string,
  title: string,
  acknowledgeWarnings: boolean,
  escluse: number[] = [],
  ricomincia = false,
  questionsPerCheck = 2,
  passingScoreCheck?: number,
  passingScoreGate?: number | null,
  examMode?: 'auto' | 'practice' | 'gate',
  maxAttempts?: number | null,
): Promise<GenerationJobStatus> {
  const response = await authedFetch(`/extractions/${id}/generate-jobs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(
      corpoGenerazione(
        title,
        acknowledgeWarnings,
        escluse,
        ricomincia,
        questionsPerCheck,
        passingScoreCheck,
        passingScoreGate,
        examMode,
        maxAttempts,
      ),
    ),
  });
  const result = await response.json();
  if (!response.ok) {
    throw new ErroreGenerazione(
      apiErrorMessage(result, 'Avvio generazione non riuscito.'),
      blocchiSalvati(result),
      apiErrorCode(result),
      attesaRipresa(result),
    );
  }
  return result as GenerationJobStatus;
}

export class GenerationJobHttpError extends Error {
  readonly status: number;
  readonly code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = 'GenerationJobHttpError';
    this.status = status;
    this.code = code;
  }
}

export async function getGenerationJob(jobId: string): Promise<GenerationJobStatus> {
  const response = await authedFetch(`/generation/jobs/${jobId}`);
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new GenerationJobHttpError(
      apiErrorMessage(result, 'Stato generazione non disponibile.'),
      response.status,
      apiErrorCode(result) ?? undefined,
    );
  }
  const parsed = result as GenerationJobStatus & { conceptTree?: RawConceptTree };
  if (parsed.draft?.course) {
    parsed.draft = { ...parsed.draft, course: CourseSchema.parse(parsed.draft.course) };
  }
  if (parsed.conceptTree) {
    parsed.conceptTree = normalizeConceptTree(parsed.conceptTree, parsed.extractionId);
  }
  return parsed as GenerationJobStatus;
}

export async function startConceptTreeJob(
  extractionId: string,
  excludePages: number[] = [],
): Promise<GenerationJobStatus> {
  let response: Response;
  try {
    response = await authedFetch(`/extractions/${extractionId}/concept-tree-jobs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ excludePages }),
    });
  } catch {
    throw new Error(
      `Server non raggiungibile (${apiUrl}). Avvia l’API o configura EXPO_PUBLIC_API_URL.`,
    );
  }
  const result = await response.json();
  if (!response.ok) {
    throw new ErroreGenerazione(
      apiErrorMessage(result, 'Generazione della mappa concettuale non riuscita.'),
      blocchiSalvati(result),
      apiErrorCode(result),
      attesaRipresa(result),
    );
  }
  return result as GenerationJobStatus;
}

export async function getActiveGenerationJob(
  extractionId: string,
  jobKind: 'course' | 'concept_tree' = 'course',
): Promise<GenerationJobStatus | null> {
  try {
    const response = await authedFetch(`/extractions/${extractionId}/active-job?jobKind=${jobKind}`);
    if (!response.ok) return null;
    const data = await response.json();
    return data?.active && data?.job ? (data.job as GenerationJobStatus) : null;
  } catch {
    return null;
  }
}

export async function cancelGenerationJob(jobId: string): Promise<void> {
  try {
    await authedFetch(`/generation/jobs/${jobId}/cancel`, { method: 'POST' });
  } catch {
    // Meglio sforzo: l'interruzione locale libera comunque la UI.
  }
}
export async function draftRequest(path: string, method = 'GET', body?: unknown): Promise<Draft> {
  const response = await authedFetch(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(apiErrorMessage(result, 'Operazione non riuscita.'));
  return { ...result, course: corsoDaLeggere(result.course) };
}
export async function recoverDraft(id: string): Promise<Draft> {
  const response = await authedFetch(`/courses/${id}`);
  if (response.status === 404) return draftRequest(`/drafts/${id}`);
  const result = await response.json();
  if (!response.ok) throw new Error(apiErrorMessage(result, 'Corso non recuperabile.'));
  return { ...result, course: corsoDaLeggere(result.course) };
}

type RawConceptTree = {
  schemaVersion?: number;
  id?: string;
  documentId?: string;
  rootTitle: string;
  summary?: string;
  treeHash?: string;
  complete?: boolean;
  warnings?: string[];
  branches: {
    id?: string;
    title: string;
    description?: string;
    originBlocks?: string[];
    nodes: {
      id?: string;
      title: string;
      summary: string;
      sourceRefs: string[];
      originBlocks?: string[];
      keyTerms?: string[];
    }[];
  }[];
};

/** Pulsante «Interrompi»: ferma davvero il ciclo a blocchi sul server (generation/cancellazione.py). */
export async function cancelGeneration(id: string): Promise<void> {
  try {
    await authedFetch(`/extractions/${id}/generation/cancel`, { method: 'POST' });
  } catch {
    // Meglio sforzo: l'abort locale libera comunque l'app.
  }
}

export async function cancelConceptTree(id: string): Promise<void> {
  try {
    await authedFetch(`/extractions/${id}/concept-tree/cancel`, { method: 'POST' });
  } catch {
    // Meglio sforzo, come sopra.
  }
}

function normalizeConceptTree(raw: RawConceptTree, extractionId: string): ConceptTree {
  return {
    schemaVersion: 1,
    id: raw.id || `tree-${extractionId}`,
    ...(raw.documentId ? { documentId: raw.documentId } : {}),
    rootTitle: raw.rootTitle,
    ...(raw.summary ? { summary: raw.summary } : {}),
    ...(raw.treeHash ? { treeHash: raw.treeHash } : {}),
    ...(typeof raw.complete === 'boolean' ? { complete: raw.complete } : {}),
    ...(raw.warnings ? { warnings: raw.warnings } : {}),
    branches: (raw.branches ?? []).map((branch, branchIdx) => ({
      id: branch.id || `branch-${branchIdx + 1}`,
      title: branch.title,
      ...(branch.description ? { description: branch.description } : {}),
      ...(branch.originBlocks ? { originBlocks: branch.originBlocks } : {}),
      nodes: (branch.nodes ?? []).map((node, nodeIdx) => ({
        id: node.id || `node-${branchIdx + 1}-${nodeIdx + 1}`,
        title: node.title,
        summary: node.summary,
        sourceRefs: node.sourceRefs ?? [],
        ...(node.originBlocks ? { originBlocks: node.originBlocks } : {}),
        ...(node.keyTerms ? { keyTerms: node.keyTerms } : {}),
      })),
    })),
  };
}

export async function fetchConceptTree(
  extractionId: string,
  excludePages: number[] = [],
  signal?: AbortSignal,
): Promise<ConceptTree> {
  let response: Response;
  try {
    response = await authedFetch(`/extractions/${extractionId}/concept-tree`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ excludePages }),
      signal,
    });
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new Error(
      `Server non raggiungibile (${apiUrl}). Avvia l’API o configura EXPO_PUBLIC_API_URL.`,
    );
  }
  const result = await response.json();
  if (!response.ok) {
    throw new Error(apiErrorMessage(result, 'Generazione della mappa concettuale non riuscita.'));
  }
  return normalizeConceptTree(result as RawConceptTree, extractionId);
}
