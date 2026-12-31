import { useCallback, useEffect, useState } from 'react';
import type {
  AnteprimaInvitoDuello,
  ConsegnaRisposta,
  DuelloVista,
  IniziaGiocataRisposta,
  RisultatoDuelloRisposta,
} from '@formazione/contracts';
import { getAccountCourses, type AccountCourseItem } from '../api/account';
import {
  acceptDuel,
  cancelDuel,
  getDuelInvite,
  getDuelResult,
  normalizeDuelCode,
  startDuel,
  submitDuel,
} from '../api/duels';

export interface DuelCourseOption {
  extraction_id: string;
  title: string;
  questionCount: number;
  eligibleQuestionCount?: number;
}

export function mapCoursesForDuels(items: AccountCourseItem[]): DuelCourseOption[] {
  return items
    .filter((c) => typeof c.extractionId === 'string' && c.extractionId.trim().length > 0)
    .map((c) => {
      const total = typeof c.questionsCount === 'number' ? c.questionsCount : 0;
      const eligible =
        typeof c.duelEligibleQuestionsCount === 'number' ? c.duelEligibleQuestionsCount : total;
      return {
        extraction_id: c.extractionId,
        title: c.title || 'Corso senza titolo',
        questionCount: total,
        eligibleQuestionCount: eligible,
      };
    });
}

export interface UseDuelsStateParams {
  isAuthenticated: boolean;
  isPro: boolean;
  onRefreshDuels: () => Promise<void>;
}

