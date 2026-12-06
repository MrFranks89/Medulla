import type { Course } from '@formazione/contracts';
import type { GameQuestion } from './types';

export function courseToGameQuestions(course: Course | null | undefined): GameQuestion[] {
  if (!course || !Array.isArray(course.questions)) return [];
  const out: GameQuestion[] = [];
  for (const q of course.questions) {
    const correctOptionId = (q as { correctOptionId?: string }).correctOptionId;
    if (!correctOptionId || !Array.isArray(q.options) || q.options.length < 2) {
      continue;
    }
    out.push({
      id: q.id,
      prompt: q.prompt,
      options: q.options.map((o) => ({ id: o.id, text: o.text })),
      correctOptionId,
      explanation: q.explanation || '',
    });
  }
  return out;
}
