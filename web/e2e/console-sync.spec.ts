import { test, expect } from '@playwright/test';
import { ADMIN, API_BASE, ensureAdmin, login } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

// A failed run leaves its utility behind, and a long list of Utilities makes the Sync tab's
// per-utility badges (and the Send button's clear-on-send) ambiguous on the next run. Revoke the
// ones these two specs create, so a retry starts from a clean slate on a long-lived local DB.
test.afterEach(async ({ request }) => {
  const token = (await (await request.post(`${API_BASE}/api/v1/auth/login`, { data: ADMIN })).json()).access_token;
  const headers = { Authorization: `Bearer ${token}` };
  const utilities = await (await request.get(`${API_BASE}/api/v1/sync/utilities`, { headers })).json();
  for (const utility of utilities) {
    if (/^(Console sync|Unsent) /.test(utility.name || '')) {
      await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
    }
  }
});

test('Sync tab shows per-utility stats and settings for pushed lists', async ({ page, request }) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };

  const utility = await (
    await request.post(`${API_BASE}/api/v1/sync/utilities`, {
      headers,
      data: { name: `Console sync ${Date.now()}` },
    })
  ).json();
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `Console sync job ${Date.now()}` },
    })
  ).json();
  const list = await (
    await request.post(`${API_BASE}/api/v1/jobs/${job.id}/channel-lists`, {
      headers,
      data: { name: 'FOH' },
    })
  ).json();
  const assignment = await (
    await request.post(`${API_BASE}/api/v1/sync/assignments`, {
      headers,
      data: { utility_id: utility.id, job_id: job.id, list_id: list.id },
    })
  ).json();

  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await page.getByTestId('console-tab-profile').waitFor();
  await page.getByTestId('console-tab-sync').click();
  // Select THIS test's utility explicitly. LinkPanel auto-selects the first utility in the
  // registry (utilities are listed alphabetically by name), so on a long-lived local DB a leftover
  // utility from another spec can win and every "Send" would push to the wrong utility.
  await page.getByTestId('console-sync-utility').click();
  // The picker searches the lists a Link is on, and each option says so (status and linked list).
  await page.getByTestId('console-sync-utility').fill('FOH');
  await expect(page.getByTestId(`console-sync-utility-option-${utility.id}`)).toContainText('On: FOH');
  await page.getByRole('option', { name: utility.name }).click();

  // Every pushed utility gets its own status badge, stats and settings action. Scope the badge to
  // the utility header: the assignment rows repeat the same testid, so `toBeVisible()` on the bare
  // locator would be a strict-mode violation once this test's utility is the selected one.
  await expect(
    page.getByTestId('console-sync-status').getByTestId('console-sync-status-badge'),
  ).toBeVisible();
  await expect(page.getByTestId('console-sync-stats')).toBeVisible();
  await expect(
    page.getByTestId(`console-sync-settings-${utility.id}`),
  ).toBeEnabled();
  // Console check (same as the Sync utilities menu): only a connected, current Link can run it.
  // This utility never connected, so the button is there but disabled.
  // the Link row says which list it is on, not only which utility
  await expect(page.getByTestId(`console-sync-list-${assignment.id}`)).toContainText('FOH');
  await expect(page.getByTestId(`console-sync-drift-${utility.id}`)).toBeVisible();
  await expect(page.getByTestId(`console-sync-drift-${utility.id}`)).toBeDisabled();

  // Mixer data without a mic plan (issue #343): off by default, saved on the assignment, and a
  // change made elsewhere (here: the API, as another tab would) shows without a reload
  const mixerSwitch = page.getByTestId(`console-sync-mixer-without-plan-${assignment.id}`);
  await expect(mixerSwitch).toHaveAttribute('aria-checked', 'false');
  await mixerSwitch.click();
  await expect(mixerSwitch).toHaveAttribute('aria-checked', 'true');
  const saved = async () =>
    (
      await (
        await request.get(`${API_BASE}/api/v1/sync/assignments`, { headers, params: { job_id: job.id } })
      ).json()
    )[0].mixer_without_plan;
  await expect.poll(saved).toBe(true);
  await request.patch(`${API_BASE}/api/v1/sync/assignments/${assignment.id}`, {
    headers,
    data: { mixer_without_plan: false },
  });
  await expect(mixerSwitch).toHaveAttribute('aria-checked', 'false');

  await page.getByTestId(`console-sync-settings-${utility.id}`).click();
  await expect(page.getByTestId('sync-settings-ms-url')).toBeVisible();
  await page.getByTestId('sync-settings-ms-url').fill('http://127.0.0.1:8080');
  await page.getByTestId('sync-settings-save').click();
  await expect(page.getByTestId('sync-settings-ms-url')).toBeHidden();

  await page.getByTestId('console-sync-manage').click();
  await expect(page).toHaveURL(new RegExp(`/sync-utilities\\?utility=${utility.id}`));
  await expect(page.getByTestId('sync-settings-ms-url')).toBeVisible();

  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
});

