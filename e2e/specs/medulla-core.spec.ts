import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * M9: Suite E2E reale desktop (1280x800) & mobile (390x844) con backend, auth, AI, storage,
 * email e pagamenti completamente mockati tramite page.route (zero chiamate verso rete esterna).
 */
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

async function mockApi(
  page: Page,
  opts: { isAdmin?: boolean; piano?: 'base' | 'pro' | 'ultra'; userLabel?: string; savedChunks?: number } = {},
) {
  const piano = opts.piano ?? 'base';
  const isAdmin = opts.isAdmin ?? false;
  const userLabel = opts.userLabel ?? 'Utente A';
  const limiteBase = piano === 'base' ? 1 : piano === 'pro' ? 2 : null;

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

    if (pathname === '/health') {
      await fulfillJson(route, { status: 'ok', ocrAvailable: true });
      return;
    }
    if (pathname === '/auth/config') {
      await fulfillJson(route, { auth_required: true, supabase_url: 'https://e2e.supabase.local', supabase_anon_key: 'anon-e2e' });
      return;
    }
    if (pathname === '/me' || pathname === '/account/me') {
      await fulfillJson(route, {
        user_id: isAdmin ? 'admin-1' : `user-${userLabel}`,
        email: isAdmin ? 'admin@medulla.test' : `${userLabel.toLowerCase().replace(/\s+/g, '')}@medulla.test`,
        nome_visualizzato: userLabel,
        piano_effettivo: piano,
        is_admin: isAdmin,
        limite_base: limiteBase,
        corsi_extra_referral: 0,
        limite_effettivo: limiteBase,
        corsi_usati: 1,
        auth_required: true,
        permessi: {
          mappa_concettuale: piano !== 'base',
          ripasso_dinamico_sfida: piano === 'ultra',
          ripetizione_voce: piano === 'ultra',
          duelli_creazione: piano !== 'base',
          quiz_illimitati: piano !== 'base',
          pubblicita: piano === 'base',
          documento_completo: piano !== 'base',
        },
        quota_mensile: {
          periodo_mese: '2026-12',
          rinnovo_il: '2027-01-01T00:00:00+01:00',
          corsi_usati_mese: 1,
          limite_mensile_base: limiteBase,
          corsi_extra_referral: 0,
          limite_mensile_effettivo: limiteBase,
          corsi_residui_mese: limiteBase === null ? null : Math.max(0, limiteBase - 1),
          materiali_attivi: 1,
          quiz_usati_mese: 0,
          limite_quiz_mensile: piano === 'base' ? 10 : null,
          upload_consuma_corso: piano === 'base',
          cancellazione_non_ripristina_quota: true,
        },
      });
      return;
    }
    if (pathname === '/account/policy') {
      await fulfillJson(route, {
        policy: {
          piano,
          is_admin: isAdmin,
          prezzo_tipo: piano === 'base' ? 'free' : 'paid',
          corsi_al_mese: limiteBase,
          limite_quiz_mensile: piano === 'base' ? 10 : null,
          limite_quiz_confermato: true,
          upload_consuma_corso: piano === 'base',
          soglia_pagine_riduzione: piano === 'base' ? 30 : null,
          percentuale_pagine_oltre_soglia: 50,
          permessi: {
            mappa_concettuale: piano !== 'base',
            ripasso_dinamico_sfida: piano === 'ultra',
            ripetizione_voce: piano === 'ultra',
            duelli_creazione: piano !== 'base',
            quiz_illimitati: piano !== 'base',
            pubblicita: piano === 'base',
            documento_completo: piano !== 'base',
          },
        },
        quota: null,
      });
      return;
    }
    if (pathname === '/funzioni') {
      await fulfillJson(route, { funzioni: [] });
      return;
    }
    if (pathname === '/referral/me') {
      await fulfillJson(route, {
        codice: 'REF-E2E01',
        registrazioni_accreditate: 1,
        registrazioni_non_accreditate: 0,
        corsi_extra_guadagnati: 1,
        tetto_corsi_extra: 5,
        ultime_registrazioni: [],
      });
      return;
    }
    if (pathname === '/account/courses') {
      await fulfillJson(route, {
        courses: [
          {
            extractionId: '2'.repeat(32),
            title: `Manuale_${userLabel}.pdf`,
            status: 'active',
            createdAt: '2026-12-24T10:00:00Z',
            updatedAt: '2026-12-24T10:00:00Z',
            modulesCount: 3,
            questionsCount: 9,
            rigenerazioniUsate: 0,
            maxRigenerazioni: 3,
            rigenerazioniRimanenti: 3,
          },
        ],
      });
      return;
    }
    if (pathname === '/account/materials') {
      await fulfillJson(route, {
        materials: [
          {
            documentId: '1'.repeat(32),
            extractionId: '2'.repeat(32),
            courseId: '3'.repeat(32),
            name: `Manuale_${userLabel}.pdf`,
            kind: 'pdf',
            pageCount: 14,
            status: 'course',
            canDelete: true,
            canReopen: true,
          },
        ],
        total: 1,
        limit: 10,
        offset: 0,
        hasMore: false,
        nextOffset: null,
        quota: null,
      });
      return;
    }
    if (pathname === '/vouchers/me') {
      await fulfillJson(route, {
        vouchers:
          piano === 'ultra'
            ? [
                {
                  voucher_id: 'vch_e2e_1',
                  codice: 'MED-E2E1-E2E2-E2E3',
                  proprietario_user_id: `user-${userLabel}`,
                  beneficiario_user_id: null,
                  origine_transaction_id: 'tx_pro_e2e',
                  modalita_uso: null,
                  origine_etichetta: 'Conversione Pro da invito',
                  prossimo_periodo_suggerito: '2027-01',
                  valore_centesimi: 500,
                  sconto_percentuale: 0,
                  stato: 'attivo',
                  scade_il: null,
                  creato_il: '2026-12-24T10:00:00Z',
                  trasferito_il: null,
                  riscattato_il: null,
                  revocato_il: null,
                  ruolo_utente: 'proprietario',
                  azioni_disponibili: ['ULTRA_NEXT_MONTH_CREDIT', 'TRANSFER_TO_PRO'],
                },
              ]
            : [],
      });
      return;
    }
    if (pathname === '/settings') {
      await fulfillJson(route, { configured: true, activeProvider: 'groq', activeModel: 'openai/gpt-oss-20b', providers: [] });
      return;
    }
    if (pathname === '/generation/config') {
      await fulfillJson(
        route,
        isAdmin
          ? { configured: true, provider: 'groq', missing: [] }
          : { configured: true, available: true },
      );
      return;
    }
    if (pathname.endsWith('/generation-estimate')) {
      await fulfillJson(route, {
        available: true,
        allowed: true,
        chunks: opts.savedChunks ? 22 - opts.savedChunks : 22,
        savedChunks: opts.savedChunks ?? 0,
        totalChunks: 22,
        isLongJob: true,
        ...(isAdmin ? { provider: 'groq', model: 'openai/gpt-oss-20b', maxCalls: 22, maxCostUsd: '0.12' } : {}),
      });
      return;
    }

    await fulfillJson(route, {});
  });
}

