import { expect, test, type Page, type Route } from '@playwright/test';

const CORS_HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET,POST,PUT,PATCH,DELETE,OPTIONS',
  'Access-Control-Allow-Headers': '*',
};

async function fulfillJson(route: Route, body: unknown, status = 200) {
  if (route.request().method() === 'OPTIONS') {
    await route.fulfill({ status: 204, headers: CORS_HEADERS });
    return;
  }
  await route.fulfill({
    status,
    contentType: 'application/json',
    headers: CORS_HEADERS,
    body: JSON.stringify(body),
  });
}

async function assertNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2,
  );
  expect(overflow).toBe(false);
}

async function setupFase2Mocks(
  page: Page,
  opts: { piano: 'base' | 'pro'; deleteStatus?: number },
) {
  const piano = opts.piano;
  const userId = piano === 'base' ? 'u-base-e2e' : 'u-pro-e2e';
  const duelsList: any[] = [];
  let deleteCalls = 0;

  await page.addInitScript(() => {
    window.localStorage.setItem('@civis_auth_token', 'mock-e2e-jwt-token');
  });

  await page.route('**/*', async (route) => {
    const url = route.request().url();
    if (!url.startsWith('http://127.0.0.1:8000') && !url.startsWith('http://localhost:8000')) {
      await route.continue();
      return;
    }
    if (route.request().method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: CORS_HEADERS });
      return;
    }
    const pathname = new URL(url).pathname;
    const method = route.request().method();

    if (pathname === '/health') return fulfillJson(route, { status: 'ok', ocrAvailable: false });
    if (pathname === '/auth/config') {
      return fulfillJson(route, {
        auth_required: true,
        supabase_url: 'https://e2e.supabase.local',
        supabase_anon_key: 'anon-e2e',
      });
    }
    if (pathname === '/me' || pathname === '/account/me') {
      if (method === 'DELETE') {
        deleteCalls += 1;
        if (opts.deleteStatus && opts.deleteStatus >= 400) {
          return fulfillJson(
            route,
            { detail: { code: 'ACCOUNT_DELETE_AUTH_FAILED', message: 'Impossibile completare eliminazione su Supabase Auth. Riprova.' } },
            opts.deleteStatus,
          );
        }
        return route.fulfill({ status: 204, headers: CORS_HEADERS });
      }
      return fulfillJson(route, {
        user_id: userId,
        email: `${piano}@medulla.test`,
        nome_visualizzato: piano === 'base' ? 'Utente Base E2E' : 'Utente Pro E2E',
        piano_effettivo: piano,
        is_admin: false,
        limite_base: piano === 'base' ? 1 : 2,
        corsi_extra_referral: 0,
        limite_effettivo: piano === 'base' ? 1 : 2,
        corsi_usati: 0,
        auth_required: true,
        permessi: {
          mappa_concettuale: piano !== 'base',
          ripasso_dinamico_sfida: false,
          ripetizione_voce: false,
          duelli_creazione: piano !== 'base',
          quiz_illimitati: piano !== 'base',
          pubblicita: piano === 'base',
          documento_completo: piano !== 'base',
        },
      });
    }
    if (pathname === '/account/courses') {
      return fulfillJson(route, {
        courses: [
          {
            extractionId: 'b'.repeat(32),
            title: 'Corso Sicurezza 2026',
            status: 'published',
            createdAt: '2026-12-29T10:00:00Z',
            updatedAt: '2026-12-29T10:00:00Z',
            modulesCount: 2,
            questionsCount: 10,
            rigenerazioniUsate: 0,
            maxRigenerazioni: 3,
            rigenerazioniRimanenti: 3,
          },
        ],
      });
    }
    if (pathname === '/vouchers/me' || pathname === '/account/vouchers') return fulfillJson(route, { vouchers: [] });
    if (pathname === '/referral/me') {
      return fulfillJson(route, {
        codice: 'REF-E2E',
        registrazioni_accreditate: 0,
        registrazioni_non_accreditate: 0,
        corsi_extra_guadagnati: 0,
        tetto_corsi_extra: 5,
        ultime_registrazioni: [],
      });
    }
    if (pathname === '/duels' && method === 'GET') {
      return fulfillJson(route, { duelli: duelsList, totale: duelsList.length });
    }
    if (pathname === '/duels' && method === 'POST') {
      duelsList.unshift({
        duello_id: 'duel-pro-1',
        stato: 'in_attesa',
        titolo_corso: 'Corso Sicurezza 2026',
        n_domande: 5,
        scade_il: '2027-01-02T10:00:00Z',
        ruolo: 'creatore',
        la_mia_giocata: 'non_iniziata',
        giocata_altro: null,
        codice_invito: 'DUE-PRO99900',
        avversario_nome: null,
        creatore_nome: 'Utente Pro E2E',
      });
      return fulfillJson(
        route,
        { duello_id: 'duel-pro-1', codice_invito: 'DUE-PRO99900', scade_il: '2027-01-02T10:00:00Z' },
        201,
      );
    }
    if (pathname === '/duels/invite/DUE-55443322' && method === 'GET') {
      return fulfillJson(route, {
        duello_id: 'duel-base-1',
        titolo_corso: 'Corso Sicurezza 2026',
        n_domande: 1,
        creatore_nome: 'Marco Pro',
        scade_il: '2027-01-02T10:00:00Z',
        stato: 'in_attesa',
      });
    }
    if (pathname === '/duels/duel-base-1/accept' && method === 'POST') {
      duelsList.splice(0, duelsList.length, {
        duello_id: 'duel-base-1',
        stato: 'aperto',
        titolo_corso: 'Corso Sicurezza 2026',
        n_domande: 1,
        scade_il: '2027-01-02T10:00:00Z',
        ruolo: 'avversario',
        la_mia_giocata: 'non_iniziata',
        giocata_altro: 'consegnata',
        codice_invito: null,
        avversario_nome: 'Utente Base E2E',
        creatore_nome: 'Marco Pro',
      });
      return fulfillJson(route, duelsList[0]);
    }
    if (pathname === '/duels/duel-base-1/start' && method === 'POST') {
      return fulfillJson(route, {
        domande: [
          {
            domanda_id: 'q-e2e-1',
            testo: 'Qual è la priorità in caso di emergenza?',
            opzioni: ['Sicurezza delle persone', 'Spegnere le luci'],
          },
        ],
        tempo_max_giocata_s: 900,
        iniziata_il: '2026-12-30T10:00:00Z',
      });
    }
    if (pathname === '/duels/duel-base-1/submit' && method === 'POST') {
      duelsList.splice(0, duelsList.length, {
        duello_id: 'duel-base-1',
        stato: 'completato',
        titolo_corso: 'Corso Sicurezza 2026',
        n_domande: 1,
        scade_il: '2027-01-02T10:00:00Z',
        ruolo: 'avversario',
        la_mia_giocata: 'consegnata',
        giocata_altro: 'consegnata',
        codice_invito: null,
        avversario_nome: 'Utente Base E2E',
        creatore_nome: 'Marco Pro',
      });
      return fulfillJson(route, { corrette: 1, tempo_totale_ms: 4200, duello_chiuso: true });
    }
    if (pathname === '/duels/duel-base-1/result' && method === 'GET') {
      return fulfillJson(route, {
        stato: 'completato',
        esito: {
          vincitore_id: userId,
          motivo: 'PUNTEGGIO',
          punteggi: {
            'u-pro-e2e': { corrette: 0, tempo_totale_ms: 9000 },
            [userId]: { corrette: 1, tempo_totale_ms: 4200 },
          },
        },
        soluzioni: [{ domanda_id: 'q-e2e-1', corretta: 0, spiegazione: 'Le persone hanno sempre la priorità.' }],
      });
    }
    if (pathname === '/generation/config' || pathname === '/settings/ai' || pathname === '/settings') {
      return fulfillJson(route, { configured: true, available: true, activeProvider: 'groq', activeModel: 'openai/gpt-oss-20b', providers: [] });
    }
    return fulfillJson(route, {});
  });

  return { getDeleteCalls: () => deleteCalls };
}

