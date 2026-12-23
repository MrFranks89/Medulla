import React from 'react';
import { describe, expect, it, jest, beforeEach } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';
import { CourseSchema, type Course } from '@formazione/contracts';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { Btn } from '@formazione/civis-ui/src/comune/Btn';
import { ScrollContext, type ScrollPannelloContesto } from '../../components/Guscio';
import { CourseScreen } from '../CourseScreen';
import { loadProgress, saveProgress } from '../../state/course';
import { multiLessonCourse, twoModulesNoExam } from './courseNavFixtures';

jest.mock('../../state/course', () => ({
  course: null,
  loadProgress: jest.fn(),
  saveProgress: jest.fn(),
  resetProgress: jest.fn(),
}));

const mockLoadProgress = loadProgress as jest.MockedFunction<typeof loadProgress>;
const mockSaveProgress = saveProgress as jest.MockedFunction<typeof saveProgress>;

function allText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

function findBtn(renderer: ReactTestRenderer.ReactTestRenderer, label: string) {
  return renderer.root.findAllByType(Btn).find((b) => b.props.label === label);
}

describe('CourseScreen — CTA fine lezione, Modulo successivo e Corso completato (Blocchi D3 e E)', () => {
  let scrollMock: ScrollPannelloContesto;

  beforeEach(() => {
    jest.clearAllMocks();
    scrollMock = {
      scrollRef: { current: null },
      getScrollY: () => 0,
      scrollaDi: jest.fn(),
      scrollToEnd: jest.fn(),
      scrollTo: jest.fn(),
      scrollToTop: jest.fn(),
    };
    mockLoadProgress.mockResolvedValue({
      courseId: 'course-d3',
      courseVersion: 1,
      completedLessonIds: [],
      attempts: [],
    });
    mockSaveProgress.mockResolvedValue(undefined);
  });

  async function mountCourse(c: Course = multiLessonCourse) {
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <ScrollContext.Provider value={scrollMock}>
            <CourseScreen currentCourse={c} kind="published" />
          </ScrollContext.Provider>
        </ThemeProvider>,
      );
      await Promise.resolve();
    });
    return renderer;
  }

  it('ultima slide passa a Lezione 2 con scroll in alto e poi a Vai al test senza navigatore superiore', async () => {
    const renderer = await mountCourse();

    await act(async () => { findBtn(renderer, 'Inizia la lezione')!.props.onPress(); });
    expect(findBtn(renderer, 'Continua →')).toBeTruthy();

    await act(async () => { findBtn(renderer, 'Continua →')!.props.onPress(); });
    const nextLessonBtn = findBtn(renderer, 'Passa alla lezione 2');
    expect(nextLessonBtn).toBeTruthy();

    await act(async () => { await nextLessonBtn!.props.onPress(); });
    expect(mockSaveProgress).toHaveBeenCalledWith(expect.objectContaining({ completedLessonIds: ['l1'] }));
    expect(allText(renderer)).toContain('Lezione Due · slide 1 / 1');
    expect(scrollMock.scrollToTop).toHaveBeenCalled();

    const toTestBtn = findBtn(renderer, 'Vai al test');
    expect(toTestBtn).toBeTruthy();
    expect(findBtn(renderer, 'Modulo successivo')).toBeUndefined();

    await act(async () => { await toTestBtn!.props.onPress(); });
    expect(mockSaveProgress).toHaveBeenCalledWith(expect.objectContaining({ completedLessonIds: ['l1', 'l2'] }));
    expect(scrollMock.scrollToEnd).toHaveBeenCalled();
    expect(allText(renderer)).toContain('Consegna il test');
    act(() => renderer.unmount());
  });

  it('blocca il passaggio alla lezione 2 se il salvataggio fallisce e consente retry', async () => {
    mockSaveProgress.mockRejectedValueOnce(new Error('Storage pieno')).mockResolvedValueOnce(undefined);
    const renderer = await mountCourse();

    await act(async () => { findBtn(renderer, 'Inizia la lezione')!.props.onPress(); });
    await act(async () => { findBtn(renderer, 'Continua →')!.props.onPress(); });
    await act(async () => { await findBtn(renderer, 'Passa alla lezione 2')!.props.onPress(); });
    expect(allText(renderer)).toContain('Salvataggio non riuscito');
    expect(allText(renderer)).toContain('Lezione Uno · slide 2 / 2');

    await act(async () => { await findBtn(renderer, 'Passa alla lezione 2')!.props.onPress(); });
    expect(allText(renderer)).toContain('Lezione Due · slide 1 / 1');
    act(() => renderer.unmount());
  });

  it('modulo senza esame offre Modulo successivo e apre la prima lezione non completata con scroll in alto', async () => {
    mockLoadProgress.mockResolvedValue({
      courseId: 'course-e-no-exam',
      courseVersion: 1,
      completedLessonIds: ['l2'],
      attempts: [],
    });
    const renderer = await mountCourse(twoModulesNoExam);

    await act(async () => { findBtn(renderer, 'Inizia la lezione')!.props.onPress(); });
    const nextModBtn = findBtn(renderer, 'Modulo successivo');
    expect(nextModBtn).toBeTruthy();

    await act(async () => { await nextModBtn!.props.onPress(); });
    expect(mockSaveProgress).toHaveBeenCalledWith(expect.objectContaining({ completedLessonIds: ['l2', 'l1'] }));
    expect(allText(renderer)).toContain('Lezione M2b · slide 1 / 1');
    expect(scrollMock.scrollToTop).toHaveBeenCalled();

    const completeBtn = findBtn(renderer, 'Corso completato');
    expect(completeBtn).toBeTruthy();
    await act(async () => { await completeBtn!.props.onPress(); });
    expect(allText(renderer)).toContain('Corso completato');
    expect(findBtn(renderer, 'Torna al riepilogo del corso')).toBeTruthy();
    act(() => renderer.unmount());
  });

  it('dopo esame gate superato offre Modulo successivo; se non superato resta bloccato', async () => {
    mockLoadProgress.mockResolvedValue({
      courseId: 'course-d3',
      courseVersion: 1,
      completedLessonIds: ['l1', 'l2'],
      attempts: [
        {
          id: 'att-fail',
          examId: 'e1',
          questionIds: ['q1'],
          answers: [{ questionId: 'q1', optionId: 'o2' }],
          correct: 0,
          total: 1,
          passed: false,
        },
      ],
    });
    const rFail = await mountCourse();
    expect(findBtn(rFail, 'Modulo successivo')).toBeUndefined();
    expect(allText(rFail)).toContain('Supera');
    act(() => rFail.unmount());

    mockLoadProgress.mockResolvedValue({
      courseId: 'course-d3',
      courseVersion: 1,
      completedLessonIds: ['l1', 'l2'],
      attempts: [
        {
          id: 'att-ok',
          examId: 'e1',
          questionIds: ['q1'],
          answers: [{ questionId: 'q1', optionId: 'o1' }],
          correct: 1,
          total: 1,
          passed: true,
        },
      ],
    });
    const rPass = await mountCourse();
    const nextModBtn = findBtn(rPass, 'Modulo successivo');
    expect(nextModBtn).toBeTruthy();
    await act(async () => { nextModBtn!.props.onPress(); });
    expect(allText(rPass)).toContain('Lezione Tre · slide 1 / 1');
    expect(scrollMock.scrollToTop).toHaveBeenCalled();
    act(() => rPass.unmount());
  });

  it('modulo senza esame: salvataggio fallito blocca il passaggio a Modulo successivo', async () => {
    mockLoadProgress.mockResolvedValue({
      courseId: 'course-e-no-exam',
      courseVersion: 1,
      completedLessonIds: [],
      attempts: [],
    });
    mockSaveProgress.mockRejectedValueOnce(new Error('Errore disco'));
    const renderer = await mountCourse(twoModulesNoExam);

    await act(async () => { findBtn(renderer, 'Inizia la lezione')!.props.onPress(); });
    await act(async () => { await findBtn(renderer, 'Modulo successivo')!.props.onPress(); });
    expect(allText(renderer)).toContain('Salvataggio non riuscito');
    expect(allText(renderer)).toContain('Lezione M1 · slide 1 / 1');
    act(() => renderer.unmount());
  });

  it('esame gate non superato sull ultimo modulo non dichiara Corso completato', async () => {
    const singleGateCourse: Course = CourseSchema.parse({
      ...multiLessonCourse,
      modules: [multiLessonCourse.modules[0]],
    });
    mockLoadProgress.mockResolvedValue({
      courseId: 'course-d3',
      courseVersion: 1,
      completedLessonIds: ['l1', 'l2'],
      attempts: [
        {
          id: 'att-fail',
          examId: 'e1',
          questionIds: ['q1'],
          answers: [{ questionId: 'q1', optionId: 'o2' }],
          correct: 0,
          total: 1,
          passed: false,
        },
      ],
    });
    const renderer = await mountCourse(singleGateCourse);
    expect(allText(renderer)).not.toContain('Corso completato');
    expect(findBtn(renderer, 'Torna al riepilogo del corso')).toBeUndefined();
    act(() => renderer.unmount());
  });

  it('concorso di moduli completati dopo reload: clic su Modulo successivo apre il riepilogo', async () => {
    mockLoadProgress.mockResolvedValue({
      courseId: 'course-e-no-exam',
      courseVersion: 1,
      completedLessonIds: ['l1', 'l2', 'l3'],
      attempts: [],
    });
    const renderer = await mountCourse(twoModulesNoExam);
    const nextModBtn = findBtn(renderer, 'Modulo successivo');
    expect(nextModBtn).toBeTruthy();
    await act(async () => { nextModBtn!.props.onPress(); });
    expect(allText(renderer)).toContain('Corso completato');
    await act(async () => { findBtn(renderer, 'Torna al riepilogo del corso')!.props.onPress(); });
    expect(scrollMock.scrollToTop).toHaveBeenCalled();
    act(() => renderer.unmount());
  });
});
