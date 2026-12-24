import React, { useState } from 'react';
import { Pressable, Text, View, useWindowDimensions } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { Button, Card, colors, useUiStyles } from './ui';
import { ExamRulesConfig, descriviRegoleEsame } from './ExamRulesConfig';
import { localStyles } from './StudyConfigCardStyles';
import type { PlanPermissions } from '@formazione/contracts';
import type { ExamModePreference } from '../state/import';

const DARK_TONE: Record<string, { fg: string; bg: string }> = {
  [colors.tierBase]: { fg: '#60a5fa', bg: 'rgba(37,99,235,0.16)' },
  [colors.tierPro]: { fg: '#fbbf24', bg: 'rgba(217,119,6,0.18)' },
  [colors.tierUltra]: { fg: '#c084fc', bg: 'rgba(124,58,237,0.18)' },
};

export interface StudyConfigCardProps {
  includeMap: boolean;
  includeCourse: boolean;
  includeGamify: boolean;
  includeVoice: boolean;
  examMode?: ExamModePreference;
  questionsPerCheck?: 1 | 2 | 3;
  passingScoreCheck?: number;
  passingScoreGate?: number | null;
  maxAttempts?: number | null;
  onToggleMap: () => void;
  onToggleCourse: () => void;
  onToggleGamify: () => void;
  onToggleVoice: () => void;
  onChangeExamMode?: (val: ExamModePreference) => void;
  onChangePassingScoreCheck?: (val: number) => void;
  onChangePassingScoreGate?: (val: number | null) => void;
  onChangeMaxAttempts?: (val: number | null) => void;
  onNext: () => void;
  defaultExpanded?: boolean;
  permessi?: PlanPermissions | null;
}

interface ToggleOptionCardProps {
  icon: string;
  title: string;
  subtitle: string;
  description: string;
  footerText: string;
  active: boolean;
  locked?: boolean;
  accentColor: string;
  softBg: string;
  badgeText?: string;
  toggleLabel: string;
  compatto?: boolean;
  onToggle: () => void;
}

function ToggleOptionCard({
  icon,
  title,
  subtitle,
  description,
  footerText,
  active,
  locked = false,
  accentColor,
  softBg,
  badgeText,
  toggleLabel,
  compatto,
  onToggle,
}: ToggleOptionCardProps) {
  const C = usePalette();
  const { dark } = useTheme();
  const tone = DARK_TONE[accentColor];
  const accent = dark && tone ? tone.fg : accentColor;
  const activeBg = dark && tone ? tone.bg : softBg;
  const effectiveActive = active && !locked;

  return (
    <View
      style={[
        localStyles.optionCard,
        compatto && { width: '100%', minWidth: '100%', flex: undefined },
        effectiveActive
          ? { borderColor: accent, backgroundColor: activeBg, borderWidth: 2, opacity: 1 }
          : [localStyles.optionCardInactive, dark && { borderColor: C.border, backgroundColor: C.surface }],
      ]}
    >
      <View style={localStyles.optionHeader}>
        <View style={localStyles.iconRow}>
          <Text style={localStyles.iconText}>{icon}</Text>
          {!!badgeText && (
            <View style={[localStyles.tagBadge, { backgroundColor: accentColor }]}>
              <Text style={localStyles.tagBadgeText}>{badgeText}</Text>
            </View>
          )}
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={toggleLabel}
          accessibilityState={{ selected: effectiveActive, disabled: locked }}
          disabled={locked}
          onPress={onToggle}
          style={({ pressed }) => [
            localStyles.togglePill,
            { backgroundColor: effectiveActive ? accentColor : dark ? '#1e293b' : '#e2e8f0' },
            pressed && !locked && { opacity: 0.8 },
          ]}
        >
          <Text style={[localStyles.togglePillText, !effectiveActive && { color: dark ? C.textMuted : colors.muted }]}>
            {locked ? `Piano ${badgeText || 'superiore'}` : effectiveActive ? 'Sì, Includi' : 'No, Escludi'}
          </Text>
        </Pressable>
      </View>

      <View style={localStyles.optionBody}>
        <Text style={[localStyles.optionTitle, dark && { color: C.text }]}>{title}</Text>
        <Text style={[localStyles.optionSubtitle, { color: active ? accent : colors.muted }]}>{subtitle}</Text>
        <Text style={[localStyles.optionDesc, dark && { color: C.textMuted }]}>{description}</Text>
      </View>

      <View style={[localStyles.optionFooter, dark && { backgroundColor: C.surfaceDark, borderColor: C.border }]}>
        <Text style={[localStyles.optionFooterText, { color: active ? accent : colors.muted }]}>{footerText}</Text>
      </View>
    </View>
  );
}

