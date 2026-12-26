import React from 'react';
import { beforeEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, TextInput } from 'react-native';

import { ProfileCard } from '../../components/account/ProfileCard';
import { AuthConfigProvider } from '../../state/AuthConfigContext';
import { AdminDashboard } from '../../components/admin/AdminDashboard';
import { SettingsScreen } from '../SettingsScreen';

const mockGetAdminDashboard = jest.fn<() => Promise<any>>();
const mockGetAdminUserHistory = jest.fn<(uid: string) => Promise<any>>();
const mockUpdateAdminUserPlan = jest.fn<(uid: string, plan: string) => Promise<any>>();
const mockUpdateAdminUserRole = jest.fn<(uid: string, isAdmin: boolean) => Promise<any>>();
const mockDeleteAdminUser = jest.fn<(uid: string, email: string) => Promise<any>>();

jest.mock('../../api/admin', () => ({
  getAdminDashboard: () => mockGetAdminDashboard(),
  getAdminUserHistory: (uid: string) => mockGetAdminUserHistory(uid),
  updateAdminUserPlan: (uid: string, p: string) => mockUpdateAdminUserPlan(uid, p),
  updateAdminUserRole: (uid: string, a: boolean) => mockUpdateAdminUserRole(uid, a),
  deleteAdminUser: (uid: string, e: string) => mockDeleteAdminUser(uid, e),
  downloadAdminDocument: jest.fn(),
}));

jest.mock('../../api/account', () => ({
  getMe: jest.fn(() =>
    Promise.resolve({
      user_id: 'u-normal',
      email: 'normale@medulla.test',
      nome_visualizzato: 'Utente Normale',
      piano_effettivo: 'base',
      is_admin: false,
      auth_required: true,
    }),
  ),
  deleteAccount: jest.fn(() => Promise.resolve()),
}));

jest.mock('../../api/settings', () => ({
  leggiConfigAi: jest.fn(() => Promise.resolve({ configured: true, provider: 'groq', model: 'llama' })),
}));

function readText(r: ReactTestRenderer.ReactTestRenderer): string {
  return r.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

function makeUtente(piano: 'base' | 'pro' | 'ultra', isAdmin: boolean, authRequired = true) {
  return {
    user_id: authRequired ? '11111111-1111-4111-8111-111111111111' : 'local',
    email: authRequired ? 'admin@medulla.test' : null,
    nome_visualizzato: 'Test User',
    piano_effettivo: piano,
    is_admin: isAdmin,
    limite_base: 1,
    corsi_extra_referral: 0,
    limite_effettivo: 1,
    corsi_usati: 0,
    auth_required: authRequired,
  };
}

describe('Badge Amministratore nel profilo (Sezione 5)', () => {
  test.each<['base' | 'pro' | 'ultra', string]>([
    ['base', 'Piano Base'],
    ['pro', 'Piano Pro'],
    ['ultra', 'Piano Ultra'],
  ])('admin autenticato con piano %s mostra %s e Amministratore', (piano, label) => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AuthConfigProvider authRequired ocrAvailable ocrAutoDefault={false}>
          <ProfileCard utente={makeUtente(piano, true)} />
        </AuthConfigProvider>,
      );
    });
    const txt = readText(r);
    expect(txt).toContain(label);
    expect(txt).toContain('Amministratore');
  });

  test('utente non admin mostra solo il proprio piano e mai Amministratore', () => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AuthConfigProvider authRequired ocrAvailable ocrAutoDefault={false}>
          <ProfileCard utente={makeUtente('pro', false)} />
        </AuthConfigProvider>,
      );
    });
    const txt = readText(r);
    expect(txt).toContain('Piano Pro');
    expect(txt).not.toContain('Amministratore');
  });

  test('utente locale o non autenticato non mostra mai il badge Amministratore', () => {
    let rLocal!: ReactTestRenderer.ReactTestRenderer;
    let rAnon!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      rLocal = ReactTestRenderer.create(
        <AuthConfigProvider authRequired={false} ocrAvailable ocrAutoDefault={false}>
          <ProfileCard utente={makeUtente('base', true, false)} />
        </AuthConfigProvider>,
      );
      rAnon = ReactTestRenderer.create(
        <AuthConfigProvider authRequired ocrAvailable ocrAutoDefault={false}>
          <ProfileCard utente={null} />
        </AuthConfigProvider>,
      );
    });
    expect(readText(rLocal)).not.toContain('Amministratore');
    expect(readText(rAnon)).not.toContain('Amministratore');
  });

  test('utente non admin in SettingsScreen non vede console admin né provider AI', async () => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      r = ReactTestRenderer.create(<SettingsScreen onChiudi={() => {}} />);
      await Promise.resolve();
    });
    const txt = readText(r);
    expect(txt).not.toContain('Console utenti e attività');
    expect(txt).not.toContain('Fornitore AI');
    expect(txt).not.toContain('Gestione account');
  });
});

