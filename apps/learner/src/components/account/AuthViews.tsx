import React from 'react';
import {
  Text,
  TextInput,
  TouchableOpacity,
  View,
  ActivityIndicator,
} from 'react-native';
import { ACCOUNT_MICROCOPY } from './microcopy';
import { type AuthMode } from './types';
import { authViewStyles as styles, type AuthViewProps } from './authViewStyles';

type ViewProps = AuthViewProps;

// Re-export: verifica email e recupero password vivono in AuthViewsSecondary.tsx
// (regola delle 400 righe); gli import esistenti da questo modulo restano validi.
export { VerifyEmailView, ResetPasswordView, UpdatePasswordView } from './AuthViewsSecondary';

export function WelcomeView({
  dark,
  C,
  primaryColor,
  onSwitchMode,
}: ViewProps & { onSwitchMode: (mode: AuthMode) => void }) {
  return (
    <View style={styles.viewSection}>
      <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
        {ACCOUNT_MICROCOPY['auth.welcome.subtitle']}
      </Text>

      <TouchableOpacity
        style={[styles.primaryBtn, { backgroundColor: primaryColor }]}
        onPress={() => onSwitchMode('login')}
        accessibilityRole="button"
        accessibilityLabel="Vai al login con email"
      >
        <Text style={styles.primaryBtnText}>{ACCOUNT_MICROCOPY['auth.welcome.ctaLogin']}</Text>
      </TouchableOpacity>

      <TouchableOpacity
        style={[styles.secondaryBtn, dark && { borderColor: C.border, backgroundColor: C.surfaceHover }]}
        onPress={() => onSwitchMode('register')}
        accessibilityRole="button"
        accessibilityLabel="Vai alla registrazione"
      >
        <Text style={[styles.secondaryBtnText, dark && { color: C.text }]}>
          {ACCOUNT_MICROCOPY['auth.welcome.ctaRegister']}
        </Text>
      </TouchableOpacity>

      <Text style={[styles.hintText, dark && { color: C.textMuted }]}>
        {ACCOUNT_MICROCOPY['auth.welcome.guestNote']}
      </Text>
    </View>
  );
}

export function LoginView({
  dark,
  C,
  primaryColor,
  email,
  setEmail,
  password,
  setPassword,
  loading,
  onLogin,
  onSwitchMode,
  showResendConfirmation = false,
  resending = false,
  resendNotice = null,
  onResendConfirmation,
}: ViewProps & {
  email: string;
  setEmail: (s: string) => void;
  password: string;
  setPassword: (s: string) => void;
  loading: boolean;
  onLogin: () => void;
  onSwitchMode: (mode: AuthMode) => void;
  showResendConfirmation?: boolean;
  resending?: boolean;
  resendNotice?: string | null;
  onResendConfirmation?: () => void;
}) {
  return (
    <View style={styles.viewSection}>
      <TextInput
        style={[styles.input, dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border }]}
        placeholder={ACCOUNT_MICROCOPY['auth.login.emailPlaceholder']}
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={email}
        onChangeText={setEmail}
        autoCapitalize="none"
        keyboardType="email-address"
        accessibilityLabel="Campo email login"
      />
      <TextInput
        style={[styles.input, dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border }]}
        placeholder={ACCOUNT_MICROCOPY['auth.login.passwordPlaceholder']}
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        accessibilityLabel="Campo password login"
      />

      <TouchableOpacity
        style={[styles.primaryBtn, { backgroundColor: primaryColor }]}
        onPress={onLogin}
        disabled={loading}
        accessibilityRole="button"
        accessibilityLabel="Effettua il login"
      >
        {loading ? (
          <ActivityIndicator color="#ffffff" />
        ) : (
          <Text style={styles.primaryBtnText}>{ACCOUNT_MICROCOPY['auth.login.ctaSubmit']}</Text>
        )}
      </TouchableOpacity>

      {!!resendNotice && (
        <View style={styles.successBox}>
          <Text style={styles.successText}>{resendNotice}</Text>
        </View>
      )}

      {showResendConfirmation && onResendConfirmation && (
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

      <TouchableOpacity onPress={() => onSwitchMode('reset_password')} style={styles.linkBtn} accessibilityRole="button">
        <Text style={[styles.linkBtnText, { color: primaryColor }]}>
          {ACCOUNT_MICROCOPY['auth.login.forgotPassword']}
        </Text>
      </TouchableOpacity>

      <TouchableOpacity onPress={() => onSwitchMode('register')} style={styles.linkBtn} accessibilityRole="button">
        <Text style={[styles.linkBtnText, { color: primaryColor }]}>
          {ACCOUNT_MICROCOPY['auth.login.noAccount']}
        </Text>
      </TouchableOpacity>
    </View>
  );
}

