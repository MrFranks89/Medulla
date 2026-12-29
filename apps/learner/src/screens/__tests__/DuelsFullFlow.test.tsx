import React from 'react';
import { afterEach, beforeEach, describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, TextInput, TouchableOpacity } from 'react-native';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { AuthConfigProvider } from '../../state/AuthConfigContext';
import { ProfileNetworkScreen } from '../ProfileNetworkScreen';
import {
  CreateDuelModal,
  DuelInvitePreviewModal,
  DuelPlayModal,
  DuelResultModal,
} from '../../components/duels';
import { getDuels } from '../../api/duels';
import { setAuthToken } from '../../api/account';

function readAllText(renderer: ReactTestRenderer.ReactTestRenderer): string {
  return renderer.root
    .findAllByType(Text)
    .map((t) => [t.props.children].flat().join(''))
    .join(' ');
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

function jsonResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response;
}

describe('Punto 2.1: Duelli collegati end-to-end (HTTP reale mockato a livello fetch)', () => {
  const originalFetch = global.fetch;

  beforeEach(async () => {
    jest.clearAllMocks();
    await setAuthToken('jwt-duels-test');
  });

  afterEach(async () => {
    global.fetch = originalFetch;
    await setAuthToken(null);
  });

  it('getDuels legge la chiave reale { duelli, totale } restituita dal backend FastAPI', async () => {
    global.fetch = jest.fn(async () =>
      jsonResponse({
        duelli: [
          {
            duello_id: 'd-real-1',
            stato: 'in_attesa',
            titolo_corso: 'Diritto Civile',
            n_domande: 5,
            scade_il: '2026-12-31T12:00:00Z',
            ruolo: 'creatore',
            la_mia_giocata: 'non_iniziata',
            giocata_altro: null,
            codice_invito: 'DUE-AABBCCDD',
            avversario_nome: null,
            creatore_nome: 'Marco',
          },
        ],
        totale: 1,
      }),
    ) as unknown as typeof global.fetch;

    const list = await getDuels();
    expect(list).toHaveLength(1);
    expect(list[0].duello_id).toBe('d-real-1');
  });

  it('Pro crea duello dai propri corsi reali (mai courses=[]) e il codice invito resta visibile', async () => {
    const fetchCalls: Array<{ url: string; method: string; body?: string }> = [];
    const createdDuels: unknown[] = [];

    global.fetch = jest.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method || 'GET').toUpperCase();
      fetchCalls.push({ url, method, body: typeof init?.body === 'string' ? init.body : undefined });

      if (url.endsWith('/me')) {
        return jsonResponse({
          user_id: 'u-pro-1',
          email: 'pro@medulla.test',
          nome_visualizzato: 'Marco Pro',
          piano_effettivo: 'pro',
          limite_base: 2,
          corsi_extra_referral: 0,
          limite_effettivo: 2,
          corsi_usati: 1,
          auth_required: true,
        });
      }
      if (url.endsWith('/account/courses')) {
        return jsonResponse({
          courses: [
            {
              extractionId: 'ext-diritto-1',
              title: 'Diritto Pubblico',
              status: 'published',
              createdAt: '2026-12-29T10:00:00Z',
              updatedAt: '2026-12-29T10:00:00Z',
              modulesCount: 3,
              questionsCount: 18,
              rigenerazioniUsate: 0,
              maxRigenerazioni: 3,
              rigenerazioniRimanenti: 3,
            },
          ],
        });
      }
      if (url.endsWith('/duels') && method === 'POST') {
        createdDuels.push({
          duello_id: 'd-new-1',
          stato: 'in_attesa',
          titolo_corso: 'Diritto Pubblico',
          n_domande: 10,
          scade_il: '2027-01-02T12:00:00Z',
          ruolo: 'creatore',
          la_mia_giocata: 'non_iniziata',
          giocata_altro: null,
          codice_invito: 'DUE-99887766',
          avversario_nome: null,
          creatore_nome: 'Marco Pro',
        });
        return jsonResponse(
          {
            duello_id: 'd-new-1',
            codice_invito: 'DUE-99887766',
            scade_il: '2027-01-02T12:00:00Z',
          },
          201,
        );
      }
      if (url.endsWith('/duels') && method === 'GET') {
        return jsonResponse({ duelli: createdDuels, totale: createdDuels.length });
      }
      if (url.endsWith('/duels/d-new-1/cancel') && method === 'POST') {
        createdDuels.length = 0;
        return jsonResponse({ ok: true });
      }
      if (url.endsWith('/referral/me')) return jsonResponse({ codice: 'REF-PRO00001', registrazioni_accreditate: 0, registrazioni_non_accreditate: 0, corsi_extra_guadagnati: 0, tetto_corsi_extra: 5, ultime_registrazioni: [] });
      if (url.endsWith('/vouchers/me')) return jsonResponse({ vouchers: [] });
      return jsonResponse({});
    }) as unknown as typeof global.fetch;

    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={true}>
            <ProfileNetworkScreen initialTab="duels" />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    await flush();
    await flush();

    // Apri modale creazione sfida
    const newBtn = renderer.root.findByProps({ accessibilityLabel: 'Crea una nuova sfida duello' });
    await act(async () => {
      newBtn.props.onPress();
    });
    await flush();

    // La finestra di creazione DEVE ricevere il corso reale dell'utente (non [])
    const createModal = renderer.root.findByType(CreateDuelModal);
    expect(createModal.props.visible).toBe(true);
    expect(createModal.props.courses).toEqual([
      { extraction_id: 'ext-diritto-1', title: 'Diritto Pubblico', questionCount: 18 },
    ]);

    // Crea il duello: invia POST /duels con extraction_id reale
    const submitCreate = createModal.findAllByProps({ accessibilityRole: 'button' }).find((b) => {
      const c = b.props.children;
      return c?.props?.children === 'Crea e invita' || c === 'Crea e invita';
    });
    expect(submitCreate).toBeTruthy();
    await act(async () => {
      await submitCreate!.props.onPress();
    });
    await flush();

    const postDuel = fetchCalls.find((c) => c.url.endsWith('/duels') && c.method === 'POST');
    expect(postDuel).toBeTruthy();
    expect(JSON.parse(postDuel!.body || '{}')).toEqual({
      extraction_id: 'ext-diritto-1',
      n_domande: 10,
    });

    // Il codice invito DEVE restare visibile nella modale (non chiusa subito!)
    expect(renderer.root.findByType(CreateDuelModal).props.visible).toBe(true);
    expect(readAllText(renderer)).toContain('DUE-99887766');

    // Chiudi la modale e annulla la sfida in attesa
    const closeCreate = renderer.root.findByProps({ accessibilityLabel: 'Chiudi modale creazione duello' });
    await act(async () => {
      closeCreate.props.onPress();
    });
    await flush();

    const cancelBtn = renderer.root.findByProps({ accessibilityLabel: 'Annulla sfida su Diritto Pubblico' });
    await act(async () => {
      await cancelBtn.props.onPress();
    });
    await flush();

    expect(fetchCalls.some((c) => c.url.endsWith('/duels/d-new-1/cancel') && c.method === 'POST')).toBe(true);
    act(() => renderer.unmount());
  });

  it('utente Base inserisce codice invito, accetta, gioca, consegna risposte reali e vede risultato reale', async () => {
    const fetchCalls: Array<{ url: string; method: string; body?: string }> = [];
    let accepted = false;
    let submitted = false;

    global.fetch = jest.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method || 'GET').toUpperCase();
      fetchCalls.push({ url, method, body: typeof init?.body === 'string' ? init.body : undefined });

      if (url.endsWith('/me')) {
        return jsonResponse({
          user_id: 'u-base-2',
          email: 'base2@medulla.test',
          nome_visualizzato: 'Giulia Base',
          piano_effettivo: 'base',
          limite_base: 1,
          corsi_extra_referral: 0,
          limite_effettivo: 1,
          corsi_usati: 0,
          auth_required: true,
        });
      }
      if (url.endsWith('/account/courses')) return jsonResponse({ courses: [] });
      if (url.endsWith('/duels') && method === 'GET') {
        const list = accepted
          ? [
              {
                duello_id: 'd-join-1',
                stato: submitted ? 'completato' : 'aperto',
                titolo_corso: 'Storia Moderna',
                n_domande: 2,
                scade_il: '2027-01-02T12:00:00Z',
                ruolo: 'avversario',
                la_mia_giocata: submitted ? 'consegnata' : 'non_iniziata',
                giocata_altro: 'consegnata',
                codice_invito: null,
                avversario_nome: 'Giulia Base',
                creatore_nome: 'Marco Pro',
              },
            ]
          : [];
        return jsonResponse({ duelli: list, totale: list.length });
      }
      if (url.endsWith('/duels/invite/DUE-55443322') && method === 'GET') {
        return jsonResponse({
          duello_id: 'd-join-1',
          titolo_corso: 'Storia Moderna',
          n_domande: 2,
          creatore_nome: 'Marco Pro',
          scade_il: '2027-01-02T12:00:00Z',
          stato: 'in_attesa',
        });
      }
      if (url.endsWith('/duels/d-join-1/accept') && method === 'POST') {
        accepted = true;
        return jsonResponse({
          duello_id: 'd-join-1',
          stato: 'aperto',
          titolo_corso: 'Storia Moderna',
          n_domande: 2,
          scade_il: '2027-01-02T12:00:00Z',
          ruolo: 'avversario',
          la_mia_giocata: 'non_iniziata',
          giocata_altro: 'consegnata',
          codice_invito: null,
          avversario_nome: 'Giulia Base',
          creatore_nome: 'Marco Pro',
        });
      }
      if (url.endsWith('/duels/d-join-1/start') && method === 'POST') {
        return jsonResponse({
          domande: [
            { domanda_id: 'q-1', testo: 'Anno scoperta America?', opzioni: ['1492', '1789', '1861'] },
            { domanda_id: 'q-2', testo: 'Capitale Francia?', opzioni: ['Lione', 'Parigi', 'Marsiglia'] },
          ],
          tempo_max_giocata_s: 900,
          iniziata_il: '2026-12-30T00:00:00Z',
        });
      }
      if (url.endsWith('/duels/d-join-1/submit') && method === 'POST') {
        submitted = true;
        return jsonResponse({ corrette: 2, tempo_totale_ms: 8400, duello_chiuso: true });
      }
      if (url.endsWith('/duels/d-join-1/result') && method === 'GET') {
        return jsonResponse({
          stato: 'completato',
          esito: {
            vincitore_id: 'u-base-2',
            motivo: 'PUNTEGGIO',
            punteggi: {
              'u-pro-1': { corrette: 1, tempo_totale_ms: 12000 },
              'u-base-2': { corrette: 2, tempo_totale_ms: 8400 },
            },
          },
          soluzioni: [
            { domanda_id: 'q-1', corretta: 0, spiegazione: '12 ottobre 1492.' },
            { domanda_id: 'q-2', corretta: 1, spiegazione: 'Parigi.' },
          ],
        });
      }
      if (url.endsWith('/referral/me')) return jsonResponse({ codice: 'REF-BASE0002', registrazioni_accreditate: 0, registrazioni_non_accreditate: 0, corsi_extra_guadagnati: 0, tetto_corsi_extra: 5, ultime_registrazioni: [] });
      if (url.endsWith('/vouchers/me')) return jsonResponse({ vouchers: [] });
      return jsonResponse({});
    }) as unknown as typeof global.fetch;

    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <AuthConfigProvider authRequired={true}>
            <ProfileNetworkScreen initialTab="duels" />
          </AuthConfigProvider>
        </ThemeProvider>,
      );
    });
    await flush();
    await flush();

    // Anche il piano Base vede il pulsante per inserire un codice invito!
    const joinBtn = renderer.root.findByProps({ accessibilityLabel: 'Inserisci un codice duello per unirti' });
    await act(async () => {
      joinBtn.props.onPress();
    });
    await flush();

    // Inserisce il codice e cerca l'anteprima
    const inviteModal = renderer.root.findByType(DuelInvitePreviewModal);
    expect(inviteModal.props.visible).toBe(true);
    const codeInput = inviteModal.findByType(TextInput);
    await act(async () => {
      codeInput.props.onChangeText('DUE-55443322');
    });
    const lookupBtn = inviteModal.findByProps({ accessibilityLabel: 'Cerca invito duello' });
    await act(async () => {
      await lookupBtn.props.onPress();
    });
    await flush();

    expect(readAllText(renderer)).toContain('Storia Moderna');
    expect(readAllText(renderer)).toContain('Marco Pro');

    // Accetta la sfida
    const acceptBtn = renderer.root.findByProps({ accessibilityLabel: 'Accetta sfida ed entra nel duello' });
    await act(async () => {
      await acceptBtn.props.onPress();
    });
    await flush();
    await flush();

    expect(fetchCalls.some((c) => c.url.endsWith('/duels/d-join-1/accept') && c.method === 'POST')).toBe(true);

    // Apri il duello accettato -> chiama /start e mostra domanda 1
    const openDuelBtn = renderer.root.findByProps({ accessibilityLabel: 'Apri duello su Storia Moderna' });
    await act(async () => {
      await openDuelBtn.props.onPress();
    });
    await flush();
    await flush();

    expect(fetchCalls.some((c) => c.url.endsWith('/duels/d-join-1/start') && c.method === 'POST')).toBe(true);
    expect(readAllText(renderer)).toContain('Anno scoperta America?');

    // Rispondi a entrambe le domande e consegna -> chiama /submit con le scelte reali
    const playModal = renderer.root.findByType(DuelPlayModal);
    const radios = () =>
      playModal.findAllByType(TouchableOpacity).filter((b) => b.props.accessibilityRole === 'radio');
    act(() => {
      radios()[0].props.onPress();
    });
    act(() => {
      playModal.findByProps({ accessibilityLabel: 'Prossima Domanda' }).props.onPress();
    });
    act(() => {
      radios()[1].props.onPress();
    });
    await act(async () => {
      await playModal.findByProps({ accessibilityLabel: 'Consegna Prova' }).props.onPress();
    });
    await flush();
    await flush();

    const submitCall = fetchCalls.find((c) => c.url.endsWith('/duels/d-join-1/submit') && c.method === 'POST');
    expect(submitCall).toBeTruthy();
    const submittedPayload = JSON.parse(submitCall!.body || '{}');
    expect(submittedPayload.risposte).toHaveLength(2);
    expect(submittedPayload.risposte[0]).toMatchObject({ domanda_id: 'q-1', scelta: 0 });
    expect(submittedPayload.risposte[1]).toMatchObject({ domanda_id: 'q-2', scelta: 1 });

    // Risultato reale caricato automaticamente da /result con vittoria corretta dell'utente Base
    expect(fetchCalls.some((c) => c.url.endsWith('/duels/d-join-1/result') && c.method === 'GET')).toBe(true);
    const resultModal = renderer.root.findByType(DuelResultModal);
    expect(resultModal.props.visible).toBe(true);
    const resText = readAllText(renderer);
    expect(resText).toContain('Hai vinto il duello!');
    expect(resText).toContain('12 ottobre 1492.');
    act(() => renderer.unmount());
  });
});
