import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import { useColorScheme } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { C as DARK } from './tema';

export type ThemeMode = 'light' | 'dark' | 'system';
// Palette chiara allineata al sito Francas (mappatura_sito_francas_per_kimi.md):
// verde bosco + oro su fondi crema, testo blu notte (inchiostro), bordi grigio-verde.
export const LIGHT: typeof DARK = {
  ...DARK,
  bg: '#FDFBF6', surface: '#ffffff', surfaceHover: '#F4EFE4',
  border: '#8A948C', borderSubtle: '#d8dfd9',
  text: '#14213B', textMuted: '#3D4B3F', textDim: '#3D4B3F', textVeryDim: '#55625a',
  green: '#01401A', greenBg: '#E3EFE7', greenText: '#01401A',
  red: '#B3261E', redBg: '#fbe9e7', redText: '#B3261E',
  yellow: '#8a6a1f', yellowBg: '#F9EED7', orange: '#B98A2E', orangeBg: '#F9EED7',
  teal: '#0E5A34', selBg: '#E3EFE7', selBorder: '#01401A',
  greenPrimary: '#01401A', greenSoft: '#0E5A34', greenAccent: '#0E5A34',
  scenario: '#B98A2E', gold: '#B98A2E', surfaceDark: '#F4EFE4',
  divider: '#c9d2cb', dividerFaint: '#8A948C55', lightText: '#3D4B3F',
  inputBg: '#ffffff', indigoLight: '#0E5A34', indigoPale: '#01401A',
  fuchsia: '#B98A2E', magenta: '#8a6a1f', lightMuted: '#3D4B3F', optionText: '#14213B',
};
export const THEME_STORAGE_KEY = 'civis.ui.theme';
export function resolveTheme(mode: ThemeMode, system: string | null | undefined) {
  return mode === 'system' ? system === 'light' ? 'light' : 'dark' : mode;
}
const Context = createContext({ C: DARK, mode: 'system' as ThemeMode, dark: true, setMode: (_mode: ThemeMode) => {} });
export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const system = useColorScheme();
  const [mode, setPreference] = useState<ThemeMode>('light');
  // Una scelta fatta prima che AsyncStorage risponda ha sempre precedenza sul
  // valore persistito: altrimenti la promessa vecchia la sovrascriveva.
  const changedBeforeLoad = useRef(false);
  useEffect(() => {
    let alive = true;
    AsyncStorage.getItem(THEME_STORAGE_KEY).then(value => {
      if (alive && !changedBeforeLoad.current && (value === 'light' || value === 'dark' || value === 'system')) setPreference(value);
    }).catch(error => console.warn('Cannot load theme preference', error));
    return () => { alive = false; };
  }, []);
  const setMode = (value: ThemeMode) => {
    changedBeforeLoad.current = true;
    setPreference(value);
    AsyncStorage.setItem(THEME_STORAGE_KEY, value).catch(error => console.warn('Cannot save theme preference', error));
  };
  const dark = resolveTheme(mode, system) === 'dark';
  return <Context.Provider value={{ C: dark ? DARK : LIGHT, mode, dark, setMode }}>{children}</Context.Provider>;
}
export const useTheme = () => useContext(Context);
export const usePalette = () => useTheme().C;
