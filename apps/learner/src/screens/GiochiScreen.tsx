import React, { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { permessiPerPiano, type UtenteVista } from '@formazione/contracts';
import { getMe } from '../api/account';
import { GamificationCard } from '../components/GamificationCard';
import { VoiceRecallCard } from '../components/VoiceRecallCard';
import { AdBannerPlaceholder } from '../components/account';
import { Button, Card, colors } from '../components/ui';
import { useAuthConfig } from '../state/AuthConfigContext';
import { useGiochiState } from '../state/useGiochiState';

export interface GiochiScreenProps {
  onNavigateDuels?: () => void;
  onNavigateReferral?: () => void;
  onNavigateMaterials?: () => void;
}

export function GiochiScreen({
  onNavigateDuels,
  onNavigateReferral,
  onNavigateMaterials,
}: GiochiScreenProps) {
  const C = usePalette(),
    { dark } = useTheme();
  const { authRequired } = useAuthConfig();
  const [utente, setUtente] = useState<UtenteVista | null>(null);
  useEffect(() => {
    if (!authRequired || typeof getMe !== 'function') return;
    Promise.resolve(getMe())
      .then((u) => {
        if (u) setUtente(u);
      })
      .catch(() => {});
  }, [authRequired]);
  const isAdmin = utente?.is_admin === true;
  const piano = utente?.piano_effettivo ?? 'base';
  const permessi = authRequired && utente
    ? (utente.permessi ?? permessiPerPiano(piano, isAdmin))
    : null;
  const ultraLocked = permessi !== null && !permessi.ripasso_dinamico_sfida;
  const {
    courses,
    playableCourses,
    loadingCourses,
    loadError,
    selectedId,
    setSelectedId,
    selectedCourse,
    courseQuestions,
    loadingQuestions,
  } = useGiochiState();

  return (
    <View style={styles.container}>
      <View style={styles.header}>
        <View
          style={[
            styles.badge,
            dark && {
              backgroundColor: 'rgba(234,179,8,0.16)',
              borderColor: 'rgba(234,179,8,0.35)',
            },
          ]}
        >
          <Text style={[styles.badgeText, dark && { color: '#fde047' }]}>
            ⚡ Allenamento & Sfide
          </Text>
        </View>
        <Text style={[styles.title, dark && { color: C.text }]}>Giochi & Ripasso Dinamico</Text>
        <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
          Allenati sulle domande e sulle flashcard reali generati dai tuoi corsi.
        </Text>
      </View>

      {ultraLocked ? (
        <Card>
          <View style={styles.emptyBox}>
            <Text style={styles.emptyIcon}>🔒</Text>
            <Text style={[styles.emptyTitle, dark && { color: C.text }]}>
              Funzioni riservate al piano Ultra
            </Text>
            <Text style={[styles.emptyDesc, dark && { color: C.textMuted }]}>
              Ripasso dinamico, sfida a tempo e ripetizione a voce sono inclusi nel piano Ultra.
            </Text>
            {onNavigateMaterials && (
              <Button label="Torna ai Materiali" onPress={onNavigateMaterials} />
            )}
          </View>
        </Card>
      ) : loadingCourses ? (
        <Card>
          <View style={styles.centerBox}>
            <ActivityIndicator color={dark ? '#60a5fa' : '#4f46e5'} />
            <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
              Caricamento dei tuoi corsi...
            </Text>
          </View>
        </Card>
      ) : playableCourses.length === 0 ? (
        <Card>
          <View style={styles.emptyBox}>
            <Text style={styles.emptyIcon}>📚</Text>
            <Text style={[styles.emptyTitle, dark && { color: C.text }]}>
              {courses.length === 0
                ? 'Genera il tuo primo corso per giocare'
                : 'Nessun corso con domande: genera un corso'}
            </Text>
            <Text style={[styles.emptyDesc, dark && { color: C.textMuted }]}>
              {loadError ||
                'Carica un documento nella sezione Materiali e genera un corso: le sue domande e flashcard compariranno automaticamente qui.'}
            </Text>
            {onNavigateMaterials && (
              <Button label="Vai ai Materiali" onPress={onNavigateMaterials} />
            )}
          </View>
        </Card>
      ) : (
        <>
          <Card>
            <Text style={[styles.selectorLabel, dark && { color: C.textMuted }]}>
              Corso selezionato per le sfide
            </Text>
            <View style={styles.coursePills}>
              {playableCourses.map((course) => {
                const active = course.extractionId === selectedId;
                return (
                  <Pressable
                    key={course.extractionId}
                    accessibilityRole="button"
                    accessibilityLabel={`Seleziona corso ${course.title}`}
                    accessibilityState={{ selected: active }}
                    onPress={() => setSelectedId(course.extractionId)}
                    style={[
                      styles.coursePill,
                      dark && { backgroundColor: C.surfaceHover, borderColor: C.border },
                      active && styles.coursePillActive,
                    ]}
                  >
                    <Text
                      style={[
                        styles.coursePillText,
                        dark && { color: C.text },
                        active && styles.coursePillTextActive,
                      ]}
                      numberOfLines={1}
                    >
                      {course.status === 'draft' ? `${course.title} (Bozza)` : course.title}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
            {loadingQuestions && (
              <Text style={[styles.subtitle, dark && { color: C.textMuted }]}>
                Caricamento domande del corso...
              </Text>
            )}
          </Card>

          {selectedCourse && (
            <>
              <GamificationCard
                key={selectedCourse.extractionId}
                extractionId={selectedCourse.extractionId}
                topicHint={selectedCourse.title}
                questions={courseQuestions}
                flashcards={[]}
                onNavigateDuels={authRequired ? onNavigateDuels : undefined}
                onNavigateReferral={authRequired ? onNavigateReferral : undefined}
              />

              <VoiceRecallCard
                extractionId={selectedCourse.extractionId}
                topic={
                  selectedCourse.title && selectedCourse.title !== 'Corso di formazione'
                    ? selectedCourse.title
                    : undefined
                }
              />
            </>
          )}
        </>
      )}
      {authRequired && utente && (
        <AdBannerPlaceholder piano={utente.piano_effettivo} isAdmin={isAdmin} />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { gap: 20, width: '100%' },
  header: { gap: 8, marginBottom: 4 },
  badge: {
    alignSelf: 'flex-start',
    backgroundColor: '#fef9c3',
    borderColor: '#fde047',
    borderWidth: 1,
    borderRadius: 99,
    paddingHorizontal: 10,
    paddingVertical: 3,
  },
  badgeText: { fontSize: 12, fontWeight: '700', color: '#854d0e' },
  title: { fontSize: 22, fontWeight: '800', color: colors.navy },
  subtitle: { fontSize: 14, lineHeight: 20, color: colors.muted },
  centerBox: { alignItems: 'center', gap: 10, paddingVertical: 16 },
  emptyBox: { alignItems: 'center', gap: 12, paddingVertical: 20, paddingHorizontal: 12 },
  emptyIcon: { fontSize: 36 },
  emptyTitle: { fontSize: 18, fontWeight: '800', color: colors.navy, textAlign: 'center' },
  emptyDesc: { fontSize: 14, lineHeight: 20, color: colors.muted, textAlign: 'center' },
  selectorLabel: {
    fontSize: 12,
    fontWeight: '700',
    color: colors.muted,
    textTransform: 'uppercase',
  },
  coursePills: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 6 },
  coursePill: {
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 99,
    borderWidth: 1,
    borderColor: '#cbd5e1',
    backgroundColor: '#ffffff',
    maxWidth: '100%',
  },
  coursePillActive: { borderColor: '#4f46e5', backgroundColor: '#4f46e5' },
  coursePillText: { fontSize: 13, fontWeight: '600', color: colors.navy },
  coursePillTextActive: { color: '#ffffff', fontWeight: '700' },
});
