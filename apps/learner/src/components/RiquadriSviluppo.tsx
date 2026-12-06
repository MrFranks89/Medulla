import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import type { GenerationEstimate, DraftUsage } from '../api/generation';
import { colors } from './ui';

/** Sei riquadri di sviluppo accanto a «Genera il corso» (richiesta del committente del 3 dicembre
 * 2026): a) il contatore dei token necessari/spesi per creare il corso; b)–f) quanto sarebbe
 * costata la stessa generazione con i modelli confrontati dal server (label dal preventivo). */
export function RiquadriSviluppo({
  estimate,
  spesi,
}: {
  estimate: GenerationEstimate | null;
  spesi: DraftUsage | null;
}) {
  const C = usePalette(), { dark } = useTheme();
  const stimaToken =
    estimate?.tokens && typeof estimate.tokens.total === 'number' ? estimate.tokens : null;
  const tokenSpesi =
    spesi && typeof spesi.inputTokens === 'number' && typeof spesi.outputTokens === 'number'
      ? spesi.inputTokens + spesi.outputTokens
      : null;
  const riquadri: { label: string; valore: string }[] = [
    {
      label: 'Contatore token',
      valore: tokenSpesi !== null
        ? `${tokenSpesi.toLocaleString('it-IT')} spesi`
        : stimaToken
          ? `~${stimaToken.total.toLocaleString('it-IT')} stimati`
          : '—',
    },
    ...(estimate?.modelCosts ?? []).map((m) => ({
      label: m.label,
      valore: m.free ? 'gratis' : `≈ ${m.costUsd} $`,
    })),
  ];
  return (
    <View style={styles.row} accessibilityLabel="Contatore token e confronto costi">
      {riquadri.map((r) => (
        <View
          key={r.label}
          style={[styles.box, dark && { backgroundColor: C.surface, borderColor: C.border }]}
        >
          <Text style={[styles.label, dark && { color: C.textMuted }]}>{r.label}</Text>
          <Text style={[styles.value, dark && { color: C.text }]}>{r.valore}</Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  box: {
    minWidth: 108,
    flexGrow: 1,
    flexBasis: 108,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: 10,
    backgroundColor: 'white',
    paddingHorizontal: 10,
    paddingVertical: 8,
    gap: 2,
  },
  label: {
    fontSize: 11,
    fontWeight: '700',
    color: colors.muted,
    textTransform: 'uppercase',
  },
  value: {
    fontSize: 13,
    fontWeight: '600',
    color: colors.navy,
  },
});
