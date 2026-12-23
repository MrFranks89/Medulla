import React from 'react';
import { Modal, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';

export interface ProInfoModalProps {
  visible: boolean;
  email?: string | null;
  onClose: () => void;
  onNavigateReferral?: () => void;
}

export function ProInfoModal({
  visible,
  email,
  onClose,
  onNavigateReferral,
}: ProInfoModalProps) {
  const C = usePalette(),
    { dark } = useTheme();
  const primaryColor = C.indigoLight || '#4f46e5';

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.overlay}>
        <View
          style={[
            styles.card,
            dark && { backgroundColor: C.surfaceDark, borderColor: C.border },
          ]}
        >
          <View style={styles.badge}>
            <Text style={styles.badgeText}>VERSIONE PRO</Text>
          </View>
          <Text style={[styles.title, dark && { color: C.text }]}>
            La versione Pro non è ancora attivabile da qui
          </Text>
          <Text style={[styles.body, dark && { color: C.textMuted }]}>
            {email
              ? `Sei già autenticato con l’account ${email} (Piano Base). `
              : 'Sei già autenticato sul tuo account (Piano Base). '}
            L’attivazione diretta del piano Pro dall’app non è ancora disponibile: per informazioni o
            abilitazione contatta l’amministratore della piattaforma.
          </Text>
          <Text style={[styles.body, dark && { color: C.textMuted }]}>
            Nel frattempo puoi ottenere corsi extra gratuiti invitando amici dalla scheda «Invita
            Amici».
          </Text>

          <View style={styles.actions}>
            {onNavigateReferral && (
              <TouchableOpacity
                style={[
                  styles.secondaryBtn,
                  dark && { backgroundColor: C.surfaceHover, borderColor: C.border },
                ]}
                onPress={() => {
                  onClose();
                  onNavigateReferral();
                }}
                accessibilityRole="button"
                accessibilityLabel="Vai a Invita Amici"
              >
                <Text style={[styles.secondaryBtnText, dark && { color: C.text }]}>
                  Vai a Invita Amici
                </Text>
              </TouchableOpacity>
            )}
            <TouchableOpacity
              style={[styles.primaryBtn, { backgroundColor: primaryColor }]}
              onPress={onClose}
              accessibilityRole="button"
              accessibilityLabel="Chiudi informativa Pro"
            >
              <Text style={styles.primaryBtnText}>Chiudi</Text>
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
    maxWidth: 440,
    backgroundColor: '#ffffff',
    borderRadius: 16,
    padding: 22,
    borderWidth: 1,
    borderColor: '#e5e7eb',
    gap: 12,
  },
  badge: {
    alignSelf: 'flex-start',
    backgroundColor: '#fef3c7',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 10,
  },
  badgeText: {
    color: '#92400e',
    fontSize: 11,
    fontWeight: '700',
  },
  title: {
    fontSize: 18,
    fontWeight: '700',
    color: '#111827',
  },
  body: {
    fontSize: 14,
    lineHeight: 20,
    color: '#4b5563',
  },
  actions: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    flexWrap: 'wrap',
    gap: 10,
    marginTop: 6,
  },
  secondaryBtn: {
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#d1d5db',
    backgroundColor: '#f8fafc',
  },
  secondaryBtnText: {
    fontSize: 14,
    fontWeight: '600',
    color: '#1f2937',
  },
  primaryBtn: {
    paddingHorizontal: 18,
    paddingVertical: 11,
    borderRadius: 8,
  },
  primaryBtnText: {
    fontSize: 14,
    fontWeight: '700',
    color: '#ffffff',
  },
});
