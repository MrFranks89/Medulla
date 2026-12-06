import React, { useState, useEffect } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import { Card } from './ui';
import type {
  ActiveGamifyMode,
  FlashcardItem,
  GameQuestion,
  GamificationState,
} from './gamification/types';
import { GamificationBanner } from './gamification/GamificationBanner';
import { ModesGrid } from './gamification/ModesGrid';
import { SurvivalGame } from './gamification/SurvivalGame';
import { TimeAttackGame } from './gamification/TimeAttackGame';
import { FlashcardDeck } from './gamification/FlashcardDeck';
import { RecoveryGame } from './gamification/RecoveryGame';
import { ProModesCard } from './gamification/ProModesCard';
import {
  generateEventId,
  getClientTodayDate,
  getFlashcards,
  getGamificationState,
  mappaLivelloFascia,
  postGamificationEvent,
} from '../api/gamification';
import { fetchConceptTree } from '../api/generation';

export interface GamificationCardProps {
  initialXp?: number;
  streakDays?: number;
  topicHint?: string;
  extractionId?: string;
  questions?: GameQuestion[];
  flashcards?: FlashcardItem[];
  initialErrors?: GameQuestion[];
  onXpEarned?: (xp: number) => void;
  onNavigateDuels?: () => void;
  onNavigateReferral?: () => void;
}

function calcolaPercentualePadronanza(mastery: Record<string, number>): number {
  const values = Object.values(mastery);
  if (values.length === 0) return 0;
  const avg = values.reduce((acc, v) => acc + v, 0) / values.length;
  return avg <= 3 ? Math.round((avg / 3) * 100) : Math.min(100, Math.round(avg));
}

function fasciaDaXp(xp: number): 'Bronzo' | 'Argento' | 'Oro' {
  if (xp >= 1000) return 'Oro';
  if (xp >= 200) return 'Argento';
  return 'Bronzo';
}

