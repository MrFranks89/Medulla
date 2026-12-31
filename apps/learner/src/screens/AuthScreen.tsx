import React, { useEffect, useState } from 'react';
import {
  StyleSheet,
  Text,
  View,
  ScrollView,
  KeyboardAvoidingView,
  Platform,
} from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { type UtenteVista } from '@formazione/contracts';
import { type AuthMode } from '../components/account/types';
import { ACCOUNT_MICROCOPY } from '../components/account/microcopy';
import {
  WelcomeView,
  LoginView,
  RegisterView,
  VerifyEmailView,
  ResetPasswordView,
  UpdatePasswordView,
} from '../components/account/AuthViews';
import {
  signInWithEmail,
  signUpWithEmail,
  requestPasswordReset,
  getAuthToken,
  getMe,
} from '../api/account';
import { updateRecoveredPassword } from '../api/accountRecovery';
import { AuthUiError, resendSignupConfirmation } from '../api/authErrors';
import {
  captureInviteParamsFromLocation,
  clearPendingInviteParams,
  hasPendingInvite,
} from '../state/inviteParams';

export function AuthScreen({
  onAuthSuccess,
  initialMode = 'welcome',
  initialReferralCode = '',
  initialError = null,
}: {
  onAuthSuccess: (utente: UtenteVista) => void;
  initialMode?: AuthMode;
  initialReferralCode?: string;
  initialError?: string | null;
}) {
  const C = usePalette();
  const { dark } = useTheme();
  const primaryColor = C.indigoLight || '#4f46e5';

  const [mode, setMode] = useState<AuthMode>(initialMode);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [passwordConfirm, setPasswordConfirm] = useState('');
  const [nomeVisualizzato, setNomeVisualizzato] = useState('');
  const [referralCode, setReferralCode] = useState(initialReferralCode);
  const [pendingInviteToken, setPendingInviteToken] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState<string | null>(initialError);
  const [infoNotice, setInfoNotice] = useState<string | null>(null);
  const [resendNotice, setResendNotice] = useState<string | null>(null);
  const [canResendConfirmation, setCanResendConfirmation] = useState<boolean>(() =>
    Boolean(initialError && /scadut|expired|conferma|non valido/i.test(initialError)),
  );
  const [resetSuccess, setResetSuccess] = useState(false);

  useEffect(() => {
    let active = true;
    void captureInviteParamsFromLocation().then((params) => {
      if (!active || !params) return;
      if (params.referralCode && !referralCode.trim()) setReferralCode(params.referralCode);
      if (params.inviteToken) setPendingInviteToken(params.inviteToken);
      if (params.email && !email.trim()) setEmail(params.email);
      // Link di invito: apre direttamente la creazione account senza passare da welcome/login
      if (initialMode === 'welcome' && !initialError && hasPendingInvite(params)) {
        setMode('register');
      }
    });
    return () => {
      active = false;
    };
  }, []);

  const resetForm = () => {
    setError(null);
    setInfoNotice(null);
    setResendNotice(null);
    setLoading(false);
    setResetSuccess(false);
  };

  const switchMode = (newMode: AuthMode) => {
    resetForm();
    setMode(newMode);
  };

  const handleResendConfirmation = async () => {
    setResending(true);
    setError(null);
    setResendNotice(null);
    try {
      const res = await resendSignupConfirmation(email);
      setResendNotice(res.message);
    } catch (e: any) {
      setError(e?.message || 'Impossibile reinviare l’email di conferma.');
    } finally {
      setResending(false);
    }
  };

  const handleLogin = async () => {
    if (!email.trim() || !password) {
      setError('Inserisci sia email che password.');
      return;
    }
    setLoading(true);
    setError(null);
    setInfoNotice(null);
    setResendNotice(null);
    try {
      await signInWithEmail(email.trim(), password);
      const user = await getMe();
      await clearPendingInviteParams();
      onAuthSuccess(user);
    } catch (e: any) {
      if (e instanceof AuthUiError && e.kind === 'email_not_confirmed') {
        setCanResendConfirmation(true);
      } else {
        setCanResendConfirmation(false);
      }
      setError(e?.message || 'Errore durante l’accesso.');
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async () => {
    if (!email.trim() || !password) {
      setError('Inserisci email e password.');
      return;
    }
    if (password.length < 6) {
      setError('La password deve contenere almeno 6 caratteri.');
      return;
    }
    if (password !== passwordConfirm) {
      setError('Le due password non coincidono: controllale e riprova.');
      return;
    }
    setLoading(true);
    setError(null);
    setInfoNotice(null);
    try {
      const res = await signUpWithEmail(email.trim(), password, {
        nome_visualizzato: nomeVisualizzato.trim() || undefined,
        referral_code: referralCode.trim() || undefined,
        invite_token: pendingInviteToken || undefined,
      });
      if (res.session || res.access_token) {
        if (res.user?.email_confirmed_at) {
          setInfoNotice('Email già confermata: accesso effettuato.');
        }
        await clearPendingInviteParams();
        const user = await getMe();
        onAuthSuccess(user);
      } else {
        // Conserva il contesto invito finché l'email non viene confermata!
        setCanResendConfirmation(true);
        switchMode('verify_email');
      }
    } catch (e: any) {
      if (e instanceof AuthUiError && e.kind === 'already_registered') {
        setCanResendConfirmation(true);
      }
      setError(e?.message || 'Errore durante la registrazione.');
    } finally {
      setLoading(false);
    }
  };

  const handleResetPassword = async () => {
    if (!email.trim()) {
      setError('Inserisci l’indirizzo email.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await requestPasswordReset(email.trim());
      setResetSuccess(true);
    } catch (e: any) {
      setError(e.message || 'Errore durante l’invio del link.');
    } finally {
      setLoading(false);
    }
  };

  const handleUpdatePassword = async () => {
    if (!password || password.length < 6) {
      setError('La nuova password deve contenere almeno 6 caratteri.');
      return;
    }
    if (password !== passwordConfirm) {
      setError('Le due password non coincidono: controllale e riprova.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const currentToken = await getAuthToken();
      if (!currentToken) throw new Error('Sessione di ripristino scaduta. Richiedi un nuovo link.');
      await updateRecoveredPassword(password, currentToken);
      const user = await getMe();
      onAuthSuccess(user);
    } catch (e: any) {
      setError(e.message || 'Impossibile aggiornare la password.');
    } finally {
      setLoading(false);
    }
  };

  const getTitle = () => {
    switch (mode) {
      case 'login':
        return ACCOUNT_MICROCOPY['auth.login.title'];
      case 'register':
        return ACCOUNT_MICROCOPY['auth.register.title'];
      case 'verify_email':
        return ACCOUNT_MICROCOPY['auth.verify.title'];
      case 'reset_password':
        return ACCOUNT_MICROCOPY['auth.reset.title'];
      case 'update_password':
        return 'Imposta nuova password';
      case 'welcome':
      default:
        return ACCOUNT_MICROCOPY['auth.welcome.title'];
    }
  };

  return (
    <KeyboardAvoidingView
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      style={[styles.container, { backgroundColor: C.bg }]}
    >
      <View
        style={[
          styles.card,
          {
            backgroundColor: dark ? C.surface || '#1e293b' : '#ffffff',
            borderColor: dark ? C.border || '#334155' : '#e2e8f0',
          },
        ]}
      >
        <View
          style={[
            styles.header,
            { borderBottomColor: dark ? 'rgba(255,255,255,0.08)' : '#f1f5f9' },
          ]}
        >
          <Text style={[styles.headerTitle, { color: dark ? '#f8fafc' : '#0f172a' }]}>
            {getTitle()}
          </Text>
        </View>

        <ScrollView contentContainerStyle={styles.bodyScroll} keyboardShouldPersistTaps="handled">
          {!!infoNotice && (
            <View style={[styles.errorBox, { backgroundColor: '#dcfce7', borderColor: '#86efac' }]}>
              <Text style={[styles.errorText, { color: '#166534' }]}>{infoNotice}</Text>
            </View>
          )}
          {error && (
            <View style={styles.errorBox}>
              <Text style={styles.errorText}>{error}</Text>
            </View>
          )}

          {mode === 'welcome' && (
            <WelcomeView dark={dark} C={C} primaryColor={primaryColor} onSwitchMode={switchMode} />
          )}

          {mode === 'login' && (
            <LoginView
              dark={dark} C={C} primaryColor={primaryColor}
              email={email} setEmail={setEmail} password={password} setPassword={setPassword}
              loading={loading} onLogin={handleLogin} onSwitchMode={switchMode}
              showResendConfirmation={canResendConfirmation}
              resending={resending} resendNotice={resendNotice}
              onResendConfirmation={() => void handleResendConfirmation()}
            />
          )}

          {mode === 'register' && (
            <RegisterView
              dark={dark} C={C} primaryColor={primaryColor}
              email={email} setEmail={setEmail} password={password} setPassword={setPassword}
              passwordConfirm={passwordConfirm} setPasswordConfirm={setPasswordConfirm}
              nomeVisualizzato={nomeVisualizzato} setNomeVisualizzato={setNomeVisualizzato}
              referralCode={referralCode} setReferralCode={setReferralCode}
              loading={loading} onRegister={handleRegister} onSwitchMode={switchMode}
            />
          )}

          {mode === 'verify_email' && (
            <VerifyEmailView
              dark={dark} C={C} primaryColor={primaryColor}
              email={email} setEmail={setEmail}
              resending={resending} resendNotice={resendNotice}
              onResendConfirmation={() => void handleResendConfirmation()}
              onSwitchMode={switchMode}
            />
          )}

          {mode === 'reset_password' && (
            <ResetPasswordView
              dark={dark}
              C={C}
              primaryColor={primaryColor}
              email={email}
              setEmail={setEmail}
              loading={loading}
              resetSuccess={resetSuccess}
              onResetPassword={handleResetPassword}
              onSwitchMode={switchMode}
            />
          )}

          {mode === 'update_password' && (
            <UpdatePasswordView
              dark={dark}
              C={C}
              primaryColor={primaryColor}
              password={password}
              setPassword={setPassword}
              passwordConfirm={passwordConfirm}
              setPasswordConfirm={setPasswordConfirm}
              loading={loading}
              onUpdatePassword={handleUpdatePassword}
              onSwitchMode={switchMode}
            />
          )}
        </ScrollView>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 16,
    width: '100%',
  },
  card: {
    width: '100%',
    maxWidth: 440,
    maxHeight: '92%',
    borderRadius: 20,
    borderWidth: 1,
    overflow: 'hidden',
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.12,
    shadowRadius: 16,
    elevation: 8,
  },
  header: {
    paddingHorizontal: 24,
    paddingVertical: 18,
    borderBottomWidth: 1,
  },
  headerTitle: {
    fontSize: 20,
    fontWeight: '800',
  },
  bodyScroll: {
    padding: 24,
  },
  errorBox: {
    backgroundColor: '#fee2e2',
    borderWidth: 1,
    borderColor: '#fca5a5',
    borderRadius: 10,
    padding: 12,
    marginBottom: 16,
  },
  errorText: {
    color: '#991b1b',
    fontSize: 13,
    fontWeight: '500',
  },
});
