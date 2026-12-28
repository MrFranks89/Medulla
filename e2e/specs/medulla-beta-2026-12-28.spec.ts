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

async function mockHeaderSession(page: Page, coursesFail = false) {
  await page.addInitScript(() => {
    window.localStorage.setItem('@civis_auth_token', 'mock-e2e-jwt-token');
  });
  await page.route('**/*', async (route) => {
    const url = route.request().url();
    if (!url.startsWith('http://127.0.0.1:8000') && !url.startsWith('http://localhost:8000')) {
      await route.continue();
      return;
    }
    const pathname = new URL(url).pathname;
    if (pathname === '/health') return fulfillJson(route, { status: 'ok', ocrAvailable: true });
    if (pathname === '/auth/config') {
      return fulfillJson(route, {
        auth_required: true,
        supabase_url: 'https://e2e.supabase.local',
        supabase_anon_key: 'anon-e2e',
      });
    }
    if (pathname === '/me' || pathname === '/account/me') {
      return fulfillJson(route, {
        user_id: 'u-beta-1',
        email: 'giulia.bianchi@medulla.test',
        nome_visualizzato: 'Giulia Bianchi',
        piano_effettivo: 'pro',
        is_admin: false,
        limite_base: 2,
        corsi_extra_referral: 0,
        limite_effettivo: 2,
        corsi_usati: 1,
        auth_required: true,
        permessi: {
          mappa_concettuale: true,
          ripasso_dinamico_sfida: false,
          ripetizione_voce: false,
          duelli_creazione: true,
          quiz_illimitati: true,
          pubblicita: false,
          documento_completo: true,
        },
      });
    }
    if (pathname === '/account/courses') {
      if (coursesFail) {
        return fulfillJson(
          route,
          { detail: { code: 'COURSES_DB_UNAVAILABLE', message: 'Servizio corsi temporaneamente non disponibile.' } },
          503,
        );
      }
      return fulfillJson(route, {
        courses: [
          {
            extractionId: 'a'.repeat(32),
            title: 'Corso Sicurezza 2026',
            status: 'active',
            metadataStatus: 'ok',
            modulesCount: 2,
            questionsCount: 6,
          },
        ],
      });
    }
    if (pathname === '/generation/config' || pathname === '/settings/ai' || pathname === '/settings') {
      return fulfillJson(route, { configured: true, available: true, activeProvider: 'groq', activeModel: 'openai/gpt-oss-20b', providers: [] });
    }
    return fulfillJson(route, {});
  });
}

test.describe('Ordine Errori Beta 2026-12-28 — Testata, TemaDropdown e Corsi', () => {
  test('verifica Indice operativo, Medulla nero, slogan pulito, identità account e dropdown Tema', async ({ page }) => {
    await mockHeaderSession(page, false);
    await page.goto('/');

    // 1. Pulsante operativo Indice + Medulla nero pieno + slogan senza "aziendale"
    await expect(page.getByRole('button', { name: 'Indice' })).toBeVisible();
    const medulla = page.getByText('Medulla', { exact: true }).first();
    await expect(medulla).toBeVisible();
    await expect(page.getByText('Il sapere, un passo alla volta.')).toBeVisible();
    await expect(page.getByText(/Il sapere aziendale/i)).toHaveCount(0);

    // 2. Identità account autenticato in testata
    await expect(page.getByText('Giulia Bianchi')).toBeVisible();

    // 3. Dropdown Tema compatto (Sistema / Chiaro / Scuro)
    const temaBtn = page.getByRole('button', { name: /^Tema:/ });
    await expect(temaBtn).toBeVisible();
    await temaBtn.click();
    await expect(page.getByRole('menuitem', { name: 'Scuro' })).toBeVisible();
    await page.getByRole('menuitem', { name: 'Scuro' }).click();
    await expect(page.getByRole('button', { name: 'Tema: Scuro' })).toBeVisible();

    // 4. Zero overflow orizzontale
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2,
    );
    expect(overflow).toBe(false);
  });

  test('I tuoi corsi mostra errore con Riprova su HTTP 503 e mai falso stato vuoto', async ({ page }) => {
    await mockHeaderSession(page, true);
    await page.goto('/');
    await page.getByRole('button', { name: 'I tuoi corsi' }).click();

    await expect(page.getByText('Servizio corsi temporaneamente non disponibile', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Riprova' })).toBeVisible();
    await expect(page.getByText('Non hai ancora corsi salvati')).toHaveCount(0);
  });
});
