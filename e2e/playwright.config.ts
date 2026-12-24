import fs from 'node:fs';
import { defineConfig, devices } from '@playwright/test';

/**
 * M9: Configurazione E2E Playwright locale (desktop + mobile).
 * Nessuna chiamata a produzione: avvia/ferma automaticamente il frontend locale
 * su http://127.0.0.1:8081 tramite webServer e mocka tutte le API via page.route.
 * Screenshot e trace vengono salvati solo in caso di fallimento.
 */
function resolveBrowserChannel(): string | undefined {
  if (process.env.PLAYWRIGHT_CHANNEL) {
    return process.env.PLAYWRIGHT_CHANNEL;
  }
  const chromeCandidates = [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
  ];
  if (chromeCandidates.some((p) => fs.existsSync(p))) {
    return 'chrome';
  }
  return undefined;
}

const browserChannel = resolveBrowserChannel();

export default defineConfig({
  testDir: './specs',
  timeout: 30_000,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://127.0.0.1:8081',
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    video: 'off',
    ...(browserChannel ? { channel: browserChannel } : {}),
  },
  webServer: {
    command: 'node serve-web.mjs',
    url: process.env.E2E_BASE_URL || 'http://127.0.0.1:8081',
    reuseExistingServer: false,
    timeout: 120_000,
  },
  projects: [
    {
      name: 'desktop-chrome',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 800 } },
    },
    {
      name: 'mobile-chrome',
      use: { ...devices['Pixel 7'], viewport: { width: 390, height: 844 } },
    },
  ],
});
