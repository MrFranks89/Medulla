import { describe, expect, it } from 'vitest';
import { CourseSchema, type Course } from '@formazione/contracts';
import {
  canAccessModule,
  completeLesson,
  createProgress,
  displayOptions,
  examAttemptSize,
  selectExamQuestions,
  submitExam,
} from '@formazione/learning-engine';
import { riepilogoUltimoTentativo, statoInCorso } from '../../../apps/learner/src/state/riepilogo';

function makePoolCourse(poolSize: number, questionsPerAttempt?: number, maxAttempts: number | null = null): Course {
  const questions = Array.from({ length: poolSize }, (_, i) => ({
    id: `q${i + 1}`,
    moduleId: 'm1',
    lessonId: 'l1',
    kind: 'single' as const,
    prompt: `Quale affermazione corrisponde al punto ${i + 1}?`,
    options: [
      { id: `o${i + 1}-a`, text: `Risposta corretta ${i + 1}` },
      { id: `o${i + 1}-b`, text: `Alternativa errata ${i + 1}` },
      { id: `o${i + 1}-c`, text: `Seconda alternativa ${i + 1}` },
    ],
    correctOptionId: `o${i + 1}-a`,
    explanation: `Spiegazione sintetica e autonoma relativa al punto ${i + 1}.`,
    sourceRefs: ['s1'],
  }));

  const qids = questions.map((q) => q.id);
  const size = questionsPerAttempt ?? poolSize;
  const passingScore = Math.max(1, Math.ceil(size * 0.6));

  return CourseSchema.parse({
    schemaVersion: 1,
    id: `pool-${poolSize}-${questionsPerAttempt ?? 'full'}`,
    version: 1,
    title: 'Corso Pool',
    description: 'Verifica selezione deterministica domande fra tentativi.',
    objectives: ['Verificare il pool'],
    sources: [
      { id: 's1', documentId: 'd1', page: 1, label: 'Pagina 1', excerpt: 'Contenuto di riferimento.' },
    ],
    modules: [
      {
        id: 'm1',
        title: 'Modulo 1',
        lessons: [
          {
            id: 'l1',
            title: 'Lezione 1',
            slides: [
              { id: 'sl1', heading: 'Titolo', body: 'Corpo', highlight: '', sourceRefs: ['s1'] },
            ],
            questionIds: qids,
          },
        ],
        exam: {
          id: 'e1',
          questionIds: qids,
          ...(questionsPerAttempt !== undefined ? { questionsPerAttempt } : {}),
          mode: 'gate',
          passingScore,
          maxAttempts,
        },
      },
      {
        id: 'm2',
        title: 'Modulo 2',
        lessons: [
          {
            id: 'l2',
            title: 'Lezione 2',
            slides: [
              { id: 'sl2', heading: 'Titolo 2', body: 'Corpo 2', highlight: '', sourceRefs: ['s1'] },
            ],
            questionIds: [],
          },
        ],
        exam: null,
      },
    ],
    questions,
  });
}

function wrongAnswers(ids: string[]) {
  return ids.map((id) => ({ questionId: id, optionId: `o${id.slice(1)}-b` }));
}
function rightAnswers(ids: string[]) {
  return ids.map((id) => ({ questionId: id, optionId: `o${id.slice(1)}-a` }));
}

