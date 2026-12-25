import { defineConfig, devices } from '@playwright/test';

// Runs against the real server with a scripted chat model, on a fresh seeded database.
// It uses an installed browser, so nothing is downloaded: Chrome by default, or set
// PW_CHANNEL=msedge. TEST_DATABASE_URL names a local Postgres the server may create a database in.
const port = 3100;
const channel = process.env.PW_CHANNEL ?? 'chrome';

export default defineConfig({
  testDir: '.',
  timeout: 90_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  workers: process.env.CI ? 1 : 2, // More makes a laptop too slow for the time limits.
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? 'github' : 'list',
  outputDir: '../test-results',
  use: { baseURL: `http://localhost:${port}`, channel, trace: 'retain-on-failure' },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], channel } },
    { name: 'phone', use: { ...devices['Pixel 7'], channel } },
  ],
  webServer: {
    command: `uv run --no-sync python -m tests.e2e.server --port ${port} --database-url "${process.env.TEST_DATABASE_URL ?? ''}"`,
    cwd: '../..',
    url: `http://localhost:${port}/livez`,
    timeout: 120_000,
    reuseExistingServer: !process.env.CI,
  },
});
