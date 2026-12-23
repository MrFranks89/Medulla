import type { Course } from '@formazione/contracts';

type ExamMode = NonNullable<Course['modules'][number]['exam']>['mode'];

export type AvvisoTentativi = {
  testo: string;
  errore: boolean;
};

export type StatoPresentazioneEsame = {
  anyPassed: boolean;
  gatePassed: boolean;
  exhausted: boolean;
  canShowNextModule: boolean;
  nextModuleIsPrimary: boolean;
  avvisoTentativi: AvvisoTentativi | null;
};

/**
 * Calcola stato di presentazione e visibilità CTA per la sezione esame
 * separando:
 * - superamento dello sbarramento (`gatePassed`), che chiude i tentativi;
 * - almeno un tentativo superato (`anyPassed`), che evita falsi errori terminali;
 * - accesso al modulo successivo, sempre derivato da `canAccessModule` nel padre.
 */
export function statoPresentazioneEsame({
  mode,
  maxAttempts,
  attemptsCount,
  anyPassed,
  lastPassed,
  hasNextModule,
  nextModuleBlockedReason,
}: {
  mode: ExamMode;
  maxAttempts: number | null;
  attemptsCount: number;
  anyPassed: boolean;
  lastPassed: boolean;
  hasNextModule: boolean;
  nextModuleBlockedReason: string | null | undefined;
}): StatoPresentazioneEsame {
  const gatePassed = mode === 'gate' && anyPassed;
  const exhausted = maxAttempts !== null && attemptsCount >= maxAttempts;
  const nextAccessible = hasNextModule && !nextModuleBlockedReason;
  const canShowNextModule = nextAccessible && (anyPassed || mode === 'practice');
  const nextModuleIsPrimary = lastPassed || exhausted;

  let avvisoTentativi: AvvisoTentativi | null = null;
  if (exhausted && !gatePassed) {
    if (mode === 'gate') {
      avvisoTentativi = {
        testo:
          'Tentativi terminati. Il modulo successivo rimane bloccato. Nel corso dimostrativo puoi azzerare i progressi.',
        errore: true,
      };
    } else if (!anyPassed) {
      avvisoTentativi = {
        testo: nextAccessible
          ? 'Tentativi terminati per questo test di controllo. Puoi comunque proseguire al modulo successivo.'
          : 'Tentativi terminati per questo test di controllo.',
        errore: false,
      };
    }
  }

  return {
    anyPassed,
    gatePassed,
    exhausted,
    canShowNextModule,
    nextModuleIsPrimary,
    avvisoTentativi,
  };
}
