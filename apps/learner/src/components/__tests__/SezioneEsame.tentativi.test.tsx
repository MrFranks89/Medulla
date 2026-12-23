import React from 'react';
import { describe, expect, it, jest, beforeEach } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { CourseSchema, type Course } from '@formazione/contracts';
import { type Progress } from '@formazione/learning-engine';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { Btn } from '@formazione/civis-ui/src/comune/Btn';
import { Avviso } from '../lettore';
import { SezioneEsame } from '../SezioneEsame';

function makeCourse(mode: 'practice' | 'gate', maxAttempts: number | null): Course {
  return CourseSchema.parse({
    schemaVersion: 1,
    id: 'course-o25',
    version: 1,
    title: 'Corso Caso Limite Tentativi',
    description: 'Verifica tentativi esauriti per test di controllo e sbarramento.',
    objectives: ['Obiettivo 1'],
    sources: [
      {
        id: 's1',
        documentId: 'doc-1',
        page: 1,
        label: 'Pagina 1',
        excerpt: 'Testo di riferimento.',
      },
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
              { id: 'sl1', heading: 'S1', body: 'Corpo', highlight: 'Nota', sourceRefs: ['s1'] },
            ],
            questionIds: ['q1'],
          },
        ],
        exam: { id: 'e1', questionIds: ['q1'], mode, passingScore: 1, maxAttempts },
      },
      {
        id: 'm2',
        title: 'Modulo 2',
        lessons: [
          {
            id: 'l2',
            title: 'Lezione 2',
            slides: [
              { id: 'sl2', heading: 'S2', body: 'Corpo 2', highlight: 'Nota 2', sourceRefs: ['s1'] },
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
        prompt: 'La verifica del controllo qualità precede la consegna.',
        options: [
          { id: 'o1', text: 'Vero' },
          { id: 'o2', text: 'Falso' },
        ],
        correctOptionId: 'o1',
        explanation: 'Confermare il risultato prima della consegna riduce gli errori.',
        sourceRefs: ['s1'],
      },
    ],
  });
}

function makeAttempt(id: string, passed: boolean) {
  return {
    id,
    examId: 'e1',
    questionIds: ['q1'],
    answers: [{ questionId: 'q1', optionId: passed ? 'o1' : 'o2' }],
    correct: passed ? 1 : 0,
    total: 1,
    passed,
  };
}

function allText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

function findBtn(renderer: ReactTestRenderer.ReactTestRenderer, label: string) {
  return renderer.root.findAllByType(Btn).find((b) => b.props.label === label);
}

function findErrorNotices(renderer: ReactTestRenderer.ReactTestRenderer) {
  return renderer.root.findAllByType(Avviso).filter((a) => Boolean(a.props.errore));
}

