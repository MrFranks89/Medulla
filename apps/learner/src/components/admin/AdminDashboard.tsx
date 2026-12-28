import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { usePalette } from '@formazione/civis-ui/src/ThemeProvider';
import { Button, Card } from '../ui';
import {
  downloadAdminDocument,
  getAdminDashboard,
  getAdminUserHistory,
  type AdminDashboardData,
  type AdminUserHistory,
  type AdminUserSummary,
} from '../../api/admin';
import { AdminUserManagementSection } from './AdminUserManagementSection';
import { AdminUsersTable } from './AdminUsersTable';
import { AdminEmailStatusPanel } from './AdminEmailStatusPanel';
import { AdminStorageLegacyPanel } from './AdminStorageLegacyPanel';

function dataLeggibile(value: unknown): string {
  if (!value) return '—';
  const parsed = new Date(String(value));
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString('it-IT');
}

function valore(item: Record<string, unknown>, chiave: string): string {
  const value = item[chiave];
  return value === null || value === undefined || value === '' ? '—' : String(value);
}

export function AdminDashboard() {
  const C = usePalette();
  const [dashboard, setDashboard] = useState<AdminDashboardData | null>(null);
  const [history, setHistory] = useState<AdminUserHistory | null>(null);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const carica = useCallback(async (ricerca = '') => {
    setLoading(true);
    setError('');
    try {
      setDashboard(await getAdminDashboard(ricerca));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Errore di caricamento.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void carica();
  }, [carica]);

  async function apriUtente(user: AdminUserSummary) {
    setLoading(true);
    setError('');
    try {
      setHistory(await getAdminUserHistory(user.user_id));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Errore di caricamento.');
    } finally {
      setLoading(false);
    }
  }

  async function apriDocumento(item: AdminUserHistory['documents'][number]) {
    setError('');
    try {
      const blob = await downloadAdminDocument(item);
      if (Platform.OS !== 'web') {
        throw new Error('La consultazione del file sorgente è disponibile nella console web.');
      }
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.target = '_blank';
      anchor.rel = 'noopener noreferrer';
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Impossibile aprire il documento.');
    }
  }

  const stats = dashboard?.stats;
  return (
    <Card>
      <View style={styles.container}>
      <View style={styles.headerRow}>
        <View style={{ flex: 1 }}>
          <Text style={[styles.eyebrow, { color: C.indigo }]}>Solo amministratore</Text>
          <Text style={[styles.title, { color: C.text }]}>Console utenti e attività</Text>
        </View>
        {history && <Button label="Torna all'elenco" secondary onPress={() => setHistory(null)} />}
      </View>
      {!!error && <Text style={styles.error}>{error}</Text>}
      {!!notice && <Text style={styles.notice}>{notice}</Text>}
      {loading && <ActivityIndicator color={C.indigo} />}

      {!history && stats && (
        <>
          <View style={styles.statsGrid}>
            <Stat label="Utenti totali" value={stats.users_total} />
            <Stat label="Utenti attivi · 30 giorni" value={stats.active_users_30d} />
            <Stat label="Corsi generati" value={stats.courses_generated} />
            <Stat label="Gaming sviluppati" value={stats.gaming_developed} />
            <Stat label="Documenti caricati" value={stats.documents_uploaded} />
          </View>
          <Text style={[styles.note, { color: C.textMuted }]}>{stats.gaming_definition}</Text>
          <View style={styles.searchRow}>
            <TextInput
              accessibilityLabel="Cerca utente"
              value={query}
              onChangeText={setQuery}
              placeholder="Cerca nome, email o ID utente"
              style={[styles.input, { color: C.text, borderColor: C.border }]}
              onSubmitEditing={() => void carica(query)}
            />
            <Button label="Cerca" onPress={() => void carica(query)} />
          </View>
          <Text style={[styles.sectionTitle, { color: C.text }]}>Elenco generale utenti · {dashboard?.total ?? 0}</Text>
          <AdminUsersTable
            users={dashboard?.users ?? []}
            onSelectUser={(user) => void apriUtente(user)}
          />
          <AdminEmailStatusPanel />
          <AdminStorageLegacyPanel />
        </>
      )}

      {history && (
        <ScrollView style={styles.history} nestedScrollEnabled>
          <Text style={[styles.sectionTitle, { color: C.text }]}>Storiografico di {history.user.email || history.user.user_id}</Text>
          <Text style={[styles.note, { color: C.textMuted }]}>
            Piano attivo: {history.user.piano || '—'}
            {history.user.is_admin ? ` · Amministratore (${history.user.admin_source || 'console'})` : ''}
            {' · '}Ultimo accesso: {dataLeggibile(history.user.ultimo_accesso_il)}
          </Text>
          <Text style={[styles.note, { color: C.textMuted }]}>Documenti {history.user.documents_count} · Corsi {history.user.courses_count} · Gaming {history.user.gaming_count}</Text>

          {history.is_deleted_tombstone || history.user.account_status === 'deleted' ? (
            <View style={[styles.tombstoneBox, { borderColor: C.border }]}>
              <Text style={styles.tombstoneTitle}>Account cancellato definitivamente</Text>
              <Text style={[styles.note, { color: C.textMuted }]}>
                Eliminato il: {dataLeggibile(history.user.eliminato_il || history.deletion_job?.completato_il)} ·
                Data registrazione: {dataLeggibile(history.user.registrato_il)} ·
                Piano al momento dell’eliminazione: {history.user.piano || '—'}
              </Text>
              <Text style={[styles.note, { color: C.textMuted }]}>
                Nessuna modifica piano, ruolo o nuova eliminazione è consentita su un account già cancellato.
              </Text>
            </View>
          ) : (
            <>
              {history.deletion_job && history.deletion_job.stato !== 'completed' && (
                <View style={[styles.tombstoneBox, { borderColor: C.border }]}>
                  <Text style={styles.tombstoneTitle}>
                    Stato eliminazione: {valore(history.deletion_job, 'stato')}
                  </Text>
                  <Text style={[styles.note, { color: C.textMuted }]}>
                    Ultimo errore: {valore(history.deletion_job, 'ultimo_errore')}
                  </Text>
                </View>
              )}
              <AdminUserManagementSection
                user={history.user}
                onUserUpdated={async () => {
                  const [updatedHistory, updatedDash] = await Promise.all([
                    getAdminUserHistory(history.user.user_id),
                    getAdminDashboard(query),
                  ]);
                  setHistory(updatedHistory);
                  setDashboard(updatedDash);
                }}
                onUserDeleted={async (label) => {
                  setHistory(null);
                  setNotice(`Utente ${label} eliminato definitivamente.`);
                  await carica(query);
                }}
              />
            </>
          )}

          {!!history.admin_audit?.length && (
            <Section title={`Audit amministrativo (${history.admin_audit.length})`}>
              {history.admin_audit.map((item, index) => (
                <Text key={`aa${index}`} style={{ color: C.text }}>
                  {dataLeggibile(item.creato_il)} · {valore(item, 'azione')}
                  {item.piano_precedente || item.piano_nuovo
                    ? ` · ${valore(item, 'piano_precedente')} → ${valore(item, 'piano_nuovo')}`
                    : ''}
                  {' · '}operatore: {valore(item, 'attore_email')} · {valore(item, 'motivo')}
                </Text>
              ))}
            </Section>
          )}

          <Section title={`Registrazioni e accessi (${history.registrations.length})`}>
            {history.registrations.map((item, index) => <Text key={index} style={{ color: C.text }}>{valore(item, 'tipo')} · {dataLeggibile(item.data || item.visto_il)}</Text>)}
          </Section>
          <Section title={`Piani e transazioni (${history.plan_history.length + history.transactions.length})`}>
            {history.plan_history.map((item, index) => <Text key={`p${index}`} style={{ color: C.text }}>{dataLeggibile(item.creato_il)} · {valore(item, 'piano_precedente')} → {valore(item, 'piano_nuovo')} · {valore(item, 'motivo')}</Text>)}
            {history.transactions.map((item, index) => <Text key={`t${index}`} style={{ color: C.text }}>{dataLeggibile(item.creato_il)} · {valore(item, 'piano')} · {valore(item, 'stato')} · {(Number(item.importo_finale_centesimi || 0) / 100).toFixed(2)} EUR</Text>)}
          </Section>
          <Section title={`Inviti fatti (${history.invites_sent.length}) e ricevuti (${history.invites_received.length})`}>
            {history.invites_sent.map((item, index) => <Text key={`s${index}`} style={{ color: C.text }}>Invitato: {valore(item, 'invitato_email')} · {dataLeggibile(item.creato_il)}</Text>)}
            {history.invites_received.map((item, index) => <Text key={`r${index}`} style={{ color: C.text }}>Invitato da: {valore(item, 'invitante_email')} · {dataLeggibile(item.creato_il)}</Text>)}
          </Section>
          <Section title={`Gaming (${history.duels.length + history.gamification.length})`}>
            {history.duels.map((item, index) => <Text key={`d${index}`} style={{ color: C.text }}>Duello · {valore(item, 'titolo_corso')} · {valore(item, 'stato_salvato')} · {dataLeggibile(item.creato_il)}</Text>)}
            {history.gamification.map((item, index) => <Text key={`g${index}`} style={{ color: C.text }}>Gamification · livello {valore(item, 'livello')} · XP {valore(item, 'xp')}</Text>)}
          </Section>
          <Section title={`Documenti caricati (${history.documents.length})`}>
            {history.documents.map((item) => (
              <View key={item.documentId} style={[styles.documentRow, { borderColor: C.border }]}>
                <Text style={[styles.userName, { color: C.text }]}>{item.name}</Text>
                <Text style={[styles.note, { color: C.textMuted }]}>{item.kind} · {item.pageCount || '—'} pagine · {item.status} · {dataLeggibile(item.createdAt)}</Text>
                {item.canViewSource && <Button label="Visualizza documento" secondary onPress={() => void apriDocumento(item)} />}
              </View>
            ))}
          </Section>
        </ScrollView>
      )}
      </View>
    </Card>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return <View style={styles.stat}><Text style={styles.statValue}>{value}</Text><Text style={styles.statLabel}>{label}</Text></View>;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <View style={styles.section}><Text style={styles.sectionHeading}>{title}</Text>{children}</View>;
}

const styles = StyleSheet.create({
  container: { gap: 14 },
  headerRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 10, alignItems: 'center' },
  eyebrow: { fontSize: 12, fontWeight: '800', textTransform: 'uppercase' },
  title: { fontSize: 23, fontWeight: '800' },
  statsGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  stat: { backgroundColor: '#eef6ff', borderRadius: 12, padding: 12, minWidth: 145, flexGrow: 1 },
  statValue: { fontSize: 26, fontWeight: '800', color: '#12335b' },
  statLabel: { fontSize: 12, color: '#45627d' },
  searchRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, alignItems: 'center' },
  input: { borderWidth: 1, borderRadius: 10, padding: 10, minWidth: 220, flex: 1 },
  userRow: { borderWidth: 1, borderRadius: 12, padding: 12, flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  userName: { fontWeight: '700', fontSize: 15 },
  userNumbers: { alignItems: 'flex-end', gap: 4 },
  note: { fontSize: 12, lineHeight: 18 },
  sectionTitle: { fontSize: 17, fontWeight: '800', marginTop: 4 },
  error: { color: '#b91c1c', fontWeight: '600' },
  notice: { color: '#047857', fontWeight: '700' },
  history: { maxHeight: 900 },
  section: { gap: 7, paddingVertical: 12 },
  sectionHeading: { fontSize: 15, fontWeight: '800', color: '#174a70', marginBottom: 3 },
  documentRow: { borderWidth: 1, borderRadius: 10, padding: 10, gap: 6 },
  tombstoneBox: { borderWidth: 1, borderRadius: 10, padding: 12, gap: 6, marginVertical: 8 },
  tombstoneTitle: { fontSize: 14, fontWeight: '800', color: '#b91c1c' },
});
