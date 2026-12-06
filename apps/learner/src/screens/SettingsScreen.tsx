import React, { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { useStyles } from '@formazione/civis-ui/src/comune/stili';
import { TESTO } from '@formazione/civis-ui/src/tema';
import { Btn } from '@formazione/civis-ui/src/comune/Btn';
import { Card } from '@formazione/civis-ui/src/comune/Card';
import { InterruttoreTema } from '../components/lettore';
import { leggiConfigAi, type AiConfigStatus } from '../api/settings';

/**
 * Schermata impostazioni utente (tema, preferenze e stato AI in sola lettura).
 * La configurazione dei provider AI resta esclusivamente in services/api/.env sul server.
 */
export function SettingsScreen({ onChiudi }: { primoAvvio?: boolean; onChiudi: () => void }) {
  const C = usePalette();
  const { dark } = useTheme();
  const s = useStyles();
  const [aiConfig, setAiConfig] = useState<AiConfigStatus | null>(null);
  const [aiError, setAiError] = useState(false);

  useEffect(() => {
    let active = true;
    leggiConfigAi()
      .then((cfg) => {
        if (!active) return;
        setAiConfig(cfg);
        setAiError(false);
      })
      .catch(() => {
        if (active) setAiError(true);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <View style={localStyles.container}>
      <View style={localStyles.header}>
        <Text style={s.eyebrow}>Impostazioni</Text>
        <Text style={[s.slideHeading, { marginBottom: 0 }]}>Preferenze dell'applicazione</Text>
      </View>

      <Card style={{ gap: 14 }}>
        <Text style={s.eyebrow}>Aspetto e tema</Text>
        <Text style={[localStyles.bodyText, { color: C.textMuted }]}>
          Scegli la modalità di visualizzazione preferita per lo studio e la lettura dei contenuti.
        </Text>
        <View style={localStyles.row}>
          <Text style={[localStyles.rowLabel, { color: C.text }]}>Tema dell'interfaccia</Text>
          <InterruttoreTema />
        </View>
      </Card>

      <Card style={{ gap: 12 }}>
        <Text style={s.eyebrow}>Fornitore AI</Text>
        {aiError ? (
          <Text style={[localStyles.bodyText, { color: C.textMuted }]}>
            Impossibile leggere lo stato della configurazione AI dal server.
          </Text>
        ) : !aiConfig ? (
          <Text style={[localStyles.bodyText, { color: C.textMuted }]}>
            Verifica configurazione AI in corso...
          </Text>
        ) : (
          <>
            <View style={localStyles.row}>
              <Text style={[localStyles.rowLabel, { color: C.text }]}>Stato</Text>
              <View
                style={[
                  localStyles.statusBadge,
                  aiConfig.configured
                    ? dark
                      ? localStyles.badgeOkDark
                      : localStyles.badgeOk
                    : dark
                      ? localStyles.badgeWarnDark
                      : localStyles.badgeWarn,
                ]}
              >
                <Text
                  style={[
                    localStyles.statusBadgeText,
                    aiConfig.configured
                      ? { color: dark ? '#86efac' : '#166534' }
                      : { color: dark ? '#fcd34d' : '#92400e' },
                  ]}
                >
                  {aiConfig.configured ? 'Configurato' : 'Non configurato'}
                </Text>
              </View>
            </View>
            <View style={localStyles.row}>
              <Text style={[localStyles.infoTitle, { color: C.textMuted }]}>Provider</Text>
              <Text style={[localStyles.infoTitle, { color: C.text }]}>
                {aiConfig.provider || 'Non impostato'}
              </Text>
            </View>
            <View style={localStyles.row}>
              <Text style={[localStyles.infoTitle, { color: C.textMuted }]}>Modello</Text>
              <Text style={[localStyles.infoTitle, { color: C.text }]}>
                {aiConfig.model || 'Non impostato'}
              </Text>
            </View>
            {!aiConfig.configured && (
              <Text style={[localStyles.infoDesc, { color: C.textMuted }]}>
                Imposta GENERATION_PROVIDER, il modello e la chiave in services/api/.env sul server,
                poi riavvia l'API.
              </Text>
            )}
          </>
        )}
      </Card>

      <Card style={{ gap: 14 }}>
        <Text style={s.eyebrow}>Esperienza di studio</Text>
        <Text style={[localStyles.bodyText, { color: C.textMuted }]}>
          La piattaforma ottimizza automaticamente le sessioni di ripasso, il tracciamento dei
          progressi e la sincronizzazione locale del materiale.
        </Text>
        <View style={localStyles.infoBox}>
          <Text style={[localStyles.infoTitle, { color: C.text }]}>Stato archivio locale</Text>
          <Text style={[localStyles.infoDesc, { color: C.textMuted }]}>
            Documenti, estrazioni e percorsi formativi salvati localmente.
          </Text>
        </View>
      </Card>

      <Btn label="Torna ai materiali" primary color={C.indigo} onPress={onChiudi} />
    </View>
  );
}

const localStyles = StyleSheet.create({
  container: { gap: 18, width: '100%', maxWidth: 760, alignSelf: 'center' },
  header: { gap: 6 },
  bodyText: { fontSize: TESTO.corpoPiccolo, lineHeight: 22 },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: 4,
    gap: 12,
  },
  rowLabel: { fontSize: TESTO.corpo, fontWeight: '600' },
  infoBox: { gap: 4, paddingTop: 4 },
  infoTitle: { fontSize: 14, fontWeight: '700' },
  infoDesc: { fontSize: 13, lineHeight: 18 },
  statusBadge: { paddingHorizontal: 10, paddingVertical: 3, borderRadius: 99, borderWidth: 1 },
  badgeOk: { backgroundColor: '#dcfce7', borderColor: '#86efac' },
  badgeOkDark: { backgroundColor: 'rgba(34,197,94,0.18)', borderColor: 'rgba(134,239,172,0.4)' },
  badgeWarn: { backgroundColor: '#fef3c7', borderColor: '#f59e0b' },
  badgeWarnDark: { backgroundColor: 'rgba(245,158,11,0.18)', borderColor: 'rgba(251,191,36,0.45)' },
  statusBadgeText: { fontSize: 12, fontWeight: '700' },
});
