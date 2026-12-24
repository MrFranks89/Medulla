import React, { useState } from 'react';
import { StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import {
  releaseVoucherReservation,
  reserveVoucherForRenewal,
  transferVoucherByEmail,
  type VoucherItem,
} from '../../api/vouchers';

const STATO_LABEL: Record<VoucherItem['stato'], string> = {
  attivo: 'Attivo',
  riservato: 'Riservato',
  trasferito: 'Trasferito',
  riscattato: 'Riscattato',
  revocato: 'Revocato',
  scaduto: 'Scaduto',
};

function describeVoucher(v: VoucherItem): string {
  const eur = `${((v.valore_centesimi ?? 500) / 100).toFixed(2).replace('.', ',')} €`;
  if (v.stato === 'attivo') {
    return `Disponibile (${eur}): usalo sul prossimo rinnovo Ultra oppure regalalo a un utente Pro.`;
  }
  if (v.stato === 'riservato') {
    const periodo = v.target_billing_period ? ` (${v.target_billing_period})` : '';
    return `Prenotato (${eur}) per il rinnovo del mese successivo${periodo}.`;
  }
  if (v.stato === 'trasferito') {
    return v.ruolo_utente === 'beneficiario'
      ? `Ricevuto (${eur}): scegli se usarlo sulla fee di entrata Pro o come credito sul mese successivo.`
      : `Trasferito (${eur}) a un utente Pro.`;
  }
  return `Valore ${eur} · Stato: ${STATO_LABEL[v.stato]}`;
}

export function VouchersCard({
  vouchers,
  onUpdated,
}: {
  vouchers: VoucherItem[];
  onUpdated: () => Promise<void> | void;
}) {
  const C = usePalette();
  const { dark } = useTheme();
  const [targetVoucherId, setTargetVoucherId] = useState<string | null>(null);
  const [friendEmail, setFriendEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [error, setError] = useState('');

  async function handleTransfer(voucherId: string) {
    if (!friendEmail.trim()) {
      setError('Inserisci l’email dell’utente Pro destinatario.');
      return;
    }
    setBusy(true);
    setError('');
    setFeedback('');
    try {
      await transferVoucherByEmail(voucherId, friendEmail);
      setFriendEmail('');
      setTargetVoucherId(null);
      setFeedback('Voucher da 5,00 € trasferito all’utente Pro.');
      await onUpdated();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Trasferimento non riuscito.');
    } finally {
      setBusy(false);
    }
  }

  async function handleReserve(
    v: VoucherItem,
    modalita: 'ULTRA_NEXT_MONTH_CREDIT' | 'PRO_NEXT_MONTH_CREDIT',
  ) {
    const periodo = v.prossimo_periodo_suggerito;
    if (!periodo) {
      setError('Periodo di fatturazione successivo non disponibile.');
      return;
    }
    setBusy(true);
    setError('');
    setFeedback('');
    try {
      await reserveVoucherForRenewal(v.voucher_id, modalita, periodo);
      setFeedback(`Voucher da 5,00 € prenotato per il rinnovo ${periodo}.`);
      await onUpdated();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Prenotazione non riuscita.');
    } finally {
      setBusy(false);
    }
  }

  async function handleRelease(voucherId: string) {
    setBusy(true);
    setError('');
    setFeedback('');
    try {
      await releaseVoucherReservation(voucherId);
      setFeedback('Prenotazione annullata: il voucher da 5,00 € è di nuovo disponibile.');
      await onUpdated();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Impossibile annullare la prenotazione.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={[styles.card, dark && { backgroundColor: C.surfaceDark, borderColor: C.border }]}>
      <Text style={[styles.title, dark && { color: C.text }]}>🎟️ I tuoi voucher (5,00 €)</Text>
      <Text style={[styles.desc, dark && { color: C.textMuted }]}>
        Quando un utente invitato da un account Ultra attiva il piano Pro, maturi un voucher
        monouso da 5,00 € fissi: usalo sul tuo prossimo rinnovo Ultra oppure regalalo a un utente
        Pro (fee di entrata o credito mese successivo).
      </Text>

      {!!feedback && <Text style={styles.okText}>{feedback}</Text>}
      {!!error && <Text style={styles.errText}>{error}</Text>}

      {vouchers.length === 0 ? (
        <Text style={[styles.empty, dark && { color: C.textMuted }]}>
          Nessun voucher presente nel tuo account.
        </Text>
      ) : (
        <View style={styles.list}>
          {vouchers.map((v) => {
            const azioni = v.azioni_disponibili ?? [];
            const canUseUltra = azioni.includes('ULTRA_NEXT_MONTH_CREDIT');
            const canGift = azioni.includes('TRANSFER_TO_PRO');
            const canProFee = azioni.includes('PRO_FIRST_ACTIVATION_FEE');
            const canProNext = azioni.includes('PRO_NEXT_MONTH_CREDIT');
            const canRelease = azioni.includes('RELEASE_RESERVATION');
            const showingGift = targetVoucherId === v.voucher_id;
            return (
              <View
                key={v.voucher_id}
                style={[styles.item, dark && { backgroundColor: C.surface, borderColor: C.border }]}
              >
                <View style={styles.row}>
                  <Text style={[styles.code, dark && { color: C.text }]}>{v.codice}</Text>
                  <Text style={styles.badge}>{STATO_LABEL[v.stato]}</Text>
                </View>
                {!!v.origine_etichetta && (
                  <Text style={[styles.origin, dark && { color: C.textMuted }]}>
                    Origine: {v.origine_etichetta}
                  </Text>
                )}
                <Text style={[styles.meta, dark && { color: C.textMuted }]}>
                  {describeVoucher(v)}
                </Text>

                <View style={styles.actionsRow}>
                  {canUseUltra && (
                    <TouchableOpacity
                      accessibilityRole="button"
                      disabled={busy}
                      onPress={() => void handleReserve(v, 'ULTRA_NEXT_MONTH_CREDIT')}
                      style={styles.primaryBtn}
                    >
                      <Text style={styles.btnText}>Usa sul prossimo rinnovo (-5,00 €)</Text>
                    </TouchableOpacity>
                  )}
                  {canGift && !showingGift && (
                    <TouchableOpacity
                      accessibilityRole="button"
                      accessibilityLabel={`Regala voucher ${v.codice}`}
                      disabled={busy}
                      onPress={() => {
                        setTargetVoucherId(v.voucher_id);
                        setError('');
                        setFeedback('');
                      }}
                      style={styles.secondaryBtn}
                    >
                      <Text style={styles.secondaryBtnText}>Regala a un utente Pro</Text>
                    </TouchableOpacity>
                  )}
                  {canProFee && (
                    <Text style={[styles.proHint, dark && { color: C.text }]}>
                      ✓ Idoneo per Fee di entrata Pro (-5,00 €) al checkout
                    </Text>
                  )}
                  {canProNext && (
                    <TouchableOpacity
                      accessibilityRole="button"
                      disabled={busy}
                      onPress={() => void handleReserve(v, 'PRO_NEXT_MONTH_CREDIT')}
                      style={styles.primaryBtn}
                    >
                      <Text style={styles.btnText}>Credito mese successivo (-5,00 €)</Text>
                    </TouchableOpacity>
                  )}
                  {canRelease && (
                    <TouchableOpacity
                      accessibilityRole="button"
                      disabled={busy}
                      onPress={() => void handleRelease(v.voucher_id)}
                      style={styles.cancelBtn}
                    >
                      <Text style={styles.cancelText}>Annulla prenotazione</Text>
                    </TouchableOpacity>
                  )}
                </View>

                {showingGift && (
                  <View style={styles.giftForm}>
                    <TextInput
                      accessibilityLabel="Email utente Pro beneficiario voucher"
                      placeholder="Email dell'utente Pro destinatario"
                      placeholderTextColor={dark ? '#94a3b8' : '#64748b'}
                      value={friendEmail}
                      onChangeText={setFriendEmail}
                      autoCapitalize="none"
                      style={[
                        styles.input,
                        dark && { color: C.text, borderColor: C.border, backgroundColor: C.surfaceDark },
                      ]}
                    />
                    <View style={styles.row}>
                      <TouchableOpacity
                        accessibilityRole="button"
                        disabled={busy}
                        onPress={() => void handleTransfer(v.voucher_id)}
                        style={styles.primaryBtn}
                      >
                        <Text style={styles.btnText}>{busy ? 'Invio…' : 'Conferma regalo'}</Text>
                      </TouchableOpacity>
                      <TouchableOpacity
                        accessibilityRole="button"
                        disabled={busy}
                        onPress={() => setTargetVoucherId(null)}
                        style={styles.cancelBtn}
                      >
                        <Text style={styles.cancelText}>Annulla</Text>
                      </TouchableOpacity>
                    </View>
                  </View>
                )}
              </View>
            );
          })}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: '#ffffff',
    borderRadius: 16,
    padding: 18,
    borderWidth: 1,
    borderColor: '#e5e7eb',
    gap: 10,
  },
  title: { fontSize: 17, fontWeight: '700', color: '#111827' },
  desc: { fontSize: 13, lineHeight: 19, color: '#4b5563' },
  empty: { fontSize: 13, color: '#6b7280', fontStyle: 'italic' },
  okText: { fontSize: 13, fontWeight: '600', color: '#15803d' },
  errText: { fontSize: 13, fontWeight: '600', color: '#b91c1c' },
  list: { gap: 10 },
  item: {
    borderWidth: 1,
    borderColor: '#e2e8f0',
    borderRadius: 12,
    padding: 12,
    gap: 6,
    backgroundColor: '#f8fafc',
  },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 },
  actionsRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 4, alignItems: 'center' },
  code: { fontSize: 14, fontWeight: '800', color: '#0f172a', letterSpacing: 0.5 },
  badge: {
    fontSize: 11,
    fontWeight: '700',
    color: '#4338ca',
    backgroundColor: '#e0e7ff',
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 99,
  },
  origin: { fontSize: 11, fontWeight: '600', color: '#64748b' },
  meta: { fontSize: 12, color: '#475569' },
  proHint: { fontSize: 12, fontWeight: '600', color: '#0f766e' },
  primaryBtn: {
    backgroundColor: '#4f46e5',
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 8,
  },
  btnText: { color: '#ffffff', fontSize: 12, fontWeight: '700' },
  secondaryBtn: {
    borderWidth: 1,
    borderColor: '#4f46e5',
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: 8,
  },
  secondaryBtnText: { color: '#4f46e5', fontSize: 12, fontWeight: '700' },
  giftForm: { gap: 8, marginTop: 6 },
  input: {
    borderWidth: 1,
    borderColor: '#cbd5e1',
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 8,
    fontSize: 13,
    backgroundColor: '#ffffff',
  },
  cancelBtn: {
    borderWidth: 1,
    borderColor: '#cbd5e1',
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 8,
  },
  cancelText: { color: '#475569', fontSize: 12, fontWeight: '600' },
});
