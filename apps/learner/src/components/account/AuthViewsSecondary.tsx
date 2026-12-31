import React from 'react';
import { ActivityIndicator, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { ACCOUNT_MICROCOPY } from './microcopy';
import { type AuthMode } from './types';
import { authViewStyles as styles, type AuthViewProps } from './authViewStyles';

// Viste secondarie del flusso di autenticazione (verifica email e recupero
// password), estratte da AuthViews.tsx per la regola delle 400 righe.
// AuthViews.tsx le re-esporta: gli import esistenti non cambiano.

export function VerifyEmailView({
  dark,
  C,
  primaryColor,
  email,
  setEmail,
  resending = false,
  resendNotice = null,
  onResendConfirmation,
  onSwitchMode,
}: AuthViewProps & {
  email?: string;
  setEmail?: (s: string) => void;
  resending?: boolean;
  resendNotice?: string | null;
  onResendConfirmation?: () => void;
  onSwitchMode: (mode: AuthMode) => void;
}) {
  return (
    <View style={styles.viewSection}>
      <Text style={styles.verifyIcon}>✉️</Text>
      <Text style={[styles.subtitle, { fontWeight: '700' }, dark && { color: C.text }]}>
        Registrazione creata, in attesa di conferma email.
      </Text>
      <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
        {ACCOUNT_MICROCOPY['auth.verify.description']} Se il link è scaduto o non è arrivato, puoi
        richiederne uno nuovo senza creare un altro account.
      </Text>
      {setEmail && (
        <TextInput
          style={[styles.input, dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border }]}
          placeholder={ACCOUNT_MICROCOPY['auth.login.emailPlaceholder']}
          placeholderTextColor={dark ? '#888' : '#aaa'}
          value={email || ''}
          onChangeText={setEmail}
          autoCapitalize="none"
          keyboardType="email-address"
          accessibilityLabel="Campo email reinvio conferma"
        />
      )}
      {!!resendNotice && (
        <View style={styles.successBox}>
          <Text style={styles.successText}>{resendNotice}</Text>
        </View>
      )}
      {onResendConfirmation && (
        <TouchableOpacity
          style={[styles.secondaryBtn, dark && { borderColor: C.border, backgroundColor: C.surfaceHover }]}
          onPress={onResendConfirmation}
          disabled={resending}
          accessibilityRole="button"
          accessibilityLabel="Reinvia email di conferma"
        >
          {resending ? (
            <ActivityIndicator color={primaryColor} />
          ) : (
            <Text style={[styles.secondaryBtnText, dark && { color: C.text }]}>
              Reinvia email di conferma
            </Text>
          )}
        </TouchableOpacity>
      )}
      <TouchableOpacity
        style={[styles.primaryBtn, { backgroundColor: primaryColor }]}
        onPress={() => onSwitchMode('login')}
        accessibilityRole="button"
      >
        <Text style={styles.primaryBtnText}>{ACCOUNT_MICROCOPY['auth.verify.ctaDone']}</Text>
      </TouchableOpacity>
    </View>
  );
}

export function ResetPasswordView({
  dark,
  C,
  primaryColor,
  email,
  setEmail,
  loading,
  resetSuccess,
  onResetPassword,
  onSwitchMode,
}: AuthViewProps & {
  email: string;
  setEmail: (s: string) => void;
  loading: boolean;
  resetSuccess: boolean;
  onResetPassword: () => void;
  onSwitchMode: (mode: AuthMode) => void;
}) {
  if (resetSuccess) {
    return (
      <View style={styles.viewSection}>
        <View style={styles.successBox}>
          <Text style={styles.successText}>
            Link inviato con successo! Controlla la tua casella di posta per reimpostare la password.
          </Text>
          <TouchableOpacity
            onPress={() => onSwitchMode('login')}
            style={[styles.primaryBtn, { backgroundColor: primaryColor, marginTop: 16 }]}
            accessibilityRole="button"
          >
            <Text style={styles.primaryBtnText}>{ACCOUNT_MICROCOPY['auth.reset.backToLogin']}</Text>
          </TouchableOpacity>
        </View>
      </View>
    );
  }

  return (
    <View style={styles.viewSection}>
      <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
        {ACCOUNT_MICROCOPY['auth.reset.description']}
      </Text>
      <TextInput
        style={[styles.input, dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border }]}
        placeholder={ACCOUNT_MICROCOPY['auth.login.emailPlaceholder']}
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={email}
        onChangeText={setEmail}
        autoCapitalize="none"
        keyboardType="email-address"
        accessibilityLabel="Campo email recupero password"
      />
      <TouchableOpacity
        style={[styles.primaryBtn, { backgroundColor: primaryColor }]}
        onPress={onResetPassword}
        disabled={loading}
        accessibilityRole="button"
      >
        {loading ? (
          <ActivityIndicator color="#ffffff" />
        ) : (
          <Text style={styles.primaryBtnText}>{ACCOUNT_MICROCOPY['auth.reset.ctaSubmit']}</Text>
        )}
      </TouchableOpacity>
      <TouchableOpacity onPress={() => onSwitchMode('login')} style={styles.linkBtn} accessibilityRole="button">
        <Text style={[styles.linkBtnText, { color: primaryColor }]}>
          {ACCOUNT_MICROCOPY['auth.reset.backToLogin']}
        </Text>
      </TouchableOpacity>
    </View>
  );
}

export function UpdatePasswordView({
  dark,
  C,
  primaryColor,
  password,
  setPassword,
  passwordConfirm,
  setPasswordConfirm,
  loading,
  onUpdatePassword,
  onSwitchMode,
}: AuthViewProps & {
  password: string;
  setPassword: (s: string) => void;
  passwordConfirm: string;
  setPasswordConfirm: (s: string) => void;
  loading: boolean;
  onUpdatePassword: () => void;
  onSwitchMode: (mode: AuthMode) => void;
}) {
  return (
    <View style={styles.viewSection}>
      <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
        Scegli una nuova password per completare il ripristino del tuo account.
      </Text>
      <TextInput
        style={[
          styles.input,
          dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border },
        ]}
        placeholder="Nuova password (min 6 caratteri)"
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        accessibilityLabel="Campo nuova password"
      />
      <TextInput
        style={[
          styles.input,
          dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border },
        ]}
        placeholder="Conferma nuova password"
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={passwordConfirm}
        onChangeText={setPasswordConfirm}
        secureTextEntry
        accessibilityLabel="Campo conferma nuova password"
      />
      <TouchableOpacity
        style={[styles.primaryBtn, { backgroundColor: primaryColor }]}
        onPress={onUpdatePassword}
        disabled={loading}
        accessibilityRole="button"
        accessibilityLabel="Salva nuova password"
      >
        {loading ? (
          <ActivityIndicator color="#ffffff" />
        ) : (
          <Text style={styles.primaryBtnText}>Salva nuova password</Text>
        )}
      </TouchableOpacity>
      <TouchableOpacity
        onPress={() => onSwitchMode('login')}
        style={styles.linkBtn}
        accessibilityRole="button"
      >
        <Text style={[styles.linkBtnText, { color: primaryColor }]}>
          {ACCOUNT_MICROCOPY['auth.reset.backToLogin']}
        </Text>
      </TouchableOpacity>
    </View>
  );
}
