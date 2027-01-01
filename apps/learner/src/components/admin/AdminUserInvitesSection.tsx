import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { usePalette } from '@formazione/civis-ui/src/ThemeProvider';
import type { AdminInviteHistoryItem, AdminReferralCreditItem } from '../../api/admin';

function dataLeggibile(value: unknown): string {
  if (!value) return '—';
  const parsed = new Date(String(value));
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString('it-IT');
}

const ESITO_LABELS: Record<string, string> = {
  ACCREDITATO: 'accreditato',
  EMAIL_GIA_REGISTRATA: 'rifiutato (EMAIL_GIA_REGISTRATA · email già registrata)',
  STESSO_UTENTE: 'rifiutato (STESSO_UTENTE · auto-invito)',
  CODICE_SCONOSCIUTO: 'rifiutato (CODICE_SCONOSCIUTO)',
  GIA_ACCREDITATO: 'già accreditato in precedenza',
  LIMITE_RAGGIUNTO: 'non accreditato (LIMITE_RAGGIUNTO)',
  NON_ACCREDITATO: 'non accreditato',
};

function describeReferralOutcome(item: AdminInviteHistoryItem): string {
  if (item.referral_accreditato) {
    return item.referral_accreditato_il
      ? `Accredito referral: accreditato (${dataLeggibile(item.referral_accreditato_il)})`
      : 'Accredito referral: accreditato';
  }
  const esito = item.referral_esito ? String(item.referral_esito) : '';
  if (esito) {
    const label = ESITO_LABELS[esito] || `rifiutato / non accreditato (${esito})`;
    return `Accredito referral: ${label}`;
  }
  if (item.stato === 'pending') return 'Accredito referral: in attesa di registrazione';
  if (item.stato === 'expired' || item.stato === 'cancelled') {
    return 'Accredito referral: non applicabile';
  }
  return 'Accredito referral: non accreditato';
}

export interface AdminUserInvitesSectionProps {
  invitesSent: AdminInviteHistoryItem[];
  invitesReceived: AdminInviteHistoryItem[];
  referralCreditsSent?: AdminReferralCreditItem[];
  referralCreditsReceived?: AdminReferralCreditItem[];
}

