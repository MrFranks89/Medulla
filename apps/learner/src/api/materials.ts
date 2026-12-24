import type { QuotaMensileStato } from '@formazione/contracts';
import { authedFetch } from './account';
import { apiErrorMessage } from './errors';
import type { Document, Extraction } from './documents';

export interface AccountMaterialItem {
  documentId: string | null;
  extractionId: string | null;
  courseId: string | null;
  name: string;
  kind: string;
  pageCount?: number | null;
  status: 'uploaded' | 'extracted' | 'draft' | 'published';
  createdAt?: string | null;
  updatedAt?: string | null;
  canDelete: boolean;
  canReopen: boolean;
}

export interface AccountMaterialsResponse {
  materials: AccountMaterialItem[];
  quota: QuotaMensileStato | null;
  total?: number;
  limit?: number;
  offset?: number;
  hasMore?: boolean;
  nextOffset?: number | null;
}

export interface MaterialsQueryOptions {
  q?: string;
  kind?: string;
  status?: string;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export async function getAccountMaterials(
  opts: MaterialsQueryOptions = {},
): Promise<AccountMaterialsResponse> {
  const params = new URLSearchParams();
  if (opts.q?.trim()) params.set('q', opts.q.trim());
  if (opts.kind?.trim()) params.set('kind', opts.kind.trim());
  if (opts.status?.trim()) params.set('status', opts.status.trim());
  if (typeof opts.limit === 'number') params.set('limit', String(opts.limit));
  if (typeof opts.offset === 'number') params.set('offset', String(opts.offset));
  const qs = params.toString();
  const r = await authedFetch(`/account/materials${qs ? `?${qs}` : ''}`, {
    method: 'GET',
    signal: opts.signal,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile caricare i tuoi materiali.'));
  }
  const materials = Array.isArray(data?.materials) ? (data.materials as AccountMaterialItem[]) : [];
  return {
    materials,
    quota: (data?.quota as QuotaMensileStato | null) ?? null,
    total: typeof data?.total === 'number' ? data.total : materials.length,
    limit: typeof data?.limit === 'number' ? data.limit : 20,
    offset: typeof data?.offset === 'number' ? data.offset : 0,
    hasMore: Boolean(data?.hasMore),
    nextOffset: typeof data?.nextOffset === 'number' ? data.nextOffset : null,
  };
}

export async function getDocumentById(id: string): Promise<Document> {
  const r = await authedFetch(`/documents/${encodeURIComponent(id)}`, { method: 'GET' });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Documento non più disponibile.'));
  }
  return data as Document;
}

export async function getExtractionById(id: string): Promise<Extraction> {
  const r = await authedFetch(`/extractions/${encodeURIComponent(id)}`, { method: 'GET' });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Estrazione non più disponibile.'));
  }
  return data as Extraction;
}
