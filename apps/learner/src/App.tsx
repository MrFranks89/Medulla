import React, { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { Text, View, useWindowDimensions, Platform } from 'react-native';
import * as Picker from 'expo-document-picker';
import { File } from 'expo-file-system';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider, initialWindowMetrics } from 'react-native-safe-area-context';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { TESTO } from '@formazione/civis-ui/src/tema';
import { Button, Card, colors, useUiStyles } from './components/ui';
import { Avviso } from './components/lettore';
import { TemaIniziale } from './components/TemaIniziale';
import { Guscio, Pannello } from './components/Guscio';
import { CampoTesto } from './components/CampoTesto';
import { TestataNav, type AccountHeaderIdentity } from './components/TestataNav';
import { useIndietro } from './components/useIndietro';
import { ImportScreen } from './screens/ImportScreen';
import { CourseScreen } from './screens/CourseScreen';
import { EditorScreen } from './screens/EditorScreen';
import { SettingsScreen } from './screens/SettingsScreen';
import { ProfileNetworkScreen } from './screens/ProfileNetworkScreen';
import { GiochiScreen } from './screens/GiochiScreen';
import { CorsiScreen } from './screens/CorsiScreen';
import { leggiImpostazioni } from './api/settings';
import { apriImpostazioniAllAvvio } from './state/impostazioni';
import { navigate, initialNavigation } from './state/navigation';
import { corsoImportato } from './state/lettura';
import { recoverDraft as fetchDraft } from './api/generation';
import { apiUrl } from './api/documents';
import { getAuthToken, getMe } from './api/account';
import { notifyAccountDataChanged, subscribeAccountDataChanged } from './state/accountEvents';
import { captureInviteParamsFromLocation } from './state/inviteParams';
import { useStartupAuth } from './state/useStartupAuth';
import { AuthConfigProvider } from './state/AuthConfigContext';
import { AuthScreen } from './screens/AuthScreen';
import { ServerUnreachableView } from './components/ServerUnreachableView';
import { StartupLoadingView } from './components/StartupLoadingView';

export default function App() {
  return (
    <SafeAreaProvider initialMetrics={initialWindowMetrics}>
      <TemaIniziale>
        <Shell />
      </TemaIniziale>
    </SafeAreaProvider>
  );
}

// Importazione ed editor usano ancora components/ui.tsx, con colori chiari
// fissi: il tema unico arriva con il TASK-08 (decisioni 002 e 005).
const FONDO_STRUMENTI = '#f3f7f8';

