import React from 'react';
import { Text, View } from 'react-native';
import { usePalette } from '@formazione/civis-ui/src/ThemeProvider';
import { TESTO } from '@formazione/civis-ui/src/tema';
import { Button, Card, useUiStyles } from './ui';

type Props = {
  onRetry: () => void;
};

export function ServerUnreachableView({ onRetry }: Props) {
  const C = usePalette();
  const ui = useUiStyles();

  return (
    <View
      style={{
        flex: 1,
        backgroundColor: C.bg,
        justifyContent: 'center',
        alignItems: 'center',
        padding: 24,
      }}
    >
      <View style={{ width: '100%', maxWidth: 440 }}>
        <Card>
          <Text style={[ui.subtitle, { fontSize: TESTO.titoloMedio }]}>
            Server non raggiungibile
          </Text>
          <Text style={ui.muted}>
            Impossibile contattare il server Medulla. Verifica che il servizio sia attivo e che la
            connessione di rete funzioni, poi riprova.
          </Text>
          <Button label="Riprova" onPress={onRetry} />
        </Card>
      </View>
    </View>
  );
}