describe('Console Admin: Gestione account (Sezioni 8-13)', () => {
  const baseUser = {
    user_id: 'u-target-1',
    email: 'target@medulla.test',
    nome_visualizzato: 'Target User',
    piano: 'base',
    is_admin: false,
    admin_source: null as 'environment' | 'console' | null,
    admin_revocable: false,
    registrato_il: '2026-12-01T10:00:00Z',
    ultimo_accesso_il: '2026-12-25T10:00:00Z',
    attivo_30_giorni: true,
    documents_count: 1,
    courses_count: 1,
    duels_count: 0,
    gamification_count: 0,
    gaming_count: 0,
  };

  const bootstrapUser = {
    ...baseUser,
    user_id: 'u-boot-1',
    email: 'boss@medulla.test',
    is_admin: true,
    admin_source: 'environment' as const,
    admin_revocable: false,
  };

  function makeHistory(user: any) {
    return {
      user,
      registrations: [],
      plan_history: [],
      admin_audit: [],
      transactions: [],
      invites_sent: [],
      invites_received: [],
      duels: [],
      gamification: [],
      documents: [],
    };
  }

  beforeEach(() => {
    jest.clearAllMocks();
    mockGetAdminDashboard.mockResolvedValue({
      stats: {
        users_total: 2,
        active_users_30d: 2,
        courses_generated: 1,
        gaming_developed: 0,
        documents_uploaded: 1,
        duels_total: 0,
        active_definition: '30g',
        gaming_definition: 'gaming',
      },
      users: [baseUser, bootstrapUser],
      total: 2,
      hasMore: false,
    });
  });

  test('cambio piano, promozione/revoca ruolo, errori backend e conferma eliminazione email', async () => {
    let current = { ...baseUser };
    mockGetAdminUserHistory.mockImplementation(async () => makeHistory(current));
    mockUpdateAdminUserPlan.mockImplementation(async (_uid, plan) => {
      const prev = current.piano;
      current = { ...current, piano: plan };
      return { changed: true, user_id: current.user_id, piano_precedente: prev, piano_nuovo: plan, motivo: 'admin_manual', attore_email: 'boss@medulla.test', aggiornato_il: '2026-12-26T12:00:00Z' };
    });
    mockUpdateAdminUserRole.mockImplementation(async (_uid, grant) => {
      current = { ...current, is_admin: grant, admin_source: grant ? 'console' : null, admin_revocable: grant };
      return { changed: true, user_id: current.user_id, is_admin: grant, admin_source: current.admin_source, admin_revocable: grant, admin_granted_by: 'boss@medulla.test', admin_granted_at: '2026-12-26T12:00:00Z' };
    });
    mockDeleteAdminUser
      .mockRejectedValueOnce(new Error('Errore temporaneo Auth'))
      .mockResolvedValueOnce({ deleted: true, idempotent: false, user_id: current.user_id, job: { stato: 'completed' } });

    let r!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      r = ReactTestRenderer.create(<AdminDashboard />);
      await Promise.resolve();
    });

    // Apri scheda target
    await act(async () => {
      r.root.findByProps({ accessibilityLabel: 'Apri storico target@medulla.test' }).props.onPress();
      await Promise.resolve();
    });
    expect(readText(r)).toContain('Gestione account');

    // Cambio piano Base -> Pro con conferma
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Seleziona Piano Pro' }).props.onPress();
    });
    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Conferma cambio piano' }).props.onPress();
    });
    expect(mockUpdateAdminUserPlan).toHaveBeenCalledWith('u-target-1', 'pro');
    expect(readText(r)).toContain('Piano aggiornato da Piano Base a Piano Pro.');

    // Promuovi amministratore + revoca amministratore
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Promuovi amministratore' }).props.onPress();
    });
    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Conferma promozione' }).props.onPress();
    });
    expect(mockUpdateAdminUserRole).toHaveBeenCalledWith('u-target-1', true);
    expect(readText(r)).toContain('Ruolo Amministratore assegnato con successo.');

    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Revoca amministratore' }).props.onPress();
    });
    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Conferma revoca' }).props.onPress();
    });
    expect(mockUpdateAdminUserRole).toHaveBeenCalledWith('u-target-1', false);

    // Modale eliminazione: email errata bloccata -> errore backend senza falso successo -> successo
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Elimina utente' }).props.onPress();
    });
    const emailInput = r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' });
    act(() => {
      emailInput.props.onChangeText('errata@medulla.test');
    });
    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.onPress();
    });
    expect(mockDeleteAdminUser).not.toHaveBeenCalled();
    expect(readText(r)).toContain('Digita esattamente l’indirizzo email');

    act(() => {
      emailInput.props.onChangeText('target@medulla.test');
    });
    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.onPress();
    });
    expect(readText(r)).toContain('Errore temporaneo Auth');
    expect(readText(r)).not.toContain('eliminato definitivamente');

    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.onPress();
    });
    expect(mockDeleteAdminUser).toHaveBeenCalledTimes(2);
    expect(readText(r)).toContain('Utente target@medulla.test eliminato definitivamente.');
  });

  test('admin bootstrap (environment) è chiaramente indicato come non revocabile dalla console', async () => {
    mockGetAdminUserHistory.mockResolvedValue(makeHistory(bootstrapUser));
    let r!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      r = ReactTestRenderer.create(<AdminDashboard />);
      await Promise.resolve();
    });
    await act(async () => {
      r.root.findByProps({ accessibilityLabel: 'Apri storico boss@medulla.test' }).props.onPress();
      await Promise.resolve();
    });
    const txt = readText(r);
    expect(txt).toContain('Amministratore bootstrap (ADMIN_EMAILS): non revocabile dalla console.');
    expect(r.root.findAllByProps({ accessibilityLabel: 'Revoca amministratore' })).toHaveLength(0);
  });
});
