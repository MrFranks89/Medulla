import React, { useEffect, useState } from 'react';
import {
  Modal,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
  ScrollView,
  ActivityIndicator,
  Platform,
} from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { type CreateDuelModalProps } from './types';
import { DUELS_MICROCOPY } from './microcopy';
import { createDuel } from '../../api/duels';

const MIN_DUEL_QUESTIONS = 5;
const QUESTION_OPTIONS = [5, 10, 15, 20] as const;

function eligibleOf(c: CreateDuelModalProps['courses'][number]): number {
  return typeof c.eligibleQuestionCount === 'number' ? c.eligibleQuestionCount : c.questionCount;
}

function defaultCountFor(eligible: number): number {
  const valid = QUESTION_OPTIONS.filter((n) => n <= eligible);
  if (!valid.length) return MIN_DUEL_QUESTIONS;
  return valid.includes(10) ? 10 : valid[valid.length - 1];
}

export function CreateDuelModal({
  visible,
  courses,
  onClose,
  onDuelCreated,
}: CreateDuelModalProps) {
  const C = usePalette(), { dark } = useTheme();
  const primaryColor = C.indigoLight || '#4f46e5';

  const firstEligible = courses.find((c) => eligibleOf(c) >= MIN_DUEL_QUESTIONS);
  const [selectedCourseId, setSelectedCourseId] = useState<string>(firstEligible?.extraction_id || '');
  const [questionCount, setQuestionCount] = useState<number>(() =>
    firstEligible ? defaultCountFor(eligibleOf(firstEligible)) : MIN_DUEL_QUESTIONS,
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdCode, setCreatedCode] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const selectedCourse = courses.find((c) => c.extraction_id === selectedCourseId) || null;
  const selectedEligible = selectedCourse ? eligibleOf(selectedCourse) : 0;
  const hasAnyEligibleCourse = courses.some((c) => eligibleOf(c) >= MIN_DUEL_QUESTIONS);
  const canCreate = Boolean(
    selectedCourse && selectedEligible >= MIN_DUEL_QUESTIONS && questionCount <= selectedEligible,
  );

  useEffect(() => {
    const eligibles = courses.filter((c) => eligibleOf(c) >= MIN_DUEL_QUESTIONS);
    if (!eligibles.length) {
      setSelectedCourseId('');
      setQuestionCount(MIN_DUEL_QUESTIONS);
      return;
    }
    const current = eligibles.find((c) => c.extraction_id === selectedCourseId) || eligibles[0];
    if (current.extraction_id !== selectedCourseId) {
      setSelectedCourseId(current.extraction_id);
      setQuestionCount(defaultCountFor(eligibleOf(current)));
    } else if (questionCount > eligibleOf(current)) {
      setQuestionCount(defaultCountFor(eligibleOf(current)));
    }
  }, [courses, visible, selectedCourseId, questionCount]);

  const handleSelectCourse = (c: CreateDuelModalProps['courses'][number]) => {
    const elig = eligibleOf(c);
    if (elig < MIN_DUEL_QUESTIONS) return;
    setSelectedCourseId(c.extraction_id);
    if (questionCount > elig) setQuestionCount(defaultCountFor(elig));
    setError(null);
  };

  const handleReset = () => {
    setError(null);
    setCreatedCode(null);
    setCopied(false);
    setLoading(false);
    onClose();
  };

  const handleCreate = async () => {
    if (!canCreate || !selectedCourse) {
      setError(`Servono almeno ${MIN_DUEL_QUESTIONS} domande eleggibili per creare un duello.`);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await createDuel({
        extraction_id: selectedCourse.extraction_id,
        n_domande: questionCount,
      });
      setCreatedCode(res.codice_invito);
      onDuelCreated(res.duello_id, res.codice_invito);
    } catch (e: any) {
      setError(e.message || 'Impossibile creare il duello.');
    } finally {
      setLoading(false);
    }
  };

  const handleCopyCode = async () => {
    if (!createdCode) return;
    try {
      if (Platform.OS === 'web' && typeof navigator !== 'undefined' && navigator.clipboard) {
        await navigator.clipboard.writeText(createdCode);
      }
    } finally {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  return (
    <Modal visible={visible} animationType="slide" transparent onRequestClose={handleReset}>
      <View style={styles.overlay}>
        <View style={[styles.container, dark && { backgroundColor: C.surfaceDark, borderColor: C.border }]}>
          <View style={styles.header}>
            <Text style={[styles.headerTitle, dark && { color: C.text }]}>
              {createdCode ? DUELS_MICROCOPY['create.successTitle'] : DUELS_MICROCOPY['create.title']}
            </Text>
            <TouchableOpacity
              onPress={handleReset}
              accessibilityRole="button"
              accessibilityLabel="Chiudi modale creazione duello"
              style={styles.closeBtn}
            >
              <Text style={[styles.closeBtnText, dark && { color: C.textMuted }]}>✕</Text>
            </TouchableOpacity>
          </View>

          <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
            {createdCode ? (
              <View style={styles.successSection}>
                <Text style={styles.trophyIcon}>⚔️</Text>
                <Text style={[styles.successSubtitle, dark && { color: C.textMuted }]}>
                  {DUELS_MICROCOPY['create.successSubtitle']}
                </Text>
                <View style={[styles.codeBox, dark && { backgroundColor: C.surfaceHover, borderColor: C.border }]}>
                  <Text style={[styles.codeDisplay, { color: primaryColor }]}>{createdCode}</Text>
                </View>
                <TouchableOpacity style={[styles.primaryBtn, { backgroundColor: primaryColor }]} onPress={handleCopyCode} accessibilityRole="button">
                  <Text style={styles.primaryBtnText}>
                    {copied ? '✓ Codice Copiato!' : DUELS_MICROCOPY['create.ctaCopyCode']}
                  </Text>
                </TouchableOpacity>
                <TouchableOpacity style={[styles.secondaryBtn, dark && { backgroundColor: C.surfaceHover, borderColor: C.border }]} onPress={handleReset} accessibilityRole="button">
                  <Text style={[styles.secondaryBtnText, dark && { color: C.text }]}>
                    {DUELS_MICROCOPY['create.ctaDone']}
                  </Text>
                </TouchableOpacity>
              </View>
            ) : (
              <View style={styles.formSection}>
                {error && (
                  <View style={styles.errorBox}>
                    <Text style={styles.errorText}>{error}</Text>
                  </View>
                )}

                <Text style={[styles.fieldLabel, dark && { color: C.text }]}>
                  {DUELS_MICROCOPY['create.selectCourse']}
                </Text>
                <Text style={[styles.helperText, dark && { color: C.textMuted }]}>
                  Servono almeno {MIN_DUEL_QUESTIONS} domande eleggibili (scelta singola, scenario, intruso o correzione) per avviare un duello.
                </Text>

                <View style={styles.coursesList}>
                  {courses.length === 0 ? (
                    <Text style={[styles.noCoursesText, dark && { color: C.textMuted }]}>
                      Nessun corso disponibile. Carica prima un documento per creare un duello.
                    </Text>
                  ) : (
                    courses.map((c) => {
                      const elig = eligibleOf(c);
                      const isEligible = elig >= MIN_DUEL_QUESTIONS;
                      const missing = Math.max(0, MIN_DUEL_QUESTIONS - elig);
                      const isSelected = isEligible && selectedCourseId === c.extraction_id;
                      const meta = isEligible
                        ? `${elig} domande eleggibili${c.questionCount > elig ? ` (${c.questionCount} totali)` : ''}`
                        : `${elig} di ${MIN_DUEL_QUESTIONS} domande eleggibili (${missing === 1 ? 'manca 1 domanda' : `mancano ${missing} domande`}${c.questionCount > elig ? ` · ${c.questionCount} totali` : ''})`;
                      return (
                        <TouchableOpacity
                          key={c.extraction_id}
                          disabled={!isEligible}
                          style={[
                            styles.courseOption,
                            !isEligible && styles.courseOptionDisabled,
                            isSelected && { borderColor: primaryColor, backgroundColor: dark ? C.surfaceHover : '#eff6ff' },
                            dark && !isSelected && { backgroundColor: C.surfaceHover, borderColor: C.border },
                          ]}
                          onPress={() => handleSelectCourse(c)}
                          accessibilityRole="radio"
                          accessibilityState={{ selected: isSelected, disabled: !isEligible }}
                        >
                          <Text
                            style={[
                              styles.courseOptionTitle,
                              isSelected && { color: primaryColor, fontWeight: '700' },
                              dark && !isSelected && { color: C.text },
                            ]}
                          >
                            {c.title}
                          </Text>
                          <Text style={[styles.courseOptionMeta, !isEligible && styles.ineligibleMeta, dark && isEligible && { color: C.textMuted }]}>
                            {meta}
                          </Text>
                        </TouchableOpacity>
                      );
                    })
                  )}
                </View>

                {courses.length > 0 && !hasAnyEligibleCourse && (
                  <View style={styles.warnBox}>
                    <Text style={styles.warnText}>
                      Nessun corso ha almeno {MIN_DUEL_QUESTIONS} domande eleggibili per il duello.
                    </Text>
                  </View>
                )}

                <Text style={[styles.fieldLabel, dark && { color: C.text }]}>
                  {DUELS_MICROCOPY['create.selectQuestions'](questionCount)}
                </Text>
                <View style={styles.questionButtonsRow}>
                  {QUESTION_OPTIONS.map((num) => {
                    const optionDisabled = !selectedCourse || num > selectedEligible;
                    const isSelected = !optionDisabled && questionCount === num;
                    return (
                      <TouchableOpacity
                        key={num}
                        disabled={optionDisabled}
                        style={[
                          styles.countBtn,
                          optionDisabled && styles.countBtnDisabled,
                          isSelected && { backgroundColor: primaryColor, borderColor: primaryColor },
                          dark && !isSelected && { backgroundColor: C.surfaceHover, borderColor: C.border },
                        ]}
                        onPress={() => setQuestionCount(num)}
                        accessibilityRole="button"
                        accessibilityState={{ disabled: optionDisabled, selected: isSelected }}
                      >
                        <Text
                          style={[
                            styles.countBtnText,
                            isSelected ? { color: '#ffffff' } : dark ? { color: C.text } : { color: '#374151' },
                          ]}
                        >
                          {num}
                        </Text>
                      </TouchableOpacity>
                    );
                  })}
                </View>

                <TouchableOpacity
                  style={[
                    styles.primaryBtn,
                    { backgroundColor: primaryColor, marginTop: 12 },
                    (!canCreate || loading) && styles.primaryBtnDisabled,
                  ]}
                  onPress={handleCreate}
                  disabled={loading || !canCreate}
                  accessibilityRole="button"
                  accessibilityState={{ disabled: loading || !canCreate }}
                >
                  {loading ? (
                    <ActivityIndicator color="#ffffff" />
                  ) : (
                    <Text style={styles.primaryBtnText}>{DUELS_MICROCOPY['create.ctaGenerate']}</Text>
                  )}
                </TouchableOpacity>
              </View>
            )}
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  overlay: { flex: 1, backgroundColor: 'rgba(0,0,0,0.6)', justifyContent: 'center', alignItems: 'center', padding: 16 },
  container: { width: '100%', maxWidth: 440, maxHeight: '90%', backgroundColor: '#ffffff', borderRadius: 16, borderWidth: 1, borderColor: '#e5e7eb', overflow: 'hidden' },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 20, paddingVertical: 16, borderBottomWidth: 1, borderBottomColor: '#f3f4f6' },
  headerTitle: { fontSize: 18, fontWeight: '700', color: '#111827' },
  closeBtn: { width: 44, height: 44, justifyContent: 'center', alignItems: 'center' },
  closeBtnText: { fontSize: 20, color: '#6b7280', fontWeight: '600' },
  body: { padding: 20 },
  formSection: { gap: 12 },
  fieldLabel: { fontSize: 14, fontWeight: '600', color: '#374151' },
  helperText: { fontSize: 12, color: '#6b7280', lineHeight: 17 },
  coursesList: { gap: 8, marginBottom: 6 },
  courseOption: { padding: 12, borderRadius: 8, borderWidth: 1, borderColor: '#d1d5db', backgroundColor: '#ffffff' },
  courseOptionDisabled: { opacity: 0.55, backgroundColor: '#f3f4f6' },
  courseOptionTitle: { fontSize: 14, fontWeight: '600', color: '#1f2937' },
  courseOptionMeta: { fontSize: 12, color: '#6b7280', marginTop: 2 },
  ineligibleMeta: { color: '#b45309', fontWeight: '600' },
  noCoursesText: { fontSize: 13, color: '#6b7280', fontStyle: 'italic' },
  warnBox: { backgroundColor: '#fef3c7', borderWidth: 1, borderColor: '#fcd34d', borderRadius: 8, padding: 10 },
  warnText: { color: '#92400e', fontSize: 12, fontWeight: '600' },
  questionButtonsRow: { flexDirection: 'row', gap: 10 },
  countBtn: { flex: 1, height: 44, borderRadius: 8, borderWidth: 1, borderColor: '#d1d5db', backgroundColor: '#f9fafb', justifyContent: 'center', alignItems: 'center' },
  countBtnDisabled: { opacity: 0.4 },
  countBtnText: { fontSize: 15, fontWeight: '700' },
  primaryBtn: { height: 48, borderRadius: 8, justifyContent: 'center', alignItems: 'center' },
  primaryBtnDisabled: { opacity: 0.45 },
  primaryBtnText: { color: '#ffffff', fontSize: 15, fontWeight: '600' },
  secondaryBtn: { height: 48, borderRadius: 8, justifyContent: 'center', alignItems: 'center', borderWidth: 1, borderColor: '#d1d5db', backgroundColor: '#ffffff', marginTop: 10 },
  secondaryBtnText: { fontSize: 14, fontWeight: '600', color: '#374151' },
  errorBox: { backgroundColor: '#fee2e2', borderWidth: 1, borderColor: '#fca5a5', borderRadius: 8, padding: 10 },
  errorText: { color: '#991b1b', fontSize: 13 },
  successSection: { alignItems: 'center', gap: 12, paddingVertical: 10 },
  trophyIcon: { fontSize: 48 },
  successSubtitle: { fontSize: 14, color: '#4b5563', textAlign: 'center', lineHeight: 20 },
  codeBox: { width: '100%', paddingVertical: 16, borderRadius: 12, backgroundColor: '#f3f4f6', borderWidth: 1, borderColor: '#e5e7eb', alignItems: 'center', marginVertical: 6 },
  codeDisplay: { fontSize: 24, fontWeight: '800', letterSpacing: 2 },
});
