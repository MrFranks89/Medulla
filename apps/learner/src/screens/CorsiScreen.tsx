import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { deleteAccountCourse, getAccountCourses, type AccountCourseItem } from '../api/account';
import { recoverDraft, type Draft } from '../api/generation';
import { Button, Card, Notice, colors } from '../components/ui';
import { notifyAccountDataChanged, subscribeAccountDataChanged } from '../state/accountEvents';

export interface CorsiScreenProps {
  onOpenCourse: (draft: Draft) => void;
  onNavigateMaterials?: () => void;
}

function formatDate(iso?: string): string {
  if (!iso) return 'Data non disponibile';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const day = String(d.getDate()).padStart(2, '0');
  const month = String(d.getMonth() + 1).padStart(2, '0');
  return `${day}/${month}/${d.getFullYear()}`;
}

export function CorsiScreen({ onOpenCourse, onNavigateMaterials }: CorsiScreenProps) {
  const C = usePalette(),
    { dark } = useTheme();
  const isNative = Platform.OS === 'ios' || Platform.OS === 'android';

  const [courses, setCourses] = useState<AccountCourseItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState('');
  const deletingIdsRef = useRef<Set<string>>(new Set());

  const loadCourses = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setCourses(await getAccountCourses());
    } catch (e) {
      setCourses([]);
      setError(e instanceof Error ? e.message : 'Impossibile caricare i tuoi corsi.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCourses();
    return subscribeAccountDataChanged((source) => {
      if (source !== 'courses-delete') void loadCourses();
    });
  }, [loadCourses]);

  async function handleOpen(course: AccountCourseItem) {
    setBusyId(course.extractionId);
    setError('');
    try {
      const draft = await recoverDraft(course.extractionId);
      onOpenCourse(draft);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Impossibile aprire il corso selezionato.');
    } finally {
      setBusyId(null);
    }
  }

  function confirmAndDelete(course: AccountCourseItem) {
    if (busyId === course.extractionId || deletingIdsRef.current.has(course.extractionId)) {
      return;
    }
    const confirmMessage = `Eliminare “${course.title}”? Il corso e la bozza vengono cancellati e non si può annullare.`;
    const run = async () => {
      if (deletingIdsRef.current.has(course.extractionId)) return;
      deletingIdsRef.current.add(course.extractionId);
      setBusyId(course.extractionId);
      setError('');
      try {
        await deleteAccountCourse(course.extractionId);
        setCourses((prev) => prev.filter((c) => c.extractionId !== course.extractionId));
        setSelectedId((prev) => (prev === course.extractionId ? null : prev));
        notifyAccountDataChanged('courses-delete');
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Impossibile eliminare il corso.');
      } finally {
        deletingIdsRef.current.delete(course.extractionId);
        setBusyId(null);
      }
    };

    if (Platform.OS === 'web') {
      if (typeof window !== 'undefined' && typeof window.confirm === 'function') {
        if (window.confirm(confirmMessage)) {
          void run();
        }
      }
      return;
    }

    Alert.alert('Eliminare il corso?', confirmMessage, [
      { text: 'Annulla', style: 'cancel' },
      { text: 'Elimina', style: 'destructive', onPress: () => void run() },
    ]);
  }

  return (
    <View style={styles.container}>
      <View style={styles.header}>
        <Text style={[styles.title, dark && { color: C.text }]}>I tuoi corsi</Text>
        <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
          Riapri i corsi generati dai tuoi documenti o gestisci lo spazio del tuo profilo.
        </Text>
      </View>

      {!!error && courses.length > 0 && <Notice text={error} error />}

      {loading ? (
        <Card>
          <View style={styles.centerBox}>
            <ActivityIndicator color={dark ? '#60a5fa' : '#4f46e5'} />
            <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
              Caricamento dei tuoi corsi...
            </Text>
          </View>
        </Card>
      ) : error && courses.length === 0 ? (
        <Card>
          <View style={styles.emptyBox}>
            <Text style={[styles.emptyTitle, dark && { color: C.text }]}>
              Servizio corsi temporaneamente non disponibile
            </Text>
            <Text style={[styles.subtitle, dark && { color: C.textMuted, textAlign: 'center' }]}>
              {error}
            </Text>
            <Button label="Riprova" onPress={() => void loadCourses()} />
          </View>
        </Card>
      ) : courses.length === 0 ? (
        <Card>
          <View style={styles.emptyBox}>
            <Text style={styles.emptyIcon}>📚</Text>
            <Text style={[styles.emptyTitle, dark && { color: C.text }]}>
              Non hai ancora corsi: carica un documento dalla sezione Materiali.
            </Text>
            {onNavigateMaterials && (
              <Button label="Vai ai Materiali" onPress={onNavigateMaterials} />
            )}
          </View>
        </Card>
      ) : (
        <View style={styles.list}>
          {courses.map((course) => {
            const isSelected = selectedId === course.extractionId;
            const isBusy = busyId === course.extractionId;
            const metaParts: string[] = [`Creato il ${formatDate(course.createdAt)}`];
            if (typeof course.modulesCount === 'number') {
              metaParts.push(
                `${course.modulesCount} ${course.modulesCount === 1 ? 'modulo' : 'moduli'}`,
              );
            }
            if (typeof course.questionsCount === 'number') {
              metaParts.push(
                `${course.questionsCount} ${course.questionsCount === 1 ? 'domanda' : 'domande'}`,
              );
            }
            const used = course.rigenerazioniUsate ?? 0;
            const remaining =
              course.rigenerazioniRimanenti ?? Math.max(0, (course.maxRigenerazioni ?? 3) - used);

            const content = (
              <>
                <View style={styles.cardTop}>
                  <View style={styles.titleBlock}>
                    <Text style={[styles.courseTitle, dark && { color: C.text }]} numberOfLines={2}>
                      {course.title}
                    </Text>
                    {course.status === 'draft' && (
                      <View style={[styles.draftBadge, dark && styles.draftBadgeDark]}>
                        <Text style={[styles.draftBadgeText, dark && styles.draftBadgeTextDark]}>
                          Bozza da revisionare
                        </Text>
                      </View>
                    )}
                    {course.metadataStatus && course.metadataStatus !== 'ok' && (
                      <View style={[styles.degradedBadge, dark && styles.degradedBadgeDark]}>
                        <Text style={[styles.degradedBadgeText, dark && styles.degradedBadgeTextDark]}>
                          {course.metadataWarning || 'File o metadati del corso non leggibili'}
                        </Text>
                      </View>
                    )}
                  </View>
                  {(!isNative || isSelected) && (
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel={`Elimina corso ${course.title}`}
                      disabled={isBusy}
                      onPress={() => confirmAndDelete(course)}
                      style={({ pressed, hovered }: any) => [
                        styles.deleteBtn,
                        (pressed || hovered) && {
                          backgroundColor: dark ? '#7f1d1d' : '#fee2e2',
                          borderColor: dark ? '#ef4444' : '#fca5a5',
                        },
                      ]}
                    >
                      <Text style={[styles.deleteBtnText, dark && { color: '#f87171' }]}>
                        {isNative ? '🗑' : '×'}
                      </Text>
                    </Pressable>
                  )}
                </View>

                <Text style={[styles.metaText, dark && { color: C.textMuted }]}>
                  {metaParts.join(' · ')}
                </Text>
                <Text style={[styles.regenText, dark && { color: C.textMuted }]}>
                  {`Rigenerazioni: ${used} usate · ${remaining} rimanenti`}
                </Text>

                {isNative && (
                  <Text style={[styles.hint, dark && { color: C.textMuted }]}>
                    {isSelected
                      ? 'Selezionato: tocca il cestino per eliminare'
                      : 'Tocca la scheda per selezionare'}
                  </Text>
                )}

                <View style={styles.actionsRow}>
                  <Button
                    label={
                      isBusy
                        ? 'Apertura…'
                        : course.status === 'draft'
                          ? 'Revisiona bozza →'
                          : 'Apri corso →'
                    }
                    disabled={isBusy}
                    onPress={() => void handleOpen(course)}
                  />
                </View>
              </>
            );

            const frameStyle = [
              styles.courseCard,
              dark && { backgroundColor: C.surface, borderColor: C.border },
              isNative && isSelected && styles.courseCardSelected,
            ];

            if (isNative) {
              return (
                <Pressable
                  key={course.extractionId}
                  accessibilityRole="button"
                  accessibilityLabel={`Seleziona corso ${course.title}`}
                  accessibilityState={{ selected: isSelected }}
                  onPress={() =>
                    setSelectedId((prev) =>
                      prev === course.extractionId ? null : course.extractionId,
                    )
                  }
                  style={frameStyle}
                >
                  {content}
                </Pressable>
              );
            }

            return (
              <View key={course.extractionId} style={frameStyle}>
                {content}
              </View>
            );
          })}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { gap: 18, width: '100%' },
  header: { gap: 6 },
  title: { fontSize: 22, fontWeight: '800', color: colors.navy },
  subtitle: { fontSize: 14, lineHeight: 20, color: colors.muted },
  centerBox: { alignItems: 'center', gap: 10, paddingVertical: 16 },
  emptyBox: { alignItems: 'center', gap: 12, paddingVertical: 20, paddingHorizontal: 12 },
  emptyIcon: { fontSize: 36 },
  emptyTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: colors.navy,
    textAlign: 'center',
    lineHeight: 22,
  },
  list: { gap: 14 },
  courseCard: {
    backgroundColor: '#ffffff',
    borderRadius: 16,
    borderWidth: 1,
    borderColor: colors.line,
    padding: 16,
    gap: 8,
  },
  courseCardSelected: { borderColor: '#ef4444', borderWidth: 2 },
  cardTop: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    gap: 10,
  },
  titleBlock: { flex: 1, gap: 6 },
  courseTitle: { fontSize: 17, fontWeight: '800', color: colors.navy },
  draftBadge: {
    alignSelf: 'flex-start',
    backgroundColor: '#fef3c7',
    borderColor: '#f59e0b',
    borderWidth: 1,
    borderRadius: 99,
    paddingHorizontal: 10,
    paddingVertical: 2,
  },
  draftBadgeDark: {
    backgroundColor: 'rgba(245,158,11,0.18)',
    borderColor: 'rgba(251,191,36,0.45)',
  },
  draftBadgeText: { fontSize: 11, fontWeight: '700', color: '#92400e' },
  draftBadgeTextDark: { color: '#fcd34d' },
  degradedBadge: {
    alignSelf: 'flex-start',
    backgroundColor: '#fee2e2',
    borderRadius: 99,
    paddingHorizontal: 10,
    paddingVertical: 2,
  },
  degradedBadgeDark: { backgroundColor: '#7f1d1d' },
  degradedBadgeText: { fontSize: 11, fontWeight: '700', color: '#991b1b' },
  degradedBadgeTextDark: { color: '#fecaca' },
  metaText: { fontSize: 13, color: colors.muted },
  regenText: { fontSize: 12, fontWeight: '600', color: colors.muted },
  hint: { fontSize: 11, color: colors.muted, fontStyle: 'italic' },
  actionsRow: { marginTop: 6, flexDirection: 'row' },
  deleteBtn: {
    width: 34,
    height: 34,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#e2e8f0',
    alignItems: 'center',
    justifyContent: 'center',
  },
  deleteBtnText: { fontSize: 18, fontWeight: '700', color: '#dc2626' },
});
