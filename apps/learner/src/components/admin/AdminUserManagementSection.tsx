import React, { useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Modal,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import {
  deleteAdminUser,
  updateAdminUserPlan,
  updateAdminUserRole,
  type AdminManagedPlan,
  type AdminUserSummary,
} from '../../api/admin';

const PLANS: AdminManagedPlan[] = ['base', 'pro', 'ultra'];
const PLAN_RANK: Record<AdminManagedPlan, number> = { base: 0, pro: 1, ultra: 2 };
const PLAN_LABELS: Record<AdminManagedPlan, string> = {
  base: 'Piano Base',
  pro: 'Piano Pro',
  ultra: 'Piano Ultra',
};

export interface AdminUserManagementSectionProps {
  user: AdminUserSummary;
  onUserUpdated: () => Promise<void>;
  onUserDeleted: (emailOrId: string) => Promise<void>;
}

export function AdminUserManagementSection({
  user,
  onUserUpdated,
  onUserDeleted,
}: AdminUserManagementSectionProps) {
  const C = usePalette();
  const { dark } = useTheme();
  const currentPlan: AdminManagedPlan =
    user.piano === 'pro' || user.piano === 'ultra' ? user.piano : 'base';

  const [pendingPlan, setPendingPlan] = useState<AdminManagedPlan | null>(null);
  const [planBusy, setPlanBusy] = useState(false);
  const [planError, setPlanError] = useState('');
  const [planSuccess, setPlanSuccess] = useState('');

  const [pendingRoleAction, setPendingRoleAction] = useState<'grant' | 'revoke' | null>(null);
  const [roleBusy, setRoleBusy] = useState(false);
  const [roleError, setRoleError] = useState('');
  const [roleSuccess, setRoleSuccess] = useState('');

  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [confirmEmail, setConfirmEmail] = useState('');
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState('');

  useEffect(() => {
    setPendingPlan(null); setPlanError(''); setPlanSuccess('');
    setPendingRoleAction(null); setRoleError(''); setRoleSuccess('');
    setShowDeleteModal(false); setConfirmEmail(''); setDeleteError('');
  }, [user.user_id]);

  const anyBusy = planBusy || roleBusy || deleteBusy;
  const isBootstrapAdmin = user.is_admin === true && user.admin_source === 'environment';
  const isConsoleAdmin = user.is_admin === true && user.admin_source === 'console';
  const roleOriginLabel = isBootstrapAdmin
    ? 'environment (ADMIN_EMAILS · non revocabile dalla console)'
    : isConsoleAdmin
      ? 'console'
      : 'nessuno';

  async function confirmPlanChange() {
    if (!pendingPlan || anyBusy) return;
    setPlanBusy(true);
    setPlanError('');
    setPlanSuccess('');
    try {
      const res = await updateAdminUserPlan(user.user_id, pendingPlan);
      setPendingPlan(null);
      await onUserUpdated();
      setPlanSuccess(
        res.changed
          ? `Piano aggiornato da ${PLAN_LABELS[res.piano_precedente]} a ${PLAN_LABELS[res.piano_nuovo]}.`
          : `L’utente ha già ${PLAN_LABELS[res.piano_nuovo]}.`,
      );
    } catch (e) {
      setPlanError(e instanceof Error ? e.message : 'Impossibile cambiare il piano.');
    } finally {
      setPlanBusy(false);
    }
  }

  async function confirmRoleChange() {
    if (!pendingRoleAction || anyBusy) return;
    const grant = pendingRoleAction === 'grant';
    setRoleBusy(true);
    setRoleError('');
    setRoleSuccess('');
    try {
      await updateAdminUserRole(user.user_id, grant);
      setPendingRoleAction(null);
      await onUserUpdated();
      setRoleSuccess(
        grant
          ? 'Ruolo Amministratore assegnato con successo.'
          : 'Ruolo Amministratore revocato con successo.',
      );
    } catch (e) {
      setRoleError(e instanceof Error ? e.message : 'Impossibile aggiornare il ruolo.');
    } finally {
      setRoleBusy(false);
    }
  }

  async function confirmDelete() {
    if (anyBusy) return;
    const expected = (user.email || '').trim().toLowerCase();
    const typed = confirmEmail.trim().toLowerCase();
    if (!typed || (expected && typed !== expected)) {
      setDeleteError('Digita esattamente l’indirizzo email dell’utente per confermare.');
      return;
    }
    setDeleteBusy(true);
    setDeleteError('');
    try {
      await deleteAdminUser(user.user_id, confirmEmail.trim());
      setShowDeleteModal(false);
      await onUserDeleted(user.email || user.user_id);
    } catch (e) {
      setDeleteError(e instanceof Error ? e.message : 'Errore durante l’eliminazione.');
    } finally {
      setDeleteBusy(false);
    }
  }

  const transitionKind =
    pendingPlan && PLAN_RANK[pendingPlan] > PLAN_RANK[currentPlan] ? 'upgrade' : 'downgrade';

  return (
    <View style={[styles.box, { borderColor: C.border, backgroundColor: dark ? C.surfaceDark : '#f8fafc' }]}>
      <Text style={[styles.heading, { color: C.text }]}>Gestione account</Text>

      {/* 1. CAMBIO PIANO */}
      <View style={[styles.subCard, { borderColor: C.border }]}>
        <Text style={[styles.subTitle, { color: C.text }]}>Piano commerciale</Text>
        <Text style={[styles.meta, { color: C.textMuted }]}>
          Piano corrente: {PLAN_LABELS[currentPlan]}
        </Text>
        <View style={styles.rowWrap}>
          {PLANS.map((plan) => {
            const active = plan === currentPlan;
            return (
              <TouchableOpacity
                key={plan}
                accessibilityRole="button"
                accessibilityLabel={`Seleziona ${PLAN_LABELS[plan]}`}
                disabled={anyBusy || active}
                onPress={() => {
                  setPlanError('');
                  setPlanSuccess('');
                  setPendingPlan(plan);
                }}
                style={[
                  styles.planBtn,
                  active
                    ? styles.planBtnActive
                    : [styles.planBtnIdle, { borderColor: C.border }],
                  anyBusy && styles.disabled,
                ]}
              >
                <Text style={active ? styles.planBtnActiveText : [styles.planBtnIdleText, { color: C.text }]}>
                  {PLAN_LABELS[plan]}{active ? ' (attuale)' : ''}
                </Text>
              </TouchableOpacity>
            );
          })}
        </View>
        {pendingPlan && (
          <View style={styles.confirmBox}>
            <Text style={[styles.confirmText, { color: C.text }]}>
              Confermi il cambio piano ({transitionKind}) da {PLAN_LABELS[currentPlan]} a{' '}
              {PLAN_LABELS[pendingPlan]}? Nessuna transazione o voucher verrà generato.
            </Text>
            <View style={styles.rowWrap}>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel="Conferma cambio piano"
                disabled={anyBusy}
                onPress={() => void confirmPlanChange()}
                style={[styles.primaryBtn, anyBusy && styles.disabled]}
              >
                {planBusy ? (
                  <ActivityIndicator size="small" color="#ffffff" />
                ) : (
                  <Text style={styles.primaryBtnText}>Conferma cambio piano</Text>
                )}
              </TouchableOpacity>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel="Annulla cambio piano"
                disabled={anyBusy}
                onPress={() => setPendingPlan(null)}
                style={[styles.secondaryBtn, { borderColor: C.border }]}
              >
                <Text style={[styles.secondaryBtnText, { color: C.text }]}>Annulla</Text>
              </TouchableOpacity>
            </View>
          </View>
        )}
        {!!planError && <Text style={styles.errorText}>{planError}</Text>}
        {!!planSuccess && <Text style={styles.okText}>{planSuccess}</Text>}
      </View>

      {/* 2. RUOLO AMMINISTRATORE */}
      <View style={[styles.subCard, { borderColor: C.border }]}>
        <Text style={[styles.subTitle, { color: C.text }]}>Ruolo amministratore</Text>
        <Text style={[styles.meta, { color: C.textMuted }]}>
          Stato: {user.is_admin ? 'Amministratore' : 'Utente standard'} · Origine ruolo: {roleOriginLabel}
        </Text>
        {!!user.admin_granted_by && (
          <Text style={[styles.meta, { color: C.textMuted }]}>
            Nominato da: {user.admin_granted_by}
            {user.admin_granted_at ? ` · ${new Date(user.admin_granted_at).toLocaleString('it-IT')}` : ''}
          </Text>
        )}
        {isBootstrapAdmin ? (
          <Text style={[styles.bootstrapNote, { color: C.textMuted }]}>
            Amministratore bootstrap (ADMIN_EMAILS): non revocabile dalla console.
          </Text>
        ) : (
          <View style={styles.rowWrap}>
            <TouchableOpacity
              accessibilityRole="button"
              accessibilityLabel={user.is_admin ? 'Revoca amministratore' : 'Promuovi amministratore'}
              disabled={anyBusy}
              onPress={() => {
                setRoleError('');
                setRoleSuccess('');
                setPendingRoleAction(user.is_admin ? 'revoke' : 'grant');
              }}
              style={[
                user.is_admin ? styles.warnBtn : styles.primaryBtn,
                anyBusy && styles.disabled,
              ]}
            >
              <Text style={styles.primaryBtnText}>
                {user.is_admin ? 'Revoca amministratore' : 'Promuovi amministratore'}
              </Text>
            </TouchableOpacity>
          </View>
        )}
        {pendingRoleAction && (
          <View style={styles.confirmBox}>
            <Text style={[styles.confirmText, { color: C.text }]}>
              {pendingRoleAction === 'grant'
                ? 'Confermi la promozione di questo utente ad Amministratore?'
                : 'Confermi la revoca del ruolo Amministratore? Il piano commerciale resterà invariato.'}
            </Text>
            <View style={styles.rowWrap}>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel={pendingRoleAction === 'grant' ? 'Conferma promozione' : 'Conferma revoca'}
                disabled={anyBusy}
                onPress={() => void confirmRoleChange()}
                style={[styles.primaryBtn, anyBusy && styles.disabled]}
              >
                {roleBusy ? <ActivityIndicator size="small" color="#ffffff" /> : (
                  <Text style={styles.primaryBtnText}>
                    {pendingRoleAction === 'grant' ? 'Conferma promozione' : 'Conferma revoca'}
                  </Text>
                )}
              </TouchableOpacity>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel="Annulla cambio ruolo"
                disabled={anyBusy}
                onPress={() => setPendingRoleAction(null)}
                style={[styles.secondaryBtn, { borderColor: C.border }]}
              >
                <Text style={[styles.secondaryBtnText, { color: C.text }]}>Annulla</Text>
              </TouchableOpacity>
            </View>
          </View>
        )}
        {!!roleError && <Text style={styles.errorText}>{roleError}</Text>}
        {!!roleSuccess && <Text style={styles.okText}>{roleSuccess}</Text>}
      </View>

      {/* 3. ELIMINAZIONE UTENTE (SEPARATA) */}
      <View style={styles.dangerCard}>
        <Text style={styles.dangerTitle}>Zona pericolosa · Eliminazione account</Text>
        <Text style={[styles.meta, { color: C.textMuted }]}>
          Rimuove definitivamente account Medulla, documenti, Storage privato, inviti e credenziali Supabase Auth.
        </Text>
        <TouchableOpacity
          accessibilityRole="button"
          accessibilityLabel="Elimina utente"
          disabled={anyBusy || isBootstrapAdmin}
          onPress={() => {
            setDeleteError('');
            setConfirmEmail('');
            setShowDeleteModal(true);
          }}
          style={[styles.dangerBtn, (anyBusy || isBootstrapAdmin) && styles.disabled]}
        >
          <Text style={styles.primaryBtnText}>Elimina utente</Text>
        </TouchableOpacity>
      </View>

      <Modal
        visible={showDeleteModal}
        transparent
        animationType="fade"
        onRequestClose={() => {
          if (!deleteBusy) setShowDeleteModal(false);
        }}
      >
        <View style={styles.modalOverlay}>
          <View style={[styles.modalCard, { backgroundColor: dark ? C.surfaceDark : '#ffffff', borderColor: C.border }]}>
            <Text style={styles.dangerTitle}>Conferma eliminazione definitiva</Text>
            <Text style={[styles.confirmText, { color: C.text }]}>
              Operazione irreversibile. Per procedere digita esattamente l’email dell’utente:{' '}
              {user.email || user.user_id}
            </Text>
            <TextInput
              accessibilityLabel="Conferma email utente da eliminare"
              value={confirmEmail}
              onChangeText={setConfirmEmail}
              placeholder={user.email || 'email@esempio.it'}
              autoCapitalize="none"
              autoCorrect={false}
              editable={!deleteBusy}
              style={[styles.input, { color: C.text, borderColor: C.border }]}
            />
            {!!deleteError && <Text style={styles.errorText}>{deleteError}</Text>}
            <View style={styles.rowWrap}>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel="Conferma eliminazione definitiva"
                disabled={deleteBusy}
                onPress={() => void confirmDelete()}
                style={[styles.dangerBtn, deleteBusy && styles.disabled]}
              >
                {deleteBusy ? (
                  <ActivityIndicator size="small" color="#ffffff" />
                ) : (
                  <Text style={styles.primaryBtnText}>Conferma eliminazione definitiva</Text>
                )}
              </TouchableOpacity>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel="Annulla eliminazione utente"
                disabled={deleteBusy}
                onPress={() => setShowDeleteModal(false)}
                style={[styles.secondaryBtn, { borderColor: C.border }]}
              >
                <Text style={[styles.secondaryBtnText, { color: C.text }]}>Annulla</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderWidth: 1, borderRadius: 14, padding: 14, gap: 12, marginVertical: 10 },
  heading: { fontSize: 16, fontWeight: '800' },
  subCard: { borderWidth: 1, borderRadius: 10, padding: 12, gap: 8 },
  subTitle: { fontSize: 14, fontWeight: '700' },
  meta: { fontSize: 12, lineHeight: 18 },
  bootstrapNote: { fontSize: 12, fontStyle: 'italic' },
  rowWrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, alignItems: 'center' },
  planBtn: { borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8 },
  planBtnActive: { backgroundColor: '#4f46e5' },
  planBtnIdle: { borderWidth: 1 },
  planBtnActiveText: { color: '#ffffff', fontWeight: '700', fontSize: 13 },
  planBtnIdleText: { fontWeight: '600', fontSize: 13 },
  confirmBox: { backgroundColor: 'rgba(79,70,229,0.08)', borderRadius: 8, padding: 10, gap: 8 },
  confirmText: { fontSize: 13, lineHeight: 18 },
  primaryBtn: { backgroundColor: '#4f46e5', borderRadius: 8, paddingHorizontal: 12, paddingVertical: 9 },
  warnBtn: { backgroundColor: '#b45309', borderRadius: 8, paddingHorizontal: 12, paddingVertical: 9 },
  dangerBtn: { backgroundColor: '#b91c1c', borderRadius: 8, paddingHorizontal: 12, paddingVertical: 9, alignSelf: 'flex-start' },
  primaryBtnText: { color: '#ffffff', fontWeight: '700', fontSize: 13 },
  secondaryBtn: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 9 },
  secondaryBtnText: { fontWeight: '600', fontSize: 13 },
  dangerCard: { borderWidth: 1, borderColor: '#fca5a5', backgroundColor: 'rgba(239,68,68,0.06)', borderRadius: 10, padding: 12, gap: 8 },
  dangerTitle: { fontSize: 14, fontWeight: '800', color: '#b91c1c' },
  errorText: { color: '#b91c1c', fontSize: 13, fontWeight: '600' },
  okText: { color: '#047857', fontSize: 13, fontWeight: '600' },
  disabled: { opacity: 0.55 },
  modalOverlay: { flex: 1, backgroundColor: 'rgba(0,0,0,0.55)', justifyContent: 'center', alignItems: 'center', padding: 16 },
  modalCard: { width: '100%', maxWidth: 440, borderRadius: 14, borderWidth: 1, padding: 18, gap: 12 },
  input: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 10, fontSize: 14 },
});
