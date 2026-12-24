import { useCallback, useEffect, useState } from 'react';
import {
  calcolaPagineAmmesse,
  permessiPerPiano,
  type PlanPermissions,
  type UtenteVista,
} from '@formazione/contracts';
import { getMe } from '../api/account';
import { subscribeAccountDataChanged } from './accountEvents';

export interface ImportAccountState {
  utente: UtenteVista | null;
  isAdmin: boolean;
  permessi: PlanPermissions | null;
  isQuotaExhausted: boolean;
  requiresBaseUploadConfirm: boolean;
  corsiResidui: number;
  limiteEffettivo: number | null;
  rinnovoIl?: string | null;
  maxAllowedPagesFor: (pageCount?: number | null) => number | null;
  refreshAccount: () => void;
}

export function useImportAccount(): ImportAccountState {
  const [utente, setUtente] = useState<UtenteVista | null>(null);

  const refreshAccount = useCallback(() => {
    getMe()
      .then(setUtente)
      .catch(() => {});
  }, []);

  useEffect(() => {
    refreshAccount();
    return subscribeAccountDataChanged(refreshAccount);
  }, [refreshAccount]);

  const isAdmin = utente?.is_admin === true;
  const authOn = utente?.auth_required === true;
  const piano = utente?.piano_effettivo ?? 'base';
  const permessi = authOn
    ? (utente?.permessi ?? permessiPerPiano(piano, isAdmin))
    : null;

  const limiteEffettivo = utente?.limite_effettivo ?? null;
  const corsiUsati = utente?.corsi_usati ?? 0;
  const isQuotaExhausted =
    authOn && !isAdmin && limiteEffettivo !== null && corsiUsati >= limiteEffettivo;
  const corsiResidui =
    limiteEffettivo !== null ? Math.max(0, limiteEffettivo - corsiUsati) : 0;

  const requiresBaseUploadConfirm =
    authOn &&
    !isAdmin &&
    (utente?.quota_mensile?.upload_consuma_corso ?? piano === 'base');

  const maxAllowedPagesFor = useCallback(
    (pageCount?: number | null): number | null => {
      if (!authOn || isAdmin || !pageCount || pageCount <= 0) return pageCount ?? null;
      return calcolaPagineAmmesse(piano, pageCount, isAdmin);
    },
    [authOn, isAdmin, piano],
  );

  return {
    utente,
    isAdmin,
    permessi,
    isQuotaExhausted,
    requiresBaseUploadConfirm,
    corsiResidui,
    limiteEffettivo,
    rinnovoIl: utente?.quota_mensile?.rinnovo_il ?? null,
    maxAllowedPagesFor,
    refreshAccount,
  };
}
