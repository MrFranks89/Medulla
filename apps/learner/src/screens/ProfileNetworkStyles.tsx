import React from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';

export function AccountStatusCard({
  loading,
  title,
  message,
  retryLabel,
  onRetry,
}: {
  loading?: boolean;
  title?: string;
  message: string;
  retryLabel?: string;
  onRetry?: () => void;
}) {
  const C = usePalette(),
    { dark } = useTheme();
  const primaryColor = C.indigoLight || '#4f46e5';

  return (
    <View
      style={[
        profileNetworkStyles.statusCard,
        dark && { backgroundColor: C.surfaceDark, borderColor: C.border },
      ]}
      accessibilityRole={loading ? 'progressbar' : undefined}
    >
      {loading && <ActivityIndicator color={primaryColor} />}
      {!!title && (
        <Text style={[profileNetworkStyles.statusTitle, dark && { color: C.text }]}>{title}</Text>
      )}
      <Text style={[profileNetworkStyles.statusDesc, dark && { color: C.textMuted }]}>
        {message}
      </Text>
      {onRetry && (
        <TouchableOpacity
          style={[profileNetworkStyles.retryBtn, { backgroundColor: primaryColor }]}
          onPress={onRetry}
          accessibilityRole="button"
          accessibilityLabel={retryLabel || 'Riprova'}
        >
          <Text style={profileNetworkStyles.retryBtnText}>Riprova</Text>
        </TouchableOpacity>
      )}
    </View>
  );
}

export const profileNetworkStyles = StyleSheet.create({
  container: { flex: 1, gap: 16 },
  tabBar: { flexDirection: 'row', gap: 8, paddingVertical: 4 },
  tabItem: {
    flex: 1,
    paddingVertical: 10,
    paddingHorizontal: 8,
    borderRadius: 12,
    backgroundColor: '#f1f5f9',
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: 44,
  },
  tabText: { fontSize: 13, fontWeight: '700', color: '#475569' },
  tabTextActive: { color: '#ffffff' },
  loaderBox: { paddingVertical: 8, alignItems: 'center' },
  content: { paddingBottom: 24, gap: 16 },
  statusCard: {
    backgroundColor: '#ffffff',
    borderRadius: 16,
    padding: 20,
    borderWidth: 1,
    borderColor: '#e5e7eb',
    alignItems: 'center',
    gap: 10,
  },
  statusTitle: { fontSize: 16, fontWeight: '700', color: '#111827', textAlign: 'center' },
  statusDesc: { fontSize: 13, color: '#4b5563', textAlign: 'center', lineHeight: 19 },
  retryBtn: { paddingHorizontal: 18, paddingVertical: 10, borderRadius: 8, marginTop: 4 },
  retryBtnText: { color: '#ffffff', fontSize: 14, fontWeight: '700' },
});