export function AdminUserInvitesSection({
  invitesSent,
  invitesReceived,
  referralCreditsSent = [],
  referralCreditsReceived = [],
}: AdminUserInvitesSectionProps) {
  const C = usePalette();
  const totalCredits = referralCreditsSent.length + referralCreditsReceived.length;

  return (
    <View style={styles.section}>
      <Text style={styles.heading}>
        Inviti fatti ({invitesSent.length}) e ricevuti ({invitesReceived.length}) · Accrediti referral ({totalCredits})
      </Text>
      <Text style={[styles.subMeta, { color: C.textMuted }]}>
        Inviti e accrediti referral sono tracciati separatamente: un invito registrato resta visibile anche se l’accredito viene rifiutato.
      </Text>

      <Text style={[styles.groupTitle, { color: C.text }]}>Inviti fatti ({invitesSent.length})</Text>
      {invitesSent.length === 0 ? (
        <Text style={[styles.empty, { color: C.textMuted }]}>Nessun invito inviato.</Text>
      ) : (
        invitesSent.map((item, idx) => {
          const dest = item.invitato_email || item.email_invitata_norm || item.invitato_user_id || '—';
          const nome = item.invitato_nome ? ` (${item.invitato_nome})` : '';
          return (
            <View key={item.invito_id || `s-${idx}`} style={[styles.card, { borderColor: C.border }]}>
              <Text style={[styles.rowTitle, { color: C.text }]}>
                Invitato: {dest}{nome}
              </Text>
              <Text style={[styles.rowMeta, { color: C.textMuted }]}>
                Stato invito: {item.stato || '—'} · Canale: {item.canale || '—'} · Codice: {item.codice_referral || '—'}
              </Text>
              <Text style={[styles.rowMeta, { color: C.textMuted }]}>
                Creato: {dataLeggibile(item.creato_il)}
                {item.registrato_il ? ` · Registrato: ${dataLeggibile(item.registrato_il)}` : ''}
                {!item.registrato_il && item.scade_il ? ` · Scadenza: ${dataLeggibile(item.scade_il)}` : ''}
              </Text>
              <Text
                style={[
                  styles.outcome,
                  { color: item.referral_accreditato ? '#047857' : item.referral_esito ? '#b45309' : C.textMuted },
                ]}
              >
                {describeReferralOutcome(item)}
              </Text>
            </View>
          );
        })
      )}

      <Text style={[styles.groupTitle, { color: C.text }]}>Inviti ricevuti ({invitesReceived.length})</Text>
      {invitesReceived.length === 0 ? (
        <Text style={[styles.empty, { color: C.textMuted }]}>Nessun invito ricevuto.</Text>
      ) : (
        invitesReceived.map((item, idx) => {
          const inviter = item.invitante_email || item.invitante_user_id || '—';
          const nome = item.invitante_nome ? ` (${item.invitante_nome})` : '';
          return (
            <View key={item.invito_id || `r-${idx}`} style={[styles.card, { borderColor: C.border }]}>
              <Text style={[styles.rowTitle, { color: C.text }]}>
                Invitato da: {inviter}{nome}
              </Text>
              <Text style={[styles.rowMeta, { color: C.textMuted }]}>
                Stato invito: {item.stato || '—'} · Canale: {item.canale || '—'} · Codice: {item.codice_referral || '—'}
              </Text>
              <Text style={[styles.rowMeta, { color: C.textMuted }]}>
                Creato: {dataLeggibile(item.creato_il)}
                {item.registrato_il ? ` · Registrato: ${dataLeggibile(item.registrato_il)}` : ''}
              </Text>
              <Text
                style={[
                  styles.outcome,
                  { color: item.referral_accreditato ? '#047857' : item.referral_esito ? '#b45309' : C.textMuted },
                ]}
              >
                {describeReferralOutcome(item)}
              </Text>
            </View>
          );
        })
      )}

      <Text style={[styles.groupTitle, { color: C.text }]}>
        Accrediti referral ({referralCreditsSent.length} generati · {referralCreditsReceived.length} ricevuti)
      </Text>
      {totalCredits === 0 ? (
        <Text style={[styles.empty, { color: C.textMuted }]}>Nessun accredito referral registrato.</Text>
      ) : (
        <>
          {referralCreditsSent.map((c, idx) => (
            <Text key={`cs-${idx}`} style={[styles.rowMeta, { color: C.text }]}>
              Accredito generato · Invitato: {c.invitato_email || c.invitato_user_id} · Codice: {c.codice} · {dataLeggibile(c.creato_il)}
            </Text>
          ))}
          {referralCreditsReceived.map((c, idx) => (
            <Text key={`cr-${idx}`} style={[styles.rowMeta, { color: C.text }]}>
              Accredito ricevuto · Invitante: {c.invitante_email || c.invitante_user_id} · Codice: {c.codice} · {dataLeggibile(c.creato_il)}
            </Text>
          ))}
        </>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: 7, paddingVertical: 12 },
  heading: { fontSize: 15, fontWeight: '800', color: '#174a70', marginBottom: 2 },
  subMeta: { fontSize: 12, lineHeight: 17 },
  groupTitle: { fontSize: 13, fontWeight: '700', marginTop: 4 },
  empty: { fontSize: 12, fontStyle: 'italic' },
  card: { borderWidth: 1, borderRadius: 10, padding: 10, gap: 3 },
  rowTitle: { fontSize: 13, fontWeight: '700' },
  rowMeta: { fontSize: 12, lineHeight: 17 },
  outcome: { fontSize: 12, fontWeight: '700', lineHeight: 17 },
});
