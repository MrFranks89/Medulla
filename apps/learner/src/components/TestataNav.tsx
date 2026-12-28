import React from 'react';
import { Linking, Platform, Pressable, ScrollView, Text, View } from 'react-native';
import { TESTO } from '@formazione/civis-ui/src/tema';
import type { Draft } from '../api/generation';
import type { Navigation, NavigationAction } from '../state/navigation';
import { NavPillola } from './NavPillola';
import { TemaDropdown } from './TemaDropdown';
import { testataNavStyles as styles } from './TestataNavStyles';

export const DEFAULT_MEDULLA_INDEX_URL = 'https://www.francas.it/provasito/formazione/medulla/';

export interface AccountHeaderIdentity {
  email: string;
  displayName?: string | null;
}

interface TestataNavProps {
  dark: boolean;
  width: number;
  screen: Navigation['screen'];
  selected: Navigation['selected'];
  draft: Draft | null;
  dispatch: (action: NavigationAction) => void;
  onImportCourse: () => void;
  accountIdentity?: AccountHeaderIdentity | null;
  onNavigateIndex?: (url: string) => void;
}

export function resolveMedullaIndexUrl(locationOverride?: {
  origin?: string;
  pathname?: string;
}): string {
  const custom = (process.env.EXPO_PUBLIC_MEDULLA_INDEX_URL || '').trim();
  if (custom) return custom;
  const loc =
    locationOverride ??
    (Platform.OS === 'web' && typeof window !== 'undefined' ? window.location : undefined);
  if (loc?.origin && loc?.pathname) {
    const match = loc.pathname.match(/^(.*\/medulla)\/app(?:\/.*)?$/i);
    if (match) {
      return `${loc.origin.replace(/\/$/, '')}${match[1]}/`;
    }
  }
  return DEFAULT_MEDULLA_INDEX_URL;
}

function openMedullaIndex(onNavigateIndex?: (url: string) => void): void {
  const url = resolveMedullaIndexUrl();
  if (onNavigateIndex) {
    onNavigateIndex(url);
    return;
  }
  if (Platform.OS === 'web' && typeof window !== 'undefined' && window.location) {
    window.location.assign(url);
    return;
  }
  void Linking.openURL(url).catch(() => {});
}

