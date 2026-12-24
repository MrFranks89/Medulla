import { authedFetch } from './account';
import { apiErrorMessage } from './errors';

export type VoucherMode =
  | 'ULTRA_NEXT_MONTH_CREDIT'
  | 'PRO_FIRST_ACTIVATION_FEE'
  | 'PRO_NEXT_MONTH_CREDIT';

export interface VoucherItem {
  voucher_id: string;
  codice: string;
  proprietario_user_id: string;
  beneficiario_user_id: string | null;
  origine_transaction_id: string;
  modalita_uso: VoucherMode | null;
  selected_mode?: VoucherMode | null;
  target_billing_period?: string | null;
  prossimo_periodo_suggerito?: string;
  origine_etichetta?: string;
  valore_centesimi: number;
  sconto_percentuale: number;
  stato: 'attivo' | 'riservato' | 'trasferito' | 'riscattato' | 'revocato' | 'scaduto';
  scade_il: string | null;
  creato_il: string;
  trasferito_il: string | null;
  riscattato_il: string | null;
  revocato_il: string | null;
  ruolo_utente?: 'proprietario' | 'beneficiario';
  azioni_disponibili?: string[];
}

export async function getMyVouchers(): Promise<VoucherItem[]> {
  const r = await authedFetch('/vouchers/me', { method: 'GET' });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile caricare i voucher dell’account.'));
  }
  return Array.isArray(data?.vouchers) ? (data.vouchers as VoucherItem[]) : [];
}

export async function transferVoucherByEmail(
  voucherId: string,
  beneficiarioEmail: string,
): Promise<VoucherItem> {
  const r = await authedFetch(`/vouchers/${encodeURIComponent(voucherId)}/transfer`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ beneficiario_email: beneficiarioEmail.trim() }),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile trasferire il voucher.'));
  }
  return data.voucher as VoucherItem;
}

export async function reserveVoucherForRenewal(
  voucherId: string,
  modalitaUso: 'ULTRA_NEXT_MONTH_CREDIT' | 'PRO_NEXT_MONTH_CREDIT',
  targetBillingPeriod: string,
): Promise<VoucherItem> {
  const r = await authedFetch(`/vouchers/${encodeURIComponent(voucherId)}/reserve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      modalita_uso: modalitaUso,
      target_billing_period: targetBillingPeriod,
    }),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile prenotare il voucher per il rinnovo.'));
  }
  return data.voucher as VoucherItem;
}

export async function releaseVoucherReservation(voucherId: string): Promise<VoucherItem> {
  const r = await authedFetch(`/vouchers/${encodeURIComponent(voucherId)}/release`, {
    method: 'POST',
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(apiErrorMessage(data, 'Impossibile annullare la prenotazione del voucher.'));
  }
  return data.voucher as VoucherItem;
}
