import React from 'react';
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
import type { AdminUserSummary } from '../../api/admin';

export interface AdminDeleteUserModalProps {
  visible: boolean;
  user: AdminUserSummary;
  confirmEmail: string;
  deleteBusy: boolean;
  deleteError: string;
  onChangeConfirmEmail: (value: string) => void;
  onConfirm: () => void;
  onCancel: () => void;
}

export function AdminDeleteUserModal({
  visible,
  user,
  confirmEmail,
  deleteBusy,
  deleteError,
  onChangeConfirmEmail,
  onConfirm,
  onCancel,
}: AdminDeleteUserModalProps) {
  const C = usePalette();
  const { dark } = useTheme();
  const targetLabel = user.email || user.user_id;

  return (
    <Modal
      visible={visible}
      transparent
      animationType="fade"
      onRequestClose={() => {
        if (!deleteBusy) onCancel();
      }}
    >
      <View style={styles.modalOverlay}>
        <View
          style={[
            styles.modalCard,
            { backgroundColor: dark ? C.surfaceDark : '#ffffff', borderColor: C.border },
          ]}
        >
          <Text style={styles.dangerTitle}>Conferma eliminazione definitiva</Text>
          <Text style={[styles.confirmText, { color: C.text }]}>
            Operazione irreversibile. Verifica o modifica l’indirizzo email completo dell’account da eliminare.
          </Text>

          <View
            style={[
              styles.targetBox,
              {
                backgroundColor: dark ? 'rgba(255,255,255,0.06)' : '#f1f5f9',
                borderColor: C.border,
              },
            ]}
          >
            <Text style={[styles.targetLabel, { color: C.textMuted }]}>Account selezionato</Text>
            <Text selectable style={[styles.targetEmail, { color: C.text }]}>
              {targetLabel}
            </Text>
          </View>

          <View style={styles.inputGroup}>
            <Text style={[styles.inputLabel, { color: C.text }]}>
              Email di conferma (campo modificabile)
            </Text>
            <TextInput
              testID="admin-delete-confirm-email-input"
              accessibilityLabel="Conferma email utente da eliminare"
              value={confirmEmail}
              onChangeText={onChangeConfirmEmail}
              placeholder="Digita l’email completa dell’utente"
              placeholderTextColor={C.textMuted}
              keyboardType="email-address"
              autoCapitalize="none"
              autoCorrect={false}
              autoComplete="off"
              editable={!deleteBusy}
              style={[
                styles.input,
                {
                  color: C.text,
                  backgroundColor: deleteBusy
                    ? dark
                      ? C.surfaceDark
                      : '#f1f5f9'
                    : dark
                      ? C.bg
                      : '#ffffff',
                  borderColor: deleteError ? '#b91c1c' : dark ? '#94a3b8' : '#334155',
                },
                deleteBusy && styles.inputDisabled,
              ]}
            />
            <Text style={[styles.helperText, { color: C.textMuted }]}>
              Puoi selezionare, cancellare o riscrivere l’indirizzo completo (inclusi eventuali alias +...).
            </Text>
          </View>

          {!!deleteError && <Text style={styles.errorText}>{deleteError}</Text>}

          <View style={styles.rowWrap}>
            <TouchableOpacity
              accessibilityRole="button"
              accessibilityLabel="Conferma eliminazione definitiva"
              disabled={deleteBusy}
              onPress={onConfirm}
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
              onPress={onCancel}
              style={[styles.secondaryBtn, { borderColor: C.border }, deleteBusy && styles.disabled]}
            >
              <Text style={[styles.secondaryBtnText, { color: C.text }]}>Annulla</Text>
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  modalOverlay: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.55)',
    justifyContent: 'center',
    alignItems: 'center',
    padding: 16,
    zIndex: 9999,
  },
  modalCard: {
    width: '100%',
    maxWidth: 460,
    borderRadius: 14,
    borderWidth: 1,
    padding: 18,
    gap: 12,
  },
  dangerTitle: { fontSize: 15, fontWeight: '800', color: '#b91c1c' },
  confirmText: { fontSize: 13, lineHeight: 19 },
  targetBox: {
    borderWidth: 1,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 8,
    gap: 2,
  },
  targetLabel: { fontSize: 11, fontWeight: '700', textTransform: 'uppercase' },
  targetEmail: { fontSize: 13, fontWeight: '700' },
  inputGroup: { gap: 6 },
  inputLabel: { fontSize: 13, fontWeight: '700' },
  input: {
    borderWidth: 2,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 14,
    minHeight: 44,
  },
  inputDisabled: { opacity: 0.6 },
  helperText: { fontSize: 12, lineHeight: 17 },
  errorText: { color: '#b91c1c', fontSize: 13, fontWeight: '600' },
  rowWrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, alignItems: 'center' },
  dangerBtn: { backgroundColor: '#b91c1c', borderRadius: 8, paddingHorizontal: 12, paddingVertical: 9 },
  primaryBtnText: { color: '#ffffff', fontWeight: '700', fontSize: 13 },
  secondaryBtn: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 9 },
  secondaryBtnText: { fontWeight: '600', fontSize: 13 },
  disabled: { opacity: 0.55 },
});
