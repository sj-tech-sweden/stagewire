import { test, expect } from '@playwright/test';
import { API_BASE, ensureAdmin, login } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test('video setup discovers an ATEM directly from the Link utility', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `Video setup ${Date.now()}` },
    })
  ).json();
  const utility = await (
    await request.post(`${API_BASE}/api/v1/sync/utilities`, {
      headers,
      data: { name: `Setup utility ${Date.now()}` },
    })
  ).json();
  await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/video-lists`, {
    headers,
    data: { name: 'Cams' },
  });
  const deviceResponse = await request.post(
    `${API_BASE}/api/v1/jobs/${job.id}/graph/devices/batch`,
    {
      headers,
      data: [{ domain: 'video', kind: 'switcher', name: 'ATEM' }],
    },
  );
  const device = (await deviceResponse.json())[0];

  await request.post(`${API_BASE}/api/v1/sync/video/assignments`, {
    headers,
    data: { utility_id: utility.id, job_id: job.id },
  });
  await page.goto(`/jobs/${job.id}/workspace?view=video`);
  await page.getByTestId('video-io-card').waitFor();
  await page.getByTestId('video-tab-link').click();
  await page.getByTestId('video-link-status').waitFor();
  await page.getByTestId('video-link-utility').click();
  await page.getByRole('option', { name: utility.name }).click();
  await page.getByTestId('video-link-device-setup').click();
  await expect(page.getByTestId('video-device-setup-device')).toBeVisible();

  // Stand in for the Link utility: answer a discovery request on its socket.
  await page.evaluate(
    ({ url, token }) => {
      const ws = new WebSocket(`${url}/api/v1/ws/sync-utilities?token=${token}`);
      (window as unknown as { __setupWs: WebSocket }).__setupWs = ws;
      ws.onmessage = (event) => {
        const message = JSON.parse(event.data);
        if (message.type === 'video.discover') {
          ws.send(
            JSON.stringify({
              type: 'video.discover.result',
              payload: {
                request_id: message.payload.request_id,
                kind: 'atem',
                devices: [
                  {
                    identifier: '192.168.1.50',
                    ip: '192.168.1.50',
                    hostname: 'studio-atem',
                    model: 'ATEM Mini Pro',
                    source: 'udp_response',
                  },
                ],
              },
            }),
          );
        }
      };
    },
    { url: API_BASE.replace(/^http/, 'ws'), token: utility.token },
  );

  await Promise.all([
    page.waitForResponse((response) => response.url().includes('/sync/video/discover')),
    page.getByTestId('video-device-setup-discover').click(),
  ]);
  await expect
    .poll(async () => {
      const response = await request.get(`${API_BASE}/api/v1/sync/video/discovery`, {
        headers,
        params: { utility_id: utility.id, kind: 'atem' },
      });
      return (await response.json()).length;
    })
    .toBe(1);
  await expect(page.getByTestId('video-device-setup-result-192.168.1.50')).toBeVisible();
  await page.getByTestId('video-device-setup-result-192.168.1.50').click();
  await expect(page.getByTestId('video-device-setup-host')).toHaveValue('192.168.1.50');
  await expect(page.getByTestId('video-device-setup-model')).toHaveValue('ATEM Mini Pro');

  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/video/devices/') && response.request().method() === 'PATCH',
    ),
    page.getByTestId('video-device-setup-save').click(),
  ]);

  const config = await (
    await request.get(`${API_BASE}/api/v1/jobs/${job.id}/video/devices/${device.id}/config`, {
      headers,
    })
  ).json();
  expect(config.atem_host).toBe('192.168.1.50');
  expect(config.atem_model).toBe('ATEM Mini Pro');

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});
