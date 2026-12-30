import React, { useState, useEffect, useCallback } from 'react';
import { Text, View, TouchableOpacity, ScrollView, ActivityIndicator } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { type UtenteVista, type ReferralStato, type DuelloVista } from '@formazione/contracts';
import { deleteAccount, getAuthToken, getMe, patchMe, signOut } from '../api/account';
import { getReferralMe } from '../api/referral';
import { getDuels } from '../api/duels';
import { getMyVouchers, type VoucherItem } from '../api/vouchers';
import {
  AccountDeletionSection,
  AdBannerPlaceholder,
  AuthModal,
  ProfileCard,
  VouchersCard,
} from '../components/account';
import { subscribeAccountDataChanged } from '../state/accountEvents';
import { ReferralCard, RedeemCodeModal } from '../components/referral';
import {
  ProDuelGuardCard,
  ProInfoModal,
  DuelsHubCard,
  CreateDuelModal,
  DuelInvitePreviewModal,
  DuelPlayModal,
  DuelResultModal,
} from '../components/duels';
import { type ProfileTab } from '../state/navigation';
import { useAuthConfig } from '../state/AuthConfigContext';
import { useDuelsState } from '../state/useDuelsState';
import { AccountStatusCard, profileNetworkStyles as styles } from './ProfileNetworkStyles';

export interface ProfileNetworkScreenProps {
  initialTab?: ProfileTab;
  onNavigateTab?: (tab: ProfileTab) => void;
}

type AccountLoadState = 'loading' | 'ready' | 'unauthenticated' | 'network_error';

