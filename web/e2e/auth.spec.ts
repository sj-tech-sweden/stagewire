import { test, expect } from '@playwright/test';
import { ADMIN, API_BASE, ensureAdmin, login, loginWithForm } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test('unauthenticated visit redirects to login', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveURL(/login/);
  await expect(page.getByText('Stagewire')).toBeVisible();
});

test('login with valid credentials reaches the jobs page', async ({ page }) => {
  await loginWithForm(page);
  await expect(page.getByRole('main').getByText('Production jobs', { exact: true })).toBeVisible();
});

test('logout returns to the login page', async ({ page }) => {
  await login(page);
  await page.getByRole('button', { name: /admin@stagewire\.test/i }).click();
  await page.getByText(/log out/i).click();
  await expect(page).toHaveURL(/login/);
});

test('session persists across a page reload', async ({ page }) => {
  await loginWithForm(page);
  // The access token is persisted in localStorage and the refresh token lives in
  // an httpOnly cookie; a reload must not force a fresh login.
  await page.reload();
  await expect(page.getByRole('main').getByText('Production jobs', { exact: true })).toBeVisible();
  const hasToken = await page.evaluate(() => !!localStorage.getItem('sw_access_token'));
  expect(hasToken).toBe(true);
});

test('httpOnly refresh cookie re-establishes the session when the access token is invalid', async ({
  page,
}) => {
  await login(page);
  // Simulate an expired/garbage access token in storage while the httpOnly refresh
  // cookie is still valid. The interceptor must refresh via the cookie and recover.
  await page.evaluate(() => localStorage.setItem('sw_access_token', 'garbage.invalid.token'));
  await page.reload();
  await expect(
    page.getByRole('main').getByText('Production jobs', { exact: true }),
    'silent refresh via the httpOnly cookie recovers the session',
  ).toBeVisible({ timeout: 15000 });
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  expect(token).not.toBe('garbage.invalid.token');
  expect(token).toBeTruthy();

  // With no access token at all, opening the app still uses the cookie instead of the login page.
  await page.evaluate(() => localStorage.removeItem('sw_access_token'));
  await page.goto('/');
  await expect(
    page.getByRole('main').getByText('Production jobs', { exact: true }),
    'a lost access token is replaced from the cookie without signing in',
  ).toBeVisible({ timeout: 15000 });
  expect(page.url()).not.toMatch(/login/);
});

// A phone PWA resumed from the background, or a laptop waking from sleep, refreshes before its
// network is back. That failure must not sign out (it used to clear the session and revoke the
// refresh cookie on the server); the refresh is retried once the device is online again.
test('a refresh that fails while offline keeps the session and retries when back online', async ({
  page,
}) => {
  await login(page);
  await page.route('**/api/v1/auth/refresh', (route) => route.abort('internetdisconnected'));
  await page.evaluate(() => localStorage.setItem('sw_access_token', 'garbage.invalid.token'));
  await page.reload();
  await page.waitForTimeout(1500);
  expect(page.url(), 'a network failure does not send you to sign in').not.toMatch(/login/);
  expect(await page.evaluate(() => localStorage.getItem('sw_access_token'))).toBe(
    'garbage.invalid.token',
  );

  await page.unroute('**/api/v1/auth/refresh');
  const refreshed = page.waitForResponse(
    (r) => r.url().includes('/api/v1/auth/refresh') && r.status() === 200,
  );
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await refreshed;
  await expect
    .poll(() => page.evaluate(() => localStorage.getItem('sw_access_token')))
    .not.toBe('garbage.invalid.token');
});

test('SAML ACS fragment tokens establish a session and are cleared from the URL', async ({
  page,
  request,
}) => {
  await ensureAdmin(request);
  // Stand in for the SAML IdP ACS response: a real access token delivered in the URL
  // fragment (the backend's saml_acs 302s back with #access_token=...&refresh_token=...).
  const loginRes = await request.post(`${API_BASE}/api/v1/auth/login`, { data: ADMIN });
  const token = (await loginRes.json()).access_token as string;
  await page.goto(`/#access_token=${token}&refresh_token=ignored`);
  await expect(
    page.getByRole('main').getByText('Production jobs', { exact: true }),
    'the SAML fragment handler hydrates the user and lands on the jobs page',
  ).toBeVisible({ timeout: 15000 });
  await expect(page, 'the tokens are stripped from the URL bar').not.toHaveURL(/access_token=/);
  const stored = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  expect(stored).toBe(token);
});

