import React from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { type AdminAccountStatus, type AdminUserSummary } from '../../api/admin';

export interface AdminUsersTableProps {
  users: AdminUserSummary[];
  onSelectUser: (user: AdminUserSummary) => void;
}

function formatDateIt(value: string | null | undefined): string {
  if (!value) return '—';
  const parsed = new Date(String(value));
  if (Number.isNaN(parsed.getTime())) return '—';
  return parsed.toLocaleDateString('it-IT', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}

function formatPlan(piano: string | null | undefined): string {
  const norm = (piano || '').trim().toLowerCase();
  if (norm === 'base') return 'Base';
  if (norm === 'pro') return 'Pro';
  if (norm === 'ultra') return 'Ultra';
  return '—';
}

function resolveStatus(user: AdminUserSummary): AdminAccountStatus {
  if (user.account_status === 'active' || user.account_status === 'inactive' || user.account_status === 'deleted') {
    return user.account_status;
  }
  return user.attivo_30_giorni ? 'active' : 'inactive';
}

function statusLabel(status: AdminAccountStatus): string {
  if (status === 'active') return 'Attivo';
  if (status === 'deleted') return 'Cancellato';
  return 'Non attivo';
}

export function AdminUsersTable({ users, onSelectUser }: AdminUsersTableProps) {
  const C = usePalette();
  const { dark } = useTheme();
  const tableBg = C.bg || C.surface;
  const headerBg = C.surfaceHover;

  return (
    <View style={[styles.outerWrap, { borderColor: C.border, backgroundColor: tableBg }]}>
      <ScrollView testID="admin-users-table-scroll" horizontal showsHorizontalScrollIndicator contentContainerStyle={styles.scrollContent}>
        <View style={[styles.table, { backgroundColor: tableBg }]}>
          <View style={[styles.row, styles.headerRow, { backgroundColor: headerBg, borderBottomColor: C.border }]}>
            <Text style={[styles.th, styles.colEmail, { color: C.text }]}>Mail registrazione</Text>
            <Text style={[styles.th, styles.colDate, { color: C.text }]}>Data</Text>
            <Text style={[styles.th, styles.colPlan, { color: C.text }]}>Tipo</Text>
            <Text style={[styles.th, styles.colStatus, { color: C.text }]}>Stato</Text>
            <Text style={[styles.th, styles.colCounts, { color: C.text }]}>Doc/Corsi/Game</Text>
          </View>

          {users.length === 0 ? (
            <View style={styles.emptyRow}>
              <Text style={[styles.emptyText, { color: C.textMuted }]}>Nessun utente trovato.</Text>
            </View>
          ) : (
            users.map((user, idx) => {
              const status = resolveStatus(user);
              const labelStatus = statusLabel(status);
              const emailLabel = user.email || '—';
              const rowBg = idx % 2 === 1 ? C.surface : tableBg;
              const statusTone =
                status === 'active'
                  ? dark
                    ? styles.statusActiveDark
                    : styles.statusActive
                  : status === 'deleted'
                    ? dark
                      ? styles.statusDeletedDark
                      : styles.statusDeleted
                    : dark
                      ? styles.statusInactiveDark
                      : styles.statusInactive;
              const statusTextTone =
                status === 'active'
                  ? dark
                    ? styles.statusActiveTextDark
                    : styles.statusActiveText
                  : status === 'deleted'
                    ? dark
                      ? styles.statusDeletedTextDark
                      : styles.statusDeletedText
                    : { color: C.textMuted };

              return (
                <Pressable
                  key={user.user_id}
                  accessibilityRole="button"
                  accessibilityLabel={`Apri storico ${user.email || user.user_id}`}
                  onPress={() => onSelectUser(user)}
                  style={({ pressed }) => [
                    styles.row,
                    styles.bodyRow,
                    {
                      borderBottomColor: C.border,
                      backgroundColor: pressed ? C.surfaceHover : rowBg,
                    },
                  ]}
                >
                  <View style={styles.colEmail}>
                    <Text numberOfLines={1} style={[styles.td, styles.emailText, { color: C.text }]}>
                      {emailLabel}
                    </Text>
                    {user.is_admin && (
                      <Text style={[styles.adminOrigin, { color: C.textMuted }]}>
                        Amministratore ({user.admin_source === 'environment' ? 'root' : 'console'})
                      </Text>
                    )}
                  </View>
                  <Text style={[styles.td, styles.colDate, { color: C.textMuted }]}>
                    {formatDateIt(user.registrato_il)}
                  </Text>
                  <Text style={[styles.td, styles.colPlan, { color: C.text }]}>
                    {formatPlan(user.piano)}
                  </Text>
                  <View style={styles.colStatus}>
                    <View
                      accessibilityLabel={`Stato account: ${labelStatus}`}
                      style={[styles.statusPill, statusTone]}
                    >
                      <Text style={[styles.statusText, statusTextTone]}>{labelStatus}</Text>
                    </View>
                  </View>
                  <Text style={[styles.td, styles.colCounts, { color: C.text }]}>
                    {user.documents_count}/{user.courses_count}/{user.gaming_count}
                  </Text>
                </Pressable>
              );
            })
          )}
        </View>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  outerWrap: { borderWidth: 1, borderRadius: 12, overflow: 'hidden', width: '100%' },
  scrollContent: { flexGrow: 1 },
  table: { minWidth: 800, width: '100%' },
  row: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12, gap: 10 },
  headerRow: { paddingVertical: 11, borderBottomWidth: 1 },
  bodyRow: { paddingVertical: 12, borderBottomWidth: 1 },
  th: { fontSize: 12, fontWeight: '800' },
  td: { fontSize: 13 },
  emailText: { fontWeight: '600' },
  adminOrigin: { fontSize: 11, marginTop: 2 },
  colEmail: { width: 220, flexGrow: 1 },
  colDate: { width: 115 },
  colPlan: { width: 110 },
  colStatus: { width: 115, alignItems: 'flex-start' },
  colCounts: { width: 135, textAlign: 'right', fontVariant: ['tabular-nums'] },
  statusPill: { borderRadius: 999, paddingHorizontal: 9, paddingVertical: 3 },
  statusText: { fontSize: 12, fontWeight: '700' },
  statusActive: { backgroundColor: '#dcfce7' },
  statusActiveDark: { backgroundColor: '#14532d' },
  statusActiveText: { color: '#166534' },
  statusActiveTextDark: { color: '#bbf7d0' },
  statusInactive: { backgroundColor: '#e2e8f0' },
  statusInactiveDark: { backgroundColor: '#334155' },
  statusDeleted: { backgroundColor: '#fee2e2' },
  statusDeletedDark: { backgroundColor: '#7f1d1d' },
  statusDeletedText: { color: '#991b1b' },
  statusDeletedTextDark: { color: '#fecaca' },
  emptyRow: { padding: 18, alignItems: 'center' },
  emptyText: { fontSize: 13 },
});
