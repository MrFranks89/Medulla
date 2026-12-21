/** Selettore «Domande per ogni verifica di controllo» (1–3), estratto da GenerationPanel
 * per tenere il pannello sotto il limite di righe dei sorgenti. Nessun cambiamento di
 * comportamento: stessi valori, stesse etichette. */
import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { colors } from '../ui';

export function SelettoreDomandeVerifica({
  value,
  onChange,
  disabled,
}: {
  value: 1 | 2 | 3;
  onChange: (n: 1 | 2 | 3) => void;
  disabled: boolean;
}) {
  const C = usePalette();
  const { dark } = useTheme();
  return (
    <View style={stili.inputWrapper}>
      <View style={stili.inputLabelRow}>
        <Text style={[stili.inputLabel, dark && { color: C.text }]}>
          Domande per ogni verifica di controllo
        </Text>
        <Text style={[stili.inputHint, dark && { color: C.textMuted }]}>1–3 domande</Text>
      </View>
      <View style={{ flexDirection: 'row', gap: 10 }}>
        {([1, 2, 3] as const).map((n) => {
          const sel = value === n;
          return (
            <Pressable
              key={n}
              accessibilityRole="button"
              accessibilityLabel={`Verifica di controllo: ${n} domande`}
              accessibilityState={{ selected: sel }}
              disabled={disabled}
              onPress={() => onChange(n)}
              style={[
                stili.numBtn,
                sel && (dark ? { backgroundColor: C.teal, borderColor: C.teal } : stili.numBtnSelected),
                dark && !sel && { backgroundColor: C.surface, borderColor: C.border },
              ]}
            >
              <Text
                style={[
                  stili.numBtnText,
                  sel && { color: 'white', fontWeight: '700' },
                  dark && !sel && { color: C.text },
                ]}
              >
                {n} {n === 1 ? 'domanda' : 'domande'}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const stili = StyleSheet.create({
  inputWrapper: { gap: 6 },
  inputLabelRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  inputLabel: { fontSize: 15, fontWeight: '600', color: colors.navy },
  inputHint: { fontSize: 12, color: colors.muted },
  numBtn: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: 'white',
    alignItems: 'center',
    justifyContent: 'center',
  },
  numBtnSelected: { backgroundColor: colors.teal, borderColor: colors.teal },
  numBtnText: { fontSize: 13, fontWeight: '600', color: colors.ink },
});
