import { test, expect } from '@playwright/test';
import { API_BASE, ensureAdmin, login } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test('video sync assignments, telemetry and approval prompts', async ({ page, request }) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `Video sync ${Date.now()}-${Math.random().toString(36).slice(2, 7)}` },
    })
  ).json();
  const utility = await (
    await request.post(`${API_BASE}/api/v1/sync/utilities`, {
      headers,
      data: { name: `Stagewire Link video ${Date.now()}-${Math.random().toString(36).slice(2, 7)}` },
    })
  ).json();
  const batch = await (
    await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/devices/batch`, {
      headers,
      data: [{ domain: 'video', kind: 'switcher', name: 'ATEM' }],
    })
  ).json();
  const switcher = batch[0];
  await request.put(
    `${API_BASE}/api/v1/jobs/${job.id}/video/devices/${switcher.id}/streaming/primary`,
    {
      headers,
      data: { platform: 'youtube', active: true, secret: 'top-secret-key' },
    },
  );
  await request.patch(
    `${API_BASE}/api/v1/jobs/${job.id}/video/devices/${switcher.id}/config`,
    { headers, data: { role: 'switcher', system_standard: '1080p50' } },
  );

  // Earlier failed runs leave utilities behind; a long pick list virtualises
  // options and hides the one we just created.
  const existing = await (await request.get(`${API_BASE}/api/v1/sync/utilities`, { headers })).json();
  for (const item of existing) {
    // only leftovers from earlier runs: one made in the last 10 minutes may belong to a copy of this
    // test running right now (tests run in parallel)
    const stale = Date.now() - new Date(item.created_at).getTime() > 10 * 60_000;
    if (String(item.name).startsWith('Stagewire Link video') && item.id !== utility.id && stale) {
      await request.delete(`${API_BASE}/api/v1/sync/utilities/${item.id}`, { headers });
    }
  }
  await page.goto('/sync-utilities');
  await page.getByTestId('video-sync-card').waitFor();

  // Push video devices to a utility via the UI.
  // a click before the utilities have loaded opens no menu (seen under a loaded CI run): reopen
  // until the new utility is offered
  await expect(async () => {
    await page.keyboard.press('Escape');
    await page.getByTestId('video-sync-utility').click();
    await expect(page.getByRole('option', { name: utility.name })).toBeVisible({ timeout: 2000 });
  }).toPass({ timeout: 20_000 });
  await page.getByRole('option', { name: utility.name }).click();
  await page.getByTestId('video-sync-job').click();
  await page.getByRole('option', { name: job.title }).click();
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/sync/video/assignments') &&
        response.request().method() === 'POST',
    ),
    page.getByTestId('video-sync-push').click(),
  ]);
  const assignments = await (
    await request.get(`${API_BASE}/api/v1/sync/video/assignments?job_id=${job.id}`, { headers })
  ).json();
  expect(assignments).toHaveLength(1);

  // Seed telemetry with a post-sync config change; the prompt must appear live
  // on the sync-utilities observer socket without polling.
  const assignment = assignments[0];
  await page.evaluate(
    ({ url, token, assignmentId, deviceId }) => {
      const ws = new WebSocket(`${url}/ws/sync-utilities?token=${token}`);
      (window as unknown as { __videoWs: WebSocket }).__videoWs = ws;
      ws.onopen = () =>
        ws.send(
          JSON.stringify({
            type: 'video.telemetry',
            payload: {
              assignment_id: assignmentId,
              revision: 1,
              devices: [
                {
                  identifier: '192.168.1.10',
                  device_id: deviceId,
                  config: { system_standard: '2160p50' },
                  streaming: [],
                  labels: {},
                },
              ],
            },
          }),
        );
    },
    {
      url: `${API_BASE.replace(/^http/, 'ws')}/api/v1`,
      token: utility.token,
      assignmentId: assignment.id,
      deviceId: switcher.id,
    },
  );
  await expect(page.getByTestId(/^video-sync-proposal-/).first()).toBeVisible({ timeout: 15000 });
  await expect
    .poll(async () => {
      const response = await request.get(
        `${API_BASE}/api/v1/sync/video/proposals?job_id=${job.id}&status=pending`,
        { headers },
      );
      return (await response.json()).length;
    })
    .toBe(1);
  const proposals = await (
    await request.get(`${API_BASE}/api/v1/sync/video/proposals?job_id=${job.id}&status=pending`, {
      headers,
    })
  ).json();
  expect(proposals).toHaveLength(1);
  expect(JSON.stringify(proposals)).not.toContain('top-secret-key');

  await Promise.all([
    page.waitForResponse((response) => response.url().includes('/approve')),
    page.getByTestId(`video-proposal-approve-${proposals[0].id}`).click(),
  ]);
  const config = await (
    await request.get(`${API_BASE}/api/v1/jobs/${job.id}/video/devices/${switcher.id}/config`, {
      headers,
    })
  ).json();
  expect(config.system_standard).toBe('2160p50');

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});
