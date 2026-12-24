import { authedFetch } from './account';
import { apiErrorMessage } from './errors';
import { apiUrl } from './documents';

export interface AdminUserSummary {
  user_id: string;
  email: string | null;
  nome_visualizzato: string | null;
  piano: string;
  registrato_il: string | null;
  ultimo_accesso_il: string | null;
  attivo_30_giorni: boolean;
  documents_count: number;
  courses_count: number;
  duels_count: number;
  gamification_count: number;
  gaming_count: number;
}

export interface AdminDashboardData {
  stats: {
    users_total: number;
    active_users_30d: number;
    courses_generated: number;
    gaming_developed: number;
    documents_uploaded: number;
    duels_total: number;
    active_definition: string;
    gaming_definition: string;
  };
  users: AdminUserSummary[];
  total: number;
  hasMore: boolean;
}

export interface AdminDocumentItem {
  documentId: string;
  extractionId: string | null;
  courseId: string | null;
  name: string;
  kind: string;
  pageCount?: number | null;
  status: string;
  createdAt?: string | null;
  updatedAt?: string | null;
  canViewSource: boolean;
  sourceUrl: string;
}

export interface AdminUserHistory {
  user: AdminUserSummary;
  registrations: Array<Record<string, unknown>>;
  plan_history: Array<Record<string, unknown>>;
  transactions: Array<Record<string, unknown>>;
  invites_sent: Array<Record<string, unknown>>;
  invites_received: Array<Record<string, unknown>>;
  duels: Array<Record<string, unknown>>;
  gamification: Array<Record<string, unknown>>;
  documents: AdminDocumentItem[];
}

async function readAdmin<T>(path: string, fallback: string): Promise<T> {
  const response = await authedFetch(path);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(apiErrorMessage(data, fallback));
  return data as T;
}

export function getAdminDashboard(q = ''): Promise<AdminDashboardData> {
  const suffix = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : '';
  return readAdmin<AdminDashboardData>(`/admin/dashboard${suffix}`, 'Impossibile caricare il pannello amministratore.');
}

export function getAdminUserHistory(userId: string): Promise<AdminUserHistory> {
  return readAdmin<AdminUserHistory>(
    `/admin/users/${encodeURIComponent(userId)}`,
    'Impossibile caricare lo storico utente.',
  );
}

export async function downloadAdminDocument(item: AdminDocumentItem): Promise<Blob> {
  const response = await authedFetch(`${apiUrl}${item.sourceUrl}`);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(apiErrorMessage(data, 'Impossibile aprire il documento.'));
  }
  return response.blob();
}
