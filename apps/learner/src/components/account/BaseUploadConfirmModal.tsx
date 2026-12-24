import React from 'react';
import { Modal, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { AVVISO_CARICAMENTO_BASE, NOTA_CANCELLAZIONE_QUOTA } from '@formazione/contracts';

export interface BaseUploadConfirmModalProps {
  visible: boolean;
  fileName?: string;
  corsiResidui: number;
  limiteEffettivo: number;
  rinnovoIl?: string;
  onCancel: () => void;
  onConfirm: () => void;
}

function formatRenewal(iso?: string): string {
  if (!iso) return 'il 1° del prossimo mese';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('it-IT', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}

export function BaseUploadConfirmModal({
  visible,
  fileName,
  corsiResidui,
  limiteEffettivo,
  rinnovoIl,
  onCancel,
  onConfirm,
}: BaseUploadConfirmModalProps) {
  const C = usePalette();
  const { dark } = useTheme();
  const primaryColor = C.indigoLight || '#4f46e5';

  if (!visible) return null;

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onCancel}>
      <View style={styles.overlay}>
        <View
          accessibilityRole="alert"
          style={[styles.card, dark && { backgroundColor: C.surface, borderColor: C.border }]}
        >
          <Text style={[styles.title, dark && { color: C.text }]}>
            Conferma caricamento (Piano Base)
          </Text>
          {!!fileName && (
            <Text style={[styles.fileName, dark && { color: C.textMuted }]}>
              File selezionato: {fileName}
            </Text>
          )}
          <View style={[styles.warningBox, dark && styles.warningBoxDark]}>
            <Text style={[styles.warningText, dark && styles.warningTextDark]}>
              {AVVISO_CARICAMENTO_BASE}
            </Text>
          </View>
          <Text style={[styles.meta, dark && { color: C.textMuted }]}>
            Quota residua questo mese: {corsiResidui} su {limiteEffettivo}. Prossimo rinnovo:{' '}
            {formatRenewal(rinnovoIl)}.
          </Text>
          <Text style={[styles.note, dark && { color: C.textMuted }]}>
            {NOTA_CANCELLAZIONE_QUOTA}
          </Text>
          <View style={styles.actions}>
            <TouchableOpacity
              accessibilityRole="button"
              accessibilityLabel="Annulla caricamento Base"
              onPress={onCancel}
              style={[styles.cancelBtn, dark && { borderColor: C.border, backgroundColor: C.surfaceHover }]}
            >
              <Text style={[styles.cancelText, dark && { color: C.text }]}>Annulla</Text>
            </TouchableOpacity>
            <TouchableOpacity
              accessibilityRole="button"
              accessibilityLabel="Conferma e carica documento"
              onPress={onConfirm}
              style={[styles.confirmBtn, { backgroundColor: primaryColor }]}
            >
              <Text style={styles.confirmText}>Conferma e carica</Text>
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  overlay: {
    flex: 1,
    backgroundColor: 'rgba(15, 23, 42, 0.55)',
    justifyContent: 'center',
    alignItems: 'center',
    padding: 20,
  },
  card: {
    width: '100%',
    maxWidth: 460,
    backgroundColor: '#ffffff',
    borderRadius: 16,
    borderWidth: 1,
    borderColor: '#e2e8f0',
    padding: 20,
    gap: 12,
  },
  title: { fontSize: 18, fontWeight: '800', color: '#0f172a' },
  fileName: { fontSize: 13, fontWeight: '600', color: '#334155' },
  warningBox: {
    backgroundColor: '#fef3c7',
    borderColor: '#f59e0b',
    borderWidth: 1,
    borderRadius: 10,
    padding: 12,
  },
  warningBoxDark: {
    backgroundColor: 'rgba(245, 158, 11, 0.16)',
    borderColor: 'rgba(251, 191, 36, 0.5)',
  },
  warningText: { fontSize: 14, fontWeight: '700', color: '#92400e', lineHeight: 20 },
  warningTextDark: { color: '#fde68a' },
  meta: { fontSize: 13, fontWeight: '600', color: '#334155', lineHeight: 19 },
  note: { fontSize: 12, color: '#64748b', lineHeight: 17 },
  actions: { flexDirection: 'row', gap: 10, marginTop: 4 },
  cancelBtn: {
    flex: 1,
    height: 44,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: '#cbd5e1',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#ffffff',
  },
  cancelText: { fontSize: 14, fontWeight: '700', color: '#334155' },
  confirmBtn: {
    flex: 1,
    height: 44,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
  },
  confirmText: { fontSize: 14, fontWeight: '700', color: '#ffffff' },
});
