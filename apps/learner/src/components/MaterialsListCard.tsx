import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { deleteDocument } from '../api/documents';
import { getAccountMaterials, type AccountMaterialItem } from '../api/materials';
import {
  notifyAccountDataChanged,
  subscribeAccountDataChanged,
} from '../state/accountEvents';
import { Button, Card, Notice, colors } from './ui';

const PAGE_SIZE = 10;

const STATUS_LABEL: Record<AccountMaterialItem['status'], string> = {
  uploaded: 'Caricato',
  extracted: 'Estratto',
  draft: 'Bozza',
  published: 'Corso pubblicato',
};

function formatDate(iso?: string | null): string {
  if (!iso) return 'Recente';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('it-IT', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

export function MaterialsListCard({
  onReopenMaterial,
}: {
  onReopenMaterial: (item: AccountMaterialItem) => Promise<void> | void;
}) {
  const C = usePalette();
  const { dark } = useTheme();
  const [items, setItems] = useState<AccountMaterialItem[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState('');
  const abortRef = useRef<AbortController | null>(null);

  const load = useCallback(async (queryText: string, pageOffset: number) => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    setError('');
    try {
      const res = await getAccountMaterials({
        q: queryText,
        limit: PAGE_SIZE,
        offset: pageOffset,
        signal: ctrl.signal,
      });
      if (ctrl.signal.aborted) return;
      setItems(res.materials);
      setTotal(res.total ?? res.materials.length);
      setHasMore(Boolean(res.hasMore));
    } catch (e) {
      if (ctrl.signal.aborted) return;
      setError(e instanceof Error ? e.message : 'Impossibile caricare i tuoi materiali.');
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(search, offset);
    return () => {
      abortRef.current?.abort();
    };
  }, [load, search, offset]);

  useEffect(() => {
    return subscribeAccountDataChanged(() => {
      void load(search, offset);
    });
  }, [load, search, offset]);

  function handleSearchChange(text: string) {
    setOffset(0);
    setSearch(text);
  }

  async function handleReopen(item: AccountMaterialItem) {
    const key = item.documentId || item.extractionId || item.name;
    setBusyKey(key);
    setError('');
    try {
      await onReopenMaterial(item);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Impossibile riaprire il materiale.');
    } finally {
      setBusyKey(null);
    }
  }

  async function handleDelete(item: AccountMaterialItem) {
    if (!item.documentId) return;
    setBusyKey(item.documentId);
    setError('');
    try {
      await deleteDocument(item.documentId);
      if (items.length === 1 && offset > 0) {
        setOffset(Math.max(0, offset - PAGE_SIZE));
      }
      notifyAccountDataChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Impossibile eliminare il materiale.');
    } finally {
      setBusyKey(null);
    }
  }

  const pageNum = Math.floor(offset / PAGE_SIZE) + 1;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <Card>
      <View style={styles.header}>
        <Text style={[styles.title, dark && { color: C.text }]}>I tuoi materiali</Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Aggiorna elenco materiali"
          onPress={() => void load(search, offset)}
        >
          <Text style={[styles.refreshLink, dark && { color: '#60a5fa' }]}>Aggiorna</Text>
        </Pressable>
      </View>
      <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
        Documenti caricati, estrazioni salvate e bozze del tuo account: riaprili in qualsiasi momento.
      </Text>

      <TextInput
        accessibilityLabel="Cerca tra i tuoi materiali"
        placeholder="Cerca per nome o formato (es. pdf, manuale)…"
        placeholderTextColor={dark ? '#94a3b8' : '#64748b'}
        value={search}
        onChangeText={handleSearchChange}
        style={[
          styles.searchInput,
          dark && { color: C.text, borderColor: C.border, backgroundColor: C.surfaceDark },
        ]}
      />

      {!!error && <Notice text={error} error />}

      {loading ? (
        <View style={styles.center}>
          <ActivityIndicator color={dark ? '#60a5fa' : '#4f46e5'} />
        </View>
      ) : items.length === 0 ? (
        <Text style={[styles.empty, dark && { color: C.textMuted }]}>
          {search.trim()
            ? 'Nessun materiale corrisponde alla ricerca.'
            : 'Nessun materiale salvato sul server al momento.'}
        </Text>
      ) : (
        <>
          <View style={styles.list}>
            {items.map((item) => {
              const key = `${item.documentId || 'doc'}-${item.extractionId || 'ext'}`;
              const busy = busyKey === (item.documentId || item.extractionId || item.name);
              return (
                <View
                  key={key}
                  style={[styles.row, dark && { backgroundColor: C.surfaceDark, borderColor: C.border }]}
                >
                  <View style={styles.info}>
                    <Text style={[styles.name, dark && { color: C.text }]} numberOfLines={1}>
                      {item.name}
                    </Text>
                    <Text style={[styles.meta, dark && { color: C.textMuted }]}>
                      {`${STATUS_LABEL[item.status]} · ${formatDate(item.updatedAt || item.createdAt)}`}
                      {typeof item.pageCount === 'number' ? ` · ${item.pageCount} pag.` : ''}
                    </Text>
                  </View>
                  <View style={styles.actions}>
                    <Button
                      label={busy ? '…' : 'Riapri'}
                      secondary
                      disabled={busy}
                      onPress={() => void handleReopen(item)}
                    />
                    {item.canDelete && item.documentId && (
                      <Button
                        label="Elimina"
                        secondary
                        disabled={busy}
                        onPress={() => void handleDelete(item)}
                      />
                    )}
                  </View>
                </View>
              );
            })}
          </View>
          {total > PAGE_SIZE && (
            <View style={styles.pager}>
              <Button
                label="Precedente"
                secondary
                disabled={offset === 0 || loading}
                onPress={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              />
              <Text style={[styles.pageInfo, dark && { color: C.textMuted }]}>
                {`Pagina ${pageNum} di ${totalPages}`}
              </Text>
              <Button
                label="Successiva"
                secondary
                disabled={!hasMore || loading}
                onPress={() => setOffset(offset + PAGE_SIZE)}
              />
            </View>
          )}
        </>
      )}
    </Card>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  title: { fontSize: 17, fontWeight: '800', color: colors.navy },
  refreshLink: { fontSize: 13, fontWeight: '700', color: '#2563eb' },
  subtitle: { fontSize: 13, color: colors.muted, lineHeight: 18 },
  searchInput: {
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 8,
    fontSize: 13,
    backgroundColor: '#ffffff',
  },
  center: { paddingVertical: 12, alignItems: 'center' },
  empty: { fontSize: 13, color: colors.muted, fontStyle: 'italic' },
  list: { gap: 10 },
  row: {
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: 12,
    padding: 12,
    backgroundColor: '#f8fafc',
    gap: 10,
  },
  info: { gap: 3 },
  name: { fontSize: 14, fontWeight: '700', color: colors.navy },
  meta: { fontSize: 12, color: colors.muted },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  pager: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 6,
  },
  pageInfo: { fontSize: 12, fontWeight: '600', color: colors.muted },
});
