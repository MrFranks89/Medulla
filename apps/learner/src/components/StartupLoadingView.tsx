import React from 'react';
import { ActivityIndicator, Text, View } from 'react-native';
import { usePalette } from '@formazione/civis-ui/src/ThemeProvider';
import { TESTO } from '@formazione/civis-ui/src/tema';
import { Card, useUiStyles } from './ui';

type Props = {
  slow?: boolean;
};

export function StartupLoadingView({ slow = false }: Props) {
  const C = usePalette();
  const ui = useUiStyles();

  return (
    <View
      accessible
      accessibilityRole="progressbar"
      accessibilityLiveRegion="polite"
      style={{
        flex: 1,
        backgroundColor: C.bg,
        justifyContent: 'center',
        alignItems: 'center',
        padding: 24,
      }}
    >
      <View style={{ width: '100%', maxWidth: 420 }}>
        <Card>
          <Text style={[ui.subtitle, { fontSize: TESTO.titoloMedio, textAlign: 'center' }]}>
            Medulla
          </Text>
          <View style={{ alignItems: 'center', paddingVertical: 12 }}>
            <ActivityIndicator size="large" color={C.indigoLight || '#4f46e5'} />
          </View>
          <Text style={[ui.muted, { textAlign: 'center', color: C.text }]}>
            Apertura di Medulla…
          </Text>
          {slow && (
            <Text style={[ui.muted, { textAlign: 'center', marginTop: 4 }]}>
              Il server si sta riattivando: attendi ancora qualche istante.
            </Text>
          )}
        </Card>
      </View>
    </View>
  );
}
