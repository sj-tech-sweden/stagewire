import { APIRequestContext, Page, expect } from '@playwright/test';

export const ADMIN = { email: 'admin@stagewire.test', password: 'Test1234!' };
// Overridable so the suite can run against a stack on other ports (E2E_API_BASE / E2E_BASE_URL).
export const API_BASE = process.env.E2E_API_BASE || 'http://localhost:8010';

export async function waitForApi(request: APIRequestContext, timeoutMs = 120_000): Promise<void> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await request.get(`${API_BASE}/api/v1/health/live`);
      if (res.ok()) return;
    } catch {
      // API not reachable yet
    }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error('API did not become healthy in time');
}

export async function ensureAdmin(request: APIRequestContext): Promise<void> {
  await waitForApi(request);
  const status = await request.get(`${API_BASE}/api/v1/auth/bootstrap-status`);
  if (!status.ok()) return;
  const body = (await status.json()) as { setup_needed?: boolean };
  if (!body.setup_needed) return;
  await request.post(`${API_BASE}/api/v1/auth/setup`, {
    data: {
      email: ADMIN.email,
      password: ADMIN.password,
      first_name: 'Admin',
      last_name: 'Test',
    },
  });
}

// Configure the stockwire-rental integration's `enabled` flag directly via the API.
// The frontend reads `settings.stockwire.enabled` on auth to decide which UI to show; CI seeds
// the integration disabled, so any test that exercises stockwire UI must enable it first. We log in
// via the API (independent of the page) to obtain a token, then PUT the setting. Doing this before
// the UI logs in means the app's `loadIntegration()` picks up the correct flag on its first load.
export async function setStockwireEnabled(request: APIRequestContext, enabled: boolean): Promise<void> {
  await waitForApi(request);
  const loginRes = await request.post(`${API_BASE}/api/v1/auth/login`, { data: ADMIN });
  const token = (await loginRes.json()).access_token as string;
  const res = await request.put(`${API_BASE}/api/v1/settings/stockwire`, {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      enabled,
      base_url: 'http://host.docker.internal:8000',
      public_url: 'http://host.docker.internal:8010',
    },
  });
  if (!res.ok()) throw new Error(`setStockwireEnabled failed: ${await res.text()}`);
}

// Show this page the Stockwire integration as disabled, without changing the server setting.
// Turning it off for real is app-wide: every other test running at the same time (tests run in
// parallel, see fullyParallel in playwright.config.ts) would lose its Stockwire controls mid-test.
// The UI only learns the state from GET /settings/integrations, so answering that is enough to test
// what a disabled integration hides. Call it before the page loads the app. The answer is fixed
// rather than the server's with a flag flipped: a fetch still in flight when the test ends fails it.
// NetBox is answered as off too (CI seeds it off).
export async function showStockwireDisabled(page: Page): Promise<void> {
  await page.route('**/api/v1/settings/integrations', (route) =>
    route.request().method() === 'GET'
      ? route.fulfill({ json: { stockwire: false, netbox: false } })
      : route.continue(),
  );
}

export async function enableStockwire(request: APIRequestContext): Promise<void> {
  await setStockwireEnabled(request, true);
}

// Configure the NetBox integration's `enabled` flag directly via the API, mirroring
// setStockwireEnabled. The frontend reads `settings.netbox.enabled` on auth to decide
// which UI to show; CI seeds the integration disabled, so a test that exercises NetBox UI
// must enable it first (the app's loadIntegration() then picks up the flag on first load).
export async function setNetboxEnabled(request: APIRequestContext, enabled: boolean): Promise<void> {
  await waitForApi(request);
  const loginRes = await request.post(`${API_BASE}/api/v1/auth/login`, { data: ADMIN });
  const token = (await loginRes.json()).access_token as string;
  const res = await request.put(`${API_BASE}/api/v1/netbox`, {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      enabled,
      base_url: 'http://host.docker.internal:8000',
      public_url: 'http://host.docker.internal:8010',
      api_token: 'dev-token-placeholder',
    },
  });
  if (!res.ok()) throw new Error(`setNetboxEnabled failed: ${await res.text()}`);
}

export async function enableNetbox(request: APIRequestContext): Promise<void> {
  await setNetboxEnabled(request, true);
}

// Signs the admin in without the sign-in page: ~280 tests start with this, and going through the
// form (load /login, type, submit, wait for the answer, then load the real page) cost about a
// second of a ~3 second test. The session is what the form would leave behind: the API's login
// answer, written to the same localStorage keys the auth store reads (stores/auth.js), before the
// app boots. The one init script runs once per tab (a sessionStorage marker), so a test that logs
// out and reloads stays logged out. auth.spec.ts still signs in through the form (loginWithForm).
export async function login(page: import('@playwright/test').Page): Promise<void> {
  const res = await page.request.post(`${API_BASE}/api/v1/auth/login`, { data: ADMIN });
  if (!res.ok()) return loginWithForm(page); // let the form report what is wrong
  const session = (await res.json()) as { access_token: string; user: unknown };
  await page.addInitScript(
    ([token, user]) => {
      if (sessionStorage.getItem('e2e-session-seeded')) return;
      sessionStorage.setItem('e2e-session-seeded', '1');
      localStorage.setItem('sw_access_token', token);
      localStorage.setItem('sw_user', user);
    },
    [session.access_token, JSON.stringify(session.user)],
  );
  await page.goto('/');
  await page.getByRole('button', { name: /admin@stagewire\.test/i }).waitFor();
}

// The real sign-in form, for the tests of sign-in itself and as the fallback above.
export async function loginWithForm(page: import('@playwright/test').Page): Promise<void> {
  await page.goto('/login');
  await page.locator('input[type="email"]').fill(ADMIN.email);
  await page.locator('input[type="password"]').fill(ADMIN.password);
  await page.getByRole('button', { name: /sign in/i }).click();
  // Wait for an authenticated element rather than the URL: after sign-in the
  // SPA navigates client-side (history mode), so the address bar does not
  // reliably end in "/" and waiting on it flakes.
  await page.getByRole('button', { name: /admin@stagewire\.test/i }).waitFor();
}

// Issue #323: adding a plot item that has a channel template (a drum kit, a mic, a performer ...)
// asks which channels it brings. Tests that are not about channels add it with none, so they keep
// checking only what they did before (no extra channels in the job).
export async function placeWithoutChannels(page: Page): Promise<void> {
  const dialog = page.getByTestId('place-item-dialog');
  await expect(dialog).toBeVisible();
  await page.getByTestId('place-item-variant').click();
  await page.locator('.q-menu .q-item', { hasText: /^(No channels|Inga kanaler)$/ }).click();
  await page.getByTestId('place-item-confirm').click();
  await expect(dialog).toBeHidden();
}

// The stage plot's Show menu holds every on/off overlay (cables, power tree, rigging, outlets,
// audience, speaker coverage, standing waves, camera and projector views). Flip one and close it.
export async function toggleOverlay(page: Page, testId: string): Promise<void> {
  await page.getByTestId('show-menu').click();
  await page.getByTestId(testId).click();
  await page.keyboard.press('Escape');
  // wait for the menu to fade out, or it is still over the plot for the next pointer move
  await expect(page.locator('.q-menu')).toHaveCount(0);
}
