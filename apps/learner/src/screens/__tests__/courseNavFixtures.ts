import { CourseSchema, type Course } from '@formazione/contracts';

export const multiLessonCourse: Course = CourseSchema.parse({
  schemaVersion: 1,
  id: 'course-d3',
  version: 1,
  title: 'Corso Navigazione',
  description: 'Due lezioni in un modulo con esame e un secondo modulo bloccato.',
  objectives: ['Obiettivo 1'],
  sources: [
    {
      id: 's1',
      documentId: 'doc-1',
      page: 1,
      label: 'Pagina 1',
      excerpt: 'Testo sorgente pagina 1.',
    },
  ],
  modules: [
    {
      id: 'm1',
      title: 'Modulo 1',
      lessons: [
        {
          id: 'l1',
          title: 'Lezione Uno',
          slides: [
            { id: 'sl1', heading: 'Slide 1.1', body: 'Corpo 1.1', highlight: 'Nota 1.1', sourceRefs: ['s1'] },
            { id: 'sl2', heading: 'Slide 1.2', body: 'Corpo 1.2', highlight: 'Nota 1.2', sourceRefs: ['s1'] },
          ],
          questionIds: ['q1'],
        },
        {
          id: 'l2',
          title: 'Lezione Due',
          slides: [
            { id: 'sl3', heading: 'Slide 2.1', body: 'Corpo 2.1', highlight: 'Nota 2.1', sourceRefs: ['s1'] },
          ],
          questionIds: [],
        },
      ],
      exam: { id: 'e1', questionIds: ['q1'], mode: 'gate', passingScore: 1, maxAttempts: null },
    },
    {
      id: 'm2',
      title: 'Modulo 2',
      lessons: [
        {
          id: 'l3',
          title: 'Lezione Tre',
          slides: [
            { id: 'sl4', heading: 'Slide 3.1', body: 'Corpo 3.1', highlight: 'Nota 3.1', sourceRefs: ['s1'] },
          ],
          questionIds: [],
        },
        {
          id: 'l4',
          title: 'Lezione Quattro',
          slides: [
            { id: 'sl5', heading: 'Slide 4.1', body: 'Corpo 4.1', highlight: 'Nota 4.1', sourceRefs: ['s1'] },
          ],
          questionIds: [],
        },
      ],
      exam: null,
    },
  ],
  questions: [
    {
      id: 'q1',
      moduleId: 'm1',
      lessonId: 'l1',
      kind: 'truefalse',
      prompt: 'La sicurezza sul lavoro richiede prevenzione continua.',
      options: [
        { id: 'o1', text: 'Vero' },
        { id: 'o2', text: 'Falso' },
      ],
      correctOptionId: 'o1',
      explanation: 'La prevenzione riduce i rischi prima che si verifichino infortuni.',
      sourceRefs: ['s1'],
    },
  ],
});

export const twoModulesNoExam: Course = CourseSchema.parse({
  schemaVersion: 1,
  id: 'course-e-no-exam',
  version: 1,
  title: 'Corso Senza Esami',
  description: 'Due moduli senza esame per verificare il passaggio diretto.',
  objectives: ['Obiettivo'],
  sources: [
    { id: 's1', documentId: 'doc-1', page: 1, label: 'Pagina 1', excerpt: 'Testo sorgente.' },
  ],
  modules: [
    {
      id: 'm1',
      title: 'Modulo 1',
      lessons: [
        {
          id: 'l1',
          title: 'Lezione M1',
          slides: [
            { id: 'sl1', heading: 'S1', body: 'C1', highlight: 'N1', sourceRefs: ['s1'] },
          ],
          questionIds: [],
        },
      ],
      exam: null,
    },
    {
      id: 'm2',
      title: 'Modulo 2',
      lessons: [
        {
          id: 'l2',
          title: 'Lezione M2a',
          slides: [
            { id: 'sl2', heading: 'S2a', body: 'C2a', highlight: 'N2a', sourceRefs: ['s1'] },
          ],
          questionIds: [],
        },
        {
          id: 'l3',
          title: 'Lezione M2b',
          slides: [
            { id: 'sl3', heading: 'S2b', body: 'C2b', highlight: 'N2b', sourceRefs: ['s1'] },
          ],
          questionIds: [],
        },
      ],
      exam: null,
    },
  ],
  questions: [],
});
