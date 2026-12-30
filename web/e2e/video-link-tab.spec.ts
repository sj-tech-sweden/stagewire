import { test, expect } from '@playwright/test';
import { API_BASE, ensureAdmin, login } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test('video Link tab manages assignments, telemetry and sync-back prompts', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `Video Link tab ${Date.now()}` },
    })
  ).json();
  const utility = await (
    await request.post(`${API_BASE}/api/v1/sync/utilities`, {
      headers,
      data: { name: `Link tab utility ${Date.now()}` },
    })
  ).json();
  await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/video-lists`, {
    headers,
    data: { name: 'Cams' },
  });
  const deviceResponse = await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/devices/batch`, {
    headers,
    data: [{ domain: 'video', kind: 'switcher', name: 'ATEM' }],
  });
  const device = (await deviceResponse.json())[0];
  await request.patch(
    `${API_BASE}/api/v1/jobs/${job.id}/video/devices/${device.id}/config`,
    { headers, data: { role: 'switcher', system_standard: '1080p50' } },
  );

  await page.goto(`/jobs/${job.id}/workspace?view=video`);
  await page.getByTestId('video-io-card').waitFor();
  await page.getByTestId('video-tab-link').click();
  await expect(page.getByTestId('video-link-no-assignments')).toBeVisible();

  await page.getByTestId('video-link-utility').click();
  await page.getByRole('option', { name: utility.name }).click();
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/sync/video/assignments') &&
        response.request().method() === 'POST',
    ),
    page.getByTestId('video-link-push').click(),
  ]);
  await expect(page.getByTestId(/^video-link-assignment-/)).toHaveCount(1);

  // Utility settings open in place (no navigation) on the Video category.
  await page.getByTestId(`video-link-settings-${utility.id}`).click();
  await expect(page.getByTestId('sync-settings-video-url')).toBeVisible();
  // LinkPanel opens the Video section by default, so Audio's fields are not rendered.
  await expect(page.getByTestId('sync-settings-section-video')).toBeVisible();
  await expect(page.getByTestId('sync-settings-ms-url')).toHaveCount(0);
  await expect(page.getByTestId('hyperdeck-tools-link')).toHaveAttribute(
    'href',
    'https://github.com/sj-tech-sweden/hyperdeck-tools',
  );
  await page.keyboard.press('Escape');

  const assignments = await (
    await request.get(`${API_BASE}/api/v1/sync/video/assignments?job_id=${job.id}`, { headers })
  ).json();
  await page.evaluate(
    ({ url, token, assignmentId, deviceId }) => {
      const ws = new WebSocket(`${url}/api/v1/ws/sync-utilities?token=${token}`);
      (window as unknown as { __linkWs: WebSocket }).__linkWs = ws;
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
                  transport: 'Recording',
                  remaining_seconds: 5400,
                },
              ],
            },
          }),
        );
    },
    {
      url: API_BASE.replace(/^http/, 'ws'),
      token: utility.token,
      assignmentId: assignments[0].id,
      deviceId: device.id,
    },
  );
  await expect(page.getByTestId(/^video-link-proposal-/)).toBeVisible({ timeout: 15000 });
  await expect(page.getByTestId('video-link-telemetry-192.168.1.10')).toContainText(
    /Recording\s*·\s*1 h 30 min left to record/,
  );

  await Promise.all([
    page.waitForResponse((response) => response.url().includes('/approve')),
    page.getByTestId(/^video-link-approve-/).first().click(),
  ]);
  const config = await (
    await request.get(`${API_BASE}/api/v1/jobs/${job.id}/video/devices/${device.id}/config`, {
      headers,
    })
  ).json();
  expect(config.system_standard).toBe('2160p50');

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});
