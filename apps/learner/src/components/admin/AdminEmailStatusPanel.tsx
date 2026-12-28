import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { getAdminEmailStatus, type AdminEmailStatus } from '../../api/admin';

export function AdminEmailStatusPanel() {
  const C = usePalette();
  const { dark } = useTheme();
  const [status, setStatus] = useState<AdminEmailStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setStatus(await getAdminEmailStatus());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Impossibile leggere lo stato del servizio email.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <View
      style={[
        styles.card,
        { borderColor: C.border, backgroundColor: dark ? C.surfaceDark : C.surface },
      ]}
    >
      <View style={styles.header}>
        <Text style={[styles.title, { color: C.text }]}>Stato servizio email</Text>
        <TouchableOpacity
          accessibilityRole="button"
          accessibilityLabel="Aggiorna stato servizio email"
          disabled={loading}
          onPress={() => void load()}
          style={[styles.refreshBtn, { borderColor: C.border, backgroundColor: C.surfaceHover }]}
        >
          <Text style={[styles.refreshText, { color: C.text }]}>Aggiorna</Text>
        </TouchableOpacity>
      </View>

      {loading && <ActivityIndicator size="small" color={C.indigo} />}
      {!!error && <Text style={styles.error}>{error}</Text>}

      {status && !loading && (() => {
        const missingVars = Array.isArray(status.missing_env_vars) ? status.missing_env_vars : [];
        const counts = status.outbox_counts ?? { pending: 0, retry_wait: 0, failed: 0, sent: 0 };
        const blockedHist = Number(status.historical_blocked_count ?? 0);
        return (
          <View style={styles.body}>
            <Text style={[styles.row, { color: C.text }]}>
              Provider: {status.provider || 'noop'} · Configurazione:{' '}
              {status.config_complete ? 'Completa' : 'Incompleta'}
            </Text>
            <Text style={[styles.note, { color: C.textMuted }]}>
              Connettività:{' '}
              {status.connectivity_verified
                ? 'Verificata'
                : 'Non verificata (nessun invio automatico di test)'}
            </Text>
            {missingVars.length > 0 && (
              <Text style={[styles.note, { color: C.textMuted }]}>
                Variabili da configurare: {missingVars.join(', ')}
              </Text>
            )}
            <Text style={[styles.note, { color: C.text }]}>
              Outbox — pending: {counts.pending ?? 0} · retry_wait: {counts.retry_wait ?? 0} ·
              failed: {counts.failed ?? 0} · sent: {counts.sent ?? 0}
            </Text>
            {blockedHist > 0 && (
              <Text style={[styles.note, { color: C.textMuted }]}>
                Coda storica protetta (non reinviata automaticamente): {blockedHist}
              </Text>
            )}
            {!!status.last_error && (
              <Text style={[styles.note, { color: C.textMuted }]}>
                Ultimo errore registrato: {status.last_error}
              </Text>
            )}
          </View>
        );
      })()}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderWidth: 1, borderRadius: 12, padding: 14, gap: 8, marginTop: 8 },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 },
  title: { fontSize: 16, fontWeight: '800' },
  refreshBtn: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 6 },
  refreshText: { fontSize: 12, fontWeight: '700' },
  body: { gap: 4 },
  row: { fontSize: 13, fontWeight: '700' },
  note: { fontSize: 12, lineHeight: 18 },
  error: { color: '#b91c1c', fontSize: 13, fontWeight: '600' },
});
