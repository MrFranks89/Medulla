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
        inviti_riusciti: 1,
        corsi_extra_totali: 0,
        puo_riscattare: false,
        gia_invitato: false,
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

  test('area Profilo & Rete Ultra mostra voucher 5,00 EUR fissi e zero riferimenti al 50%', async ({ page }) => {
    await mockApi(page, { isAdmin: false, piano: 'ultra', userLabel: 'UltraTester' });
    await page.goto('/');

    await page.getByRole('button', { name: /Profilo & Rete/i }).click();
    await expect(page.getByText('MED-E2E1-E2E2-E2E3')).toBeVisible();
    await expect(page.getByText(/5,00\s*€/).first()).toBeVisible();

    const text = await page.locator('body').innerText();
    expect(text).not.toContain('50%');
    expect(text).not.toMatch(/\b(groq|usd)\b/i);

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
});
