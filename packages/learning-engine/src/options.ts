import type { Course } from '@formazione/contracts';
import { mescola } from '@formazione/civis-engine';

// Generatore deterministico da una stringa: FNV-1a per il seme, mulberry32 per la sequenza.
function rngFrom(seed: string): () => number {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 16777619);
  return () => {
    h = (h + 0x6d2b79f5) | 0;
    let t = Math.imul(h ^ (h >>> 15), 1 | h);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
// Stesso seme, stesso ordine: un tentativo ridisegnato o ricaricato non cambia.
export function seededOrder<T>(items: T[], seed: string): T[] {
  return mescola(items, rngFrom(seed));
}
// Ordine di visualizzazione delle opzioni: la posizione generata non dice quale è giusta.
// Le opzioni restano oggetti con il loro id, quindi la valutazione per id non cambia.
// `attempt` è il numero del tentativo in corso (tentativi già consegnati per quell'esame).
export function displayOptions(course: Course, examId: string, attempt: number, questionId: string) {
  const question = course.questions.find(q => q.id === questionId);
  if (!question) throw new Error(`Unknown question ${questionId}`);
  // Vero/falso: opzioni fisse nell'ordine Vero, Falso (garantito dal contratto, tipi.ts),
  // escluse dal mescolamento come in TrueFalseStep di Civis. La posizione non è un indizio:
  // le opzioni sono sempre le stesse due.
  if (question.kind === 'truefalse') return [...question.options];
  return seededOrder(question.options, `${course.id}:${course.version}:${examId}:${attempt}:${questionId}`);
}

type ExamLike = { id: string; questionIds: string[]; questionsPerAttempt?: number };

/** Numero effettivo di domande somministrate per tentativo (default legacy: intero pool). */
export function examAttemptSize(exam: Pick<ExamLike, 'questionIds' | 'questionsPerAttempt'>): number {
  const pool = exam.questionIds.length;
  if (exam.questionsPerAttempt === undefined) return pool;
  return Math.max(1, Math.min(pool, exam.questionsPerAttempt));
}

/**
 * Selezione deterministica e senza ripetizioni premature del sottoinsieme di domande per un tentativo.
 * - Stabile a parità di `(course.id, course.version, exam.id, attemptIndex)` (refresh / riepilogo).
 * - Esaurisce tutte le domande non ancora viste prima di ripetere.
 * - Se `pool.length === size`, ruota l'ordine fra tentativi consecutivi senza promettere inedite.
 * - Per i corsi legacy (senza `questionsPerAttempt`), restituisce l'intero `exam.questionIds` nell'ordine originale.
 */
export function selectExamQuestions(
  course: Pick<Course, 'id' | 'version'>,
  exam: ExamLike,
  attemptIndex: number,
): string[] {
  const pool = exam.questionIds;
  const n = pool.length;
  if (exam.questionsPerAttempt === undefined) {
    return [...pool];
  }
  const size = examAttemptSize(exam);
  if (n <= 1) return [...pool];
  if (size === n) {
    const shift = ((attemptIndex % n) + n) % n;
    return shift === 0 ? [...pool] : [...pool.slice(shift), ...pool.slice(0, shift)];
  }
  const cycleIndex = Math.floor((attemptIndex * size) / n);
  const start = (attemptIndex * size) % n;
  const permFor = (cycle: number) =>
    seededOrder(pool, `${course.id}:${course.version}:${exam.id}:pool:${cycle}`);
  const current = permFor(cycleIndex);
  if (start + size <= n) {
    return current.slice(start, start + size);
  }
  const head = current.slice(start);
  const needed = size - head.length;
  const headSet = new Set(head);
  const next = permFor(cycleIndex + 1).filter((id) => !headSet.has(id));
  return [...head, ...next.slice(0, needed)];
}
