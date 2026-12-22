import { test, expect } from '@playwright/test';
import { API_BASE, ensureAdmin, login } from './helpers';

// The sync-utility page is the control surface for local Mixing Station helpers:
// register one, copy its token, push a job's channel list to it, and see live
// connection changes over the observer WebSocket.
test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test('register a utility, see live presence, and push a channel list', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}` };


  // Seed a job + channel list via the API first so the page's job list includes it.
  const title = `Sync Utility Job ${Date.now()}`;
  const jobRes = await request.post(`${API_BASE}/api/v1/jobs`, {
    headers,
    data: { title },
  });
  const jobId = (await jobRes.json()).id as string;
  const listRes = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, {
    headers,
    data: { name: 'FOH', position: 0 },
  });
  const listId = (await listRes.json()).id as string;
  // Channel 3 is the one the fake Link's console reports as renamed (drift report below).
  await request.post(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists/${listId}/channels`, {
    headers,
    data: { channel_number: 3, source_label: 'Snare' },
  });

  await page.goto('/sync-utilities');

  // One common download link for every OS (issue #253): the releases/latest page, not per-file
  // URLs that 404.
  await expect(page.getByTestId('sync-download')).toHaveAttribute(
    'href',
    'https://github.com/sj-tech-sweden/stagewire/releases/latest',
  );

  // Register through the UI; the raw token is shown once in the banner.
  const utilityName = `E2E laptop ${Date.now()}`;
  await page.getByTestId('sync-register').click();
  await page.getByTestId('sync-new-name').fill(utilityName);
  await page.getByTestId('sync-create').click();
  await expect(page.getByTestId('sync-token-banner')).toBeVisible();
  const token = (await page.getByTestId('sync-token-value').textContent())?.trim();
  expect(token).toBeTruthy();
  await expect(page.getByTestId('sync-ws-url')).toContainText('/api/v1/ws/sync-utilities');

  // The page's own socket is an observer; a utility socket with the freshly
  // minted token makes the registry show it as connected without a page reload.
  await page.evaluate(
    ({ baseUrl, utilityToken, reportJob, reportList }) => {
      const ws = new WebSocket(
        `${baseUrl.replace(/^http/, 'ws')}/api/v1/ws/sync-utilities?token=${encodeURIComponent(utilityToken!)}`,
      );
      ws.onopen = () =>
        ws.send(
          JSON.stringify({
            type: 'sync.hello',
            // protocol 7 is the first Link that understands sync.restart; 8 reports the mixer's
            // capabilities, which the utilities page shows under the utility's name
            payload: {
              platform: 'e2e',
              version: '19',
              console_model: 'Allen&Heath Qu16',
              capabilities: {
                protocol: 38,
                console: {
                  model: 'Allen&Heath Qu16',
                  probed: true,
                  colors: ['White', 'Red', 'Orange', 'Yellow', 'Green', 'Blue', 'Purple'],
                  phantom: true,
                  stereo: true,
                  dca: 4,
                  sends: 9,
                  patch: 'source',
                  sources: ['Local', 'dSnake', 'USB'],
                },
              },
            },
          }),
        );
      // Keep what the utility receives, so the test can see a restart arrive.
      (window as unknown as { __syncMessages: string[] }).__syncMessages = [];
      // The fake Link also answers a console drift request (issue #345): the first read finds a
      // renamed channel and a 48V mismatch, a second ("Check again") finds the console clean except
      // for a name it could not read, which must be shown as not checked, never as matching.
      let driftReads = 0;
      ws.onmessage = (event) => {
        (window as unknown as { __syncMessages: string[] }).__syncMessages.push(String(event.data));
        const message = JSON.parse(String(event.data));
        if (message.type === 'sync.drift.fix') {
          ws.send(
            JSON.stringify({
              type: 'sync.drift.fixed',
              payload: { ...message.payload, error: '' },
            }),
          );
          return;
        }
        if (message.type !== 'sync.drift.request') return;
        driftReads += 1;
        ws.send(
          JSON.stringify({
            type: 'sync.drift.result',
            payload: {
              request_id: message.payload.request_id,
              job_id: reportJob,
              list_id: reportList,
              items:
                driftReads === 1
                  ? [
                      { number: 3, field: 'name', stagewire: 'Snare', console: 'Ch 3' },
                      { number: 3, field: 'phantom', stagewire: false, console: true },
                    ]
                  : [],
              unchecked: driftReads === 1 ? [] : [{ number: 7, field: 'name' }],
            },
          }),
        );
      };
      // Keep the socket open for the rest of the test.
      (window as unknown as { __syncWs?: WebSocket }).__syncWs = ws;
    },
    { baseUrl: API_BASE, utilityToken: token, reportJob: jobId, reportList: listId },
  );
  await expect(page.getByTestId('sync-socket-state')).toContainText('Live');
  await expect(page.locator('[data-testid^="sync-utility-"]').filter({ hasText: utilityName })).toContainText('Connected');

  // The mixer capabilities Link reported are shown as chips: a Qu-like console has a source switch, not a patch matrix.
  const utilityRow = page.locator('[data-testid^="sync-utility-"]').filter({ hasText: utilityName }).first();
  await expect(utilityRow).toContainText('7 colours');
  await expect(utilityRow).toContainText('Source switch: Local, dSnake, USB');
  await expect(utilityRow).toContainText('Stereo linking');

  // Configure the utility from Stagewire; the change is stored and sent over the socket.
  const utilityRows = await request.get(`${API_BASE}/api/v1/sync/utilities`, { headers });
  const registered = (await utilityRows.json() as Array<{ id: string; name: string }>).find(
    (candidate) => candidate.name === utilityName,
  );
  expect(registered).toBeTruthy();
  // Remote restart: a connected protocol-7 Link gets sync.restart over its socket.
  await page.getByTestId(`sync-utility-menu-${registered!.id}`).click();
  await page.getByTestId(`sync-restart-${registered!.id}`).click();
  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as unknown as { __syncMessages: string[] }).__syncMessages.some((m) =>
          m.includes('"sync.restart"'),
        ),
      ),
    )
    .toBe(true);

  // Console drift report: the Link's answer to this dialog's request lists what differs. Each row
  // is resolved either way: 48V "keep Stagewire" asks the Link to write it to the console; the
  // name "keep console" renames channel 3 in Stagewire. Reading again shows a clean console.
  await page.getByTestId(`sync-utility-menu-${registered!.id}`).click();
  await page.getByTestId(`sync-drift-${registered!.id}`).click();
  const driftRows = page.getByTestId('sync-drift-row');
  await expect(driftRows).toHaveCount(2);
  const nameRow = page.locator('[data-testid="sync-drift-row"][data-field="name"]');
  const phantomRow = page.locator('[data-testid="sync-drift-row"][data-field="phantom"]');
  await expect(nameRow).toContainText('Snare');
  await expect(nameRow).toContainText('Ch 3');
  await expect(phantomRow).toContainText('On');
  await phantomRow.getByTestId('sync-drift-use-stagewire').click();
  await expect(phantomRow.getByTestId('sync-drift-resolved')).toHaveAttribute('data-kept', 'stagewire');
  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as unknown as { __syncMessages: string[] }).__syncMessages.some(
          (m) => m.includes('"sync.drift.fix"') && m.includes('"phantom"'),
        ),
      ),
    )
    .toBe(true);
  await nameRow.getByTestId('sync-drift-use-console').click();
  await expect(nameRow.getByTestId('sync-drift-resolved')).toHaveAttribute('data-kept', 'console');
  const renamed = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists/${listId}/channels`, { headers });
  expect(((await renamed.json()) as Array<{ channel_number: number; source_label: string }>)
    .find((channel) => channel.channel_number === 3)!.source_label).toBe('Ch 3');
  await page.getByTestId('sync-drift-again').click();
  // an unreadable name is not a match: the dialog says it was not checked
  await expect(page.getByTestId('sync-drift-clean')).toHaveCount(0);
  await expect(page.getByTestId('sync-drift-unchecked')).toContainText('Channel 7');
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('sync-drift-dialog')).toHaveCount(0);

  await page.getByTestId(`sync-utility-menu-${registered!.id}`).click();
  await page.getByTestId(`sync-settings-${registered!.id}`).click();
  await page.getByTestId('sync-settings-ms-url').fill('http://127.0.0.1:8080');
  await page.getByTestId('sync-settings-api-user').fill('admin');
  await page.getByTestId('sync-settings-api-password').fill('secret');

  // The Qu-like console can link strips, so the pair setting is live. When the same Link then
  // reports a GLD (no stereo-link switch: it is ganged on the desk) the setting is disabled and
  // says why, instead of a toggle that would do nothing.
  await expect(page.getByTestId('sync-settings-stereo-unsupported')).toHaveCount(0);
  await expect(page.getByTestId('sync-settings-stereo')).not.toHaveAttribute('aria-disabled', 'true');
  await page.evaluate(() => {
    const ws = (window as unknown as { __syncWs: WebSocket }).__syncWs;
    ws.send(
      JSON.stringify({
        type: 'sync.hello',
        payload: {
          platform: 'e2e',
          version: '20',
          console_model: 'Allen&Heath GLD-80',
          capabilities: {
            protocol: 38,
            console: { model: 'Allen&Heath GLD-80', probed: true, colors: [], phantom: true, stereo: false, dca: 16, sends: 20, patch: 'none', sources: [] },
          },
        },
      }),
    );
  });
  await expect(page.getByTestId('sync-settings-stereo-unsupported')).toContainText('ganged on the desk');
  await expect(page.getByTestId('sync-settings-stereo')).toHaveAttribute('aria-disabled', 'true');
  await expect(page.getByTestId('sync-settings-stereo-copy')).toHaveAttribute('aria-disabled', 'true');

  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/settings') && response.request().method() === 'PATCH'
    ),
    page.getByTestId('sync-settings-save').click(),
  ]);
  await expect(page.getByTestId(`sync-settings-${registered!.id}`)).toHaveCount(0);
  const afterRows = await request.get(`${API_BASE}/api/v1/sync/utilities`, { headers });
  const configured = (await afterRows.json() as Array<{ id: string; ms_base_url: string; settings_revision: number; has_api_password: boolean }>).find(
    (candidate) => candidate.id === registered!.id,
  );
  expect(configured!.ms_base_url).toBe('http://127.0.0.1:8080');
  expect(configured!.settings_revision).toBe(1);
  expect(configured!.has_api_password).toBe(true);

  // Choose job → channel list → utility and push.
  await page.getByTestId('sync-job-select').click();
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/channel-lists') && response.request().method() === 'GET'
    ),
    page.getByRole('option', { name: title }).click(),
  ]);
  await page.getByTestId('sync-list-select').click();
  await page.getByRole('option', { name: 'FOH' }).click();
  await page.getByTestId('sync-utility-select').click();
  await page.getByRole('option', { name: utilityName }).click();
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/sync/assignments') && response.request().method() === 'POST'
    ),
    page.getByTestId('sync-send').click(),
  ]);

  // The assignment appears in the page. The API is the authoritative check: the
  // utility also received the snapshot on its socket (covered by backend tests).
  await expect(page.getByTestId('sync-no-assignments')).toBeHidden();
  const assignments = await request.get(`${API_BASE}/api/v1/sync/assignments`, { headers });
  const rows = (await assignments.json()) as Array<{ job_id: string; list_id: string }>;
  expect(rows.some((row) => row.job_id === jobId && row.list_id === listId)).toBe(true);

  // Cleanup.
  await page.evaluate(() => (window as unknown as { __syncWs?: WebSocket }).__syncWs?.close());
  await request.delete(`${API_BASE}/api/v1/jobs/${jobId}`, { headers });
  const utilities = await request.get(`${API_BASE}/api/v1/sync/utilities`, { headers });
  for (const utility of (await utilities.json()) as Array<{ id: string; name: string }>) {
    if (utility.name.startsWith('E2E laptop')) {
      try {
        await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
      } catch {
        // A stale socket/token can make the delete flaky; the assertion below is
        // scoped to the utility created by this test anyway.
      }
    }
  }
});

// The settings dialog is organised by plugin category (Audio / Video / Lighting /
// General), and every enable toggle must survive the save round trip. The backend
// allowlist used to silently drop "shure". FreeShow was removed (#385), so Video only offers
// ATEM / HyperDeck.
test('settings are grouped by domain and the Shure/video toggles persist', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}` };
  const created = await request.post(`${API_BASE}/api/v1/sync/utilities`, {
    headers,
    data: { name: `Grouped settings ${Date.now()}` },
  });
  const utility = (await created.json()) as { id: string };

  await page.goto('/sync-utilities');
  await page.getByTestId(`sync-utility-menu-${utility.id}`).click();
  await page.getByTestId(`sync-settings-${utility.id}`).click();

  // One section per category; Audio is open by default, the others collapsed.
  await expect(page.getByTestId('sync-settings-section-audio')).toBeVisible();
  await expect(page.getByTestId('sync-settings-section-video')).toBeVisible();
  await expect(page.getByTestId('sync-settings-section-lighting')).toBeVisible();
  await expect(page.getByTestId('sync-settings-section-general')).toBeVisible();
  await expect(page.getByTestId('sync-settings-ms-url')).toBeVisible();
  await expect(page.getByTestId('sync-settings-video-url')).toHaveCount(0);
  // Ontime is general, not an Audio toggle.
  await expect(page.getByTestId('sync-settings-domain-ontime')).toHaveCount(0);

  // Shure wireless lives under Audio, ATEM / HyperDeck under Video. Click the toggle labels
  // (the same proven pattern as the Ontime domain checkbox in mic-plan.spec.ts).
  await page
    .getByTestId('sync-settings-domains-audio')
    .getByText('Shure wireless', { exact: true })
    .click();
  await page.getByTestId('sync-settings-section-video-toggle').click();
  await expect(
    page.getByTestId('sync-settings-domains-video').getByText('FreeShow', { exact: true })
  ).toHaveCount(0);
  await page
    .getByTestId('sync-settings-domains-video')
    .getByText('ATEM / HyperDeck', { exact: true })
    .click();
  // Link log level (protocol 27) is saved with the rest and pushed to the utility.
  await page.getByTestId('sync-settings-log-level').click();
  await page.getByRole('option', { name: 'DEBUG', exact: true }).click();
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes(`/sync/utilities/${utility.id}/settings`) &&
        response.request().method() === 'PATCH'
    ),
    page.getByTestId('sync-settings-save').click(),
  ]);

  const rows = await request.get(`${API_BASE}/api/v1/sync/utilities`, { headers });
  const stored = (
    (await rows.json()) as Array<{ id: string; settings: { domains: string[]; log_level: string } }>
  ).find((candidate) => candidate.id === utility.id);
  expect(stored!.settings.domains).toEqual(expect.arrayContaining(['shure', 'video']));
  expect(stored!.settings.log_level).toBe('DEBUG');
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});

