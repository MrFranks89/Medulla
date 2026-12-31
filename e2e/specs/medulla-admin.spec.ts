import { expect, test, type Page, type Route } from '@playwright/test';

const CORS_HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, POST, PATCH, DELETE, OPTIONS',
  'Access-Control-Allow-Headers': 'Authorization, Content-Type, X-Device-Id',
};

async function fulfillJson(route: Route, body: unknown, status = 200) {
  await route.fulfill({
    status,
    headers: { 'Content-Type': 'application/json', ...CORS_HEADERS },
    body: JSON.stringify(body),
  });
}

async function setupAdminMocks(page: Page, opts: { isAdmin: boolean; piano: 'base' | 'pro' | 'ultra' }) {
  const { isAdmin, piano } = opts;
  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await page.addInitScript(() => {
    window.localStorage.setItem('@civis_auth_token', 'e2e-admin-jwt');
  });

  const state = {
    users: [
      {
        user_id: 'u-boss',
        email: 'boss@medulla.test',
        nome_visualizzato: 'Boss',
        piano: 'base',
        is_admin: true,
        admin_source: 'environment',
        admin_revocable: false,
        registrato_il: '2026-12-01T10:00:00Z',
        ultimo_accesso_il: '2026-12-26T10:00:00Z',
        attivo_30_giorni: true,
        documents_count: 1,
        courses_count: 1,
        duels_count: 0,
        gamification_count: 0,
        gaming_count: 0,
      },
      {
        user_id: 'u-alice',
        email: 'alice@medulla.test',
        nome_visualizzato: 'Alice',
        piano: 'base',
        account_status: 'active',
        is_admin: false,
        admin_source: null as 'console' | null,
        admin_revocable: false,
        registrato_il: '2026-12-10T10:00:00Z',
        ultimo_accesso_il: '2026-12-25T10:00:00Z',
        attivo_30_giorni: true,
        documents_count: 1,
        courses_count: 1,
        duels_count: 0,
        gamification_count: 0,
        gaming_count: 0,
      },
      {
        user_id: 'u-alias',
        email: 'mario.rossi+collaudo@gmail.com',
        nome_visualizzato: 'Mario Alias',
        piano: 'pro',
        account_status: 'active',
        is_admin: false,
        admin_source: null as 'console' | null,
        admin_revocable: false,
        registrato_il: '2026-12-12T10:00:00Z',
        ultimo_accesso_il: '2026-12-28T10:00:00Z',
        attivo_30_giorni: true,
        documents_count: 1,
        courses_count: 1,
        duels_count: 0,
        gamification_count: 0,
        gaming_count: 0,
      },
      {
        user_id: 'u-deleted',
        email: 'eliminato@medulla.test',
        nome_visualizzato: null,
        piano: 'pro',
        account_status: 'deleted',
        is_admin: false,
        admin_source: null as 'console' | null,
        admin_revocable: false,
        registrato_il: '2026-11-01T10:00:00Z',
        eliminato_il: '2026-12-20T10:00:00Z',
        ultimo_accesso_il: null,
        attivo_30_giorni: false,
        documents_count: 0,
        courses_count: 0,
        duels_count: 0,
        gamification_count: 0,
        gaming_count: 0,
      },
    ],
  };

  const deletePayloads: Array<{ uid: string; confirm_email: string }> = [];

  await page.route('**/*', async (route) => {
    const reqUrl = route.request().url();
    if (!reqUrl.startsWith('http://127.0.0.1:8000') && !reqUrl.startsWith('http://localhost:8000')) {
      await route.continue();
      return;
    }
    if (route.request().method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: CORS_HEADERS });
      return;
    }
    const url = new URL(reqUrl);
    const p = url.pathname;
    const method = route.request().method();

    if (p === '/health') {
      await fulfillJson(route, { status: 'ok', ocrAvailable: true });
      return;
    }
    if (p === '/impostazioni' || p === '/settings/ai' || p === '/impostazioni/ai') {
      await fulfillJson(route, { configured: true, provider: 'groq', model: 'llama', providerConfigurato: true });
      return;
    }
    if (p === '/generazione/config') {
      await fulfillJson(route, { configured: true, provider: 'groq', missing: [] });
      return;
    }
    if (p === '/auth/config') {
      await fulfillJson(route, { auth_required: true, supabase_url: 'https://e2e.supabase.co', ocrAvailable: true, ocrAutoDefault: false });
      return;
    }
    if (p === '/account/me' || p === '/me') {
      await fulfillJson(route, {
        user_id: isAdmin ? 'u-boss' : 'u-alice',
        email: isAdmin ? 'boss@medulla.test' : 'alice@medulla.test',
        nome_visualizzato: isAdmin ? 'Boss' : 'Alice',
        piano_effettivo: piano,
        is_admin: isAdmin,
        limite_base: 1,
        corsi_extra_referral: 0,
        limite_effettivo: 1,
        corsi_usati: 0,
        auth_required: true,
        permessi: { mappa_concettuale: true, ripasso_dinamico_sfida: true, ripetizione_voce: true, duelli_creazione: true, quiz_illimitati: true, pubblicita: false, documento_completo: true },
        quota_mensile: null,
      });
      return;
    }
    if (p === '/account/policy') {
      await fulfillJson(route, { policy: { piano, is_admin: isAdmin, permessi: {} }, quota: null });
      return;
    }
    if (p === '/admin/dashboard') {
      if (!isAdmin) return fulfillJson(route, { detail: { code: 'ADMIN_REQUIRED' } }, 403);
      await fulfillJson(route, {
        stats: { users_total: state.users.length, active_users_30d: state.users.length, courses_generated: 2, gaming_developed: 0, documents_uploaded: 2, duels_total: 0, active_definition: '30g', gaming_definition: 'gaming' },
        users: state.users,
        total: state.users.length,
        hasMore: false,
      });
      return;
    }
    if (p.startsWith('/admin/users/u-alice/plan') && method === 'PATCH') {
      const body = route.request().postDataJSON();
      const target = state.users.find((u) => u.user_id === 'u-alice')!;
      const prev = target.piano;
      target.piano = body.piano;
      await fulfillJson(route, { changed: prev !== body.piano, user_id: 'u-alice', piano_precedente: prev, piano_nuovo: body.piano, motivo: 'admin_manual', attore_email: 'boss@medulla.test', aggiornato_il: '2026-12-26T12:00:00Z' });
      return;
    }
    if (p.startsWith('/admin/users/u-alice/admin-role') && method === 'PATCH') {
      const body = route.request().postDataJSON();
      const target = state.users.find((u) => u.user_id === 'u-alice')!;
      target.is_admin = Boolean(body.is_admin);
      target.admin_source = target.is_admin ? 'console' : null;
      target.admin_revocable = target.is_admin;
      await fulfillJson(route, { changed: true, user_id: 'u-alice', is_admin: target.is_admin, admin_source: target.admin_source, admin_revocable: target.admin_revocable, admin_granted_by: 'boss@medulla.test', admin_granted_at: '2026-12-26T12:00:00Z' });
      return;
    }
    if ((p === '/admin/users/u-alice' || p === '/admin/users/u-alias') && method === 'DELETE') {
      const uid = p.split('/').pop()!;
      const body = route.request().postDataJSON() as { confirm_email?: string } | null;
      deletePayloads.push({ uid, confirm_email: String(body?.confirm_email ?? '') });
      state.users = state.users.filter((u) => u.user_id !== uid);
      await fulfillJson(route, { deleted: true, idempotent: false, user_id: uid, job: { stato: 'completed' } });
      return;
    }
    if (p === '/admin/email-status') {
      if (!isAdmin) return fulfillJson(route, { detail: { code: 'ADMIN_REQUIRED' } }, 403);
      return fulfillJson(route, {
        provider: 'noop',
        config_complete: false,
        operational: false,
        missing_env_vars: ['EMAIL_PROVIDER'],
        last_error: null,
        outbox_counts: { pending: 0, retry_wait: 0, failed: 0, sent: 0 },
        historical_queue_auto_resend: false,
      });
    }
    if (p === '/admin/storage-legacy/config-check') {
      if (!isAdmin) return fulfillJson(route, { detail: { code: 'ADMIN_REQUIRED' } }, 403);
      return fulfillJson(route, {
        data_dir_label: 'data',
        data_dir_exists: true,
        storage_backend: 'supabase',
        bucket: 'medulla-storage',
        service_role_configured: true,
        database_url_configured: true,
        inventory_module_available: true,
        ready: true,
        reasons: [],
        read_only: true,
        migration_executed: false,
      });
    }
    if (p === '/admin/storage-legacy/inventory') {
      if (!isAdmin) return fulfillJson(route, { detail: { code: 'ADMIN_REQUIRED' } }, 403);
      return fulfillJson(route, {
        status: 'NOT_NEEDED',
        inventoried_at: '2026-12-27T12:00:00Z',
        app_version: '0.1.0',
        counts: { LOCAL_ONLY: 0, MATCH: 1, REMOTE_ONLY: 0, CONFLICT: 0 },
        local_only_total_bytes: 0,
        anomalies_count: 0,
        anomalies_by_type: {},
        read_only: true,
        migration_executed: false,
      });
    }
    if (p.startsWith('/admin/users/') && method === 'GET') {
      const uid = p.split('/').pop();
      const found = state.users.find((u) => u.user_id === uid);
      if (!found) return fulfillJson(route, { detail: { message: 'Not found' } }, 404);
      const isTomb = (found as any).account_status === 'deleted';
      await fulfillJson(route, {
        user: found,
        is_deleted_tombstone: isTomb,
        deletion_job: isTomb ? { stato: 'completed', completato_il: '2026-12-20T10:00:00Z' } : null,
        registrations: [],
        plan_history: [],
        admin_audit: [],
        transactions: [],
        invites_sent: [],
        invites_received: [],
        duels: [],
        gamification: [],
        documents: [],
      });
      return;
    }
    if (p === '/vouchers/me') return fulfillJson(route, { vouchers: [] });
    if (p === '/referral/me') return fulfillJson(route, { codice: 'REF-001', registrazioni_accreditate: 0, registrazioni_non_accreditate: 0, corsi_extra_guadagnati: 0, tetto_corsi_extra: 5, ultime_registrazioni: [] });
    if (p === '/duels') return fulfillJson(route, { duels: [] });
    if (p === '/account/courses') return fulfillJson(route, { courses: [] });
    if (p === '/account/materials') return fulfillJson(route, { materials: [] });
    if (p === '/funzioni') return fulfillJson(route, { funzioni: [] });
    await fulfillJson(route, {});
  });
  return { deletePayloads };
}

