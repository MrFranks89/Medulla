import React from 'react';
import { describe, expect, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text } from 'react-native';

import { AdminUserInvitesSection } from '../AdminUserInvitesSection';

function readText(r: ReactTestRenderer.ReactTestRenderer): string {
  return r.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

describe('AdminUserInvitesSection — Distinzione inviti e accrediti referral', () => {
  test('invito ricevuto registered senza accredito (EMAIL_GIA_REGISTRATA) mostra 1 invito ricevuto e 0 accrediti motivati', () => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AdminUserInvitesSection
          invitesSent={[]}
          invitesReceived={[
            {
              invito_id: 'inv_ea7017ea57ab4aa48880',
              invitante_user_id: '6f42c81e-d531-4db6-8177-e8317c97d460',
              invitato_user_id: '929ba6b4-9f23-4936-a0e3-63aa58760941',
              email_invitata_norm: 'marmoa.jvb@gmail.com',
              codice_referral: 'REF-ULTRA01',
              canale: 'email',
              stato: 'registered',
              creato_il: '2026-12-31T10:00:00+00:00',
              registrato_il: '2026-12-31T10:15:00+00:00',
              invitante_email: 'invitante.ultra@medulla.test',
              invitante_nome: 'Marco Invitante',
              referral_accreditato: false,
              referral_esito: 'EMAIL_GIA_REGISTRATA',
            },
          ]}
          referralCreditsSent={[]}
          referralCreditsReceived={[]}
        />,
      );
    });
    const txt = readText(r);
    expect(txt).toContain('Inviti fatti (0) e ricevuti (1) · Accrediti referral (0)');
    expect(txt).toContain('Invitato da: invitante.ultra@medulla.test (Marco Invitante)');
    expect(txt).toContain('Stato invito: registered');
    expect(txt).toContain('EMAIL_GIA_REGISTRATA');
    expect(txt).toContain('Nessun accredito referral registrato.');
  });

  test('invito registered con accredito + inviti pending/expired/cancelled mostrano inviti e accrediti separatamente', () => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <AdminUserInvitesSection
          invitesSent={[
            {
              invito_id: 'inv_cred_1',
              invitante_user_id: 'u-inv',
              invitato_user_id: 'u-acc',
              email_invitata_norm: 'lucia@medulla.test',
              codice_referral: 'REF-001',
              canale: 'email',
              stato: 'registered',
              creato_il: '2026-12-30T09:00:00+00:00',
              registrato_il: '2026-12-30T09:10:00+00:00',
              invitato_email: 'lucia@medulla.test',
              invitato_nome: 'Lucia',
              referral_accreditato: true,
              referral_esito: 'ACCREDITATO',
              referral_accreditato_il: '2026-12-30T09:10:05+00:00',
            },
            {
              invito_id: 'inv_pend_2',
              invitante_user_id: 'u-inv',
              invitato_user_id: null,
              email_invitata_norm: 'attesa@medulla.test',
              codice_referral: 'REF-001',
              canale: 'email',
              stato: 'pending',
              creato_il: '2026-12-31T12:00:00+00:00',
              scade_il: '2027-01-30T12:00:00+00:00',
              invitato_email: 'attesa@medulla.test',
              referral_accreditato: false,
              referral_esito: null,
            },
            {
              invito_id: 'inv_exp_3',
              invitante_user_id: 'u-inv',
              invitato_user_id: null,
              email_invitata_norm: null,
              codice_referral: 'REF-001',
              canale: 'whatsapp',
              stato: 'expired',
              creato_il: '2026-11-01T08:00:00+00:00',
              referral_accreditato: false,
              referral_esito: null,
            },
          ]}
          invitesReceived={[]}
          referralCreditsSent={[
            {
              invitato_user_id: 'u-acc',
              invitante_user_id: 'u-inv',
              codice: 'REF-001',
              creato_il: '2026-12-30T09:10:05+00:00',
              invitato_email: 'lucia@medulla.test',
            },
          ]}
          referralCreditsReceived={[]}
        />,
      );
    });
    const txt = readText(r);
    expect(txt).toContain('Inviti fatti (3) e ricevuti (0) · Accrediti referral (1)');
    expect(txt).toContain('Invitato: lucia@medulla.test (Lucia)');
    expect(txt).toContain('Accredito referral: accreditato');
    expect(txt).toContain('Stato invito: pending');
    expect(txt).toContain('Accredito referral: in attesa di registrazione');
    expect(txt).toContain('Stato invito: expired');
    expect(txt).toContain('Accredito generato · Invitato: lucia@medulla.test');
  });
});
