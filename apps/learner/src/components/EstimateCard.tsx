import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import type { GenerationConfig, GenerationEstimate } from '../api/generation';
import { blocchiStima, testoLavoroLungo } from '../state/generazione';
import { Notice, colors } from './ui';

export function EstimateCard({
  config,
  estimate,
  preventivo,
  isAdmin = false,
}: {
  config: GenerationConfig;
  estimate: GenerationEstimate | null;
  preventivo: { testo: string; bloccante: boolean };
  isAdmin?: boolean;
}) {
  const C = usePalette(), { dark } = useTheme();
  const notaLunga = !preventivo.bloccante ? testoLavoroLungo(estimate) : null;

  return (
    <View style={[styles.card, dark && { backgroundColor: C.surface, borderColor: C.border }]}>
      <View style={styles.header}>
        <View style={[styles.pill, dark && { backgroundColor: 'rgba(34,211,238,0.14)' }]}>
          <Text style={[styles.pillText, dark && { color: C.teal }]}>✓ Pronto</Text>
        </View>
        {!!estimate?.chunks && (
          <Text style={[styles.blocchiInfo, dark && { color: C.lightText }]}>
            Fino a {blocchiStima(estimate)}
          </Text>
        )}
      </View>

      {preventivo.bloccante && !!estimate ? (
        <Notice text={preventivo.testo} error />
      ) : (
        <View style={styles.reassurance}>
          <Text style={[styles.reassuranceText, dark && { color: C.teal }]}>
            ✓ Configurazione verificata. Il corso sarà salvato nel tuo profilo.
          </Text>
          {!!notaLunga && (
            <Text style={[styles.longJobText, dark && { color: C.textMuted }]}>{notaLunga}</Text>
          )}
          {isAdmin && !!estimate?.maxCalls && (
            <Text style={[styles.adminCallsText, dark && { color: C.textMuted }]}>
              Stima base: fino a {estimate.maxCalls} chiamate (eventuali retry o suddivisioni possono aumentarla).
            </Text>
          )}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: '#f8fafc',
    borderRadius: 16,
    borderWidth: 1,
    borderColor: colors.line,
    padding: 16,
    gap: 12,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    flexWrap: 'wrap',
  },
  pill: {
    backgroundColor: colors.pale,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 6,
  },
  pillText: {
    fontSize: 13,
    fontWeight: '600',
    color: colors.teal,
  },
  blocchiInfo: {
    fontSize: 13,
    fontWeight: '600',
    color: colors.ink,
  },
  reassurance: {
    paddingTop: 2,
    gap: 6,
  },
  reassuranceText: {
    fontSize: 13,
    color: colors.teal,
    fontWeight: '500',
  },
  longJobText: {
    fontSize: 12,
    color: colors.muted,
    lineHeight: 18,
  },
  adminCallsText: {
    fontSize: 12,
    color: colors.muted,
    fontStyle: 'italic',
  },
});