test.describe('Medulla E2E essenziali (Desktop & Mobile)', () => {
  test('carica home e sezione I tuoi corsi senza overflow orizzontale e con privacy non-admin', async ({ page }) => {
    await mockApi(page, { isAdmin: false, piano: 'base', userLabel: 'Utente A' });
    await page.goto('/');

    await expect(page.getByText('Dal documento alla conoscenza')).toBeVisible();
    await expect(page.getByText(/Server non raggiungibile/i)).toHaveCount(0);

    await page.getByRole('button', { name: 'I tuoi corsi' }).click();
    await expect(page.getByText('Manuale_Utente A.pdf')).toBeVisible();

    const bodyText = await page.locator('body').innerText();
    expect(bodyText).not.toMatch(/\b(groq|usd|50%)\b/i);

    const hasHorizontalOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2,
    );
    expect(hasHorizontalOverflow).toBe(false);
  });

  test('area Profilo & Rete Ultra mostra I tuoi voucher sopra Elimina account e senza 5,00 € o 50%', async ({ page }) => {
    await mockApi(page, { isAdmin: false, piano: 'ultra', userLabel: 'UltraTester' });
    await page.goto('/');

    await page.getByRole('button', { name: /Profilo & Rete/i }).click();
    await expect(page.getByText('I tuoi voucher')).toBeVisible();
    await expect(
      page.getByText('Sei un utente Ultra? Invita un tuo amico e hai un voucher che puoi utilizzare o regalare'),
    ).toBeVisible();
    await expect(page.getByText('MED-E2E1-E2E2-E2E3')).toBeVisible();

    const text = await page.locator('body').innerText();
    expect(text).not.toContain('50%');
    expect(text).not.toContain('5,00 €');
    expect(text).not.toMatch(/\b(groq|usd)\b/i);
    expect(text.indexOf('I tuoi voucher')).toBeLessThan(text.indexOf('Elimina account'));

    const hasHorizontalOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2,
    );
    expect(hasHorizontalOverflow).toBe(false);
  });

  test('pannello Materiali non espone costi USD, token o provider a utente Pro non-admin', async ({ page }) => {
    await mockApi(page, { isAdmin: false, piano: 'pro', userLabel: 'ProTester' });
    await page.goto('/');

    await expect(page.getByText('Dal documento alla conoscenza')).toBeVisible();
    const bodyText = await page.locator('body').innerText();
    expect(bodyText).not.toMatch(/\b(groq|anthropic|openai|usd|tokens?|50%)\b/i);
  });

  test('invito WhatsApp web: popup sincrono consentito, bloccato ed errore backend', async ({ page }) => {
    await mockApi(page, { isAdmin: false, piano: 'ultra', userLabel: 'Marco' });
    let prepareMode: 'ok' | 'error' = 'ok';
    const expectedLink =
      'https://www.francas.it/provasito/formazione/medulla/app/?ref=REF-E2E01&invite=tokE2E999';
    const expectedMsg = `Marco ti invita a iscriverti a Medulla. Ecco un voucher da 5 euro per te\n\n${expectedLink}`;

    await page.route('**/referral/invites/prepare', async (route) => {
      if (prepareMode === 'error') {
        await route.fulfill({
          status: 500,
          contentType: 'application/json',
          body: JSON.stringify({ detail: { message: 'Errore temporaneo backend invito' } }),
        });
        return;
      }
      await fulfillJson(route, {
        invito_id: 'inv-e2e-1',
        codice: 'REF-E2E01',
        invite_token: 'tokE2E999',
        link: expectedLink,
        messaggio: expectedMsg,
        canale: 'whatsapp',
        stato: 'prepared',
      });
    });

    await page.addInitScript(() => {
      (window as any).__waPopupMode = 'allow';
      (window as any).__waEvents = [];
      (window as any).open = (url?: string) => {
        const mode = (window as any).__waPopupMode;
        if (mode === 'block') {
          (window as any).__waEvents.push({ type: 'blocked', url });
          return null;
        }
        const stub = {
          closed: false,
          opener: window,
          navigatedTo: null as string | null,
          location: {
            replace(nextUrl: string) {
              stub.navigatedTo = nextUrl;
              (window as any).__waEvents.push({ type: 'navigated', url: nextUrl });
            },
          },
          close() {
            stub.closed = true;
            (window as any).__waEvents.push({ type: 'closed' });
          },
        };
        (window as any).__waEvents.push({ type: 'opened', url });
        (window as any).__lastPopup = stub;
        return stub;
      };
    });

    await page.goto('/');
    await page.getByRole('button', { name: /Profilo & Rete/i }).click();
    await page.getByRole('tab', { name: /Scheda Invita Amici/i }).click();
    await page.getByRole('button', { name: /Condividi link invito/i }).click();
    await expect(page.getByText('Scegli come inviare l’invito')).toBeVisible();

    // 1. Popup consentito: apertura sincrona + navigazione wa.me + stato "Si apre WhatsApp" (mai "inviato")
    await page.getByRole('button', { name: /Invia invito con WhatsApp/i }).click();
    await expect(page.getByText('Si apre WhatsApp: scegli il contatto e conferma l’invio')).toBeVisible();
    const eventsOk = await page.evaluate(() => (window as any).__waEvents);
    expect(eventsOk[0].type).toBe('opened');
    expect(eventsOk[0].url).toBe('about:blank');
    expect(eventsOk[1].type).toBe('navigated');
    expect(decodeURIComponent(eventsOk[1].url.split('text=')[1])).toBe(expectedMsg);

    // 2. Popup bloccato: mostra avviso e pulsante sincrono "Apri WhatsApp"
    await page.evaluate(() => {
      (window as any).__waPopupMode = 'block';
      (window as any).__waEvents = [];
    });
    await page.getByRole('button', { name: /Invia invito con WhatsApp/i }).click();
    await expect(page.getByRole('button', { name: 'Apri WhatsApp' })).toBeVisible();

    // 3. Errore backend: chiude la finestra pre-aperta e mostra errore (mai "inviato")
    prepareMode = 'error';
    await page.evaluate(() => {
      (window as any).__waPopupMode = 'allow';
      (window as any).__waEvents = [];
    });
    await page.getByRole('button', { name: /Invia invito con WhatsApp/i }).click();
    await expect(page.getByText(/Errore temporaneo backend invito/i)).toBeVisible();
    const closedState = await page.evaluate(() => ({
      closed: (window as any).__lastPopup?.closed,
      events: (window as any).__waEvents,
    }));
    expect(closedState.closed).toBe(true);
    expect(closedState.events.some((e: any) => e.type === 'closed')).toBe(true);
  });
});