// Deleting a user asks in an in-app dialog (it was the browser's own confirm()); Cancel keeps the user.
test('deleting a user asks for confirmation first', async ({ page, request }) => {
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const email = `delete-me-${Date.now()}@stagewire.test`;
  const created = await request.post(`${API_BASE}/api/v1/auth/users`, {
    headers,
    data: { email, password: 'Test1234!', full_name: 'Delete Me' },
  });
  expect(created.status()).toBe(201);
  const exists = async () =>
    ((await (await request.get(`${API_BASE}/api/v1/auth/users`, { headers })).json()) as any[]).some(
      (u) => u.email === email,
    );

  await page.goto('/settings');
  const row = page.locator('tr', { hasText: email });
  // made with a full name only, as the first admin and SSO accounts are: the name still shows
  await expect(row).toContainText('Delete Me');
  // cancelling keeps the user
  await row.getByTestId('user-delete').click();
  await page.getByRole('dialog').getByRole('button', { name: /cancel|avbryt/i }).click();
  expect(await exists()).toBe(true);
  // confirming deletes it
  await row.getByTestId('user-delete').click();
  await page.getByTestId('user-delete-confirm').getByRole('button').last().click();
  await expect(row).toHaveCount(0);
  expect(await exists()).toBe(false);
});

// Self-hosted instances send no email, so an admin makes an invite link in Settings and passes it
// on. Covers: the invite dialog makes a link listed under "Links not used yet"; opening it signed out
// shows the invited email; a short password is refused; the account is made and signed in; and the
// used link is dead afterwards. A local user's row also offers a password reset link.
test('an admin invites a user by link and the link works once', async ({ page, browser }) => {
  await login(page);
  const email = `invited-${Date.now()}@stagewire.test`;
  await page.goto('/settings');
  await page.getByTestId('user-invite').click();
  await page.getByTestId('invite-email-input').fill(email);
  await page.getByTestId('invite-make').click();
  const linkInput = page.getByTestId('made-link');
  await expect(linkInput).toHaveValue(/\/invite\//);
  const url = await linkInput.inputValue();
  // a headless browser may refuse the clipboard, which a person's own click does not
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  const linkDialog = page.getByRole('dialog').filter({ has: linkInput });
  await linkDialog.getByRole('button', { name: 'Copy link' }).click();
  await expect(linkDialog.getByRole('status')).toHaveText('Copied');
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(url);
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('pending-links')).toContainText(email);
  await expect(page.getByTestId('user-reset-link').first()).toBeVisible();

  const guest = await browser.newContext();
  const invitee = await guest.newPage();
  await invitee.goto(url);
  await expect(invitee.getByTestId('invite-email')).toHaveText(email);
  await invitee.getByTestId('invite-first-name').fill('Invited');
  await invitee.getByTestId('invite-password').fill('short');
  await invitee.getByTestId('invite-confirm').fill('short');
  await expect(invitee.getByTestId('invite-submit')).toBeDisabled();
  await invitee.getByTestId('invite-password').fill('Invited123!');
  await invitee.getByTestId('invite-confirm').fill('Invited123!');
  await invitee.getByTestId('invite-submit').click();
  await expect(
    invitee.getByRole('main').getByText('Production jobs', { exact: true }),
  ).toBeVisible({ timeout: 15000 });

  // used once: opening it again says so
  const again = await guest.newPage();
  await again.goto(url);
  await expect(again.getByTestId('invite-invalid')).toBeVisible();
  await guest.close();
});

// An unknown address shows the 404 page inside its own layout (a bare q-page logged "QPage needs
// to be a deep child of QLayout") with translated text and a way home. Also: the runtime config
// script index.html loads is served (it was a 404 outside the Docker image).
test('an unknown address shows the not-found page', async ({ page }) => {
  await login(page);
  const errors: string[] = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') errors.push(msg.text());
  });
  await page.goto('/no-such-page');
  await expect(page.getByTestId('not-found')).toContainText('Page not found');
  expect(errors.filter((e) => /QPage/.test(e))).toEqual([]);
  await page.getByTestId('not-found').getByRole('link').click();
  await expect(page).toHaveURL(/\/$/);
  expect((await page.request.get('/env-config.js')).status()).toBe(200);
});

// Security review 2026-12-16. Covers: a job link opened while signed out comes back to that job
// after signing in; an expired session lands on /login with a notice (it used to go to "/#/login",
// which in history mode loaded "/" and lost both); a crafted redirect to another site is ignored.
test('signing in returns to the page you were sent away from', async ({ page, request }) => {
  const token = (
    await (await request.post(`${API_BASE}/api/v1/auth/login`, { data: ADMIN })).json()
  ).access_token as string;
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      data: { title: `Return here ${Date.now()}` },
      headers: { Authorization: `Bearer ${token}` },
    })
  ).json();

  await page.goto(`/jobs/${job.id}`);
  await expect(page).toHaveURL(/\/login\?redirect=/);
  await page.locator('input[type="email"]').fill(ADMIN.email);
  await page.locator('input[type="password"]').fill(ADMIN.password);
  await page.getByRole('button', { name: /sign in/i }).click();
  await expect(page).toHaveURL(new RegExp(`/jobs/${job.id}`));

  await page.goto('/login?reason=expired&redirect=%2F%2Fevil.example');
  await expect(page.getByTestId('session-expired')).toBeVisible();
  await page.locator('input[type="email"]').fill(ADMIN.email);
  await page.locator('input[type="password"]').fill(ADMIN.password);
  await page.getByRole('button', { name: /sign in/i }).click();
  await page.getByRole('button', { name: /admin@stagewire\.test/i }).waitFor();
  await expect(page).not.toHaveURL(/evil\.example/);
});