describe('Selezione deterministica del pool domande (Blocco E)', () => {
  it('pool 4 / 2 domande: due tentativi consecutivi coprono tutto il pool senza ripetizioni premature', () => {
    const course = makePoolCourse(4, 2);
    const exam = course.modules[0].exam!;
    expect(examAttemptSize(exam)).toBe(2);

    const a0 = selectExamQuestions(course, exam, 0);
    const a1 = selectExamQuestions(course, exam, 1);
    expect(a0).toHaveLength(2);
    expect(a1).toHaveLength(2);
    expect(a0).not.toEqual(a1);
    expect(new Set([...a0, ...a1])).toEqual(new Set(['q1', 'q2', 'q3', 'q4']));

    // Stabilità dello stesso tentativo
    expect(selectExamQuestions(course, exam, 0)).toEqual(a0);
    expect(selectExamQuestions(course, exam, 1)).toEqual(a1);
  });

  it('pool esaurito riparte con un nuovo ciclo senza errori e pool 1 resta valido', () => {
    const course = makePoolCourse(4, 2);
    const exam = course.modules[0].exam!;
    const a2 = selectExamQuestions(course, exam, 2);
    const a3 = selectExamQuestions(course, exam, 3);
    expect(new Set([...a2, ...a3])).toEqual(new Set(['q1', 'q2', 'q3', 'q4']));

    const single = makePoolCourse(1, 1);
    expect(selectExamQuestions(single, single.modules[0].exam!, 0)).toEqual(['q1']);
    expect(selectExamQuestions(single, single.modules[0].exam!, 1)).toEqual(['q1']);
  });

  it('quando pool == questionsPerAttempt ruota ordine senza promettere inedite', () => {
    const course = makePoolCourse(3, 3);
    const exam = course.modules[0].exam!;
    const a0 = selectExamQuestions(course, exam, 0);
    const a1 = selectExamQuestions(course, exam, 1);
    expect(a0).not.toEqual(a1);
    expect(new Set(a1)).toEqual(new Set(a0));
  });

  it('grading, soglia, riepilogo, gate, maxAttempts e rifiuto risposte fuori sottoinsieme', () => {
    const course = makePoolCourse(4, 2, 2);
    const exam = course.modules[0].exam!;
    const ready = completeLesson(course, createProgress(course), 'l1');

    const a0 = selectExamQuestions(course, exam, 0);
    const outside = exam.questionIds.find((id) => !a0.includes(id))!;

    // Risposta fuori dal sottoinsieme rifiutata
    expect(() =>
      submitExam(course, ready, 'e1', 'bad', [{ questionId: outside, optionId: `o${outside.slice(1)}-a` }]),
    ).toThrow('Unknown answer question');

    // Tentativo 1 fallito (0/2) -> modulo 2 bloccato, riepilogo mostra SOLO le 2 domande di a0
    const failed = submitExam(course, ready, 'e1', 'att-1', wrongAnswers(a0));
    expect(failed.attempts[0]).toMatchObject({ correct: 0, total: 2, passed: false, questionIds: a0 });
    expect(canAccessModule(course, failed, 'm2')).toBe(false);

    const riep1 = riepilogoUltimoTentativo(course, exam, failed.attempts);
    expect(riep1.map((r) => r.questionId)).toEqual(a0);
    expect(riep1.map((r) => r.opzioni.map((o) => o.id))).toEqual(
      a0.map((id) => displayOptions(course, 'e1', 0, id).map((o) => o.id)),
    );

    // Duplicate submission idempotente
    expect(submitExam(course, failed, 'e1', 'att-1', wrongAnswers(a0))).toBe(failed);

    // Tentativo 2 superato (2/2) -> modulo 2 sbloccato, domande diverse da a0
    const a1 = selectExamQuestions(course, exam, 1);
    expect(new Set(a1)).not.toEqual(new Set(a0));
    const passed = submitExam(course, failed, 'e1', 'att-2', rightAnswers(a1));
    expect(passed.attempts[1]).toMatchObject({ correct: 2, total: 2, passed: true, questionIds: a1 });
    expect(canAccessModule(course, passed, 'm2')).toBe(true);
    expect(riepilogoUltimoTentativo(course, exam, passed.attempts).map((r) => r.questionId)).toEqual(a1);

    // Limite tentativi / gate già superato rispettato
    expect(() => submitExam(course, passed, 'e1', 'att-3', rightAnswers(a0))).toThrow();

    // Nessuna risposta corretta rivelata prima della consegna
    expect(statoInCorso(false)).not.toBe('cor');
    expect(statoInCorso(true)).not.toBe('cor');
  });

  it('compatibilità legacy: corso senza questionsPerAttempt e tentativo senza questionIds', () => {
    const legacy = makePoolCourse(2);
    const exam = legacy.modules[0].exam!;
    expect(exam.questionsPerAttempt).toBeUndefined();
    expect(selectExamQuestions(legacy, exam, 0)).toEqual(['q1', 'q2']);
    expect(selectExamQuestions(legacy, exam, 1)).toEqual(['q1', 'q2']);

    const ready = completeLesson(legacy, createProgress(legacy), 'l1');
    const legacyAttempt = {
      id: 'leg-1',
      examId: 'e1',
      answers: rightAnswers(['q1', 'q2']),
      correct: 2,
      total: 2,
      passed: true,
    };
    const riep = riepilogoUltimoTentativo(legacy, exam, [legacyAttempt]);
    expect(riep.map((r) => r.questionId)).toEqual(['q1', 'q2']);
    expect(submitExam(legacy, { ...ready, attempts: [legacyAttempt] }, 'e1', 'leg-1', legacyAttempt.answers)).toEqual({
      ...ready,
      attempts: [legacyAttempt],
    });
  });
});