export function RegisterView({
  dark,
  C,
  primaryColor,
  nomeVisualizzato,
  setNomeVisualizzato,
  email,
  setEmail,
  password,
  setPassword,
  passwordConfirm,
  setPasswordConfirm,
  referralCode,
  setReferralCode,
  loading,
  onRegister,
  onSwitchMode,
}: ViewProps & {
  nomeVisualizzato: string;
  setNomeVisualizzato: (s: string) => void;
  email: string;
  setEmail: (s: string) => void;
  password: string;
  setPassword: (s: string) => void;
  passwordConfirm: string;
  setPasswordConfirm: (s: string) => void;
  referralCode: string;
  setReferralCode: (s: string) => void;
  loading: boolean;
  onRegister: () => void;
  onSwitchMode: (mode: AuthMode) => void;
}) {
  return (
    <View style={styles.viewSection}>
      <TextInput
        style={[styles.input, dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border }]}
        placeholder={ACCOUNT_MICROCOPY['auth.register.namePlaceholder']}
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={nomeVisualizzato}
        onChangeText={setNomeVisualizzato}
        maxLength={40}
        accessibilityLabel="Campo nome visualizzato"
      />
      <TextInput
        style={[styles.input, dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border }]}
        placeholder={ACCOUNT_MICROCOPY['auth.register.emailPlaceholder']}
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={email}
        onChangeText={setEmail}
        autoCapitalize="none"
        keyboardType="email-address"
        accessibilityLabel="Campo email registrazione"
      />
      <TextInput
        style={[styles.input, dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border }]}
        placeholder={ACCOUNT_MICROCOPY['auth.register.passwordPlaceholder']}
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        accessibilityLabel="Campo password registrazione"
      />
      <TextInput
        style={[styles.input, dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border }]}
        placeholder="Conferma password"
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={passwordConfirm}
        onChangeText={setPasswordConfirm}
        secureTextEntry
        accessibilityLabel="Campo conferma password registrazione"
      />
      <TextInput
        style={[styles.input, dark && { backgroundColor: C.surfaceHover, color: C.text, borderColor: C.border }]}
        placeholder={ACCOUNT_MICROCOPY['auth.register.referralPlaceholder']}
        placeholderTextColor={dark ? '#888' : '#aaa'}
        value={referralCode}
        onChangeText={setReferralCode}
        autoCapitalize="characters"
        accessibilityLabel="Campo codice invito referral opzionale"
      />

      <TouchableOpacity
        style={[styles.primaryBtn, { backgroundColor: primaryColor }]}
        onPress={onRegister}
        disabled={loading}
        accessibilityRole="button"
        accessibilityLabel="Completa registrazione"
      >
        {loading ? (
          <ActivityIndicator color="#ffffff" />
        ) : (
          <Text style={styles.primaryBtnText}>{ACCOUNT_MICROCOPY['auth.register.ctaSubmit']}</Text>
        )}
      </TouchableOpacity>

      <TouchableOpacity onPress={() => onSwitchMode('login')} style={styles.linkBtn} accessibilityRole="button">
        <Text style={[styles.linkBtnText, { color: primaryColor }]}>
          {ACCOUNT_MICROCOPY['auth.register.hasAccount']}
        </Text>
      </TouchableOpacity>
    </View>
  );
}