// A viewer is read-only across the app (security review 2026-12-16): the header says so and the
// jobs and venues pages offer no create button. The API refuses the write either way.
test('a viewer sees a view-only badge and no create buttons', async ({ page, request }) => {
  const adminToken = (
    await (await request.post(`${API_BASE}/api/v1/auth/login`, { data: ADMIN })).json()
  ).access_token as string;
  const viewer = { email: `viewer-${Date.now()}@stagewire.test`, password: 'Viewer1234!' };
  const created = await request.post(`${API_BASE}/api/v1/auth/users`, {
    data: { ...viewer, first_name: 'View', last_name: 'Only', role: 'viewer' },
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  expect(created.ok()).toBeTruthy();

  await page.goto('/login');
  await page.locator('input[type="email"]').fill(viewer.email);
  await page.locator('input[type="password"]').fill(viewer.password);
  await page.getByRole('button', { name: /sign in/i }).click();
  await expect(page.getByTestId('view-only-badge')).toBeVisible();
  await expect(page.getByRole('main').getByText('Production jobs', { exact: true })).toBeVisible();
  await expect(page.getByTestId('new-job')).toHaveCount(0);
  await page.goto('/venues');
  await expect(page.getByRole('main').getByText(/venues/i).first()).toBeVisible();
  await expect(page.getByTestId('new-venue')).toHaveCount(0);

  // In a job the editors stay visible but every field and edit button is disabled (Samuel's
  // call), while view-only controls such as the console search keep working. A field focused
  // with the keyboard is let go at once, so nothing can be typed into it.
  const adminHeaders = { Authorization: `Bearer ${adminToken}` };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, { data: { title: `Viewer ${Date.now()}` }, headers: adminHeaders })
  ).json();
  const list = await (
    await request.post(`${API_BASE}/api/v1/jobs/${job.id}/channel-lists`, { data: { name: 'FOH' }, headers: adminHeaders })
  ).json();
  await request.post(`${API_BASE}/api/v1/jobs/${job.id}/channel-lists/${list.id}/channels`, {
    data: { channel_number: 1, source_label: 'Kick' },
    headers: adminHeaders,
  });
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  const label = page.getByTestId('channel-label').first();
  await expect(label).toHaveValue('Kick');
  await expect(page.locator('body')).toHaveClass(/sw-view-only/);
  const field = label.locator('xpath=ancestor::*[contains(@class,"q-field")][1]');
  await expect(field).toHaveCSS('pointer-events', 'none');
  await label.focus();
  await page.keyboard.type('Snare');
  await expect(label).toHaveValue('Kick');
  await expect(label).not.toBeFocused();

  const viewerToken = (
    await (await request.post(`${API_BASE}/api/v1/auth/login`, { data: viewer })).json()
  ).access_token as string;
  const refused = await request.post(`${API_BASE}/api/v1/jobs`, {
    data: { title: 'nope' },
    headers: { Authorization: `Bearer ${viewerToken}` },
  });
  expect(refused.status()).toBe(403);

  // Signed-in devices (user menu): the viewer may sign out their own other sign-in, here one made
  // "on a phone" above, and its access token stops working at once.
  const phone = await request.post(`${API_BASE}/api/v1/auth/login`, {
    data: viewer,
    headers: {
      'user-agent':
        'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1',
    },
  });
  const phoneToken = (await phone.json()).access_token as string;
  await page.getByRole('button', { name: viewer.email }).click();
  await page.getByTestId('open-signed-in-devices').click();
  const dialog = page.getByTestId('signed-in-devices');
  const phoneRow = dialog.locator('.q-item', { hasText: 'Safari on iPhone' }).first();
  await expect(phoneRow).toBeVisible();
  await expect(dialog.getByText('This device')).toBeVisible();
  await phoneRow.getByRole('button', { name: 'Sign out' }).click();
  await page.getByRole('dialog', { name: 'Sign out Safari on iPhone?' }).getByRole('button', { name: 'Sign out' }).click();
  await expect(dialog.getByText('Safari on iPhone')).toHaveCount(0);
  const after = await request.get(`${API_BASE}/api/v1/auth/me`, {
    headers: { Authorization: `Bearer ${phoneToken}` },
  });
  expect(after.status()).toBe(401);
});
