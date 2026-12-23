import React, { useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';
import type { Course } from '@formazione/contracts';
import { examAttemptSize } from '@formazione/learning-engine';
import { strictPositive } from '../state/editor';
import { Button, Notice, useUiStyles } from './ui';

type Exam = NonNullable<Course['modules'][number]['exam']>;

export function ExamRulesSummary({
  moduleIndex,
  exam,
  sogliaErrore,
  disabled,
  onChange,
}: {
  moduleIndex: number;
  exam: Exam;
  sogliaErrore?: string;
  disabled: boolean;
  onChange: (path: (string | number)[], value: unknown) => void;
}) {
  const styles = useUiStyles();
  const [showAdvanced, setShowAdvanced] = useState(false);
  const expanded = showAdvanced || Boolean(sogliaErrore);

  const administeredCount = examAttemptSize(exam);
  const poolNote =
    administeredCount < exam.questionIds.length ? ` (pool di ${exam.questionIds.length})` : '';
  const modeLabel = exam.mode === 'gate' ? 'Esame di sbarramento' : 'Test di controllo';
  const attemptsLabel =
    exam.maxAttempts === null ? 'Tentativi illimitati' : `Max ${exam.maxAttempts} tentativi`;

  return (
    <View style={{ gap: 10 }}>
      <Text style={styles.subtitle}>Regole esame applicate</Text>
      <Text style={styles.body}>
        {modeLabel} · soglia {exam.passingScore}/{administeredCount}{poolNote} · {attemptsLabel}
      </Text>
      {!!sogliaErrore && <Notice error text={sogliaErrore} />}

      {!disabled && (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`Modifica regole esame modulo ${moduleIndex + 1}`}
          onPress={() => setShowAdvanced((v) => !v)}
          style={{ alignSelf: 'flex-start', paddingVertical: 4 }}
        >
          <Text style={[styles.muted, { fontWeight: '700', textDecorationLine: 'underline' }]}>
            {expanded
              ? 'Nascondi opzioni avanzate esame ▲'
              : 'Modifica regole esame (avanzate) ▼'}
          </Text>
        </Pressable>
      )}

      {expanded && (
        <View style={{ gap: 10 }}>
          <View style={styles.row}>
            <Button
              label="Controllo"
              secondary={exam.mode !== 'practice'}
              disabled={disabled}
              onPress={() => onChange(['modules', moduleIndex, 'exam', 'mode'], 'practice')}
            />
            <Button
              label="Sbarramento"
              secondary={exam.mode !== 'gate'}
              disabled={disabled}
              onPress={() => onChange(['modules', moduleIndex, 'exam', 'mode'], 'gate')}
            />
          </View>
          <Text style={styles.muted}>
            Risposte corrette richieste (su {administeredCount})
          </Text>
          <TextInput
            accessibilityLabel={`Soglia modulo ${moduleIndex + 1}`}
            editable={!disabled}
            style={styles.input}
            keyboardType="number-pad"
            defaultValue={String(exam.passingScore)}
            onChangeText={(text) =>
              onChange(['modules', moduleIndex, 'exam', 'passingScore'], strictPositive(text))
            }
          />
          <Text style={styles.muted}>Tentativi massimi · vuoto = illimitati</Text>
          <TextInput
            accessibilityLabel={`Tentativi modulo ${moduleIndex + 1}`}
            editable={!disabled}
            style={styles.input}
            keyboardType="number-pad"
            defaultValue={exam.maxAttempts === null ? '' : String(exam.maxAttempts)}
            onChangeText={(text) =>
              onChange(
                ['modules', moduleIndex, 'exam', 'maxAttempts'],
                text === '' ? null : strictPositive(text),
              )
            }
          />
        </View>
      )}
    </View>
  );
}