function UtilityButton({
  label,
  attiva,
  dark,
  onPress,
}: {
  label: string;
  attiva: boolean;
  dark: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ selected: attiva }}
      onPress={onPress}
      style={({ pressed }) => [
        styles.utilBtn,
        dark ? styles.utilBtnDark : styles.utilBtnLight,
        attiva && (dark ? styles.utilBtnActiveDark : styles.utilBtnActiveLight),
        pressed && styles.pressed,
      ]}
    >
      <Text
        numberOfLines={1}
        style={[
          styles.utilBtnText,
          dark ? styles.utilTextDark : styles.utilTextLight,
          attiva && styles.utilBtnTextActive,
        ]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

/**
 * Testata globale compatta a 2 livelli (Parte D + correzioni UI 2026-12-28):
 * - Livello 1: pulsante operativo «Indice» con accanto «Medulla» (nero pieno) e
 *   «Il sapere, un passo alla volta.»; a destra identità account, Profilo & Rete,
 *   Impostazioni e menu a tendina Tema.
 * - Livello 2: navigazione operativa primaria separata dalle azioni secondarie.
 */
export function TestataNav({
  dark,
  width,
  screen,
  selected,
  draft,
  dispatch,
  onImportCourse,
  accountIdentity = null,
  onNavigateIndex,
}: TestataNavProps) {
  const isCompact = width < 600;
  const visibleAccountLabel =
    accountIdentity?.displayName?.trim() || accountIdentity?.email?.trim() || '';
  const accountA11y = accountIdentity
    ? accountIdentity.displayName?.trim()
      ? `Account autenticato: ${accountIdentity.displayName.trim()} (${accountIdentity.email})`
      : `Account autenticato: ${accountIdentity.email}`
    : '';

  const primaryNav = (
    <View style={styles.navGroup}>
      <NavPillola
        label="Materiali"
        attiva={screen === 'import'}
        dark={dark}
        onPress={() => dispatch({ type: 'screen', screen: 'import' })}
      />
      <NavPillola
        label="I tuoi corsi"
        attiva={screen === 'courses'}
        dark={dark}
        onPress={() => dispatch({ type: 'screen', screen: 'courses' })}
      />
      <NavPillola
        label="Giochi"
        attiva={screen === 'giochi'}
        dark={dark}
        onPress={() => dispatch({ type: 'screen', screen: 'giochi' })}
      />
      {draft && (
        <NavPillola
          label="Il tuo corso"
          attiva={screen === 'editor'}
          dark={dark}
          onPress={() => dispatch({ type: 'draft', draft })}
        />
      )}
    </View>
  );

  const secondaryNav = (
    <View style={styles.navGroup}>
      <NavPillola
        label="Prova il corso"
        attiva={screen === 'course' && selected === null}
        dark={dark}
        onPress={() => dispatch({ type: 'demo' })}
      />
      <NavPillola label="Importa corso JSON" dark={dark} onPress={onImportCourse} />
    </View>
  );

  return (
    <View
      style={[
        styles.shell,
        {
          backgroundColor: dark ? '#0f172a' : '#eff6ff',
          borderColor: dark ? 'rgba(96,165,250,0.22)' : '#bfdbfe',
          paddingVertical: isCompact ? 10 : 12,
          paddingHorizontal: isCompact ? 12 : 16,
        },
      ]}
    >
      <View style={styles.topRow}>
        <View style={styles.brandCluster}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Indice"
            accessibilityHint="Vai alla pagina indice di Medulla"
            onPress={() => openMedullaIndex(onNavigateIndex)}
            style={({ pressed }) => [
              styles.indexBtn,
              dark ? styles.indexBtnDark : styles.indexBtnLight,
              pressed && styles.pressed,
            ]}
          >
            <Text style={[styles.indexBtnText, dark ? styles.indexTextDark : styles.indexTextLight]}>
              Indice
            </Text>
          </Pressable>

          <View style={styles.brandTextCol}>
            <Text numberOfLines={1} style={[styles.brandTitle, { color: dark ? '#f8fafc' : '#000000' }]}>
              Medulla
            </Text>
            <Text
              numberOfLines={isCompact ? 2 : 1}
              style={{ color: dark ? '#94a3b8' : '#475569', fontSize: TESTO.piccolo }}
            >
              Il sapere, un passo alla volta.
            </Text>
          </View>
        </View>

        <View style={[styles.utilityCluster, isCompact && { width: '100%' }]}>
          {!!visibleAccountLabel && (
            <View
              accessible
              accessibilityLabel={accountA11y}
              style={[
                styles.accountChip,
                dark ? styles.accountChipDark : styles.accountChipLight,
                { maxWidth: isCompact ? 150 : 210 },
              ]}
            >
              <Text
                numberOfLines={1}
                ellipsizeMode="tail"
                style={[styles.accountText, dark ? styles.utilTextDark : styles.utilTextLight]}
              >
                {visibleAccountLabel}
              </Text>
            </View>
          )}
          <UtilityButton
            label="Profilo & Rete"
            attiva={screen === 'profile'}
            dark={dark}
            onPress={() => dispatch({ type: 'profile' })}
          />
          <UtilityButton
            label="Impostazioni"
            attiva={screen === 'settings'}
            dark={dark}
            onPress={() => dispatch({ type: 'screen', screen: 'settings' })}
          />
          <TemaDropdown alignLeft={isCompact} />
        </View>
      </View>

      <View style={{ height: 1, backgroundColor: dark ? 'rgba(255,255,255,0.1)' : '#dbeafe' }} />

      {isCompact ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.scrollNav}>
          {primaryNav}
          <View
            style={[
              styles.vDivider,
              { backgroundColor: dark ? 'rgba(255,255,255,0.16)' : '#bfdbfe' },
            ]}
          />
          {secondaryNav}
        </ScrollView>
      ) : (
        <View style={styles.desktopNavRow}>
          {primaryNav}
          {secondaryNav}
        </View>
      )}
    </View>
  );
}
