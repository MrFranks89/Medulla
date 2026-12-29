import React from 'react';
import { View } from 'react-native';
import type { BlocchiSalvati } from '../../api/errors';
import { testoAttesaRipresa, testoRipresa } from '../../state/generazione';
import { Button, Notice, useUiStyles } from '../ui';

/** M11: Blocco estratto da GenerationPanel per stato attesa, errori, avanzamento e conflitto server. */
export function GenerationStatusBanner({
  error,
  fallitaMessaggio,
  resumeAt,
  secondiAttesa,
  ripresa,
  progresso,
  jobStatus,
  conflittoServer,
  onTerminateAndStart,
  onDismissConflict,
}: {
  error: string;
  fallitaMessaggio: string | null;
  resumeAt: string | null;
  secondiAttesa: number;
  ripresa: BlocchiSalvati | null;
  progresso?: { completed: number; total: number } | null;
  jobStatus?: string | null;
  conflittoServer: boolean;
  onTerminateAndStart: () => void;
  onDismissConflict: () => void;
}) {
  const s = useUiStyles();
  return (
    <>
      {!!error && <Notice text={error} error />}
      {!!fallitaMessaggio && <Notice text={fallitaMessaggio} error />}
      {jobStatus === 'queued' && (
        <Notice text="In coda: un'altra generazione è in corso, la tua partirà automaticamente appena si libera il posto." />
      )}
      {jobStatus !== 'queued' && !!progresso && progresso.total > 0 && (
        <Notice text={`Avanzamento: blocco ${progresso.completed} di ${progresso.total}.`} />
      )}
      {secondiAttesa > 0 && <Notice text={testoAttesaRipresa(resumeAt, secondiAttesa)} />}
      {!!ripresa && <Notice text={testoRipresa(ripresa)} />}

      {conflittoServer && (
        <>
          <Notice
            error
            text="Sul server è già in corso un'altra generazione (magari da un'altra scheda o dispositivo). Puoi terminarla e avviare questa, oppure attendere che finisca."
          />
          <View style={s.row}>
            <Button label="Termina quella in corso e avvia questa" onPress={onTerminateAndStart} />
            <Button label="Attendi che finisca" secondary onPress={onDismissConflict} />
          </View>
        </>
      )}
    </>
  );
}