describe('SezioneEsame — caso limite tentativi test di controllo (Ordine n. 25)', () => {
  let onSalva: jest.MockedFunction<(next: Progress) => Promise<boolean>>;
  let onErrore: jest.MockedFunction<(messaggio: string) => void>;
  let onNextModule: jest.MockedFunction<() => void>;

  beforeEach(() => {
    onSalva = jest.fn(async () => true);
    onErrore = jest.fn();
    onNextModule = jest.fn();
  });

  function mount(
    course: Course,
    attempts: Progress['attempts'],
    nextModuleBlockedReason: string | null = null,
  ) {
    const exam = course.modules[0].exam!;
    const progress: Progress = {
      courseId: course.id,
      courseVersion: course.version,
      completedLessonIds: ['l1'],
      attempts,
    };
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <SezioneEsame
            course={course}
            exam={exam}
            progress={progress}
            lessonsDone
            ready
            saving={false}
            onSalva={onSalva}
            onErrore={onErrore}
            onNextModule={onNextModule}
            nextModuleBlockedReason={nextModuleBlockedReason}
          />
        </ThemeProvider>,
      );
    });
    return renderer;
  }

  it('practice, maxAttempts=1, superato: nessun avviso di modulo bloccato e CTA Modulo successivo', () => {
    const renderer = mount(makeCourse('practice', 1), [makeAttempt('a1', true)]);
    const text = allText(renderer);

    expect(text).toContain('TEST SUPERATO');
    expect(text).not.toMatch(/rimane bloccato/i);
    expect(findErrorNotices(renderer)).toHaveLength(0);
    expect(findBtn(renderer, 'Nuovo tentativo')).toBeUndefined();

    const nextBtn = findBtn(renderer, 'Modulo successivo');
    expect(nextBtn).toBeTruthy();
    act(() => {
      nextBtn!.props.onPress();
    });
    expect(onNextModule).toHaveBeenCalledTimes(1);
    act(() => renderer.unmount());
  });

  it('practice, maxAttempts=1, fallito e modulo successivo accessibile: nessun falso gate e Modulo successivo disponibile', () => {
    const renderer = mount(makeCourse('practice', 1), [makeAttempt('a1', false)], null);
    const text = allText(renderer);

    expect(text).toContain('TEST NON SUPERATO');
    expect(text).not.toMatch(/rimane bloccato/i);
    expect(findErrorNotices(renderer)).toHaveLength(0);
    expect(findBtn(renderer, 'Nuovo tentativo')).toBeUndefined();
    expect(text).toMatch(/Tentativi terminati/i);

    const nextBtn = findBtn(renderer, 'Modulo successivo');
    expect(nextBtn).toBeTruthy();
    act(() => {
      nextBtn!.props.onPress();
    });
    expect(onNextModule).toHaveBeenCalledTimes(1);
    act(() => renderer.unmount());
  });

  it('practice con tentativo precedente superato e tentativi esauriti: nessun falso errore terminale', () => {
    const renderer = mount(makeCourse('practice', 2), [
      makeAttempt('a1', true),
      makeAttempt('a2', false),
    ]);
    const text = allText(renderer);

    expect(text).not.toMatch(/rimane bloccato/i);
    expect(findErrorNotices(renderer)).toHaveLength(0);
    expect(findBtn(renderer, 'Nuovo tentativo')).toBeUndefined();
    expect(findBtn(renderer, 'Modulo successivo')).toBeTruthy();
    act(() => renderer.unmount());
  });

  it('practice non esaurito ma fallito con modulo accessibile: offre sia Nuovo tentativo sia Modulo successivo', () => {
    const renderer = mount(makeCourse('practice', 2), [makeAttempt('a1', false)], null);

    expect(findErrorNotices(renderer)).toHaveLength(0);
    expect(allText(renderer)).not.toMatch(/rimane bloccato/i);
    expect(findBtn(renderer, 'Nuovo tentativo')).toBeTruthy();
    expect(findBtn(renderer, 'Modulo successivo')).toBeTruthy();
    act(() => renderer.unmount());
  });

  it('practice con blocco reale proveniente dal padre: non offre Modulo successivo e mostra il motivo reale', () => {
    const reason = 'Supera l’esame di sbarramento del modulo precedente.';
    const renderer = mount(makeCourse('practice', 1), [makeAttempt('a1', false)], reason);

    expect(allText(renderer)).toContain(reason);
    expect(allText(renderer)).not.toMatch(/rimane bloccato/i);
    expect(findErrorNotices(renderer)).toHaveLength(0);
    expect(findBtn(renderer, 'Modulo successivo')).toBeUndefined();
    act(() => renderer.unmount());
  });

  it('gate, tentativi esauriti senza superamento: conserva blocco, avviso errore e nessuna CTA di bypass', () => {
    const reason = 'Supera l’esame di sbarramento di «Modulo 1» per sbloccare il modulo successivo.';
    const renderer = mount(makeCourse('gate', 1), [makeAttempt('a1', false)], reason);
    const text = allText(renderer);

    expect(text).toContain('TEST NON SUPERATO');
    expect(text).toContain(reason);
    expect(text).toContain('Tentativi terminati. Il modulo successivo rimane bloccato.');
    expect(findErrorNotices(renderer)).toHaveLength(1);
    expect(findBtn(renderer, 'Modulo successivo')).toBeUndefined();
    expect(findBtn(renderer, 'Nuovo tentativo')).toBeUndefined();
    act(() => renderer.unmount());
  });

  it('gate superato: chiude i tentativi e mostra Modulo successivo senza errori', () => {
    const renderer = mount(makeCourse('gate', 1), [makeAttempt('a1', true)], null);
    const text = allText(renderer);

    expect(text).toContain('TEST SUPERATO');
    expect(text).toContain('modulo successivo sbloccato');
    expect(text).not.toMatch(/rimane bloccato/i);
    expect(findErrorNotices(renderer)).toHaveLength(0);
    expect(findBtn(renderer, 'Nuovo tentativo')).toBeUndefined();
    expect(findBtn(renderer, 'Modulo successivo')).toBeTruthy();
    act(() => renderer.unmount());
  });

  it('tentativi illimitati: riepilogo e nuovo tentativo restano invariati', () => {
    const renderer = mount(makeCourse('practice', null), [makeAttempt('a1', false)], null);

    expect(allText(renderer)).toContain('tentativi illimitati');
    expect(allText(renderer)).not.toMatch(/Tentativi terminati/i);
    expect(findErrorNotices(renderer)).toHaveLength(0);

    const retryBtn = findBtn(renderer, 'Nuovo tentativo');
    expect(retryBtn).toBeTruthy();
    act(() => {
      retryBtn!.props.onPress();
    });
    expect(findBtn(renderer, 'Consegna il test')).toBeTruthy();
    act(() => renderer.unmount());
  });
});
