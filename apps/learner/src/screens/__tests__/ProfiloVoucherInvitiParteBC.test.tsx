import React from 'react';
import { beforeEach, describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Linking, Text, TextInput, TouchableOpacity } from 'react-native';

import { ProfileNetworkScreen } from '../ProfileNetworkScreen';
import { AuthConfigProvider } from '../../state/AuthConfigContext';
import { VouchersCard } from '../../components/account/VouchersCard';
import { ReferralCard } from '../../components/referral/ReferralCard';
import {
  buildInviteMessage,
  buildReferralShareUrl,
  buildWhatsAppShareUrl,
  DEFAULT_MEDULLA_PUBLIC_URL,
  sanitizeInviterName,
} from '../../api/referral';
import { buildAuthRedirectUrl } from '../../api/accountRecovery';
import { extractInviteParamsFromSearch } from '../../state/inviteParams';

const mockGetAuthToken = jest.fn<() => Promise<string | null>>();
const mockGetMe = jest.fn<() => Promise<any>>();
const mockSignOut = jest.fn<() => Promise<void>>();
const mockDeleteAccount = jest.fn<() => Promise<void>>();
const mockGetReferralMe = jest.fn<() => Promise<any>>();
const mockPrepareWhatsAppInvite = jest.fn<() => Promise<any>>();
const mockSendEmailInvite = jest.fn<(email: string) => Promise<any>>();
const mockGetDuels = jest.fn<() => Promise<any[]>>();
const mockGetMyVouchers = jest.fn<() => Promise<any[]>>();

jest.mock('../../api/account', () => ({
  getAuthToken: () => mockGetAuthToken(),
  getMe: () => mockGetMe(),
  patchMe: jest.fn(() => Promise.resolve()),
  signOut: () => mockSignOut(),
  deleteAccount: () => mockDeleteAccount(),
  signInWithEmail: jest.fn(),
  signUpWithEmail: jest.fn(),
  requestPasswordReset: jest.fn(),
}));

jest.mock('../../api/referral', () => {
  const actual = jest.requireActual('../../api/referral') as Record<string, unknown>;
  return {
    ...actual,
    getReferralMe: () => mockGetReferralMe(),
    prepareWhatsAppInvite: () => mockPrepareWhatsAppInvite(),
    sendEmailInvite: (email: string) => mockSendEmailInvite(email),
  };
});

jest.mock('../../api/duels', () => ({
  getDuels: () => mockGetDuels(),
}));

jest.mock('../../api/vouchers', () => ({
  getMyVouchers: () => mockGetMyVouchers(),
  redeemVoucher: jest.fn(),
  giftVoucher: jest.fn(),
}));