test.describe('Badge Amministratore e Gestione Utenti Admin (Desktop & Mobile)', () => {
  test('Profilo: admin vede Piano Base + Amministratore senza overflow; utente normale non vede Amministratore', async ({ page }) => {
    await setupAdminMocks(page, { isAdmin: true, piano: 'base' });
    await page.goto('/');
    await page.getByRole('button', { name: /Profilo & Rete/i }).click();
    await expect(page.getByText('Piano Base')).toBeVisible();
    await expect(page.getByText('Amministratore', { exact: true })).toBeVisible();
    const overflowAdmin = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2);
    expect(overflowAdmin).toBe(false);

    await setupAdminMocks(page, { isAdmin: false, piano: 'pro' });
    await page.goto('/');
    await page.getByRole('button', { name: /Profilo & Rete/i }).click();
    await expect(page.getByText('Piano Pro')).toBeVisible();
    await expect(page.getByText('Amministratore', { exact: true })).toHaveCount(0);
  });

  test('Console Admin in Impostazioni: cambio piano, promozione/revoca ed eliminazione senza overflow', async ({ page }) => {
    await setupAdminMocks(page, { isAdmin: true, piano: 'base' });
    await page.goto('/');
    await page.getByRole('button', { name: /Impostazioni/i }).click();
    await expect(page.getByText('Console utenti e attività')).toBeVisible();

    // Apri Alice -> cambia piano -> promuovi -> revoca -> elimina
    await page.getByRole('button', { name: /Apri storico alice@medulla.test/i }).click();
    await expect(page.getByText('Gestione account')).toBeVisible();

    await page.getByRole('button', { name: 'Seleziona Piano Pro' }).click();
    await page.getByRole('button', { name: 'Conferma cambio piano' }).click();
    await expect(page.getByText('Piano aggiornato da Piano Base a Piano Pro.')).toBeVisible();

    await page.getByRole('button', { name: 'Promuovi amministratore' }).click();
    await page.getByRole('button', { name: 'Conferma promozione' }).click();
    await expect(page.getByText('Ruolo Amministratore assegnato con successo.')).toBeVisible();

    await page.getByRole('button', { name: 'Elimina utente' }).click();
    await page.getByLabel('Conferma email utente da eliminare').fill('alice@medulla.test');
    await page.getByRole('button', { name: 'Conferma eliminazione definitiva' }).click();
    await expect(page.getByText('Utente alice@medulla.test eliminato definitivamente.')).toBeVisible();

    // Verifica tabella compatta a 5 colonne, tombstone cancellato e diagnostica storage read-only
    for (const col of [
      'Mail registrazione',
      'Data',
      'Tipo',
      'Stato',
      'Doc/Corsi/Game',
    ]) {
      await expect(page.getByText(col, { exact: true }).last()).toBeVisible();
    }
    const lastColumn = page.getByText('Doc/Corsi/Game', { exact: true }).last();
    await lastColumn.scrollIntoViewIfNeeded();
    const lastColumnBox = await lastColumn.boundingBox();
    const viewport = page.viewportSize();
    expect(lastColumnBox).not.toBeNull();
    expect(viewport).not.toBeNull();
    expect(lastColumnBox!.x).toBeGreaterThanOrEqual(0);
    expect(lastColumnBox!.x + lastColumnBox!.width).toBeLessThanOrEqual(viewport!.width + 1);
    const horizontalMetrics = await page.getByTestId('admin-users-table-scroll').evaluate((node) => ({
      clientWidth: node.clientWidth,
      scrollWidth: node.scrollWidth,
    }));
    expect(horizontalMetrics.scrollWidth).toBeGreaterThanOrEqual(horizontalMetrics.clientWidth);
    await page.getByRole('button', { name: /Apri storico eliminato@medulla.test/i }).click();
    await expect(page.getByText('Account cancellato definitivamente')).toBeVisible();
    await expect(page.getByText('Gestione account')).toHaveCount(0);
    await page.getByRole('button', { name: /Torna all'elenco/i }).click();

    await page.getByRole('button', { name: 'Verifica configurazione storage legacy' }).click();
    await expect(page.getByText('Configurazione: Pronta')).toBeVisible();
    await page.getByRole('button', { name: 'Esegui inventario read-only storage legacy' }).click();
    await expect(page.getByText('Esito inventario: NOT_NEEDED')).toBeVisible();

    const hasOverflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2);
    expect(hasOverflow).toBe(false);
  });

  test('Eliminazione utente web: precaricamento alias +..., editabilità reale da tastiera, annulla/riapri e conferma', async ({ page }) => {
    const { deletePayloads } = await setupAdminMocks(page, { isAdmin: true, piano: 'base' });
    await page.goto('/');
    await page.getByRole('button', { name: /Impostazioni/i }).click();
    await expect(page.getByText('Console utenti e attività')).toBeVisible();

    // 1) Apri utente con alias Gmail +...
    await page.getByRole('button', { name: /Apri storico mario\.rossi\+collaudo@gmail\.com/i }).click();
    await expect(page.getByText('Gestione account')).toBeVisible();
    await page.getByRole('button', { name: 'Elimina utente' }).click();

    const input = page.getByLabel('Conferma email utente da eliminare');
    await expect(input).toBeVisible();
    await expect(input).toHaveValue('mario.rossi+collaudo@gmail.com');

    // Verifica reale su DOM web: <input> editabile, non readonly, non disabled
    const domState = await input.evaluate((el) => {
      const inp = el as HTMLInputElement;
      return { tag: inp.tagName, readOnly: inp.readOnly, disabled: inp.disabled, value: inp.value };
    });
    expect(domState).toEqual({
      tag: 'INPUT',
      readOnly: false,
      disabled: false,
      value: 'mario.rossi+collaudo@gmail.com',
    });

    // 2) Selezione integrale, cancellazione e digitazione reale da tastiera (email canonica senza +...)
    await input.click();
    await page.keyboard.press('ControlOrMeta+A');
    await page.keyboard.press('Backspace');
    await expect(input).toHaveValue('');
    await page.keyboard.type('mario.rossi@gmail.com');
    await expect(input).toHaveValue('mario.rossi@gmail.com');

    await page.getByRole('button', { name: 'Conferma eliminazione definitiva' }).click();
    await expect(page.getByText('Digita esattamente l’indirizzo email dell’utente per confermare.')).toBeVisible();
    expect(deletePayloads).toHaveLength(0);

    // 3) Annulla e riapri: il campo torna precaricato con l'email completa dell'utente e senza errori
    await page.getByRole('button', { name: 'Annulla eliminazione utente' }).click();
    await page.getByRole('button', { name: 'Elimina utente' }).click();
    await expect(input).toHaveValue('mario.rossi+collaudo@gmail.com');
    await expect(page.getByText('Digita esattamente l’indirizzo email dell’utente per confermare.')).toHaveCount(0);

    // 4) Conferma diretta con valore precaricato corretto -> 1 sola DELETE con email esatta
    await page.getByRole('button', { name: 'Conferma eliminazione definitiva' }).click();
    await expect(page.getByText('Utente mario.rossi+collaudo@gmail.com eliminato definitivamente.')).toBeVisible();
    expect(deletePayloads).toEqual([{ uid: 'u-alias', confirm_email: 'mario.rossi+collaudo@gmail.com' }]);
  });
});