test('a change after the last send toasts, marks the Send button, and clears on send', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const api = `${API_BASE}/api/v1`;

  const utility = await (
    // a random suffix too: copies started in the same millisecond must not pick each other's utility
    await request.post(`${api}/sync/utilities`, {
      headers,
      data: { name: `Unsent ${Date.now()}-${Math.random().toString(36).slice(2, 7)}` },
    })
  ).json();
  const job = await (
    await request.post(`${api}/jobs`, { headers, data: { title: `Unsent job ${Date.now()}` } })
  ).json();
  const list = await (
    await request.post(`${api}/jobs/${job.id}/channel-lists`, { headers, data: { name: 'FOH' } })
  ).json();
  const channel = await (
    await request.post(`${api}/jobs/${job.id}/channel-lists/${list.id}/channels`, {
      headers,
      data: { channel_number: 1, source_label: 'Kick' },
    })
  ).json();
  const assignment = await (
    await request.post(`${api}/sync/assignments`, {
      headers,
      data: { utility_id: utility.id, job_id: job.id, list_id: list.id },
    })
  ).json();

  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  // The rename below reaches this page only over the job socket, and an event is delivered only to
  // a socket already in the job's room: wait until the header says the socket is open (under a
  // loaded run it could still be connecting when the rename went out, so no toast came).
  await expect(page.getByTestId('job-header')).toHaveAttribute('data-live', 'open');
  await page.getByTestId('console-tab-profile').waitFor();
  await page.getByTestId('console-tab-sync').click();
  // Same as the spec above: pin the utility so Send cannot target a leftover utility on a
  // long-lived local DB (see the comment there). CI starts from a fresh DB, but a developer's
  // stack does not.
  await page.getByTestId('console-sync-utility').click();
  // a long list of utilities is virtual-scrolled: search for this one rather than scroll to it
  await page.getByTestId('console-sync-utility').fill(utility.name);
  await page.getByRole('option', { name: utility.name }).click();
  // just sent: nothing to say
  await expect(page.getByTestId(`console-sync-unsent-${assignment.id}`)).toBeHidden();

  // A co-editor renames the channel (done over the API, so this page learns of it by realtime).
  const renamed = await request.patch(`${api}/jobs/${job.id}/channels/${channel.id}`, {
    headers,
    data: { source_label: 'Snare', expected_revision: channel.revision },
  });
  expect(renamed.ok()).toBeTruthy();

  // Names are always written to the console, so this one is worth a toast and a marked button.
  await expect(page.locator('.q-notification')).toContainText('Names changed');
  await expect(page.getByTestId('console-sync-refresh')).toBeVisible();
  await page.getByTestId('console-sync-refresh').click();
  await expect(page.getByTestId(`console-sync-unsent-${assignment.id}`)).toContainText('Names');

  await page.getByTestId('console-sync-send').click();
  await expect(page.getByTestId(`console-sync-unsent-${assignment.id}`)).toBeHidden();

  await request.delete(`${api}/sync/utilities/${utility.id}`, { headers });
  await request.delete(`${api}/jobs/${job.id}`, { headers });
});