export function ProfileNetworkScreen({
  initialTab = 'profile',
  onNavigateTab,
}: ProfileNetworkScreenProps) {
  const C = usePalette(),
    { dark } = useTheme();
  const { authRequired } = useAuthConfig();
  const primaryColor = C.indigoLight || '#4f46e5';

  const [activeTab, setActiveTab] = useState<ProfileTab>(authRequired ? initialTab : 'profile');
  const [utente, setUtente] = useState<UtenteVista | null>(null);
  const [referralStato, setReferralStato] = useState<ReferralStato | null>(null);
  const [duelli, setDuelli] = useState<DuelloVista[]>([]);
  const [vouchers, setVouchers] = useState<VoucherItem[]>([]);
  const [accountState, setAccountState] = useState<AccountLoadState>('loading');
  const [loadError, setLoadError] = useState<string | null>(null);

  const [showAuth, setShowAuth] = useState(false);
  const [showProInfo, setShowProInfo] = useState(false);
  const [showRedeem, setShowRedeem] = useState(false);

  useEffect(() => {
    if (!authRequired) setActiveTab('profile');
    else if (initialTab) setActiveTab(initialTab);
  }, [initialTab, authRequired]);

  const ricaricaDati = useCallback(async () => {
    setAccountState('loading');
    setLoadError(null);
    try {
      const token = await getAuthToken();
      if (authRequired && !token) {
        setUtente(null);
        setReferralStato(null);
        setDuelli([]);
        setAccountState('unauthenticated');
        return;
      }
      const u = await getMe();
      setUtente(u);
      setAccountState('ready');
      const [ref, d, v] = await Promise.all([
        getReferralMe().catch(() => null),
        getDuels().catch(() => []),
        getMyVouchers().catch(() => []),
      ]);
      setReferralStato(ref);
      setDuelli(d);
      setVouchers(v);
    } catch (err) {
      const stillHasToken = await getAuthToken().catch(() => null);
      const msg = err instanceof Error ? err.message : '';
      const errStatus = (err as { status?: number })?.status;
      const errCode = (err as { code?: string | null })?.code;
      const isAuthCode =
        errCode === 'AUTH_TOKEN_MISSING' ||
        errCode === 'AUTH_TOKEN_INVALID' ||
        errCode === 'AUTH_TOKEN_EXPIRED' ||
        errCode === 'ACCOUNT_DELETED';
      const isAuthErr =
        errStatus === 401 ||
        isAuthCode ||
        (authRequired && !stillHasToken) ||
        /\b401\b|non autorizzat|sessione scaduta|accedi per continuare/i.test(msg);
      if (isAuthErr) {
        setUtente(null); setReferralStato(null); setDuelli([]); setAccountState('unauthenticated');
      } else {
        setLoadError(msg || 'Connessione non disponibile. Controlla la rete e riprova.');
        setAccountState('network_error');
      }
    }
  }, [authRequired]);

  useEffect(() => {
    ricaricaDati();
    return subscribeAccountDataChanged(() => {
      void ricaricaDati();
    });
  }, [ricaricaDati]);

  const handleTabChange = (t: ProfileTab) => {
    setActiveTab(t);
    onNavigateTab?.(t);
  };

  const isAuthenticatedUser =
    accountState === 'ready' && !!utente && (!authRequired || utente.user_id !== 'local');
  const isPro =
    isAuthenticatedUser &&
    (utente?.piano_effettivo === 'pro' ||
      utente?.piano_effettivo === 'ultra' ||
      utente?.is_admin === true);
  const loading = accountState === 'loading';
  const duelsState = useDuelsState({
    isAuthenticated: isAuthenticatedUser,
    isPro,
    onRefreshDuels: ricaricaDati,
  });

  return (
    <View style={styles.container}>
      <View style={styles.tabBar}>
        <TouchableOpacity
          accessibilityRole="tab"
          accessibilityLabel="Scheda Profilo"
          accessibilityState={{ selected: activeTab === 'profile' }}
          style={[
            styles.tabItem,
            activeTab === 'profile' && { backgroundColor: primaryColor },
            dark && activeTab !== 'profile' && { backgroundColor: C.surfaceHover },
          ]}
          onPress={() => handleTabChange('profile')}
        >
          <Text
            style={[
              styles.tabText,
              activeTab === 'profile' ? styles.tabTextActive : dark && { color: C.textMuted },
            ]}
          >
            👤 Profilo
          </Text>
        </TouchableOpacity>

        {authRequired && (
          <>
            <TouchableOpacity
              accessibilityRole="tab"
              accessibilityLabel="Scheda Invita Amici"
              accessibilityState={{ selected: activeTab === 'referral' }}
              style={[
                styles.tabItem,
                activeTab === 'referral' && { backgroundColor: primaryColor },
                dark && activeTab !== 'referral' && { backgroundColor: C.surfaceHover },
              ]}
              onPress={() => handleTabChange('referral')}
            >
              <Text
                style={[
                  styles.tabText,
                  activeTab === 'referral' ? styles.tabTextActive : dark && { color: C.textMuted },
                ]}
              >
                🎁 Invita Amici
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              accessibilityRole="tab"
              accessibilityLabel="Scheda Duelli Pro"
              accessibilityState={{ selected: activeTab === 'duels' }}
              style={[
                styles.tabItem,
                activeTab === 'duels' && { backgroundColor: primaryColor },
                dark && activeTab !== 'duels' && { backgroundColor: C.surfaceHover },
              ]}
              onPress={() => handleTabChange('duels')}
            >
              <Text
                style={[
                  styles.tabText,
                  activeTab === 'duels' ? styles.tabTextActive : dark && { color: C.textMuted },
                ]}
              >
                ⚔️ Duelli Pro
              </Text>
            </TouchableOpacity>
          </>
        )}
      </View>

      {loading && activeTab !== 'duels' && (
        <View style={styles.loaderBox}>
          <ActivityIndicator color={primaryColor} />
        </View>
      )}

      <ScrollView contentContainerStyle={styles.content}>
        {activeTab === 'profile' &&
          (accountState === 'loading' && !utente ? (
            <AccountStatusCard loading message="Caricamento del tuo profilo in corso…" />
          ) : accountState === 'network_error' && !utente ? (
            <AccountStatusCard
              title="Impossibile verificare il tuo account"
              message={loadError || 'Connessione non disponibile. Controlla la rete e riprova.'}
              retryLabel="Riprova caricamento account"
              onRetry={ricaricaDati}
            />
          ) : (
            <>
              <ProfileCard
                utente={utente}
                loading={loading}
                hideAccountDeletion
                onOpenAuth={() => setShowAuth(true)}
                onUpdateName={async (nuovoNome) => {
                  await patchMe({ nome_visualizzato: nuovoNome });
                  await ricaricaDati();
                }}
                onLogout={async () => {
                  await signOut();
                  await ricaricaDati();
                }}
              />
              {isAuthenticatedUser && authRequired && (
                <VouchersCard vouchers={vouchers} onUpdated={ricaricaDati} />
              )}
              {isAuthenticatedUser && authRequired && (
                <AdBannerPlaceholder
                  piano={utente?.piano_effettivo}
                  isAdmin={utente?.is_admin === true}
                />
              )}
              {isAuthenticatedUser && authRequired && utente && (
                <AccountDeletionSection
                  utente={utente}
                  dark={dark}
                  C={C}
                  onDeleteAccount={async () => {
                    await deleteAccount();
                    await ricaricaDati();
                  }}
                />
              )}
            </>
          ))}

        {activeTab === 'referral' && (
          <ReferralCard
            stato={
              referralStato || {
                codice: utente?.user_id
                  ? `REF-${utente.user_id.substring(0, 8).toUpperCase()}`
                  : 'REF-LOCAL',
                registrazioni_accreditate: utente?.corsi_extra_referral || 0,
                registrazioni_non_accreditate: 0,
                corsi_extra_guadagnati: utente?.corsi_extra_referral || 0,
                tetto_corsi_extra: 5,
                ultime_registrazioni: [],
              }
            }
            inviterName={utente?.nome_visualizzato}
            onOpenRedeemModal={() => setShowRedeem(true)}
          />
        )}

        {activeTab === 'duels' &&
          (accountState === 'loading' ? (
            <AccountStatusCard
              loading
              message="Verifica dello stato del tuo piano in corso…"
            />
          ) : accountState === 'network_error' ? (
            <AccountStatusCard
              title="Impossibile verificare il tuo piano"
              message={loadError || 'Connessione non disponibile. Controlla la rete e riprova.'}
              retryLabel="Riprova verifica piano"
              onRetry={ricaricaDati}
            />
          ) : isPro ? (
            <DuelsHubCard
              duelli={duelli}
              actionError={duelsState.hubError}
              cancellingDuelId={duelsState.cancellingDuelId}
              onOpenDuel={duelsState.openDuel}
              onCreateDuel={duelsState.openCreateDuel}
              onEnterInviteCode={duelsState.openInviteModal}
              onCancelDuel={duelsState.cancelExistingDuel}
            />
          ) : (
            <>
              <ProDuelGuardCard
                onUpgradePro={() => {
                  if (accountState === 'unauthenticated') {
                    setShowAuth(true);
                  } else {
                    setShowProInfo(true);
                  }
                }}
              />
              {isAuthenticatedUser && (
                <DuelsHubCard
                  duelli={duelli}
                  actionError={duelsState.hubError}
                  onOpenDuel={duelsState.openDuel}
                  onEnterInviteCode={duelsState.openInviteModal}
                />
              )}
            </>
          ))}
      </ScrollView>

      <ProInfoModal
        visible={showProInfo}
        email={utente?.email}
        onClose={() => setShowProInfo(false)}
        onNavigateReferral={authRequired ? () => handleTabChange('referral') : undefined}
      />

      <AuthModal
        visible={showAuth}
        onClose={() => setShowAuth(false)}
        onAuthSuccess={async () => {
          setShowAuth(false);
          await ricaricaDati();
        }}
      />

      <RedeemCodeModal
        visible={showRedeem}
        onClose={() => setShowRedeem(false)}
        onSuccess={async () => {
          setShowRedeem(false);
          await ricaricaDati();
        }}
      />

      <CreateDuelModal
        visible={duelsState.showCreateDuel}
        courses={duelsState.courses}
        onClose={duelsState.closeCreateDuel}
        onDuelCreated={duelsState.handleDuelCreated}
      />

      <DuelInvitePreviewModal
        visible={duelsState.inviteModalOpen}
        inviteData={duelsState.inviteData}
        code={duelsState.inviteCode}
        loading={duelsState.inviteLoading}
        error={duelsState.inviteError}
        onChangeCode={duelsState.setInviteCode}
        onLookupCode={duelsState.lookupInvite}
        onClose={duelsState.closeInviteModal}
        onAccept={duelsState.acceptInvite}
      />

      <DuelPlayModal
        visible={!!duelsState.activePlayDuel}
        duelloId={duelsState.activePlayDuel?.duello_id || ''}
        titoloCorso={duelsState.activePlayDuel?.titolo_corso || 'Duello di Studio'}
        playData={duelsState.playData}
        loading={duelsState.playLoading}
        loadError={duelsState.playError}
        onClose={duelsState.closePlayModal}
        onSubmit={duelsState.submitActiveDuel}
      />

      <DuelResultModal
        visible={!!duelsState.selectedResultDuel}
        duello={duelsState.selectedResultDuel}
        resultData={duelsState.resultData}
        currentUserId={utente?.user_id}
        loading={duelsState.resultLoading}
        error={duelsState.resultError}
        onCancelDuel={duelsState.cancelExistingDuel}
        onClose={duelsState.closeResultModal}
      />
    </View>
  );
}
