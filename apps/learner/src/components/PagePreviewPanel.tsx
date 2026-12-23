import React, { useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Image,
  Pressable,
  ScrollView,
  Text,
  View,
} from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { fetchPagePreview, type PreviewAsset } from '../api/documentPreview';
import { colors } from './ui';
import { pagePreviewStyles as styles } from './PagePreviewPanelStyles';

export type PagePreviewPanelProps = {
  documentId: string;
  pages: number[];
  safeIndex: number;
  currentPage: number;
  isValidRange: boolean;
  onSelectIndex: (index: number) => void;
  onClose: () => void;
};

export function PagePreviewPanel({
  documentId,
  pages,
  safeIndex,
  currentPage,
  isValidRange,
  onSelectIndex,
  onClose,
}: PagePreviewPanelProps) {
  const C = usePalette(),
    { dark } = useTheme();
  const total = pages.length;
  const isFirst = safeIndex <= 0;
  const isLast = safeIndex >= total - 1;

  const [previewUri, setPreviewUri] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);

  const activeRevokeRef = useRef<(() => void) | null>(null);
  const requestSeqRef = useRef(0);

  function clearActiveAsset() {
    const revoke = activeRevokeRef.current;
    activeRevokeRef.current = null;
    if (revoke) revoke();
  }

  useEffect(() => {
    const seq = ++requestSeqRef.current;
    const controller = new AbortController();

    clearActiveAsset();
    setPreviewUri(null);
    setError(null);
    setLoading(true);

    fetchPagePreview(documentId, currentPage, controller.signal)
      .then((asset: PreviewAsset) => {
        if (seq !== requestSeqRef.current || controller.signal.aborted) {
          asset.revoke();
          return;
        }
        clearActiveAsset();
        activeRevokeRef.current = asset.revoke;
        setPreviewUri(asset.uri);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (seq !== requestSeqRef.current || controller.signal.aborted) return;
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(
          err instanceof Error && err.message
            ? err.message
            : 'Impossibile caricare l’anteprima della pagina.',
        );
        setLoading(false);
      });

    return () => {
      controller.abort();
      requestSeqRef.current += 1;
      clearActiveAsset();
    };
  }, [documentId, currentPage, retryCount]);

  function handleClose() {
    clearActiveAsset();
    onClose();
  }

  return (
    <View style={[styles.card, dark && { backgroundColor: C.surface, borderColor: C.border }]}>
      <View style={styles.header}>
        <View style={styles.titleRow}>
          <Text style={[styles.title, dark && { color: C.text }]}>Anteprima documento</Text>
          <View style={[styles.counterBadge, dark && { backgroundColor: C.surfaceHover }]}>
            <Text style={[styles.counterText, dark && { color: C.teal }]}>
              {safeIndex + 1} di {total}
            </Text>
          </View>
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Chiudi anteprima"
          onPress={handleClose}
          style={({ pressed }) => [
            styles.closeBtn,
            dark && { backgroundColor: C.surfaceHover },
            pressed && { opacity: 0.7 },
          ]}
        >
          <Text style={[styles.closeBtnText, dark && { color: C.textMuted }]}>✕ Chiudi</Text>
        </Pressable>
      </View>

      {!isValidRange && (
        <Text style={[styles.editingNotice, dark && { color: C.orange }]}>
          Intervallo in modifica: visualizzazione dell’ultimo intervallo valido
        </Text>
      )}

      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.stripContainer}
      >
        {pages.map((page, idx) => {
          const isActive = idx === safeIndex;
          return (
            <Pressable
              key={page}
              accessibilityRole="button"
              accessibilityLabel={`Vai a pagina ${page}`}
              onPress={() => onSelectIndex(idx)}
              style={({ pressed }) => [
                styles.stripPill,
                dark && { backgroundColor: C.surfaceDark, borderColor: C.border },
                isActive &&
                  (dark
                    ? { backgroundColor: '#0e7490', borderColor: C.teal }
                    : styles.stripPillActive),
                pressed && { opacity: 0.75 },
              ]}
            >
              <Text
                style={[
                  styles.stripPillText,
                  dark && { color: C.text },
                  isActive && styles.stripPillTextActive,
                ]}
              >
                p. {page}
              </Text>
            </Pressable>
          );
        })}
      </ScrollView>

      <View
        style={[
          styles.imageViewer,
          dark && { backgroundColor: C.surfaceDark, borderColor: C.border },
        ]}
      >
        <View style={styles.imagePageBadge}>
          <Text style={styles.imagePageBadgeText}>Pagina originale {currentPage}</Text>
        </View>
        {loading ? (
          <View style={styles.stateBox} accessibilityRole="progressbar">
            <ActivityIndicator size="large" color={dark ? C.teal : colors.teal} />
            <Text style={[styles.stateText, dark && { color: C.textMuted }]}>
              Caricamento anteprima pagina {currentPage}…
            </Text>
          </View>
        ) : error ? (
          <View style={styles.stateBox}>
            <Text style={[styles.errorText, dark && { color: C.orange }]}>{error}</Text>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Riprova caricamento anteprima"
              onPress={() => setRetryCount((n) => n + 1)}
              style={({ pressed }) => [
                styles.retryBtn,
                dark && { backgroundColor: C.teal },
                pressed && { opacity: 0.8 },
              ]}
            >
              <Text style={styles.retryBtnText}>Riprova</Text>
            </Pressable>
          </View>
        ) : previewUri ? (
          <Image
            accessibilityLabel={`Anteprima pagina ${currentPage}`}
            source={{ uri: previewUri }}
            style={styles.previewImage}
            resizeMode="contain"
          />
        ) : null}
      </View>

      <View style={styles.navRow}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Pagina precedente"
          disabled={isFirst}
          onPress={() => onSelectIndex(Math.max(0, safeIndex - 1))}
          style={({ pressed }) => [
            styles.navBtn,
            dark && { backgroundColor: C.surfaceHover },
            isFirst && styles.navBtnDisabled,
            pressed && !isFirst && { opacity: 0.7 },
          ]}
        >
          <Text style={[styles.navBtnText, dark && { color: C.teal }]}>← Precedente</Text>
        </Pressable>

        <Text style={[styles.navCenterText, dark && { color: C.textMuted }]}>
          Pagina {safeIndex + 1} di {total} (originale {currentPage})
        </Text>

        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Pagina successiva"
          disabled={isLast}
          onPress={() => onSelectIndex(Math.min(total - 1, safeIndex + 1))}
          style={({ pressed }) => [
            styles.navBtn,
            dark && { backgroundColor: C.surfaceHover },
            isLast && styles.navBtnDisabled,
            pressed && !isLast && { opacity: 0.7 },
          ]}
        >
          <Text style={[styles.navBtnText, dark && { color: C.teal }]}>Successiva →</Text>
        </Pressable>
      </View>
    </View>
  );
}
