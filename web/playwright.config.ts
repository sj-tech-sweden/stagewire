import { defineConfig, devices } from '@playwright/test';

// Start (or reuse) a local stack for the E2E run. We deliberately do NOT drop
// the database volume (`down -v` is avoided) so that running the test suite
// never destroys a developer's local data (users, jobs, SSO settings, ...).
// `up` is run in the foreground so Playwright can monitor the process; the
// database is migrated on API startup via `alembic upgrade head`.
export const STACK_COMPOSE =
  'docker compose -f ../docker-compose.yml down && docker compose -f ../docker-compose.yml up --build db valkey api web';

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  timeout: 120_000,
  // The default 5s expect timeout is too short when two workers share one API under load.
  expect: { timeout: 10_000 },
  // Tests within a file run in parallel too. With whole files per worker the run ended waiting on
  // the biggest file (mic-plan: ~6 minutes of tests in a row on one worker while the other was
  // idle). Every test makes its own job/venue with a unique name and no spec shares state through
  // beforeAll, serial blocks or module variables, so spreading them is safe. Keep it that way: a
  // test must not depend on another test in the same file having run first.
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  // e2e/progress-reporter.ts prints "[658/709 92% 13:05, ~1m left]" on every line, so a log shows how
  // far the run is; `github` adds the failure annotations on the PR in CI.
  reporter: process.env.CI ? [['github'], ['./e2e/progress-reporter.ts']] : [['./e2e/progress-reporter.ts']],
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://localhost:9010',
    trace: 'on-first-retry',
  },
  // The history spec switches the shared test admin to Swedish while it runs. It runs in its own
  // project that depends on the main one, so no other spec sees Swedish mid-run.
  projects: [
    {
      name: 'chromium',
      testIgnore: /history\.spec\.ts/,
      use: { ...devices['Desktop Chrome'] },
    },
    {
      name: 'locale',
      testMatch: /history\.spec\.ts/,
      dependencies: ['chromium'],
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  // With E2E_BASE_URL set the stack is started by the caller (no docker compose here).
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : {
        command: STACK_COMPOSE,
        url: 'http://localhost:9010',
        reuseExistingServer: true,
        timeout: 300_000,
      },
});
