import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import type { PianoCommerciale } from '@formazione/contracts';

/**
 * Area promozionale dedicata esclusivamente al piano Base (Parte C4).
 * Non attiva alcuna rete pubblicitaria reale: usa contenuti fittizi chiaramente distinti
 * dai comandi operativi Medulla. Completamente assente nei piani Pro, Ultra e Admin.
 */
export function AdBannerPlaceholder({
  piano,
  isAdmin = false,
}: {
  piano?: PianoCommerciale | null;
  isAdmin?: boolean;
}) {
  const C = usePalette();
  const { dark } = useTheme();

  if (isAdmin || piano === 'pro' || piano === 'ultra') {
    return null;
  }

  return (
    <View
      testID="base-ad-banner"
      accessibilityRole="none"
      accessibilityLabel="Spazio promozionale piano Base"
      style={[
        styles.banner,
        dark && { backgroundColor: C.surfaceDark, borderColor: C.border },
      ]}
    >
      <Text style={[styles.badge, dark && { color: C.textMuted }]}>
        SPAZIO PROMOZIONALE · PIANO BASE
      </Text>
      <Text style={[styles.copy, dark && { color: C.textMuted }]}>
        Annuncio dimostrativo — Passa a Pro o Ultra per rimuovere completamente gli spazi
        promozionali e sbloccare documenti completi e funzioni avanzate.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: '#cbd5e1',
    backgroundColor: '#f8fafc',
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 10,
    gap: 4,
  },
  badge: {
    fontSize: 10,
    fontWeight: '700',
    letterSpacing: 0.6,
    color: '#64748b',
  },
  copy: {
    fontSize: 12,
    lineHeight: 17,
    color: '#475569',
  },
});