function readText(r: ReactTestRenderer.ReactTestRenderer): string {
  return r.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

const sampleUser = {
  user_id: 'u-ultra-1',
  email: 'marco@example.com',
  nome_visualizzato: 'Marco',
  piano: 'ultra',
  piano_effettivo: 'ultra',
  stato_abbonamento: 'attivo',
  scadenza_abbonamento: null,
  corsi_extra_referral: 1,
  is_admin: false,
  auth_required: true,
  creato_il: '2026-12-01T10:00:00Z',
};

const sampleVoucher = {
  voucher_id: 'v-1',
  codice: 'VCH-ABCD1234',
  proprietario_user_id: 'u-ultra-1',
  beneficiario_user_id: null,
  origine_transaction_id: 'tx_1',
  modalita_uso: null,
  valore_centesimi: 500,
  sconto_percentuale: 0,
  stato: 'attivo' as const,
  scade_il: null,
  creato_il: '2026-12-20T10:00:00Z',
  trasferito_il: null,
  riscattato_il: null,
  revocato_il: null,
};

describe('Parte B e Parte C: Profilo, Voucher e Inviti guidati', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockGetAuthToken.mockResolvedValue('tok-valid');
    mockGetMe.mockResolvedValue(sampleUser);
    mockSignOut.mockResolvedValue(undefined);
    mockDeleteAccount.mockResolvedValue(undefined);
    mockGetReferralMe.mockResolvedValue({
      codice: 'REF-12345678',
      registrazioni_accreditate: 1,
      registrazioni_non_accreditate: 0,
      corsi_extra_guadagnati: 1,
      tetto_corsi_extra: 5,
      ultime_registrazioni: [],
    });
    mockGetDuels.mockResolvedValue([]);
    mockGetMyVouchers.mockResolvedValue([sampleVoucher]);
  });

  test('Parte B: VouchersCard ha titolo e copia esatti e non mostra 5,00 €', () => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <VouchersCard vouchers={[sampleVoucher]} onUpdated={async () => {}} />,
      );
    });
    const txt = readText(r);
    expect(txt).toContain('I tuoi voucher');
    expect(txt).toContain(
      'Sei un utente Ultra? Invita un tuo amico e hai un voucher che puoi utilizzare o regalare',
    );
    expect(txt).not.toContain('Ogni amico invitato che acquista Pro genera un voucher sconto.');
    expect(txt).not.toContain('5,00 €');
    expect(txt).not.toContain('5,00€');
  });

  test('Parte B: Profilo autenticato mostra I tuoi voucher prima di Elimina account (unico)', async () => {
    let r!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      r = ReactTestRenderer.create(
        <AuthConfigProvider authRequired ocrAvailable ocrAutoDefault={false}>
          <ProfileNetworkScreen initialTab="profile" />
        </AuthConfigProvider>,
      );
      await Promise.resolve();
    });
    const txt = readText(r);
    const idxVoucher = txt.indexOf('I tuoi voucher');
    const idxDelete = txt.indexOf('Elimina account');
    expect(idxVoucher).toBeGreaterThan(-1);
    expect(idxDelete).toBeGreaterThan(idxVoucher);
    expect(txt.match(/Elimina account/g)?.length).toBe(1);
    expect(txt).not.toContain('5,00 €');
  });

  test('Parte B: utente non autenticato non vede ne voucher ne elimina account', async () => {
    mockGetAuthToken.mockResolvedValue(null);
    let r!: ReactTestRenderer.ReactTestRenderer;
    await act(async () => {
      r = ReactTestRenderer.create(
        <AuthConfigProvider authRequired ocrAvailable ocrAutoDefault={false}>
          <ProfileNetworkScreen initialTab="profile" />
        </AuthConfigProvider>,
      );
      await Promise.resolve();
    });
    const txt = readText(r);
    expect(txt).not.toContain('I tuoi voucher');
    expect(txt).not.toContain('Elimina account');
  });

  test('Parte C: URL Medulla (no civis.app), messaggio verbatim e parametri invito', () => {
    const shareUrl = buildReferralShareUrl('REF-ABC12345', 'tok_xyz');
    expect(shareUrl.startsWith(DEFAULT_MEDULLA_PUBLIC_URL)).toBe(true);
    expect(shareUrl).not.toContain('civis.app');
    expect(shareUrl).toContain('ref=REF-ABC12345');
    expect(shareUrl).toContain('invite=tok_xyz');

    expect(sanitizeInviterName('user@mail.it')).toBe('Un tuo amico');
    const msg = buildInviteMessage('Marco', shareUrl);
    expect(msg).toBe(
      `Marco ti invita a iscriverti a Medulla. Ecco un voucher da 5 euro per te\n\n${shareUrl}`,
    );

    const waUrl = buildWhatsAppShareUrl(msg);
    expect(waUrl.startsWith('https://wa.me/?text=')).toBe(true);
    expect(decodeURIComponent(waUrl.split('text=')[1])).toBe(msg);

    expect(extractInviteParamsFromSearch('?ref=REF-11112222&invite=abc12345')).toEqual({
      referralCode: 'REF-11112222',
      inviteToken: 'abc12345',
    });
    expect(buildAuthRedirectUrl('https://proj.supabase.co', '/auth/v1/signup')).toContain(
      'https://proj.supabase.co/auth/v1/signup',
    );
  });

  test('Parte C: modale scelta canale apre WhatsApp con contratto reale ed esegue invio Email + dedup', async () => {
    const openUrlSpy = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    const expectedLink = `${DEFAULT_MEDULLA_PUBLIC_URL}?ref=REF-12345678&invite=waTok123`;
    const expectedMsg = `Marco ti invita a iscriverti a Medulla. Ecco un voucher da 5 euro per te\n\n${expectedLink}`;
    mockPrepareWhatsAppInvite.mockResolvedValue({
      invito_id: 'inv-wa-1',
      codice: 'REF-12345678',
      invite_token: 'waTok123',
      link: expectedLink,
      messaggio: expectedMsg,
      canale: 'whatsapp',
      stato: 'prepared',
    });
    mockSendEmailInvite
      .mockResolvedValueOnce({
        invito_id: 'inv-em-1',
        stato: 'pending',
        email_stato: 'sent',
        duplicato: false,
      })
      .mockResolvedValueOnce({
        invito_id: 'inv-em-1',
        stato: 'pending',
        email_stato: 'sent',
        duplicato: true,
      });

    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(
        <ReferralCard
          inviterName="Marco"
          stato={{
            codice: 'REF-12345678',
            registrazioni_accreditate: 0,
            registrazioni_non_accreditate: 0,
            corsi_extra_guadagnati: 0,
            tetto_corsi_extra: 5,
            ultime_registrazioni: [],
          }}
          onOpenRedeemModal={jest.fn()}
        />,
      );
    });

    // Click su "Condividi il tuo invito"
    const shareBtn = r.root.findByProps({ accessibilityLabel: 'Condividi link invito' });
    act(() => {
      shareBtn.props.onPress();
    });
    expect(readText(r)).toContain('Scegli come inviare l’invito');

    // Click su WhatsApp
    const waBtn = r.root.findByProps({ accessibilityLabel: 'Invia invito con WhatsApp' });
    await act(async () => {
      await waBtn.props.onPress();
    });
    expect(mockPrepareWhatsAppInvite).toHaveBeenCalledTimes(1);
    expect(openUrlSpy).toHaveBeenCalledTimes(1);
    const openedUrl = String(openUrlSpy.mock.calls[0][0]);
    expect(openedUrl.startsWith('https://wa.me/?text=')).toBe(true);
    const decodedText = decodeURIComponent(openedUrl.split('text=')[1]);
    expect(decodedText).toBe(expectedMsg);
    expect(decodedText).toContain('ref=REF-12345678');
    expect(decodedText).toContain('invite=waTok123');
    expect(decodedText).not.toContain('undefined');
    expect(decodedText).not.toContain('null');
    expect(decodedText).not.toContain('civis.app');
    const txtAfterWa = readText(r);
    expect(txtAfterWa).toContain('Si apre WhatsApp: scegli il contatto e conferma l’invio');
    expect(txtAfterWa).not.toContain('Invito WhatsApp inviato');

    // Click su Email -> primo invio riuscito
    const emailChannelBtn = r.root.findByProps({ accessibilityLabel: 'Invia invito con Email' });
    act(() => {
      emailChannelBtn.props.onPress();
    });
    const input = r.root.findByType(TextInput);
    act(() => {
      input.props.onChangeText('amico@example.com');
    });
    const sendBtn = r.root.findAllByType(TouchableOpacity).find(
      (btn) => btn.props.accessibilityLabel === 'Invia invito email',
    );
    expect(sendBtn).toBeDefined();
    await act(async () => {
      await sendBtn!.props.onPress();
    });
    expect(mockSendEmailInvite).toHaveBeenCalledWith('amico@example.com');
    expect(readText(r)).toContain('Invito email inviato con successo.');

    // Secondo invio allo stesso indirizzo (duplicato=true) -> messaggio distinto, non ingannevole
    act(() => {
      input.props.onChangeText('amico@example.com');
    });
    await act(async () => {
      await sendBtn!.props.onPress();
    });
    const txtAfterDup = readText(r);
    expect(txtAfterDup).toContain('Invito già inviato a questo indirizzo.');
    expect(txtAfterDup).not.toContain('Invito email inviato con successo.');

    openUrlSpy.mockRestore();
  });
});
