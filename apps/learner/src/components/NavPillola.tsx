import React from 'react';
import { Pressable, Text } from 'react-native';
import { TESTO } from '@formazione/civis-ui/src/tema';

export function NavPillola({
  label,
  attiva = false,
  dark,
  onPress,
}: {
  label: string;
  attiva?: boolean;
  dark: boolean;
  onPress: () => void;
}) {
  const borderColor = attiva
    ? dark
      ? '#60a5fa'
      : '#4338ca'
    : dark
      ? 'rgba(255,255,255,0.14)'
      : '#cbd5e1';
  const bgColor = attiva
    ? dark
      ? '#2563eb'
      : '#4f46e5'
    : dark
      ? 'rgba(255,255,255,0.06)'
      : '#ffffff';
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ selected: attiva }}
      style={({ pressed }) => [
        {
          maxWidth: '100%',
          minHeight: 44,
          justifyContent: 'center',
          paddingVertical: 8,
          paddingHorizontal: 14,
          borderRadius: 99,
          borderWidth: 1,
          borderColor,
          backgroundColor: bgColor,
        },
        pressed && { opacity: 0.82 },
      ]}
    >
      <Text
        style={{
          flexShrink: 1,
          color: attiva ? '#ffffff' : dark ? '#cbd5e1' : '#334155',
          fontSize: TESTO.piccolo,
          fontWeight: attiva ? '700' : '600',
        }}
      >
        {label}
      </Text>
    </Pressable>
  );
}