test.describe('Fase 2 Claude — Duelli (2.1) e Eliminazione account (2.5) su desktop & mobile', () => {
  test('2.1 Base: inserisce codice invito, accetta, gioca e vede il risultato reale senza overflow', async ({ page }) => {
    await setupFase2Mocks(page, { piano: 'base' });
    await page.goto('/');
    await page.getByRole('button', { name: 'Profilo' }).click();
    await page.getByRole('tab', { name: 'Scheda Duelli Pro' }).click();

    await expect(page.getByRole('button', { name: 'Inserisci un codice duello per unirti' })).toBeVisible();
    await assertNoHorizontalOverflow(page);

    await page.getByRole('button', { name: 'Inserisci un codice duello per unirti' }).click();
    await page.getByLabel('Codice invito duello').fill('DUE-55443322');
    await page.getByRole('button', { name: 'Cerca invito duello' }).click();
    await expect(page.getByText('Corso Sicurezza 2026')).toBeVisible();

    await page.getByRole('button', { name: 'Accetta sfida ed entra nel duello' }).click();
    await page.getByRole('button', { name: 'Apri duello su Corso Sicurezza 2026' }).click();
    await expect(page.getByText('Qual è la priorità in caso di emergenza?')).toBeVisible();

    await page.getByText('Sicurezza delle persone').click();
    await page.getByRole('button', { name: 'Consegna Prova' }).click();

    await expect(page.getByText(/Vittoria|Hai vinto/i)).toBeVisible();
    await assertNoHorizontalOverflow(page);
  });

  test('2.1 Pro: apre Crea un duello con corsi reali e mantiene aperto il codice copiabile DUE-PRO99900', async ({ page }) => {
    await setupFase2Mocks(page, { piano: 'pro' });
    await page.goto('/');
    await page.getByRole('button', { name: 'Profilo' }).click();
    await page.getByRole('tab', { name: 'Scheda Duelli Pro' }).click();

    await page.getByRole('button', { name: 'Crea una nuova sfida duello' }).click();
    await expect(page.getByText('Corso Sicurezza 2026')).toBeVisible();
    await page.getByRole('button', { name: 'Crea e invita' }).click();

    await expect(page.getByText('DUE-PRO99900')).toBeVisible();
    await assertNoHorizontalOverflow(page);
  });

  test('2.5 Eliminazione account: testo aggiornato e su HTTP 502 mostra errore reale senza mascherarlo', async ({ page }) => {
    const tracker = await setupFase2Mocks(page, { piano: 'base', deleteStatus: 502 });
    await page.goto('/');
    await page.getByRole('button', { name: 'Profilo' }).click();

    await page.getByRole('button', { name: 'Elimina account' }).click();
    await expect(page.getByText(/non possono essere eliminate da questa app/i)).toHaveCount(0);
    await expect(page.getByText(/pseudonimizzata solo i dati strettamente necessari/i)).toBeVisible();

    await page.getByLabel('Digita ELIMINA per confermare eliminazione').fill('ELIMINA');
    await page.getByRole('button', { name: 'Conferma eliminazione definitiva' }).click();

    await expect(page.getByText(/Impossibile completare eliminazione su Supabase Auth/i)).toBeVisible();
    expect(tracker.getDeleteCalls()).toBe(1);
    await assertNoHorizontalOverflow(page);
  });
});