// A read-only user sees the Link utilities and their status, but no actions (release review
// 2026-12-16): the API refuses them, and the page does not offer them either.
test('a read-only user sees the utilities but no actions', async ({ page, request }) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}` };
  const utility = (await (
    await request.post(`${API_BASE}/api/v1/sync/utilities`, { headers, data: { name: `Viewer ${Date.now()}` } })
  ).json()) as { id: string };
  const email = `viewer-${Date.now()}@stagewire.test`;
  const created = await request.post(`${API_BASE}/api/v1/auth/users`, {
    headers,
    data: { email, password: 'Test1234!', role: 'viewer' },
  });
  expect(created.status()).toBe(201);
  const userId = ((await created.json()) as { id: string }).id;
  const session = (await (
    await request.post(`${API_BASE}/api/v1/auth/login`, { data: { email, password: 'Test1234!' } })
  ).json()) as { access_token: string; user: unknown };

  const viewer = await page.context().browser()!.newPage();
  await viewer.addInitScript(
    ([token, user]) => {
      localStorage.setItem('sw_access_token', token);
      localStorage.setItem('sw_user', user);
    },
    [session.access_token, JSON.stringify(session.user)],
  );
  await viewer.goto('/sync-utilities');
  await expect(viewer.getByTestId(`sync-utility-${utility.id}`)).toBeVisible();
  await expect(viewer.getByTestId('sync-register')).toHaveCount(0);
  await expect(viewer.getByTestId('sync-send')).toHaveCount(0);
  await expect(viewer.getByTestId('video-sync-push')).toHaveCount(0);
  await viewer.getByTestId(`sync-utility-menu-${utility.id}`).click();
  // the read-only console check stays; the actions are gone
  await expect(viewer.getByTestId(`sync-drift-${utility.id}`)).toBeVisible();
  for (const action of ['rename', 'clear-stale', 'restart', 'settings', 'regenerate', 'revoke']) {
    await expect(viewer.getByTestId(`sync-${action}-${utility.id}`)).toHaveCount(0);
  }
  await viewer.close();
  await request.delete(`${API_BASE}/api/v1/auth/users/${userId}`, { headers });
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});
