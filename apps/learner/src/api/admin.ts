import { authedFetch } from './account';
import { apiErrorMessage } from './errors';
import { apiUrl } from './documents';

export type AdminManagedPlan = 'base' | 'pro' | 'ultra';
export type AdminRoleSource = 'environment' | 'console' | null;
export type AdminAccountStatus = 'active' | 'inactive' | 'deleted';

export interface AdminUserSummary {
  user_id: string;
  email: string | null;
  nome_visualizzato: string | null;
  piano: string | null;
  account_status?: AdminAccountStatus;
  is_admin?: boolean;
  admin_source?: AdminRoleSource;
  admin_revocable?: boolean;
  admin_granted_by?: string | null;
  admin_granted_at?: string | null;
  registrato_il: string | null;
  eliminato_il?: string | null;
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
    users_deleted_count?: number;
    users_total_definition?: string;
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

export interface AdminInviteHistoryItem {
  invito_id?: string | null;
  invitante_user_id?: string | null;
  invitato_user_id?: string | null;
  email_invitata_norm?: string | null;
  codice_referral?: string | null;
  canale?: string | null;
  stato?: string | null;
  email_stato?: string | null;
  creato_il?: string | null;
  scade_il?: string | null;
  registrato_il?: string | null;
  invitato_email?: string | null;
  invitato_nome?: string | null;
  invitante_email?: string | null;
  invitante_nome?: string | null;
  referral_accreditato?: boolean;
  referral_esito?: string | null;
  referral_accreditato_il?: string | null;
  referral_log_creato_il?: string | null;
  referral_segnali?: string[];
}

export interface AdminReferralCreditItem {
  invitato_user_id: string;
  invitante_user_id: string;
  codice: string;
  creato_il: string;
  invitato_email?: string | null;
  invitato_nome?: string | null;
  invitante_email?: string | null;
  invitante_nome?: string | null;
}

export interface AdminUserHistory {
  user: AdminUserSummary;
  is_deleted_tombstone?: boolean;
  deletion_job?: Record<string, unknown> | null;
  registrations: Array<Record<string, unknown>>;
  plan_history: Array<Record<string, unknown>>;
  admin_audit?: Array<Record<string, unknown>>;
  transactions: Array<Record<string, unknown>>;
  invites_sent: AdminInviteHistoryItem[];
  invites_received: AdminInviteHistoryItem[];
  referral_credits_sent?: AdminReferralCreditItem[];
  referral_credits_received?: AdminReferralCreditItem[];
  duels: Array<Record<string, unknown>>;
  gamification: Array<Record<string, unknown>>;
  documents: AdminDocumentItem[];
}

export interface AdminPlanChangeResult {
  changed: boolean;
  user_id: string;
  piano_precedente: AdminManagedPlan;
  piano_nuovo: AdminManagedPlan;
  motivo: string;
  attore_email: string;
  aggiornato_il: string;
}

export interface AdminRoleUpdateResult {
  changed: boolean;
  user_id: string;
  is_admin: boolean;
  admin_source: AdminRoleSource;
  admin_revocable: boolean;
  admin_granted_by: string | null;
  admin_granted_at: string | null;
}

export interface AdminDeleteUserResult {
  deleted: boolean;
  idempotent: boolean;
  user_id: string;
  job: Record<string, unknown>;
}

async function readAdmin<T>(path: string, fallback: string): Promise<T> {
  const response = await authedFetch(path);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(apiErrorMessage(data, fallback));
  return data as T;
}

async function mutateAdmin<T>(
  path: string,
  method: 'PATCH' | 'DELETE',
  body: Record<string, unknown>,
  fallback: string,
): Promise<T> {
  const response = await authedFetch(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(apiErrorMessage(data, fallback));
  return data as T;
}

export function getAdminDashboard(q = ''): Promise<AdminDashboardData> {
  const suffix = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : '';
  return readAdmin<AdminDashboardData>(
    `/admin/dashboard${suffix}`,
    'Impossibile caricare il pannello amministratore.',
  );
}

export function getAdminUserHistory(userId: string): Promise<AdminUserHistory> {
  return readAdmin<AdminUserHistory>(
    `/admin/users/${encodeURIComponent(userId)}`,
    'Impossibile caricare lo storico utente.',
  );
}

export function updateAdminUserPlan(
  userId: string,
  piano: AdminManagedPlan,
): Promise<AdminPlanChangeResult> {
  if (!['base', 'pro', 'ultra'].includes(piano)) {
    return Promise.reject(new Error('Piano non valido.'));
  }
  return mutateAdmin<AdminPlanChangeResult>(
    `/admin/users/${encodeURIComponent(userId)}/plan`,
    'PATCH',
    { piano },
    'Impossibile aggiornare il piano utente.',
  );
}

export function updateAdminUserRole(
  userId: string,
  isAdmin: boolean,
): Promise<AdminRoleUpdateResult> {
  return mutateAdmin<AdminRoleUpdateResult>(
    `/admin/users/${encodeURIComponent(userId)}/admin-role`,
    'PATCH',
    { is_admin: isAdmin },
    isAdmin
      ? 'Impossibile promuovere l’utente ad amministratore.'
      : 'Impossibile revocare il ruolo amministratore.',
  );
}

export function deleteAdminUser(
  userId: string,
  confirmEmail: string,
): Promise<AdminDeleteUserResult> {
  return mutateAdmin<AdminDeleteUserResult>(
    `/admin/users/${encodeURIComponent(userId)}`,
    'DELETE',
    { confirm_email: confirmEmail.trim() },
    'Impossibile eliminare definitivamente l’account utente.',
  );
}

export interface StorageLegacyConfigCheck {
  data_dir_label: string;
  data_dir_exists: boolean;
  storage_backend: string;
  bucket: string;
  service_role_configured: boolean;
  database_url_configured: boolean;
  inventory_module_available: boolean;
  ready: boolean;
  reasons: string[];
  read_only: boolean;
  migration_executed: boolean;
}

export interface StorageLegacyInventoryReport {
  status: 'NOT_NEEDED' | 'READY_FOR_BACKUP' | 'ATTENTION_REQUIRED';
  inventoried_at: string;
  app_version: string;
  counts: {
    LOCAL_ONLY: number;
    MATCH: number;
    REMOTE_ONLY: number;
    CONFLICT: number;
  };
  local_only_total_bytes: number;
  anomalies_count: number;
  anomalies_by_type: Record<string, number>;
  read_only: boolean;
  migration_executed: boolean;
}

export interface AdminEmailStatus {
  provider: string;
  config_complete: boolean;
  connectivity_verified?: boolean;
  operational: boolean;
  missing_env_vars: string[];
  last_error: string | null;
  outbox_counts: {
    pending: number;
    retry_wait: number;
    failed: number;
    sent: number;
  };
  historical_blocked_count?: number;
  historical_queue_auto_resend: boolean;
}

export function getAdminEmailStatus(): Promise<AdminEmailStatus> {
  return readAdmin<AdminEmailStatus>(
    '/admin/email-status',
    'Impossibile verificare lo stato operativo del servizio email.',
  );
}

export function getStorageLegacyConfigCheck(): Promise<StorageLegacyConfigCheck> {
  return readAdmin<StorageLegacyConfigCheck>(
    '/admin/storage-legacy/config-check',
    'Impossibile verificare la configurazione storage legacy.',
  );
}

export function getStorageLegacyInventory(): Promise<StorageLegacyInventoryReport> {
  return readAdmin<StorageLegacyInventoryReport>(
    '/admin/storage-legacy/inventory',
    'Impossibile eseguire l’inventario read-only dello storage legacy.',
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
