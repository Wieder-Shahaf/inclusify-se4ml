import { defineConfig, devices } from '@playwright/test';

// E2E config for the DM delete flow. Runs against the already-running dev stack
// (docker compose --profile dev up); does NOT start its own server.
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  fullyParallel: false,
  reporter: [['list']],
  use: {
    baseURL: process.env.APP_URL || 'http://localhost:3000',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});
