import type { Course } from '@formazione/contracts';
import { canAccessModule, type Progress } from '@formazione/learning-engine';

type CourseModule = Course['modules'][number];

export function isModuleExamPassed(progress: Progress, module: CourseModule): boolean {
  if (!module.exam) return true;
  return progress.attempts.some((a) => a.examId === module.exam!.id && a.passed);
}

export function isModuleLessonsDone(progress: Progress, module: CourseModule): boolean {
  return (
    module.lessons.length > 0 &&
    module.lessons.every((l) => progress.completedLessonIds.includes(l.id))
  );
}

export function isModuleCompleted(
  course: Course,
  progress: Progress,
  module: CourseModule,
): boolean {
  return (
    canAccessModule(course, progress, module.id) &&
    isModuleLessonsDone(progress, module) &&
    isModuleExamPassed(progress, module)
  );
}

export function isCourseCompleted(course: Course, progress: Progress): boolean {
  return (
    course.modules.length > 0 &&
    course.modules.every((m) => isModuleCompleted(course, progress, m))
  );
}

export function firstIncompleteLessonId(progress: Progress, module: CourseModule): string | null {
  const pending = module.lessons.find((l) => !progress.completedLessonIds.includes(l.id));
  return pending ? pending.id : null;
}

export function lessonBottomCta(
  course: Course,
  progress: Progress,
  moduleIndex: number,
  lessonIndex: number,
  slideIndex: number,
): string {
  const module = course.modules[moduleIndex];
  const lesson = module.lessons[lessonIndex];
  const isLastSlide = slideIndex >= lesson.slides.length - 1;
  if (!isLastSlide) return 'Continua →';

  const nextLesson = module.lessons[lessonIndex + 1];
  if (nextLesson) return `Passa alla lezione ${lessonIndex + 2}`;

  const projected: Progress = progress.completedLessonIds.includes(lesson.id)
    ? progress
    : { ...progress, completedLessonIds: [...progress.completedLessonIds, lesson.id] };

  const nextModule = course.modules[moduleIndex + 1];
  if (module.exam) {
    if (
      isModuleExamPassed(projected, module) &&
      nextModule &&
      canAccessModule(course, projected, nextModule.id)
    ) {
      return 'Modulo successivo';
    }
    if (isCourseCompleted(course, projected)) return 'Corso completato';
    return 'Vai al test';
  }

  if (nextModule) {
    return canAccessModule(course, projected, nextModule.id)
      ? 'Modulo successivo'
      : 'Vai al test';
  }
  return isCourseCompleted(course, projected)
    ? 'Corso completato'
    : 'Torna al riepilogo del modulo';
}

export function courseNoticeText(kind: 'demo' | 'draft' | 'published' | 'imported' | 'practice'): string {
  if (kind === 'practice') {
    return '🧭 Esercitazione mirata su un ramo della mappa concettuale. Non fa parte del corso; i progressi restano separati.';
  }
  if (kind === 'demo') {
    return 'Corso dimostrativo sintetico · contenuti e fonti di esempio. Serve a provare lezioni, autovalutazione e sbarramento; non deriva dai tuoi documenti.';
  }
  if (kind === 'published') {
    return 'Corso pubblicato sul server locale · contenuto revisionato.';
  }
  if (kind === 'draft') {
    return 'Corso in preparazione. Verifica testi, risposte e riferimenti alle fonti.';
  }
  return 'Corso importato da JSON · contenuto fornito dall’utente, non generato durante questa sessione.';
}

export function blockedModuleReason(
  course: Course,
  progress: Progress,
  nextModuleId: string,
): string | null {
  if (canAccessModule(course, progress, nextModuleId)) return null;
  const targetIdx = course.modules.findIndex((m) => m.id === nextModuleId);
  if (targetIdx <= 0) return null;
  const blocker = course.modules
    .slice(0, targetIdx)
    .find(
      (m) =>
        !isModuleLessonsDone(progress, m) ||
        (m.exam?.mode === 'gate' && !isModuleExamPassed(progress, m)),
    );
  if (!blocker) return 'Completa i prerequisiti del modulo precedente.';
  if (!isModuleLessonsDone(progress, blocker)) {
    return `Completa tutte le lezioni di «${blocker.title}» per sbloccare il modulo successivo.`;
  }
  return `Supera l’esame di sbarramento di «${blocker.title}» per sbloccare il modulo successivo.`;
}