export function StudyConfigCard({
  includeMap,
  includeCourse,
  includeGamify,
  includeVoice,
  examMode = 'auto',
  questionsPerCheck = 2,
  passingScoreCheck = 2,
  passingScoreGate = null,
  maxAttempts = null,
  onToggleMap,
  onToggleCourse,
  onToggleGamify,
  onToggleVoice,
  onChangeExamMode,
  onChangePassingScoreCheck,
  onChangePassingScoreGate,
  onChangeMaxAttempts,
  onNext,
  defaultExpanded = true,
  permessi = null,
}: StudyConfigCardProps) {
  const C = usePalette();
  const { dark } = useTheme();
  const ui = useUiStyles();
  const { width } = useWindowDimensions();
  const compatto = width < 600;

  const [expanded, setExpanded] = useState(defaultExpanded);
  const lockMap = permessi !== null && !permessi.mappa_concettuale;
  const lockGamify = permessi !== null && !permessi.ripasso_dinamico_sfida;
  const lockVoice = permessi !== null && !permessi.ripetizione_voce;

  const activeModules: string[] = [];
  if (includeMap && !lockMap) activeModules.push('Mappa');
  if (includeCourse) activeModules.push('Corso');
  activeModules.push('Quiz');
  if (includeGamify && !lockGamify) activeModules.push('Ripasso Dinamico');
  if (includeVoice && !lockVoice) activeModules.push('Ripetizione a Voce');

  return (
    <Card>
      <View style={[localStyles.headerBlock, dark && { borderBottomColor: C.border }]}>
        <Text style={ui.subtitle}>🎯 Personalizza la tua modalità di studio</Text>
        <Text style={ui.muted}>
          I quiz di autovalutazione sono la costante di verifica del metodo didattico. Configura
          gli strumenti con cui preferisci prepararti.
        </Text>
      </View>

      {/* Se chiuso (default): mostra solo configurazione attiva e link per espandere */}
      {!expanded ? (
        <View style={localStyles.collapsedWrap}>
          <View
            style={[
              localStyles.summaryBox,
              dark && { backgroundColor: C.surfaceDark, borderColor: C.border },
            ]}
          >
            <Text style={[localStyles.summaryLabel, dark && { color: C.textMuted }]}>
              CONFIGURAZIONE ATTIVA
            </Text>
            <Text style={[localStyles.summaryValue, dark && { color: '#60a5fa' }]}>
              {activeModules.join(' + ')}
            </Text>
            <Text style={[ui.muted, { fontSize: 13, marginTop: 4 }]}>
              {includeCourse
                ? 'Corso a schede teoriche e quiz di verifica'
                : 'Quiz di verifica con strumenti interattivi'}
            </Text>
            <Text style={[ui.muted, { fontSize: 12, marginTop: 4 }]}>
              Regole verifica: {descriviRegoleEsame(examMode, passingScoreCheck, passingScoreGate, maxAttempts, questionsPerCheck)}
            </Text>
          </View>

          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Personalizza la modalità di studio"
            onPress={() => setExpanded(true)}
            style={({ pressed }) => [
              localStyles.customizeLink,
              pressed && { opacity: 0.7 },
            ]}
          >
            <Text style={[localStyles.customizeLinkText, dark && { color: '#60a5fa' }]}>
              ⚙️ Personalizza la modalità di studio (apri opzioni avanzate) ▼
            </Text>
          </Pressable>

          <Button label="Avanti: Seleziona Materiale e Capitoli →" onPress={onNext} />
        </View>
      ) : (
        <>
          <View style={localStyles.sectionBlock}>
            <View style={localStyles.advancedHeader}>
              <Text style={[localStyles.sectionEyebrow, dark && { color: C.textMuted }]}>
                MODULI PRINCIPALI (PIANO BASE)
              </Text>
              <Pressable onPress={() => setExpanded(false)} style={{ padding: 4 }}>
                <Text style={[localStyles.closeLink, dark && { color: '#60a5fa' }]}>Chiudi opzioni ▲</Text>
              </Pressable>
            </View>

            <View style={localStyles.grid}>
              <ToggleOptionCard
                icon="🌳"
                title="Mappa Concettuale"
                subtitle="PRO & ULTRA · SCHEMA VISIVO AD ALBERO"
                description="Navigazione gerarchica dei nodi logici, definizioni collegate e fonti del testo."
                footerText="Sintesi visiva e relazioni tra concetti"
                active={includeMap}
                locked={lockMap}
                accentColor={colors.tierPro}
                softBg={colors.tierProBg}
                badgeText="Pro"
                toggleLabel="Includi Mappa Concettuale"
                compatto={compatto}
                onToggle={onToggleMap}
              />
              <ToggleOptionCard
                icon="📖"
                title="Corso a Schede Teoriche"
                subtitle="BASE · TEORIA PASSO-PASSO"
                description="Lezioni modulari progressive con concetti chiave ed esempi applicati."
                footerText="Studio approfondito dei contenuti"
                active={includeCourse}
                accentColor={colors.tierBase}
                softBg={colors.tierBaseBg}
                badgeText="Base"
                toggleLabel="Includi Corso a Schede"
                compatto={compatto}
                onToggle={onToggleCourse}
              />
              <View
                style={[
                  localStyles.optionCard,
                  compatto && { width: '100%', minWidth: '100%', flex: undefined },
                  localStyles.quizFixedCard,
                  dark && { backgroundColor: 'rgba(16,185,129,0.14)', borderColor: '#34d399' },
                ]}
              >
                <View style={localStyles.optionHeader}>
                  <Text style={localStyles.iconText}>💡</Text>
                  <View style={localStyles.fixedBadge}>
                    <Text style={localStyles.fixedBadgeText}>✓ Sempre Attivo</Text>
                  </View>
                </View>
                <View style={localStyles.optionBody}>
                  <Text style={[localStyles.optionTitle, dark && { color: C.text }]}>Quiz di Verifica</Text>
                  <Text style={[localStyles.optionSubtitle, { color: dark ? '#34d399' : '#059669' }]}>
                    BASE · COSTANTE DIDATTICA
                  </Text>
                  <Text style={[localStyles.optionDesc, dark && { color: C.textMuted }]}>
                    Domande a risposta multipla, vero/falso e associazioni con soglia di idoneità.
                  </Text>
                  <ExamRulesConfig
                    examMode={examMode}
                    questionsPerCheck={questionsPerCheck}
                    passingScoreCheck={passingScoreCheck}
                    passingScoreGate={passingScoreGate}
                    maxAttempts={maxAttempts}
                    onChangeExamMode={onChangeExamMode}
                    onChangePassingScoreCheck={onChangePassingScoreCheck}
                    onChangePassingScoreGate={onChangePassingScoreGate}
                    onChangeMaxAttempts={onChangeMaxAttempts}
                  />
                </View>
                <View style={[localStyles.optionFooter, dark && { backgroundColor: C.surfaceDark, borderColor: C.border }]}>
                  <Text style={[localStyles.optionFooterText, { color: dark ? '#34d399' : '#047857' }]}>
                    Verifica oggettiva dell'apprendimento
                  </Text>
                </View>
              </View>
            </View>
          </View>

          <View style={localStyles.sectionBlock}>
            <View style={localStyles.advancedHeader}>
              <View style={{ flex: 1 }}>
                <Text style={[localStyles.sectionEyebrow, dark && { color: C.textMuted }]}>
                  MODALITÀ AVANZATE (PIANI PRO & ULTRA)
                </Text>
                <Text style={ui.muted}>
                  Stato reale: Ripasso Dinamico e Ripetizione a Voce sono attivi; le modalità di gruppo (Live Arena e Boss Fight) sono in arrivo.
                </Text>
              </View>
            </View>

            <View style={localStyles.grid}>
              <ToggleOptionCard
                icon="⚡"
                title="Ripasso Dinamico & Sfida a Tempo"
                subtitle="ULTRA · PUNTI XP, STREAK E FLASHCARD"
                description="Sessioni rapide, recupero degli errori passati e badge di padronanza."
                footerText="🔥 Serie giornaliera · ⏱️ Sfida 60s · 🎯 Livelli Argento/Oro"
                active={includeGamify}
                locked={lockGamify}
                accentColor={colors.tierUltra}
                softBg={colors.tierUltraBg}
                badgeText="Ultra"
                toggleLabel="Includi Ripasso Dinamico"
                compatto={compatto}
                onToggle={onToggleGamify}
              />
              <ToggleOptionCard
                icon="🎙️"
                title="Ripetizione a Voce con AI"
                subtitle="ULTRA · FEEDBACK IMMEDIATO"
                description="Ripeti a voce i concetti chiave: analisi di completezza e parole chiave."
                footerText="🗣️ Esposizione libera · 📊 Parole chiave · 🤖 Feedback tutor"
                active={includeVoice}
                locked={lockVoice}
                accentColor={colors.tierUltra}
                softBg={colors.tierUltraBg}
                badgeText="Ultra"
                toggleLabel="Includi Ripetizione a Voce"
                compatto={compatto}
                onToggle={onToggleVoice}
              />
            </View>
          </View>

          <View
            style={[
              localStyles.summaryBar,
              compatto && { flexDirection: 'column', alignItems: 'stretch' },
              dark && { backgroundColor: C.surfaceDark, borderColor: C.border },
            ]}
          >
            <View style={localStyles.summaryTextWrap}>
              <Text style={[localStyles.summaryLabel, dark && { color: C.textMuted }]}>CONFIGURAZIONE ATTIVA</Text>
              <Text style={[localStyles.summaryValue, dark && { color: '#60a5fa' }]}>{activeModules.join(' + ')}</Text>
            </View>
            <Button label="Avanti: Seleziona Materiale e Capitoli →" onPress={onNext} />
          </View>
        </>
      )}
    </Card>
  );
}