export function useDuelsState({ isAuthenticated, isPro, onRefreshDuels }: UseDuelsStateParams) {
  const [courses, setCourses] = useState<DuelCourseOption[]>([]);
  const [showCreateDuel, setShowCreateDuel] = useState(false);

  const [inviteModalOpen, setInviteModalOpen] = useState(false);
  const [inviteCode, setInviteCode] = useState('');
  const [inviteData, setInviteData] = useState<AnteprimaInvitoDuello | null>(null);
  const [inviteLoading, setInviteLoading] = useState(false);
  const [inviteError, setInviteError] = useState<string | null>(null);

  const [activePlayDuel, setActivePlayDuel] = useState<DuelloVista | null>(null);
  const [playData, setPlayData] = useState<IniziaGiocataRisposta | null>(null);
  const [playLoading, setPlayLoading] = useState(false);
  const [playError, setPlayError] = useState<string | null>(null);

  const [selectedResultDuel, setSelectedResultDuel] = useState<DuelloVista | null>(null);
  const [resultData, setResultData] = useState<RisultatoDuelloRisposta | null>(null);
  const [resultLoading, setResultLoading] = useState(false);
  const [resultError, setResultError] = useState<string | null>(null);

  const [hubError, setHubError] = useState<string | null>(null);
  const [cancellingDuelId, setCancellingDuelId] = useState<string | null>(null);

  const loadCourses = useCallback(async () => {
    if (!isAuthenticated || !isPro) {
      setCourses([]);
      return;
    }
    try {
      const list = await getAccountCourses();
      setCourses(mapCoursesForDuels(list));
    } catch {
      // Mantiene eventuale lista già caricata senza bloccare la schermata.
    }
  }, [isAuthenticated, isPro]);

  useEffect(() => {
    void loadCourses();
  }, [loadCourses]);

  const openCreateDuel = useCallback(() => {
    setHubError(null);
    setShowCreateDuel(true);
    void loadCourses();
  }, [loadCourses]);

  const closeCreateDuel = useCallback(() => {
    setShowCreateDuel(false);
  }, []);

  // Mantiene aperta la modale di creazione così il codice invito resta visibile e copiabile.
  const handleDuelCreated = useCallback(async () => {
    await onRefreshDuels();
  }, [onRefreshDuels]);

  const openInviteModal = useCallback(() => {
    setHubError(null);
    setInviteCode('');
    setInviteData(null);
    setInviteError(null);
    setInviteLoading(false);
    setInviteModalOpen(true);
  }, []);

  const closeInviteModal = useCallback(() => {
    setInviteModalOpen(false);
    setInviteCode('');
    setInviteData(null);
    setInviteError(null);
    setInviteLoading(false);
  }, []);

  const lookupInvite = useCallback(async (rawCode: string) => {
    const clean = normalizeDuelCode(rawCode);
    if (!clean) {
      setInviteError('Inserisci un codice invito duello valido (es. DUE-XXXXXXXX).');
      return;
    }
    setInviteCode(clean);
    setInviteLoading(true);
    setInviteError(null);
    setInviteData(null);
    try {
      const preview = await getDuelInvite(clean);
      setInviteData(preview);
    } catch (err) {
      setInviteError(err instanceof Error ? err.message : 'Invito duello non valido o scaduto.');
    } finally {
      setInviteLoading(false);
    }
  }, []);

  const acceptInvite = useCallback(
    async (duelloId: string, codiceInvito: string) => {
      const clean = normalizeDuelCode(codiceInvito || inviteCode);
      setInviteLoading(true);
      setInviteError(null);
      try {
        await acceptDuel(duelloId, clean);
        closeInviteModal();
        await onRefreshDuels();
      } catch (err) {
        setInviteError(err instanceof Error ? err.message : 'Impossibile accettare il duello.');
      } finally {
        setInviteLoading(false);
      }
    },
    [closeInviteModal, inviteCode, onRefreshDuels],
  );

  const openResultForDuel = useCallback(async (duello: DuelloVista) => {
    setSelectedResultDuel(duello);
    setResultData(null);
    setResultError(null);
    if (duello.stato !== 'completato' && duello.stato !== 'scaduto') {
      setResultLoading(false);
      return;
    }
    setResultLoading(true);
    try {
      const res = await getDuelResult(duello.duello_id);
      setResultData(res);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Risultato non ancora disponibile.';
      if (!/non ancora|non terminat|in corso/i.test(msg)) {
        setResultError(msg);
      }
    } finally {
      setResultLoading(false);
    }
  }, []);

  const openDuel = useCallback(
    async (duello: DuelloVista) => {
      setHubError(null);
      const mustShowResult =
        duello.stato === 'completato' ||
        duello.stato === 'scaduto' ||
        duello.stato === 'annullato' ||
        duello.la_mia_giocata === 'consegnata';
      if (mustShowResult) {
        await openResultForDuel(duello);
        return;
      }
      setActivePlayDuel(duello);
      setPlayData(null);
      setPlayError(null);
      setPlayLoading(true);
      try {
        const started = await startDuel(duello.duello_id);
        setPlayData(started);
      } catch (err) {
        setPlayError(err instanceof Error ? err.message : 'Impossibile avviare la giocata.');
      } finally {
        setPlayLoading(false);
      }
    },
    [openResultForDuel],
  );

  const closePlayModal = useCallback(() => {
    setActivePlayDuel(null);
    setPlayData(null);
    setPlayError(null);
    setPlayLoading(false);
  }, []);

  const submitActiveDuel = useCallback(
    async (
      duelloId: string,
      risposte: Array<{ domanda_id: string; scelta: number | null; ms: number }>,
    ): Promise<ConsegnaRisposta> => {
      const played = activePlayDuel;
      const res = await submitDuel(duelloId, { risposte });
      await onRefreshDuels();
      if (played) {
        const nextDuel: DuelloVista = {
          ...played,
          stato: res.duello_chiuso ? 'completato' : played.stato,
          la_mia_giocata: 'consegnata',
        };
        void openResultForDuel(nextDuel);
      }
      return res;
    },
    [activePlayDuel, onRefreshDuels, openResultForDuel],
  );

  const closeResultModal = useCallback(() => {
    setSelectedResultDuel(null);
    setResultData(null);
    setResultError(null);
    setResultLoading(false);
  }, []);

  const cancelExistingDuel = useCallback(
    async (duelloId: string) => {
      setHubError(null);
      setCancellingDuelId(duelloId);
      try {
        await cancelDuel(duelloId);
        if (selectedResultDuel?.duello_id === duelloId) closeResultModal();
        await onRefreshDuels();
      } catch (err) {
        setHubError(err instanceof Error ? err.message : 'Impossibile annullare il duello.');
      } finally {
        setCancellingDuelId(null);
      }
    },
    [closeResultModal, onRefreshDuels, selectedResultDuel?.duello_id],
  );

  return {
    courses,
    showCreateDuel,
    openCreateDuel,
    closeCreateDuel,
    handleDuelCreated,
    inviteModalOpen,
    inviteCode,
    setInviteCode,
    inviteData,
    inviteLoading,
    inviteError,
    openInviteModal,
    closeInviteModal,
    lookupInvite,
    acceptInvite,
    activePlayDuel,
    playData,
    playLoading,
    playError,
    openDuel,
    closePlayModal,
    submitActiveDuel,
    selectedResultDuel,
    resultData,
    resultLoading,
    resultError,
    closeResultModal,
    hubError,
    cancellingDuelId,
    cancelExistingDuel,
  };
}