export function Shell() {
  const C = usePalette(),
    { dark } = useTheme(),
    ui = useUiStyles();
  const [{ screen, selected, draft, profileTab }, dispatch] = useReducer(
    navigate,
    initialNavigation,
  );
  const { width } = useWindowDimensions();
  const [error, setError] = useState(''),
    [draftId, setDraftId] = useState(''),
    [loading, setLoading] = useState(false),
    [primoAvvio, setPrimoAvvio] = useState(false),
    [sessionEpoch, setSessionEpoch] = useState(0),
    [accountIdentity, setAccountIdentity] = useState<AccountHeaderIdentity | null>(null);
  const {
    authChecked,
    authSlow,
    authRequired,
    ocrAvailable,
    ocrAutoDefault,
    authError,
    token,
    recoveryPending,
    callbackError,
    setToken,
    completeRecovery,
    retry,
  } = useStartupAuth();
  const prevTokenRef = useRef<string | null>(token);
  useEffect(() => {
    void captureInviteParamsFromLocation();
  }, []);
  // M7: al logout, cambio utente o perdita sessione azzera completamente stato e rimonta gli screen utente.
  useEffect(() => {
    if (prevTokenRef.current !== token) {
      prevTokenRef.current = token;
      dispatch({ type: 'reset' });
      setError('');
      setDraftId('');
      setLoading(false);
      setPrimoAvvio(false);
      setAccountIdentity(null);
      setSessionEpoch((n) => n + 1);
    }
  }, [token]);
  // Identità account autenticato nella testata: mai mostrata prima dell'auth,
  // aggiornata subito al cambio sessione o modifica profilo.
  useEffect(() => {
    if (!authChecked || authError || recoveryPending || (authRequired && !token)) {
      setAccountIdentity(null);
      return;
    }
    let vivo = true;
    const caricaIdentita = () => {
      if (authRequired && !token) {
        if (vivo) setAccountIdentity(null);
        return;
      }
      getMe()
        .then((me) => {
          if (!vivo) return;
          if (me && typeof me.email === 'string' && me.email.trim()) {
            setAccountIdentity({
              email: me.email.trim(),
              displayName: me.nome_visualizzato?.trim() || null,
            });
          } else {
            setAccountIdentity(null);
          }
        })
        .catch(() => {
          if (vivo) setAccountIdentity(null);
        });
    };
    caricaIdentita();
    const unsub = subscribeAccountDataChanged(caricaIdentita);
    return () => {
      vivo = false;
      unsub();
    };
  }, [authChecked, authError, authRequired, recoveryPending, token, sessionEpoch]);
  // Senza fornitore configurato la prima schermata è Impostazioni (state/impostazioni.ts).
  useEffect(() => {
    if (!authChecked || authError || recoveryPending || (authRequired && !token)) return;
    let vivo = true;
    leggiImpostazioni()
      .then((stato) => {
        if (vivo && stato && apriImpostazioniAllAvvio(stato)) {
          setPrimoAvvio(true);
          dispatch({ type: 'screen', screen: 'settings' });
        }
      })
      .catch((e) => {
        if (vivo) setError(e instanceof Error ? e.message : 'Server non raggiungibile.');
      });
    return () => {
      vivo = false;
    };
  }, [authChecked, authError, authRequired, recoveryPending, token]);
  async function importCourse() {
    try {
      const picked = await Picker.getDocumentAsync({
        type: 'application/json',
        copyToCacheDirectory: true,
      });
      if (picked.canceled) return;
      const asset = picked.assets[0];
      const text =
        Platform.OS === 'web' ? await asset.file!.text() : await new File(asset.uri).text();
      dispatch({ type: 'imported', course: corsoImportato(text) });
      setError('');
    } catch {
      setError(
        'Corso JSON non valido: controlla struttura, fonti e riferimenti prima di importarlo.',
      );
    }
  }
  async function recoverDraft() {
    setLoading(true);
    setError('');
    try {
      if (!/^[a-zA-Z0-9_-]+$/.test(draftId)) throw new Error('ID corso non valido.');
      dispatch({ type: 'draft', draft: await fetchDraft(draftId) });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Corso non recuperabile.');
    } finally {
      setLoading(false);
    }
  }
  const tornaAiMateriali = useCallback(() => dispatch({ type: 'screen', screen: 'import' }), []);
  // Tasto Indietro Android: da qualsiasi schermata si torna ai Materiali.
  useIndietro(screen !== 'import', tornaAiMateriali);
  const isAmbienteLocale =
    typeof apiUrl === 'string' &&
    /^https?:\/\/(localhost|127\.0\.0\.1|10\.0\.2\.2)(:\d+)?(\/|$)/i.test(apiUrl);
  const piede = (
    <Text style={{ color: C.textDim, fontSize: TESTO.minuscolo }}>
      {isAmbienteLocale
        ? 'Medulla · ambiente locale — materiali e progressi sul tuo dispositivo'
        : 'Medulla · piattaforma di formazione — materiali e progressi sincronizzati'}
    </Text>
  );
  // Testata e pillole di navigazione estratte in components/TestataNav.tsx (§4.8).
  const testata = (
    <>
      <TestataNav
        dark={dark}
        width={width}
        screen={screen}
        selected={selected}
        draft={draft}
        dispatch={dispatch}
        onImportCourse={importCourse}
        accountIdentity={accountIdentity}
      />
      {!!error && <Avviso testo={error} errore />}
    </>
  );
  // Cornice chiara degli strumenti fino al TASK-08.
  const corniceStrumenti = {
    backgroundColor: dark ? C.bg : FONDO_STRUMENTI,
    borderRadius: 20,
    padding: width < 600 ? 12 : 24,
    gap: 28,
  } as const;
  if (!authChecked) {
    return (
      <>
        <StatusBar style={dark ? 'light' : 'dark'} />
        <StartupLoadingView slow={authSlow} />
      </>
    );
  }
  if (authError) {
    return <ServerUnreachableView onRetry={retry} />;
  }
  if (recoveryPending || (authRequired && !token)) {
    return (
      <>
        <StatusBar style={dark ? 'light' : 'dark'} />
        <AuthScreen
          key={recoveryPending ? 'recovery' : callbackError ? 'cb-err' : 'default'}
          initialMode={recoveryPending ? 'update_password' : callbackError ? 'login' : 'welcome'}
          initialError={callbackError}
          onAuthSuccess={() => {
            completeRecovery();
            getAuthToken().then(setToken);
          }}
        />
      </>
    );
  }

  // Importazione ed editor restano montati (nascosti) quando non attivi:
  // il documento estratto, le modifiche e la posizione di scroll non si perdono.
  return (
    <AuthConfigProvider
      authRequired={authRequired}
      ocrAvailable={ocrAvailable}
      ocrAutoDefault={ocrAutoDefault}
    >
      <StatusBar style={dark ? 'light' : 'dark'} />
      <Guscio key={`session-${sessionEpoch}`} sfondo={C.bg} testata={testata}>
        <Pannello attivo={screen === 'import'} persistente piede={piede}>
          <View style={corniceStrumenti}>
            <ImportScreen
              onDraft={(draft) => dispatch({ type: 'draft', draft })}
              onStartPractice={(course) => dispatch({ type: 'practice', course })}
              onNavigateReferral={() => dispatch({ type: 'profile', tab: 'referral' })}
              onNavigateDuels={() => dispatch({ type: 'profile', tab: 'duels' })}
              onNavigateGiochi={() => dispatch({ type: 'screen', screen: 'giochi' })}
            />
            <Card>
              <Text style={ui.subtitle}>Riprendi un corso salvato</Text>
              <Text style={ui.muted}>
                Inserisci l’ID restituito dal server. Un corso JSON importato rimane una sola
                anteprima locale.
              </Text>
              <CampoTesto
                accessibilityLabel="ID corso salvato"
                style={ui.input}
                placeholderTextColor={dark ? C.textVeryDim : colors.muted}
                value={draftId}
                onChangeText={setDraftId}
                autoCapitalize="none"
              />
              <Button
                label="Recupera corso"
                disabled={loading || !draftId.trim()}
                onPress={recoverDraft}
              />
            </Card>
          </View>
        </Pannello>
        {draft && (
          <Pannello attivo={screen === 'editor'} persistente piede={piede}>
            <View style={corniceStrumenti}>
              <EditorScreen
                key={draft.id}
                draft={draft}
                onChange={(nextDraft) => dispatch({ type: 'draft', draft: nextDraft })}
                onPublished={(publishedDraft) => {
                  notifyAccountDataChanged();
                  dispatch({ type: 'openCourse', draft: publishedDraft });
                }}
                onPreview={() => dispatch({ type: 'screen', screen: 'course' })}
              />
            </View>
          </Pannello>
        )}
        <Pannello attivo={screen === 'course'} piede={piede}>
          <CourseScreen
            key={selected ? `${selected.course.id}:${selected.course.version}` : 'demo'}
            currentCourse={selected?.course}
            kind={selected?.kind}
          />
        </Pannello>
        <Pannello attivo={screen === 'courses'} piede={piede}>
          <View style={corniceStrumenti}>
            <CorsiScreen
              onOpenCourse={(d) =>
                dispatch({ type: d.status === 'draft' ? 'draft' : 'openCourse', draft: d })
              }
              onNavigateMaterials={tornaAiMateriali}
            />
          </View>
        </Pannello>
        <Pannello attivo={screen === 'profile'} piede={piede}>
          <View style={corniceStrumenti}>
            <ProfileNetworkScreen
              initialTab={profileTab}
              onNavigateTab={(tab) => dispatch({ type: 'profile', tab })}
            />
          </View>
        </Pannello>
        <Pannello attivo={screen === 'giochi'} piede={piede}>
          <View style={corniceStrumenti}>
            <GiochiScreen
              onNavigateDuels={() => dispatch({ type: 'profile', tab: 'duels' })}
              onNavigateReferral={() => dispatch({ type: 'profile', tab: 'referral' })}
              onNavigateMaterials={tornaAiMateriali}
            />
          </View>
        </Pannello>
        <Pannello attivo={screen === 'settings'} piede={piede}>
          <SettingsScreen primoAvvio={primoAvvio} onChiudi={tornaAiMateriali} />
        </Pannello>
      </Guscio>
    </AuthConfigProvider>
  );
}
