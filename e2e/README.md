# Suite E2E Playwright (M9 — Desktop & Mobile)

Suite locale isolata (nessuna chiamata verso produzione: API, auth, AI, storage, email e pagamenti sono mockati tramite `page.route`).

## Prerequisiti

`@playwright/test` è dichiarato nelle `devDependencies` del progetto root.

- Se Chrome è già installato sul sistema, `e2e/playwright.config.ts` lo rileva automaticamente (`channel: 'chrome'`).
- In alternativa (es. CI o ambiente privo di Chrome di sistema), installare Chromium gestito da Playwright:

```bash
npm run test:e2e:install
```

## Esecuzione

Il server web locale (`e2e/serve-web.mjs` su `http://127.0.0.1:8081`) viene avviato e arrestato automaticamente da Playwright tramite `webServer` (nessun server lasciato attivo):

```bash
npm run export:web
npm run test:e2e
```

Screenshot e trace sono salvati solo in caso di fallimento (`only-on-failure` / `retain-on-failure`).
