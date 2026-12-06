import { useEffect, useState } from 'react';
import { getAccountCourses, type AccountCourseItem } from '../api/account';
import { recoverDraft } from '../api/generation';
import { courseToGameQuestions } from '../components/gamification/courseQuestions';
import type { GameQuestion } from '../components/gamification/types';

export type GiochiState = {
  courses: AccountCourseItem[];
  playableCourses: AccountCourseItem[];
  loadingCourses: boolean;
  loadError: string;
  selectedId: string | null;
  setSelectedId: (id: string | null) => void;
  selectedCourse: AccountCourseItem | null;
  courseQuestions: GameQuestion[];
  loadingQuestions: boolean;
};

// Stato della schermata Giochi: elenco corsi, selezione e domande del corso
// scelto. Estratto da GiochiScreen (ordine §4.8) per tenere lo schermo sola
// presentazione.
export function useGiochiState(): GiochiState {
  const [courses, setCourses] = useState<AccountCourseItem[]>([]);
  const [loadingCourses, setLoadingCourses] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [courseQuestions, setCourseQuestions] = useState<GameQuestion[]>([]);
  const [loadingQuestions, setLoadingQuestions] = useState(false);

  const playableCourses = courses.filter((c) => (c.questionsCount ?? 0) > 0);

  useEffect(() => {
    let active = true;
    setLoadingCourses(true);
    setLoadError('');
    getAccountCourses()
      .then((list) => {
        if (!active) return;
        setCourses(list);
        const withQuestions = list.filter((c) => (c.questionsCount ?? 0) > 0);
        setSelectedId((prev) =>
          prev && withQuestions.some((c) => c.extractionId === prev)
            ? prev
            : (withQuestions[0]?.extractionId ?? null),
        );
      })
      .catch((e) => {
        if (!active) return;
        setCourses([]);
        setSelectedId(null);
        setLoadError(e instanceof Error ? e.message : 'Impossibile caricare i corsi.');
      })
      .finally(() => {
        if (active) setLoadingCourses(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedId) {
      setCourseQuestions([]);
      return;
    }
    let active = true;
    setLoadingQuestions(true);
    recoverDraft(selectedId)
      .then((draft) => {
        if (!active) return;
        setCourseQuestions(courseToGameQuestions(draft.course));
      })
      .catch(() => {
        if (active) setCourseQuestions([]);
      })
      .finally(() => {
        if (active) setLoadingQuestions(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const selectedCourse = playableCourses.find((c) => c.extractionId === selectedId) ?? null;

  return {
    courses,
    playableCourses,
    loadingCourses,
    loadError,
    selectedId,
    setSelectedId,
    selectedCourse,
    courseQuestions,
    loadingQuestions,
  };
}
