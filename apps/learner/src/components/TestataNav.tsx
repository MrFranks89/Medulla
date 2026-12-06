import React from 'react';
import { ScrollView, Text, View } from 'react-native';
import { TESTO } from '@formazione/civis-ui/src/tema';
import type { Draft } from '../api/generation';
import type { Navigation, NavigationAction } from '../state/navigation';
import { InterruttoreTema } from './lettore';
import { NavPillola } from './NavPillola';

interface TestataNavProps {
  dark: boolean;
  width: number;
  screen: Navigation['screen'];
  selected: Navigation['selected'];
  draft: Draft | null;
  dispatch: (action: NavigationAction) => void;
  onImportCourse: () => void;
}

// Testata fissa con estetica Socrate (palette slate/blue, badge traslucido e
// navigazione blu/indaco). Estratta da App.tsx (ordine §4.8): qui vive la
// navigazione a pillole, in App restano solo stato e composizione dei pannelli.
export function TestataNav({
  dark,
  width,
  screen,
  selected,
  draft,
  dispatch,
  onImportCourse,
}: TestataNavProps) {
  // Sotto 600 px le pillole scorrono in orizzontale invece di andare a capo:
  // la testata non si allunga (ordine n. 2, blocco F5).
  const pillole = (
    <>
      <NavPillola
        label="Materiali"
        attiva={screen === 'import'}
        dark={dark}
        onPress={() => dispatch({ type: 'screen', screen: 'import' })}
      />
      <NavPillola
        label="Prova il corso"
        attiva={screen === 'course' && selected === null}
        dark={dark}
        onPress={() => dispatch({ type: 'demo' })}
      />
      <NavPillola
        label="I tuoi corsi"
        attiva={screen === 'courses'}
        dark={dark}
        onPress={() => dispatch({ type: 'screen', screen: 'courses' })}
      />
      <NavPillola label="Importa corso JSON" dark={dark} onPress={onImportCourse} />
      {draft && (
        <NavPillola
          label="Il tuo corso"
          attiva={screen === 'editor'}
          dark={dark}
          onPress={() => dispatch({ type: 'draft', draft })}
        />
      )}
      <NavPillola
        label="Profilo & Rete"
        attiva={screen === 'profile'}
        dark={dark}
        onPress={() => dispatch({ type: 'profile' })}
      />
      <NavPillola
        label="Giochi"
        attiva={screen === 'giochi'}
        dark={dark}
        onPress={() => dispatch({ type: 'screen', screen: 'giochi' })}
      />
      <NavPillola
        label="Impostazioni"
        attiva={screen === 'settings'}
        dark={dark}
        onPress={() => dispatch({ type: 'screen', screen: 'settings' })}
      />
    </>
  );
  return (
    <View
      style={{
        backgroundColor: dark ? '#0f172a' : '#eff6ff',
        borderColor: dark ? 'rgba(96,165,250,0.22)' : '#bfdbfe',
        borderWidth: 1,
        borderRadius: 18,
        paddingVertical: width < 600 ? 12 : 16,
        paddingHorizontal: width < 600 ? 14 : 18,
        gap: 12,
      }}
    >
      <View
        style={{
          flexDirection: 'row',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 12,
        }}
      >
        <View style={{ gap: 6, flexShrink: 1 }}>
          <View
            style={{
              alignSelf: 'flex-start',
              backgroundColor: dark ? 'rgba(59,130,246,0.2)' : 'rgba(37,99,235,0.1)',
              borderColor: dark ? 'rgba(96,165,250,0.35)' : 'rgba(37,99,235,0.28)',
              borderWidth: 1,
              borderRadius: 99,
              paddingHorizontal: 10,
              paddingVertical: 3,
            }}
          >
            <Text
              style={{
                color: dark ? '#93c5fd' : '#1d4ed8',
                fontSize: TESTO.minuto,
                fontWeight: '700',
              }}
            >
              Medulla
            </Text>
          </View>
          <Text
            style={{
              fontSize: TESTO.titoloMedio,
              fontWeight: '800',
              color: dark ? '#f8fafc' : '#0f172a',
            }}
          >
            Med
            <Text style={{ color: dark ? '#38bdf8' : '#2563eb' }}>ulla</Text>
          </Text>
          <Text style={{ color: dark ? '#94a3b8' : '#475569', fontSize: TESTO.piccolo }}>
            Il sapere aziendale, un passo alla volta.
          </Text>
        </View>
        <InterruttoreTema />
      </View>
      <View style={{ height: 1, backgroundColor: dark ? 'rgba(255,255,255,0.1)' : '#dbeafe' }} />
      {width < 600 ? (
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={{ flexDirection: 'row', gap: 8, paddingRight: 16 }}
        >
          {pillole}
        </ScrollView>
      ) : (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>{pillole}</View>
      )}
    </View>
  );
}