export function GamificationCard({
  initialXp = 0,
  streakDays = 0,
  extractionId,
  questions = [],
  flashcards: initialFlashcards = [],
  initialErrors = [],
  onXpEarned,
  onNavigateDuels,
  onNavigateReferral,
}: GamificationCardProps) {
  const C = usePalette(),
    { dark } = useTheme();

  const [state, setState] = useState<GamificationState>({
    xp: initialXp,
    livello: fasciaDaXp(initialXp),
    streak: { days: streakDays },
    recordSopravvivenza: 0,
    recordTimeAttack: 0,
    mastery: {},
    poteri: { fiftyFifty: 3, salta: 3 },
    erroriRecenti: initialErrors,
  });

  const [cards, setCards] = useState<FlashcardItem[]>(initialFlashcards);
  const [missingConceptMap, setMissingConceptMap] = useState(false);
  const [generatingMap, setGeneratingMap] = useState(false);
  const [mapError, setMapError] = useState('');
  const [mode, setMode] = useState<ActiveGamifyMode>('idle');
  const [toastMessage, setToastMessage] = useState('');

  function applicaStatoServer(backendState: Awaited<ReturnType<typeof getGamificationState>>) {
    setState((prev) => ({
      ...prev,
      xp: backendState.xp,
      livello: mappaLivelloFascia(backendState.livello),
      streak: { days: backendState.streak.days },
      recordSopravvivenza: backendState.recordSopravvivenza,
      recordTimeAttack: backendState.recordTimeAttack,
      poteri: backendState.poteri,
      mastery: backendState.mastery,
    }));
  }

  // Fetch dello stato reale gamification e mazzo flashcard da backend
  useEffect(() => {
    setCards(initialFlashcards);
    setMissingConceptMap(false);
    setMapError('');
    if (!extractionId) return;
    let cancel = false;

    getGamificationState(extractionId)
      .then((backendState) => {
        if (cancel) return;
        applicaStatoServer(backendState);
      })
      .catch(() => {
        // Nessun dato inventato: mantiene lo stato azzerato
      });

    getFlashcards(extractionId)
      .then((mazzo) => {
        if (cancel || !mazzo.carte) return;
        setMissingConceptMap(false);
        const mappedCards: FlashcardItem[] = mazzo.carte.map((c) => ({
          id: c.cardId,
          front: c.fronte,
          back: c.retro,
          topic: c.fronte,
          intervalDays: c.box === 1 ? 1 : c.box === 2 ? 3 : 7,
        }));
        setCards(mappedCards);
      })
      .catch((err: any) => {
        if (cancel) return;
        if (err?.status === 409) {
          setMissingConceptMap(true);
        }
      });

    return () => {
      cancel = true;
    };
  }, [extractionId]);

  async function handleGenerateConceptMap() {
    if (!extractionId || generatingMap) return;
    setGeneratingMap(true);
    setMapError('');
    try {
      await fetchConceptTree(extractionId);
      const mazzo = await getFlashcards(extractionId);
      setMissingConceptMap(false);
      if (mazzo.carte) {
        setCards(
          mazzo.carte.map((c) => ({
            id: c.cardId,
            front: c.fronte,
            back: c.retro,
            topic: c.fronte,
            intervalDays: c.box === 1 ? 1 : c.box === 2 ? 3 : 7,
          })),
        );
      }
    } catch (e) {
      setMapError(e instanceof Error ? e.message : 'Impossibile generare la mappa concettuale.');
    } finally {
      setGeneratingMap(false);
    }
  }

  const haProgressi =
    state.xp > 0 ||
    state.streak.days > 0 ||
    state.recordSopravvivenza > 0 ||
    state.recordTimeAttack > 0;
  const nextGoal = !haProgressi
    ? 'Inizia a studiare'
    : state.xp >= 1000
      ? 'Livello Oro raggiunto'
      : 'Prossimo Livello a 1.000 XP';
  const masteryPercentage = calcolaPercentualePadronanza(state.mastery);

  function awardXp(amount: number, message: string) {
    setState((prev) => {
      const nextXp = prev.xp + amount;
      return { ...prev, xp: nextXp, livello: fasciaDaXp(nextXp) };
    });
    setToastMessage(message);
    onXpEarned?.(amount);
  }

  function handleUsePower(power: 'fiftyFifty' | 'salta') {
    setState((prev) => ({
      ...prev,
      poteri: {
        ...prev.poteri,
        [power]: Math.max(0, prev.poteri[power] - 1),
      },
    }));
    if (extractionId) {
      postGamificationEvent(extractionId, {
        tipo: 'potere_usato',
        eventId: generateEventId(),
        clientDate: getClientTodayDate(),
        potere: power,
      }).catch(() => {});
    }
  }

  function handleSurvivalFinish(result: {
    newRecord: number;
    xpGained: number;
    failedQuestion?: GameQuestion;
  }) {
    setState((prev) => {
      const newErrors = result.failedQuestion
        ? [
            ...prev.erroriRecenti.filter((e) => e.id !== result.failedQuestion?.id),
            result.failedQuestion,
          ]
        : prev.erroriRecenti;
      return {
        ...prev,
        recordSopravvivenza: Math.max(prev.recordSopravvivenza, result.newRecord),
        erroriRecenti: newErrors,
      };
    });
    if (result.xpGained > 0) {
      awardXp(result.xpGained, `+${result.xpGained} XP da Sopravvivenza!`);
    }
    if (extractionId) {
      postGamificationEvent(extractionId, {
        tipo: 'sopravvivenza_fine',
        eventId: generateEventId(),
        clientDate: getClientTodayDate(),
        serie: result.newRecord,
      })
        .then(applicaStatoServer)
        .catch(() => {});
    }
    setMode('idle');
  }

  function handleTimeAttackFinish(result: { score: number; newRecord: number; xpGained: number }) {
    setState((prev) => ({
      ...prev,
      recordTimeAttack: Math.max(prev.recordTimeAttack, result.newRecord),
    }));
    awardXp(result.xpGained, `+${result.xpGained} XP dalla Corsa contro il Tempo!`);
    if (extractionId) {
      postGamificationEvent(extractionId, {
        tipo: 'time_attack_fine',
        eventId: generateEventId(),
        clientDate: getClientTodayDate(),
        punteggio: result.score,
        durataSecondi: 60,
      })
        .then(applicaStatoServer)
        .catch(() => {});
    }
    setMode('idle');
  }

  function handleRateFlashcard(cardId: string, rating: 'easy' | 'medium' | 'hard', bonus: number) {
    awardXp(bonus, `+${bonus} XP dalla sessione flashcard.`);
    if (extractionId) {
      const val = rating === 'easy' ? 'facile' : rating === 'medium' ? 'medio' : 'difficile';
      postGamificationEvent(extractionId, {
        tipo: 'flashcard_valutata',
        eventId: generateEventId(),
        clientDate: getClientTodayDate(),
        cardId,
        valutazione: val,
      })
        .then(applicaStatoServer)
        .catch(() => {});
    }
  }

  function handleRecoveryQuestion(questionId: string, xpGained: number) {
    setState((prev) => ({
      ...prev,
      erroriRecenti: prev.erroriRecenti.filter((e) => e.id !== questionId),
    }));
    awardXp(xpGained, `+${xpGained} XP! Concetto debole recuperato.`);
    if (extractionId) {
      postGamificationEvent(extractionId, {
        tipo: 'recupero_completato',
        eventId: generateEventId(),
        clientDate: getClientTodayDate(),
        scopeId: 'recupero-concetti',
      })
        .then(applicaStatoServer)
        .catch(() => {});
    }
  }

  return (
    <Card>
      <GamificationBanner
        xp={state.xp}
        level={state.livello}
        streakDays={state.streak.days}
        nextGoal={nextGoal}
        masteryPercentage={masteryPercentage}
        poteri={state.poteri}
      />

      {!!toastMessage && (
        <View
          style={[styles.toastBox, dark && { backgroundColor: C.greenBg, borderColor: C.green }]}
        >
          <Text style={[styles.toastText, dark && { color: C.greenText }]}>{toastMessage}</Text>
        </View>
      )}

      {/* Griglia modalità sempre accessibile per consentire cambio modalità e retrocompatibilità */}
      <ModesGrid
        state={state}
        flashcardCount={cards.length}
        flashcardMissingMap={missingConceptMap}
        generatingConceptMap={generatingMap}
        conceptMapError={mapError}
        onGenerateConceptMap={extractionId ? handleGenerateConceptMap : undefined}
        onSelectMode={(m) => {
          setMode(m);
          setToastMessage('');
        }}
      />

      {mode === 'idle' && (
        <ProModesCard onNavigateDuels={onNavigateDuels} onNavigateReferral={onNavigateReferral} />
      )}

      {mode === 'survival' && (
        <SurvivalGame
          questions={questions}
          record={state.recordSopravvivenza}
          poteri={state.poteri}
          onUsePower={handleUsePower}
          onFinish={handleSurvivalFinish}
          onClose={() => setMode('idle')}
        />
      )}

      {mode === 'speed' && (
        <TimeAttackGame
          questions={questions}
          record={state.recordTimeAttack}
          poteri={state.poteri}
          onUsePower={handleUsePower}
          onFinish={handleTimeAttackFinish}
          onClose={() => setMode('idle')}
        />
      )}

      {mode === 'flashcard' && (
        <FlashcardDeck
          cards={cards}
          onRateCard={handleRateFlashcard}
          onFinishDeck={(xp) => {
            awardXp(xp, `Sessione flashcard conclusa: +${xp} XP.`);
            setMode('idle');
          }}
          onClose={() => setMode('idle')}
        />
      )}

      {mode === 'recovery' && (
        <RecoveryGame
          errors={state.erroriRecenti}
          onRecoverQuestion={handleRecoveryQuestion}
          onClose={() => setMode('idle')}
        />
      )}
    </Card>
  );
}

const styles = StyleSheet.create({
  toastBox: {
    backgroundColor: '#ecfdf5',
    borderWidth: 1,
    borderColor: '#10b981',
    borderRadius: 8,
    paddingVertical: 8,
    paddingHorizontal: 12,
    marginBottom: 8,
  },
  toastText: {
    color: '#065f46',
    fontSize: 12,
    fontWeight: '700',
    textAlign: 'center',
  },
});
