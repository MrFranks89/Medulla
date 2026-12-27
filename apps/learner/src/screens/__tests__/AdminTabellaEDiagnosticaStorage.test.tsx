import React from 'react';
import { beforeEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';

import { AdminDashboard } from '../../components/admin/AdminDashboard';
import { AdminUsersTable } from '../../components/admin/AdminUsersTable';
import { AdminStorageLegacyPanel } from '../../components/admin/AdminStorageLegacyPanel';

const mockGetAdminDashboard = jest.fn<() => Promise<any>>();
const mockGetAdminUserHistory = jest.fn<(uid: string) => Promise<any>>();
const mockGetConfigCheck = jest.fn<() => Promise<any>>();
const mockGetInventory = jest.fn<() => Promise<any>>();

jest.mock('../../api/admin', () => ({
  getAdminDashboard: () => mockGetAdminDashboard(),
  getAdminUserHistory: (uid: string) => mockGetAdminUserHistory(uid),
  getStorageLegacyConfigCheck: () => mockGetConfigCheck(),
  getStorageLegacyInventory: () => mockGetInventory(),
  updateAdminUserPlan: jest.fn(),
  updateAdminUserRole: jest.fn(),
  deleteAdminUser: jest.fn(),
  downloadAdminDocument: jest.fn(),
}));

function readText(r: ReactTestRenderer.ReactTestRenderer): string {
  return r.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

const sampleUsers = [
  {
    user_id: 'u-1',
    email: 'attivo@medulla.test',
    nome_visualizzato: 'Attivo',
    piano: 'pro',
    account_status: 'active' as const,
    is_admin: true,
    admin_source: 'environment' as const,
    registrato_il: '2026-12-10T10:00:00Z',
    ultimo_accesso_il: '2026-12-26T10:00:00Z',
    attivo_30_giorni: true,
    documents_count: 3,
    courses_count: 2,
    duels_count: 1,
    gamification_count: 1,
    gaming_count: 2,
  },
  {
    user_id: 'u-2',
    email: 'inattivo@medulla.test',
    nome_visualizzato: 'Inattivo',
    piano: 'base',
    account_status: 'inactive' as const,
    is_admin: true,
    admin_source: 'console' as const,
    registrato_il: '2026-10-01T10:00:00Z',
    ultimo_accesso_il: null,
    attivo_30_giorni: false,
    documents_count: 1,
    courses_count: 0,
    duels_count: 0,
    gamification_count: 0,
    gaming_count: 0,
  },
  {
    user_id: 'u-3',
    email: 'cancellato@medulla.test',
    nome_visualizzato: null,
    piano: null,
    account_status: 'deleted' as const,
    registrato_il: null,
    eliminato_il: '2026-12-20T12:00:00Z',
    ultimo_accesso_il: null,
    attivo_30_giorni: false,
    documents_count: 0,
    courses_count: 0,
    duels_count: 0,
    gamification_count: 0,
    gaming_count: 0,
  },
];

describe('Parte A e Parte C UI: Tabella Utenti Admin e Diagnostica Storage Legacy', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockGetAdminDashboard.mockResolvedValue({
      stats: {
        users_total: 3,
        users_deleted_count: 1,
        active_users_30d: 1,
        courses_generated: 2,
        gaming_developed: 2,
        documents_uploaded: 4,
        duels_total: 1,
        active_definition: '30g',
        gaming_definition: 'gaming',
      },
      users: sampleUsers,
      total: 3,
      hasMore: false,
    });
  });

  test('AdminUsersTable mostra 5 colonne compatte, origine admin e contatori unificati', () => {
    const onSelect = jest.fn();
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(<AdminUsersTable users={sampleUsers} onSelectUser={onSelect} />);
    });
    const txt = readText(r);
    const cols = [
      'Mail registrazione',
      'Data',
      'Tipo',
      'Stato',
      'Doc/Corsi/Game',
    ];
    let lastIdx = -1;
    for (const col of cols) {
      const idx = txt.indexOf(col);
      expect(idx).toBeGreaterThan(lastIdx);
      lastIdx = idx;
    }
    expect(txt).toContain('attivo@medulla.test');
    expect(txt).toContain('Pro');
    expect(txt).toContain('Attivo');
    expect(txt).toContain('Non attivo');
    expect(txt).toContain('Cancellato');
    expect(txt).toContain('3/2/2');
    expect(txt).toContain('1/0/0');
    expect(txt).toContain('0/0/0');
    expect(txt).toContain('Amministratore (root)');
    expect(txt).toContain('Amministratore (console)');
    expect(txt).toContain('—');

    const rowBtn = r.root.findByProps({ accessibilityLabel: 'Apri storico attivo@medulla.test' });
    act(() => {
      rowBtn.props.onPress();
    });
    expect(onSelect).toHaveBeenCalledWith(sampleUsers[0]);
  });

  test('click su riga cancellata in AdminDashboard apre dettaglio tombstone senza Gestione account', async () => {
    mockGetAdminUserHistory.mockResolvedValue({
      user: sampleUsers[2],
      is_deleted_tombstone: true,
      deletion_job: { stato: 'completed', completato_il: '2026-12-20T12:00:00Z' },
      registrations: [],
      plan_history: [],
      admin_audit: [],
      transactions: [],
      invites_sent: [],
      invites_received: [],
      duels: [],
      gamification: [],
      documents: [],
    });

    let r!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      r = ReactTestRenderer.create(<AdminDashboard />);
      await Promise.resolve();
    });
    await act(async () => {
      r.root.findByProps({ accessibilityLabel: 'Apri storico cancellato@medulla.test' }).props.onPress();
      await Promise.resolve();
    });
    const txt = readText(r);
    expect(txt).toContain('Account cancellato definitivamente');
    expect(txt).not.toContain('Gestione account');
    expect(txt).not.toContain('Elimina utente');
  });

  test('AdminStorageLegacyPanel esegue config-check e inventario read-only senza migrazioni', async () => {
    mockGetConfigCheck.mockResolvedValue({
      data_dir_label: 'data',
      data_dir_exists: true,
      storage_backend: 'supabase',
      bucket: 'medulla-storage',
      service_role_configured: true,
      database_url_configured: true,
      inventory_module_available: true,
      ready: true,
      reasons: [],
      read_only: true,
      migration_executed: false,
    });
    mockGetInventory.mockResolvedValue({
      status: 'NOT_NEEDED',
      inventoried_at: '2026-12-27T12:00:00Z',
      app_version: '0.1.0',
      counts: { LOCAL_ONLY: 0, MATCH: 2, REMOTE_ONLY: 1, CONFLICT: 0 },
      local_only_total_bytes: 0,
      anomalies_count: 0,
      anomalies_by_type: {},
      read_only: true,
      migration_executed: false,
    });

    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(<AdminStorageLegacyPanel />);
    });
    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Verifica configurazione storage legacy' }).props.onPress();
    });
    expect(readText(r)).toContain('Configurazione: Pronta');
    expect(readText(r)).toContain('nessuna migrazione è stata eseguita');

    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Esegui inventario read-only storage legacy' }).props.onPress();
    });
    expect(readText(r)).toContain('Esito inventario: NOT_NEEDED');
    expect(readText(r)).toContain('LOCAL_ONLY: 0');
  });
});
