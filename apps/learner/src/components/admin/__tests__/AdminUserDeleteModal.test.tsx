import React from 'react';
import { beforeEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';

import { AdminUserManagementSection } from '../AdminUserManagementSection';
import type { AdminUserSummary } from '../../../api/admin';

const mockDeleteAdminUser = jest.fn<(uid: string, email: string) => Promise<any>>();
const mockUpdateAdminUserPlan = jest.fn<(uid: string, plan: string) => Promise<any>>();
const mockUpdateAdminUserRole = jest.fn<(uid: string, grant: boolean) => Promise<any>>();

jest.mock('../../../api/admin', () => ({
  deleteAdminUser: (uid: string, email: string) => mockDeleteAdminUser(uid, email),
  updateAdminUserPlan: (uid: string, plan: string) => mockUpdateAdminUserPlan(uid, plan),
  updateAdminUserRole: (uid: string, grant: boolean) => mockUpdateAdminUserRole(uid, grant),
}));

function readText(r: ReactTestRenderer.ReactTestRenderer): string {
  return r.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

function makeUser(overrides: Partial<AdminUserSummary> = {}): AdminUserSummary {
  return {
    user_id: 'u-alias-1',
    email: 'mario.rossi+collaudo@gmail.com',
    nome_visualizzato: 'Mario Alias',
    piano: 'pro',
    is_admin: false,
    admin_source: null,
    admin_revocable: false,
    registrato_il: '2026-12-10T10:00:00Z',
    ultimo_accesso_il: '2026-12-30T10:00:00Z',
    attivo_30_giorni: true,
    documents_count: 1,
    courses_count: 1,
    duels_count: 0,
    gamification_count: 0,
    gaming_count: 0,
    ...overrides,
  };
}

describe('AdminUserManagementSection — Conferma eliminazione utente', () => {
  const onUserUpdated = jest.fn<() => Promise<void>>(() => Promise.resolve());
  const onUserDeleted = jest.fn<(label: string) => Promise<void>>(() => Promise.resolve());

  beforeEach(() => {
    jest.clearAllMocks();
    mockDeleteAdminUser.mockResolvedValue({
      deleted: true,
      idempotent: false,
      user_id: 'u-alias-1',
      job: { stato: 'completed' },
    });
  });

  test('apertura modal precarica il campo con user.email completa (incluso alias +...) ed è editabile', () => {
    const user = makeUser();
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AdminUserManagementSection user={user} onUserUpdated={onUserUpdated} onUserDeleted={onUserDeleted} />,
      );
    });

    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Elimina utente' }).props.onPress();
    });

    const input = r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' });
    expect(input.props.value).toBe('mario.rossi+collaudo@gmail.com');
    expect(input.props.editable).toBe(true);

    // Modifica effettiva del valore (cancellazione e nuova digitazione)
    act(() => {
      input.props.onChangeText('');
    });
    expect(r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' }).props.value).toBe('');

    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' }).props.onChangeText('altra@esempio.it');
    });
    expect(r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' }).props.value).toBe('altra@esempio.it');
  });

  test('conferma con valore precaricato corretto invia una sola chiamata a deleteAdminUser con UID ed email esatta', async () => {
    const user = makeUser();
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AdminUserManagementSection user={user} onUserUpdated={onUserUpdated} onUserDeleted={onUserDeleted} />,
      );
    });

    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Elimina utente' }).props.onPress();
    });

    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.onPress();
    });

    expect(mockDeleteAdminUser).toHaveBeenCalledTimes(1);
    expect(mockDeleteAdminUser).toHaveBeenCalledWith('u-alias-1', 'mario.rossi+collaudo@gmail.com');
    expect(onUserDeleted).toHaveBeenCalledWith('mario.rossi+collaudo@gmail.com');
  });

  test('alias +...: email canonica Gmail senza +... o email errata viene rifiutata senza chiamate API', async () => {
    const user = makeUser({ email: 'mario.rossi+collaudo@gmail.com' });
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AdminUserManagementSection user={user} onUserUpdated={onUserUpdated} onUserDeleted={onUserDeleted} />,
      );
    });

    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Elimina utente' }).props.onPress();
    });

    // Canonica Gmail senza +collaudo deve essere respinta
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' }).props.onChangeText('mario.rossi@gmail.com');
    });
    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.onPress();
    });
    expect(mockDeleteAdminUser).not.toHaveBeenCalled();
    expect(readText(r)).toContain('Digita esattamente l’indirizzo email dell’utente per confermare.');

    // Email con spazi esterni e maiuscole ma alias identico viene accettata dopo trim + lowercase
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' }).props.onChangeText('  MARIO.ROSSI+COLLAUDO@GMAIL.COM  ');
    });
    await act(async () => {
      await r.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.onPress();
    });
    expect(mockDeleteAdminUser).toHaveBeenCalledTimes(1);
    expect(mockDeleteAdminUser).toHaveBeenCalledWith('u-alias-1', 'MARIO.ROSSI+COLLAUDO@GMAIL.COM');
  });

  test('durante deleteBusy il campo non è editabile e un secondo clic non invia una doppia chiamata', async () => {
    let resolveDelete!: (v: any) => void;
    mockDeleteAdminUser.mockImplementation(
      () => new Promise((res) => { resolveDelete = res; }),
    );
    const user = makeUser();
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AdminUserManagementSection user={user} onUserUpdated={onUserUpdated} onUserDeleted={onUserDeleted} />,
      );
    });

    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Elimina utente' }).props.onPress();
    });

    act(() => {
      void r.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.onPress();
      void r.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.onPress();
    });

    expect(mockDeleteAdminUser).toHaveBeenCalledTimes(1);
    expect(r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' }).props.editable).toBe(false);
    expect(r.root.findByProps({ accessibilityLabel: 'Conferma eliminazione definitiva' }).props.disabled).toBe(true);

    await act(async () => {
      resolveDelete({ deleted: true, idempotent: false, user_id: user.user_id, job: { stato: 'completed' } });
      await Promise.resolve();
    });
    expect(mockDeleteAdminUser).toHaveBeenCalledTimes(1);
  });

  test('annulla/riapri ripristina l’email dell’utente e cambio utente non lascia residui precedenti', () => {
    const userA = makeUser({ user_id: 'u-a', email: 'primo+test@gmail.com' });
    const userB = makeUser({ user_id: 'u-b', email: 'secondo+altro@gmail.com' });
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AdminUserManagementSection user={userA} onUserUpdated={onUserUpdated} onUserDeleted={onUserDeleted} />,
      );
    });

    // Apri modal su A, sporca il campo, annulla e riapri
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Elimina utente' }).props.onPress();
    });
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' }).props.onChangeText('sporca@errata.it');
    });
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Annulla eliminazione utente' }).props.onPress();
    });
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Elimina utente' }).props.onPress();
    });
    expect(r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' }).props.value).toBe('primo+test@gmail.com');

    // Cambia utente ad A -> B: il modal si chiude e alla riapertura mostra solo l'email di B
    act(() => {
      r.update(
        <AdminUserManagementSection user={userB} onUserUpdated={onUserUpdated} onUserDeleted={onUserDeleted} />,
      );
    });
    act(() => {
      r.root.findByProps({ accessibilityLabel: 'Elimina utente' }).props.onPress();
    });
    expect(r.root.findByProps({ accessibilityLabel: 'Conferma email utente da eliminare' }).props.value).toBe('secondo+altro@gmail.com');
  });

  test('amministratore bootstrap resta protetto: pulsante Elimina utente disabilitato', () => {
    const boot = makeUser({ user_id: 'u-boot', email: 'boss@medulla.test', is_admin: true, admin_source: 'environment' });
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AdminUserManagementSection user={boot} onUserUpdated={onUserUpdated} onUserDeleted={onUserDeleted} />,
      );
    });
    expect(r.root.findByProps({ accessibilityLabel: 'Elimina utente' }).props.disabled).toBe(true);
  });
});
