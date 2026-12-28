import React, { useEffect, useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { useTheme, type ThemeMode } from '@formazione/civis-ui/src/ThemeProvider';
import { TESTO } from '@formazione/civis-ui/src/tema';

const OPZIONI_TEMA: { value: ThemeMode; label: string }[] = [
  { value: 'system', label: 'Sistema' },
  { value: 'light', label: 'Chiaro' },
  { value: 'dark', label: 'Scuro' },
];

export function etichettaTema(mode: ThemeMode): string {
  return OPZIONI_TEMA.find((o) => o.value === mode)?.label ?? 'Sistema';
}

/**
 * Selettore tema compatto a menu a tendina cross-platform (Web + iOS + Android).
 * Sostituisce il vecchio controllo segmentato a 3 pulsanti mantenendo persistenza via ThemeProvider.
 */
export function TemaDropdown({ alignLeft = false }: { alignLeft?: boolean }) {
  const { mode, dark, setMode } = useTheme();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open || Platform.OS !== 'web' || typeof window === 'undefined') return;
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open]);

  const corrente = etichettaTema(mode);

  return (
    <View style={styles.wrap}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`Tema: ${corrente}`}
        accessibilityHint="Apri il menu per scegliere il tema tra Sistema, Chiaro e Scuro"
        accessibilityState={{ expanded: open }}
        onPress={() => setOpen((prev) => !prev)}
        style={({ pressed }) => [
          styles.trigger,
          dark ? styles.triggerDark : styles.triggerLight,
          pressed && styles.pressed,
        ]}
      >
        <Text style={[styles.triggerText, dark ? styles.textDark : styles.textLight]}>
          Tema: {corrente} {open ? '▴' : '▾'}
        </Text>
      </Pressable>

      {open && (
        <View
          accessibilityRole="menu"
          accessibilityLabel="Seleziona tema"
          style={[
            styles.menu,
            alignLeft ? { left: 0, right: undefined } : { right: 0 },
            dark ? styles.menuDark : styles.menuLight,
          ]}
        >
          {OPZIONI_TEMA.map((opt) => {
            const active = mode === opt.value;
            return (
              <Pressable
                key={opt.value}
                accessibilityRole="menuitem"
                accessibilityLabel={opt.label}
                accessibilityState={{ selected: active }}
                onPress={() => {
                  setMode(opt.value);
                  setOpen(false);
                }}
                style={({ pressed }) => [
                  styles.item,
                  active && (dark ? styles.itemActiveDark : styles.itemActiveLight),
                  pressed && styles.pressed,
                ]}
              >
                <Text
                  style={[
                    styles.itemText,
                    dark ? styles.textDark : styles.textLight,
                    active && styles.itemTextActive,
                  ]}
                >
                  {active ? `✓ ${opt.label}` : opt.label}
                </Text>
              </Pressable>
            );
          })}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    position: 'relative',
    zIndex: 40,
  },
  trigger: {
    borderWidth: 1,
    borderRadius: 10,
    paddingHorizontal: 10,
    paddingVertical: 7,
    minHeight: 34,
    justifyContent: 'center',
  },
  triggerLight: {
    backgroundColor: '#ffffff',
    borderColor: '#cbd5e1',
  },
  triggerDark: {
    backgroundColor: '#1e293b',
    borderColor: '#334155',
  },
  triggerText: {
    fontSize: TESTO.piccolo,
    fontWeight: '600',
  },
  textLight: {
    color: '#0f172a',
  },
  textDark: {
    color: '#f8fafc',
  },
  menu: {
    position: 'absolute',
    top: 38,
    right: 0,
    minWidth: 132,
    borderWidth: 1,
    borderRadius: 10,
    paddingVertical: 4,
    zIndex: 50,
    shadowColor: '#000000',
    shadowOpacity: 0.14,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 3 },
    elevation: 6,
  },
  menuLight: {
    backgroundColor: '#ffffff',
    borderColor: '#cbd5e1',
  },
  menuDark: {
    backgroundColor: '#0f172a',
    borderColor: '#334155',
  },
  item: {
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  itemActiveLight: {
    backgroundColor: '#eff6ff',
  },
  itemActiveDark: {
    backgroundColor: '#1e293b',
  },
  itemText: {
    fontSize: TESTO.piccolo,
    fontWeight: '500',
  },
  itemTextActive: {
    fontWeight: '700',
  },
  pressed: {
    opacity: 0.8,
  },
});
