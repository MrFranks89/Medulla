import React, { useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import {
  getStorageLegacyConfigCheck,
  getStorageLegacyInventory,
  type StorageLegacyConfigCheck,
  type StorageLegacyInventoryReport,
} from '../../api/admin';

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function AdminStorageLegacyPanel() {
  const C = usePalette();
  const { dark } = useTheme();
  const [busy, setBusy] = useState<'config' | 'inventory' | null>(null);
  const [error, setError] = useState('');
  const [configRes, setConfigRes] = useState<StorageLegacyConfigCheck | null>(null);
  const [invRes, setInvRes] = useState<StorageLegacyInventoryReport | null>(null);

  async function runConfigCheck() {
    if (busy) return;
    setBusy('config');
    setError('');
    try {
      setConfigRes(await getStorageLegacyConfigCheck());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Errore nella verifica configurazione storage.');
    } finally {
      setBusy(null);
    }
  }

  async function runInventory() {
    if (busy) return;
    setBusy('inventory');
    setError('');
    try {
      setInvRes(await getStorageLegacyInventory());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Errore durante l’inventario read-only.');
    } finally {
      setBusy(null);
    }
  }

  return (
    <View
      style={[
        styles.card,
        { borderColor: C.border, backgroundColor: dark ? C.surfaceDark : C.surface },
      ]}
    >
      <Text style={[styles.title, { color: C.text }]}>Diagnostica storage legacy</Text>
      <Text style={[styles.note, { color: C.textMuted }]}>
        Modalità sola lettura: nessuna migrazione, backup o eliminazione viene eseguita da questa sezione.
      </Text>

      <View style={styles.actions}>
        <TouchableOpacity
          accessibilityRole="button"
          accessibilityLabel="Verifica configurazione storage legacy"
          disabled={busy !== null}
          onPress={() => void runConfigCheck()}
          style={[styles.btn, { backgroundColor: C.indigo }, busy !== null && styles.disabled]}
        >
          {busy === 'config' ? (
            <ActivityIndicator size="small" color="#ffffff" />
          ) : (
            <Text style={styles.btnText}>Verifica configurazione</Text>
          )}
        </TouchableOpacity>

        <TouchableOpacity
          accessibilityRole="button"
          accessibilityLabel="Esegui inventario read-only storage legacy"
          disabled={busy !== null}
          onPress={() => void runInventory()}
          style={[
            styles.btnSecondary,
            { borderColor: C.border, backgroundColor: C.surfaceHover },
            busy !== null && styles.disabled,
          ]}
        >
          {busy === 'inventory' ? (
            <ActivityIndicator size="small" color={C.indigo} />
          ) : (
            <Text style={[styles.btnSecondaryText, { color: C.text }]}>Esegui inventario read-only</Text>
          )}
        </TouchableOpacity>
      </View>

      {!!error && <Text style={styles.error}>{error}</Text>}

      {configRes && (
        <View style={[styles.resultBox, { borderColor: C.border, backgroundColor: C.bg }]}>
          <Text style={[styles.resultTitle, { color: C.text }]}>
            Configurazione: {configRes.ready ? 'Pronta' : 'Non pronta'}
          </Text>
          <Text style={[styles.note, { color: C.textMuted }]}>
            Backend: {configRes.storage_backend} · Bucket: {configRes.bucket} · Directory dati:{' '}
            {configRes.data_dir_label} ({configRes.data_dir_exists ? 'presente' : 'assente'})
          </Text>
          <Text style={[styles.note, { color: C.textMuted }]}>
            Service-role configurata: {configRes.service_role_configured ? 'Sì' : 'No'} · Database URL:{' '}
            {configRes.database_url_configured ? 'Sì' : 'No'}
          </Text>
          {configRes.reasons.length > 0 && (
            <Text style={[styles.note, { color: C.textMuted }]}>
              Motivi: {configRes.reasons.join(', ')}
            </Text>
          )}
          <Text style={[styles.readonlyConfirm, { color: C.textMuted }]}>
            Verifica in sola lettura completata: nessuna migrazione è stata eseguita.
          </Text>
        </View>
      )}

      {invRes && (
        <View style={[styles.resultBox, { borderColor: C.border, backgroundColor: C.bg }]}>
          <Text style={[styles.resultTitle, { color: C.text }]}>
            Esito inventario: {invRes.status}
          </Text>
          <Text style={[styles.note, { color: C.text }]}>
            LOCAL_ONLY: {invRes.counts.LOCAL_ONLY} ({formatBytes(invRes.local_only_total_bytes)}) · MATCH:{' '}
            {invRes.counts.MATCH} · REMOTE_ONLY: {invRes.counts.REMOTE_ONLY} · CONFLICT:{' '}
            {invRes.counts.CONFLICT}
          </Text>
          <Text style={[styles.note, { color: C.textMuted }]}>
            Anomalie rilevate: {invRes.anomalies_count}
          </Text>
          <Text style={[styles.readonlyConfirm, { color: C.textMuted }]}>
            Inventario read-only completato: nessuna migrazione è stata eseguita.
          </Text>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderWidth: 1, borderRadius: 12, padding: 14, gap: 10, marginTop: 8 },
  title: { fontSize: 16, fontWeight: '800' },
  note: { fontSize: 12, lineHeight: 18 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  btn: { borderRadius: 8, paddingHorizontal: 14, paddingVertical: 10 },
  btnText: { color: '#ffffff', fontWeight: '700', fontSize: 13 },
  btnSecondary: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 14, paddingVertical: 10 },
  btnSecondaryText: { fontWeight: '700', fontSize: 13 },
  disabled: { opacity: 0.55 },
  error: { color: '#b91c1c', fontSize: 13, fontWeight: '600' },
  resultBox: { borderWidth: 1, borderRadius: 10, padding: 12, gap: 4 },
  resultTitle: { fontSize: 14, fontWeight: '800' },
  readonlyConfirm: { fontSize: 12, fontStyle: 'italic', marginTop: 4 },
});
