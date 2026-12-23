import React, { useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';
import { sogliaMinima } from '@formazione/contracts';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { erroreRegoleVerifica } from '../state/generazione';
import type { ExamModePreference } from '../state/import';
import { localStyles } from './StudyConfigCardStyles';
import { colors } from './ui';

export interface ExamRulesConfigProps {
  examMode: ExamModePreference;
  questionsPerCheck?: 1 | 2 | 3;
  passingScoreCheck: number;
  passingScoreGate: number | null;
  maxAttempts: number | null;
  onChangeExamMode?: (mode: ExamModePreference) => void;
  onChangePassingScoreCheck?: (val: number) => void;
  onChangePassingScoreGate?: (val: number | null) => void;
  onChangeMaxAttempts?: (val: number | null) => void;
}

export function descriviRegoleEsame(
  examMode: ExamModePreference,
  passingScoreCheck: number,
  passingScoreGate: number | null,
  maxAttempts: number | null,
  questionsPerCheck: number = 2,
): string {
  const modeLabel =
    examMode === 'practice'
      ? 'Controllo'
      : examMode === 'gate'
        ? 'Sbarramento'
        : 'Automatico (controllo + sbarramento a fine capitolo)';
  const attemptsLabel = maxAttempts === null ? 'tentativi illimitati' : `max ${maxAttempts} tentativi`;
  const scoreLabel =
    examMode === 'gate'
      ? passingScoreGate !== null
        ? `soglia ${passingScoreGate}/${questionsPerCheck}`
        : 'soglia automatica'
      : `soglia controllo ${passingScoreCheck}/${questionsPerCheck}`;
  return `${modeLabel} · ${scoreLabel} · ${attemptsLabel}`;
}

export function ExamRulesConfig({
  examMode,
  questionsPerCheck = 2,
  passingScoreCheck,
  passingScoreGate,
  maxAttempts,
  onChangeExamMode,
  onChangePassingScoreCheck,
  onChangePassingScoreGate,
  onChangeMaxAttempts,
}: ExamRulesConfigProps) {
  const C = usePalette(),
    { dark } = useTheme();
  const [attemptsDraft, setAttemptsDraft] = useState(
    maxAttempts === null ? '' : String(maxAttempts),
  );
  const [attemptsError, setAttemptsError] = useState('');

  const minScore = sogliaMinima(questionsPerCheck);
  const ruleError = erroreRegoleVerifica(
    questionsPerCheck,
    examMode === 'gate' ? undefined : passingScoreCheck,
    examMode === 'practice' ? undefined : passingScoreGate,
  );

  function handleAttemptsText(text: string) {
    setAttemptsDraft(text);
    const trimmed = text.trim();
    if (!trimmed) {
      setAttemptsError('');
      onChangeMaxAttempts?.(null);
      return;
    }
    if (!/^[1-9]\d*$/.test(trimmed)) {
      setAttemptsError('Inserisci un numero intero positivo (es. 2) oppure lascia vuoto.');
      return;
    }
    const parsed = Number(trimmed);
    if (parsed > 20) {
      setAttemptsError('Massimo 20 tentativi oppure lascia vuoto per illimitati.');
      return;
    }
    setAttemptsError('');
    onChangeMaxAttempts?.(parsed);
  }

  function pickAttempts(val: number | null) {
    setAttemptsError('');
    setAttemptsDraft(val === null ? '' : String(val));
    onChangeMaxAttempts?.(val);
  }

  return (
    <View style={[localStyles.examRulesBox, dark && { borderTopColor: C.border }]}>
      <Text style={[localStyles.examRulesTitle, dark && { color: C.text }]}>
        Regole del test e dell’esame
      </Text>

      <View style={localStyles.examRuleRow}>
        <Text style={[localStyles.examRuleLabel, dark && { color: C.textMuted }]}>
          Modalità verifica
        </Text>
        <View style={localStyles.examButtonGroup}>
          {(
            [
              { id: 'auto', label: 'Automatico' },
              { id: 'practice', label: 'Controllo' },
              { id: 'gate', label: 'Sbarramento' },
            ] as const
          ).map((opt) => {
            const active = examMode === opt.id;
            return (
              <Pressable
                key={opt.id}
                accessibilityRole="button"
                accessibilityLabel={`Modalità verifica: ${opt.label}`}
                accessibilityState={{ selected: active }}
                onPress={() => onChangeExamMode?.(opt.id)}
                style={[
                  localStyles.examBtn,
                  dark && { backgroundColor: C.surface, borderColor: C.border },
                  active && localStyles.examBtnActive,
                ]}
              >
                <Text
                  style={[
                    localStyles.examBtnText,
                    dark && { color: C.text },
                    active && localStyles.examBtnTextActive,
                  ]}
                >
                  {opt.label}
                </Text>
              </Pressable>
            );
          })}
        </View>
      </View>

      {examMode !== 'gate' && (
        <View style={localStyles.examRuleRow}>
          <Text style={[localStyles.examRuleLabel, dark && { color: C.textMuted }]}>
            Risposte corrette richieste nel test di controllo (su {questionsPerCheck}, min {minScore})
          </Text>
          <View style={localStyles.examButtonGroup}>
            {[1, 2, 3].map((val) => {
              const disabled = val < minScore || val > questionsPerCheck;
              const active = passingScoreCheck === val && !disabled;
              return (
                <Pressable
                  key={val}
                  accessibilityRole="button"
                  accessibilityLabel={`Controllo: ${val} corrette`}
                  accessibilityState={{ selected: active, disabled }}
                  disabled={disabled}
                  onPress={() => {
                    if (!disabled) onChangePassingScoreCheck?.(val);
                  }}
                  style={[
                    localStyles.examBtn,
                    dark && { backgroundColor: C.surface, borderColor: C.border },
                    active && localStyles.examBtnActive,
                    disabled && { opacity: 0.4 },
                  ]}
                >
                  <Text
                    style={[
                      localStyles.examBtnText,
                      dark && { color: C.text },
                      active && localStyles.examBtnTextActive,
                    ]}
                  >
                    {val} {val === minScore && !disabled ? '(minimo)' : ''}
                  </Text>
                </Pressable>
              );
            })}
          </View>
        </View>
      )}

      {examMode !== 'practice' && (
        <View style={localStyles.examRuleRow}>
          <Text style={[localStyles.examRuleLabel, dark && { color: C.textMuted }]}>
            Risposte corrette richieste nell’esame di sbarramento (su {questionsPerCheck}, min {minScore})
          </Text>
          <View style={localStyles.examButtonGroup}>
            {[
              { label: 'Automatica', val: null },
              { label: '1', val: 1 },
              { label: '2', val: 2 },
              { label: '3', val: 3 },
              { label: '4', val: 4 },
              { label: '5', val: 5 },
            ].map((opt) => {
              const disabled =
                opt.val !== null && (opt.val < minScore || opt.val > questionsPerCheck);
              const active = passingScoreGate === opt.val && !disabled;
              return (
                <Pressable
                  key={opt.label}
                  accessibilityRole="button"
                  accessibilityLabel={`Sbarramento: ${opt.label}`}
                  accessibilityState={{ selected: active, disabled }}
                  disabled={disabled}
                  onPress={() => {
                    if (!disabled) onChangePassingScoreGate?.(opt.val);
                  }}
                  style={[
                    localStyles.examBtn,
                    dark && { backgroundColor: C.surface, borderColor: C.border },
                    active && localStyles.examBtnActive,
                    disabled && { opacity: 0.4 },
                  ]}
                >
                  <Text
                    style={[
                      localStyles.examBtnText,
                      dark && { color: C.text },
                      active && localStyles.examBtnTextActive,
                    ]}
                  >
                    {opt.label}
                  </Text>
                </Pressable>
              );
            })}
          </View>
          <Text style={[localStyles.examHint, dark && { color: C.textMuted }]}>
            Le soglie si riferiscono alle domande effettivamente somministrate nel tentativo
            (almeno 60%, arrotondato per eccesso).
          </Text>
        </View>
      )}

      {!!ruleError && (
        <Text style={{ fontSize: 12, color: '#dc2626', fontWeight: '600' }}>{ruleError}</Text>
      )}

      <View style={localStyles.examRuleRow}>
        <Text style={[localStyles.examRuleLabel, dark && { color: C.textMuted }]}>
          Tentativi massimi (vuoto = illimitati)
        </Text>
        <View style={localStyles.examButtonGroup}>
          {[
            { label: 'Illimitati', val: null },
            { label: '1', val: 1 },
            { label: '2', val: 2 },
            { label: '3', val: 3 },
          ].map((opt) => {
            const active = maxAttempts === opt.val && !attemptsError;
            return (
              <Pressable
                key={opt.label}
                accessibilityRole="button"
                accessibilityLabel={`Tentativi: ${opt.label}`}
                onPress={() => pickAttempts(opt.val)}
                style={[
                  localStyles.examBtn,
                  dark && { backgroundColor: C.surface, borderColor: C.border },
                  active && localStyles.examBtnActive,
                ]}
              >
                <Text
                  style={[
                    localStyles.examBtnText,
                    dark && { color: C.text },
                    active && localStyles.examBtnTextActive,
                  ]}
                >
                  {opt.label}
                </Text>
              </Pressable>
            );
          })}
        </View>
        <TextInput
          accessibilityLabel="Tentativi massimi verifica"
          value={attemptsDraft}
          onChangeText={handleAttemptsText}
          keyboardType="number-pad"
          placeholder="Illimitati"
          placeholderTextColor={dark ? C.textVeryDim : colors.muted}
          style={{
            borderWidth: 1,
            borderColor: attemptsError ? '#dc2626' : dark ? C.border : colors.line,
            borderRadius: 8,
            paddingHorizontal: 10,
            paddingVertical: 7,
            fontSize: 13,
            color: dark ? C.text : colors.ink,
            backgroundColor: dark ? C.surface : 'white',
            maxWidth: 160,
          }}
        />
        {!!attemptsError && (
          <Text style={{ fontSize: 12, color: '#dc2626', fontWeight: '600' }}>{attemptsError}</Text>
        )}
      </View>
    </View>
  );
}
