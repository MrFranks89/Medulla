import React from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { useAuthConfig } from '../state/AuthConfigContext';
import { colors } from './ui';

export type ReadingEngine = 'native' | 'docling';

export const OCR_UNAVAILABLE_TEXT =
  'OCR non disponibile su questo server. Usa il testo nativo oppure riprova quando il servizio OCR sarà attivo.';

interface ReadingMethodSelectorProps {
  engine: ReadingEngine;
  onChange: (engine: ReadingEngine) => void;
  disabled?: boolean;
  hasDigitalText?: boolean;
  ocrAvailable?: boolean;
}

export function ReadingMethodSelector({
  engine,
  onChange,
  disabled = false,
  hasDigitalText,
  ocrAvailable,
}: ReadingMethodSelectorProps) {
  const C = usePalette(), { dark } = useTheme();
  const cfg = useAuthConfig();
  const isOcrAvailable = ocrAvailable ?? cfg.ocrAvailable;
  const nativeSubtitle =
    hasDigitalText === true
      ? 'Consigliato · Testo digitale già presente (< 2s)'
      : hasDigitalText === false
      ? 'Non consigliato · Nessun testo digitale rilevato nel PDF'
      : 'Veloce · Ideale per PDF digitali, DOCX e TXT';

  const doclingSubtitle = !isOcrAvailable
    ? OCR_UNAVAILABLE_TEXT
    : hasDigitalText === true
    ? 'Sconsigliato / Lento (~10-15s a pagina) · Testo già presente'
    : hasDigitalText === false
    ? 'Consigliato per scansioni · Estrae testo da immagini (~10-15s/pag)'
    : 'Accurato · Consigliato per scansioni e layout complessi';

  const noteText = !isOcrAvailable
    ? OCR_UNAVAILABLE_TEXT
    : hasDigitalText === true
    ? 'Testo digitale già presente: «Testo nativo» è istantaneo. L’OCR è sconsigliato perché molto più lento.'
    : hasDigitalText === false
    ? 'Nessun testo digitale rilevato (probabile scansione): «Docling / OCR» è consigliato.'
    : 'Eventuali pagine senza testo estraibile saranno segnalate dopo la lettura.';

  const options: Array<{
    id: ReadingEngine;
    title: string;
    subtitle: string;
    badge: string;
    unavailable?: boolean;
  }> = [
    {
      id: 'native',
      title: 'Testo nativo',
      subtitle: nativeSubtitle,
      badge: hasDigitalText === true ? 'Consigliato' : hasDigitalText === false ? 'Solo testo' : 'Veloce',
    },
    {
      id: 'docling',
      title: 'Docling / OCR',
      subtitle: doclingSubtitle,
      badge: !isOcrAvailable
        ? 'Non disponibile'
        : hasDigitalText === false
        ? 'Consigliato'
        : hasDigitalText === true
        ? 'Lento · OCR'
        : 'Accurato',
      unavailable: !isOcrAvailable,
    },
  ];

  return (
    <View style={selectorStyles.container}>
      <View style={selectorStyles.grid}>
        {options.map((opt) => {
          const itemDisabled = disabled || Boolean(opt.unavailable);
          const selected = engine === opt.id && !opt.unavailable;
          return (
            <Pressable
              key={opt.id}
              accessibilityRole="button"
              accessibilityLabel={opt.title}
              accessibilityState={{ selected, disabled: itemDisabled }}
              disabled={itemDisabled}
              onPress={(e: any) => {
                if (Platform.OS === 'web' && e?.preventDefault) {
                  e.preventDefault();
                }
                if (!itemDisabled) onChange(opt.id);
              }}
              style={({ pressed }) => [
                selectorStyles.card,
                selected
                  ? dark
                    ? { backgroundColor: 'rgba(34,211,238,0.12)', borderColor: C.teal }
                    : selectorStyles.cardSelected
                  : dark
                    ? { backgroundColor: C.surface, borderColor: C.border }
                    : selectorStyles.cardUnselected,
                itemDisabled && selectorStyles.cardDisabled,
                pressed && !itemDisabled && selectorStyles.cardPressed,
              ]}
            >
              <View style={selectorStyles.header}>
                <Text
                  style={[
                    selectorStyles.title,
                    dark && { color: C.text },
                    selected && { color: dark ? C.teal : colors.teal },
                  ]}
                >
                  {opt.title}
                </Text>
                <View
                  style={[
                    selectorStyles.badge,
                    selected
                      ? dark
                        ? { backgroundColor: 'rgba(34,211,238,0.2)', borderColor: C.teal }
                        : selectorStyles.badgeSelected
                      : dark
                        ? { backgroundColor: C.surfaceDark, borderColor: C.border }
                        : selectorStyles.badgeUnselected,
                  ]}
                >
                  <Text
                    style={[
                      selectorStyles.badgeText,
                      dark && { color: C.textMuted },
                      selected && { color: dark ? C.teal : colors.teal },
                    ]}
                  >
                    {selected ? '✓ Attivo' : opt.badge}
                  </Text>
                </View>
              </View>
              <Text style={[selectorStyles.subtitle, dark && { color: C.lightText }]}>
                {opt.subtitle}
              </Text>
            </Pressable>
          );
        })}
      </View>
      <Text style={[selectorStyles.note, dark && { color: C.textMuted }]}>{noteText}</Text>
    </View>
  );
}

const selectorStyles = StyleSheet.create({
  container: {
    gap: 10,
  },
  grid: {
    flexDirection: 'row',
    gap: 12,
    flexWrap: 'wrap',
  },
  card: {
    flex: 1,
    minWidth: 200,
    padding: 14,
    borderRadius: 14,
    borderWidth: 2,
    gap: 8,
  },
  cardSelected: {
    borderColor: colors.teal,
    backgroundColor: colors.pale,
  },
  cardUnselected: {
    borderColor: colors.line,
    backgroundColor: '#f8fafc',
  },
  cardDisabled: {
    opacity: 0.5,
  },
  cardPressed: {
    opacity: 0.8,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 8,
  },
  title: {
    fontSize: 16,
    fontWeight: '700',
    color: colors.navy,
  },
  titleSelected: {
    color: colors.teal,
  },
  badge: {
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 6,
    borderWidth: 1,
  },
  badgeSelected: {
    backgroundColor: '#cde4e0',
    borderColor: colors.teal,
  },
  badgeUnselected: {
    backgroundColor: 'white',
    borderColor: colors.line,
  },
  badgeText: {
    fontSize: 11,
    fontWeight: '700',
    color: colors.muted,
  },
  badgeTextSelected: {
    color: colors.teal,
  },
  subtitle: {
    fontSize: 13,
    lineHeight: 18,
    color: colors.ink,
  },
  note: {
    fontSize: 13,
    lineHeight: 20,
    color: colors.muted,
  },
});
