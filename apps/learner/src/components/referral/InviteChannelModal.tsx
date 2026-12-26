import React, { useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Linking,
  Modal,
  Platform,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import {
  buildWhatsAppShareUrl,
  prepareWhatsAppInvite,
  sendEmailInvite,
} from '../../api/referral';

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export interface InviteChannelModalProps {
  visible: boolean;
  codice: string;
  inviterName?: string | null;
  onClose: () => void;
}

type ChannelStep = 'choose' | 'email';

export function InviteChannelModal({
  visible,
  onClose,
}: InviteChannelModalProps) {
  const C = usePalette();
  const { dark } = useTheme();
  const primaryColor = C.indigoLight || '#4f46e5';

  const [step, setStep] = useState<ChannelStep>('choose');
  const [recipientEmail, setRecipientEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [pendingWaUrl, setPendingWaUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!visible) {
      setStep('choose');
      setRecipientEmail('');
      setBusy(false);
      setStatusMessage('');
      setErrorMessage('');
      setPendingWaUrl(null);
    }
  }, [visible]);

  useEffect(() => {
    if (!visible || Platform.OS !== 'web' || typeof window === 'undefined') return;
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [visible, busy, onClose]);

  async function handleWhatsApp() {
    if (busy) return;
    setBusy(true);
    setErrorMessage('');
    setStatusMessage('');
    setPendingWaUrl(null);

    const isWeb =
      Platform.OS === 'web' && typeof window !== 'undefined' && typeof window.open === 'function';
    let popup: Window | null = null;
    if (isWeb) {
      popup = window.open('about:blank', '_blank');
      if (popup) {
        try {
          popup.opener = null;
        } catch {
          // ignore cross-realm opener assignment errors
        }
      }
    }

    try {
      const prepared = await prepareWhatsAppInvite();
      if (!prepared?.messaggio || !prepared?.link) {
        throw new Error('Risposta invito WhatsApp non valida.');
      }
      const waUrl = buildWhatsAppShareUrl(prepared.messaggio);
      if (isWeb) {
        if (popup && !popup.closed) {
          popup.location.replace(waUrl);
          setStatusMessage('Si apre WhatsApp: scegli il contatto e conferma l’invio');
        } else {
          setPendingWaUrl(waUrl);
          setStatusMessage(
            'Il browser ha bloccato l’apertura automatica di WhatsApp. Premi Apri WhatsApp qui sotto per continuare.',
          );
        }
      } else {
        await Linking.openURL(waUrl);
        setStatusMessage('Si apre WhatsApp: scegli il contatto e conferma l’invio');
      }
    } catch (e) {
      if (popup && !popup.closed) {
        try {
          popup.close();
        } catch {
          // ignore popup close errors
        }
      }
      setErrorMessage(
        e instanceof Error ? e.message : 'Impossibile aprire WhatsApp in questo momento.',
      );
    } finally {
      setBusy(false);
    }
  }

  function handleOpenPendingWhatsApp() {
    if (!pendingWaUrl) return;
    if (typeof window !== 'undefined' && typeof window.open === 'function') {
      window.open(pendingWaUrl, '_blank', 'noopener,noreferrer');
    } else {
      void Linking.openURL(pendingWaUrl);
    }
    setPendingWaUrl(null);
    setStatusMessage('Si apre WhatsApp: scegli il contatto e conferma l’invio');
  }

  async function handleSendEmail() {
    if (busy) return;
    const cleanEmail = recipientEmail.trim().toLowerCase();
    if (!cleanEmail || !EMAIL_RE.test(cleanEmail)) {
      setErrorMessage('Inserisci un indirizzo email valido.');
      return;
    }
    setBusy(true);
    setErrorMessage('');
    setStatusMessage('');
    try {
      const res = await sendEmailInvite(cleanEmail);
      if (res.email_stato === 'sent') {
        setRecipientEmail('');
        setStatusMessage(
          res.duplicato
            ? 'Invito già inviato a questo indirizzo.'
            : 'Invito email inviato con successo.',
        );
      } else {
        setErrorMessage('Invio email non confermato dal server. Riprova più tardi.');
      }
    } catch (e) {
      setErrorMessage(
        e instanceof Error ? e.message : 'Impossibile inviare l’invito email.',
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.overlay}>
        <View
          accessibilityViewIsModal
          style={[
            styles.card,
            dark && { backgroundColor: C.surfaceDark, borderColor: C.border },
          ]}
        >
          <View style={styles.header}>
            <Text style={[styles.title, dark && { color: C.text }]}>
              Scegli come inviare l’invito
            </Text>
            <TouchableOpacity
              accessibilityRole="button"
              accessibilityLabel="Chiudi finestra invito"
              disabled={busy}
              onPress={onClose}
              style={styles.closeBtn}
            >
              <Text style={[styles.closeText, dark && { color: C.textMuted }]}>✕</Text>
            </TouchableOpacity>
          </View>

          {!!errorMessage && <Text style={styles.errorText}>{errorMessage}</Text>}
          {!!statusMessage && <Text style={styles.okText}>{statusMessage}</Text>}
          {!!pendingWaUrl && (
            <TouchableOpacity
              accessibilityRole="button"
              accessibilityLabel="Apri WhatsApp"
              onPress={handleOpenPendingWhatsApp}
              style={[styles.channelBtn, styles.whatsappBtn]}
            >
              <Text style={styles.channelBtnText}>Apri WhatsApp</Text>
            </TouchableOpacity>
          )}

          {step === 'choose' ? (
            <View style={styles.channelRow}>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel="Invia invito con WhatsApp"
                disabled={busy}
                onPress={() => void handleWhatsApp()}
                style={[styles.channelBtn, styles.whatsappBtn, busy && styles.disabled]}
              >
                {busy ? (
                  <ActivityIndicator size="small" color="#ffffff" />
                ) : (
                  <Text style={styles.channelBtnText}>WhatsApp</Text>
                )}
              </TouchableOpacity>

              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel="Invia invito con Email"
                disabled={busy}
                onPress={() => {
                  setErrorMessage('');
                  setStatusMessage('');
                  setStep('email');
                }}
                style={[
                  styles.channelBtn,
                  { backgroundColor: primaryColor },
                  busy && styles.disabled,
                ]}
              >
                <Text style={styles.channelBtnText}>Email</Text>
              </TouchableOpacity>
            </View>
          ) : (
            <View style={styles.emailForm}>
              <Text style={[styles.label, dark && { color: C.text }]}>
                Email della persona da invitare
              </Text>
              <TextInput
                accessibilityLabel="Email destinatario invito"
                placeholder="nome@esempio.it"
                placeholderTextColor={dark ? '#94a3b8' : '#64748b'}
                value={recipientEmail}
                onChangeText={setRecipientEmail}
                keyboardType="email-address"
                autoCapitalize="none"
                autoCorrect={false}
                editable={!busy}
                style={[
                  styles.input,
                  dark && {
                    color: C.text,
                    borderColor: C.border,
                    backgroundColor: C.surfaceHover,
                  },
                ]}
              />
              <View style={styles.formActions}>
                <TouchableOpacity
                  accessibilityRole="button"
                  accessibilityLabel="Invia invito email"
                  disabled={busy}
                  onPress={() => void handleSendEmail()}
                  style={[
                    styles.submitBtn,
                    { backgroundColor: primaryColor },
                    busy && styles.disabled,
                  ]}
                >
                  {busy ? (
                    <ActivityIndicator size="small" color="#ffffff" />
                  ) : (
                    <Text style={styles.channelBtnText}>Invia invito</Text>
                  )}
                </TouchableOpacity>
                <TouchableOpacity
                  accessibilityRole="button"
                  accessibilityLabel="Torna alla scelta canale"
                  disabled={busy}
                  onPress={() => {
                    setStep('choose');
                    setErrorMessage('');
                    setStatusMessage('');
                  }}
                  style={[styles.cancelBtn, dark && { borderColor: C.border }]}
                >
                  <Text style={[styles.cancelText, dark && { color: C.textMuted }]}>Indietro</Text>
                </TouchableOpacity>
              </View>
            </View>
          )}

          <TouchableOpacity
            accessibilityRole="button"
            accessibilityLabel="Annulla invito"
            disabled={busy}
            onPress={onClose}
            style={[styles.footerClose, dark && { borderColor: C.border }]}
          >
            <Text style={[styles.cancelText, dark && { color: C.textMuted }]}>Chiudi</Text>
          </TouchableOpacity>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  overlay: {
    flex: 1,
    backgroundColor: 'rgba(15,23,42,0.55)',
    justifyContent: 'center',
    alignItems: 'center',
    padding: 16,
  },
  card: {
    width: '100%',
    maxWidth: 440,
    backgroundColor: '#ffffff',
    borderRadius: 16,
    borderWidth: 1,
    borderColor: '#e2e8f0',
    padding: 20,
    gap: 14,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: 8,
  },
  title: { fontSize: 18, fontWeight: '800', color: '#0f172a', flex: 1 },
  closeBtn: { padding: 6, minWidth: 36, alignItems: 'center' },
  closeText: { fontSize: 16, fontWeight: '700', color: '#64748b' },
  channelRow: { flexDirection: 'row', gap: 12 },
  channelBtn: {
    flex: 1,
    minHeight: 48,
    borderRadius: 10,
    justifyContent: 'center',
    alignItems: 'center',
    paddingHorizontal: 14,
  },
  whatsappBtn: { backgroundColor: '#16a34a' },
  channelBtnText: { color: '#ffffff', fontSize: 15, fontWeight: '700' },
  emailForm: { gap: 10 },
  label: { fontSize: 13, fontWeight: '600', color: '#1e293b' },
  input: {
    height: 46,
    borderWidth: 1,
    borderColor: '#cbd5e1',
    borderRadius: 10,
    paddingHorizontal: 12,
    fontSize: 14,
    backgroundColor: '#ffffff',
    color: '#0f172a',
  },
  formActions: { flexDirection: 'row', gap: 10 },
  submitBtn: {
    flex: 1,
    minHeight: 44,
    borderRadius: 10,
    justifyContent: 'center',
    alignItems: 'center',
  },
  cancelBtn: {
    minHeight: 44,
    paddingHorizontal: 16,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: '#cbd5e1',
    justifyContent: 'center',
    alignItems: 'center',
  },
  footerClose: {
    minHeight: 42,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: '#e2e8f0',
    justifyContent: 'center',
    alignItems: 'center',
  },
  cancelText: { fontSize: 13, fontWeight: '600', color: '#475569' },
  errorText: { fontSize: 13, fontWeight: '600', color: '#b91c1c' },
  okText: { fontSize: 13, fontWeight: '600', color: '#15803d' },
  disabled: { opacity: 0.6 },
});
