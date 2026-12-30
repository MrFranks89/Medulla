import React, { useState } from 'react';
import {
  ActivityIndicator,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { isCloudProfileUser, type UtenteVista } from '@formazione/contracts';
import { deleteAccount } from '../../api/account';
import { useAuthConfig } from '../../state/AuthConfigContext';

interface AccountDeletionSectionProps {
  utente: UtenteVista;
  dark: boolean;
  C: any;
  onDeleteAccount?: () => Promise<void>;
}

export function AccountDeletionSection({
  utente,
  dark,
  C,
  onDeleteAccount,
}: AccountDeletionSectionProps) {
  const { authRequired } = useAuthConfig();
  const [confirming, setConfirming] = useState(false);
  const [confirmText, setConfirmText] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isCloudProfileUser(utente, authRequired)) {
    return null;
  }

  const handleDelete = async () => {
    if (confirmText.trim() !== 'ELIMINA') {
      return;
    }
    setDeleting(true);
    setError(null);
    try {
      if (onDeleteAccount) {
        await onDeleteAccount();
      } else {
        await deleteAccount();
      }
    } catch (e: any) {
      setError(e.message || "Errore durante l'eliminazione dell'account.");
      setDeleting(false);
    }
  };

  return (
    <View style={styles.container}>
      {confirming ? (
        <View style={[styles.confirmBox, dark && { backgroundColor: C.surfaceHover, borderColor: '#ef4444' }]}>
          <Text style={styles.warningTitle}>Eliminazione definitiva account</Text>
          <Text style={[styles.warningText, dark && { color: C.textMuted }]}>
            L'azione è irreversibile. Verranno eliminati definitivamente il tuo accesso, i tuoi
            documenti, i corsi e i dati personali non necessari. Restano conservati in forma
            pseudonimizzata solo i dati strettamente necessari per adempimenti fiscali sui
            pagamenti e prevenzione abusi.
          </Text>
          <Text style={[styles.instruction, dark && { color: C.text }]}>
            Digita <Text style={styles.boldRed}>ELIMINA</Text> per confermare:
          </Text>
          <TextInput
            style={[styles.input, dark && { backgroundColor: C.surfaceDark, color: C.text, borderColor: '#ef4444' }]}
            value={confirmText}
            onChangeText={setConfirmText}
            placeholder="ELIMINA"
            placeholderTextColor="#9ca3af"
            autoCapitalize="characters"
            accessibilityLabel="Digita ELIMINA per confermare eliminazione"
          />
          {error && <Text style={styles.errorText}>{error}</Text>}
          <View style={styles.btnRow}>
            <TouchableOpacity
              style={[
                styles.confirmBtn,
                confirmText.trim() !== 'ELIMINA' && styles.disabledBtn,
              ]}
              disabled={confirmText.trim() !== 'ELIMINA' || deleting}
              onPress={handleDelete}
              accessibilityRole="button"
              accessibilityLabel="Conferma eliminazione definitiva"
            >
              {deleting ? (
                <ActivityIndicator size="small" color="#ffffff" />
              ) : (
                <Text style={styles.confirmBtnText}>Elimina definitivamente</Text>
              )}
            </TouchableOpacity>
            <TouchableOpacity
              style={[styles.cancelBtn, dark && { borderColor: C.border }]}
              onPress={() => {
                setConfirming(false);
                setConfirmText('');
                setError(null);
              }}
              accessibilityRole="button"
              accessibilityLabel="Annulla eliminazione"
            >
              <Text style={[styles.cancelBtnText, dark && { color: C.textMuted }]}>Annulla</Text>
            </TouchableOpacity>
          </View>
        </View>
      ) : (
        <TouchableOpacity
          style={styles.deleteBtn}
          onPress={() => setConfirming(true)}
          accessibilityRole="button"
          accessibilityLabel="Elimina account"
        >
          <Text style={styles.deleteBtnText}>Elimina account</Text>
        </TouchableOpacity>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    marginTop: 12,
  },
  deleteBtn: {
    height: 44,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#ef4444',
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: 'transparent',
  },
  deleteBtnText: {
    color: '#ef4444',
    fontSize: 14,
    fontWeight: '600',
  },
  confirmBox: {
    borderWidth: 1,
    borderColor: '#ef4444',
    borderRadius: 12,
    padding: 16,
    backgroundColor: '#fef2f2',
    gap: 10,
  },
  warningTitle: {
    fontSize: 15,
    fontWeight: '700',
    color: '#b91c1c',
  },
  warningText: {
    fontSize: 13,
    color: '#4b5563',
    lineHeight: 18,
  },
  instruction: {
    fontSize: 13,
    color: '#111827',
  },
  boldRed: {
    fontWeight: '700',
    color: '#b91c1c',
  },
  input: {
    height: 42,
    borderWidth: 1,
    borderColor: '#ef4444',
    borderRadius: 8,
    paddingHorizontal: 12,
    fontSize: 14,
    backgroundColor: '#ffffff',
  },
  errorText: {
    fontSize: 12,
    color: '#ef4444',
  },
  btnRow: {
    flexDirection: 'row',
    gap: 8,
    marginTop: 4,
  },
  confirmBtn: {
    flex: 1,
    height: 42,
    backgroundColor: '#dc2626',
    borderRadius: 8,
    justifyContent: 'center',
    alignItems: 'center',
  },
  disabledBtn: {
    opacity: 0.5,
  },
  confirmBtnText: {
    color: '#ffffff',
    fontSize: 13,
    fontWeight: '600',
  },
  cancelBtn: {
    height: 42,
    paddingHorizontal: 16,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#d1d5db',
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: 'transparent',
  },
  cancelBtnText: {
    color: '#6b7280',
    fontSize: 13,
    fontWeight: '500',
  },
});
