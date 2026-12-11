import { test, expect } from '@playwright/test';
import { API_BASE, ensureAdmin, login } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

// Also covers streaming profiles added or removed by another client appearing live.
test('video card configures switcher, multiview, streaming and validation', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `Video switcher ${Date.now()}` },
    })
  ).json();
  const batch = await (
    await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/devices/batch`, {
      headers,
      data: [
        { domain: 'video', kind: 'camera', name: 'Camera A' },
        { domain: 'video', kind: 'switcher', name: 'ATEM' },
      ],
    })
  ).json();
  const [camera, switcher] = batch;
  await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/video-lists`, {
    headers,
    data: { name: 'Cams' },
  });
  const config = {
    role: 'switcher',
    system_standard: '1080p50',
    bus_tap_points: {},
    ports: [{ id: 'in1', connector: 'sdi', direction: 'in', formats: ['1080p50'] }],
    buses: [{ id: 'aux-1', kind: 'aux', index: 1, name: 'Aux 1', source: '' }],
    multiviews: [
      {
        id: '1',
        name: 'MultiView 1',
        layout: '2x2',
        windows: [{ index: 0, source: 'Cam 1', label: 'Cam 1' }],
      },
    ],
  };
  await request.patch(
    `${API_BASE}/api/v1/jobs/${job.id}/video/devices/${switcher.id}/config`,
    { headers, data: config },
  );

  await page.goto(`/jobs/${job.id}/workspace?view=video`);
  await page.getByTestId('video-io-card').waitFor();

  // Switcher tab mirrors the sound console card: device + format + save.
  await page.getByTestId('video-tab-switcher').click();
  await page.getByTestId('video-config-device').click();
  await page.getByRole('option', { name: 'ATEM' }).click();
  await expect(page.getByTestId('video-config-device')).toBeVisible();
  await expect(page.getByTestId('video-system-standard')).toBeVisible();
  await expect(page.getByTestId('video-bus-row').first()).toBeVisible();

  // MultiView windows are cards on every screen so they stay editable on phones.
  await page.getByTestId('video-tab-multiview').click();
  await expect(page.getByTestId('video-multiview-card')).toBeVisible();
  await expect(page.getByTestId('video-multiview-window').first()).toBeVisible();
  await page.getByTestId('video-window-label-0-0').fill('Cam 1 label');
  await page.getByTestId('video-multiview-save').click();

  // Streaming secrets are write-only in the UI.
  await page.getByTestId('video-tab-streaming').click();
  await page.getByTestId('video-add-profile').click();
  await page.getByTestId('video-profile-secret-0').fill('secret-key');
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/streaming/') && response.request().method() === 'PUT'
    ),
    page.getByTestId('video-profile-save-0').click(),
  ]);
  await expect(page.getByTestId('video-stream-profile')).toHaveCount(1);
  const profiles = await (
    await request.get(
      `${API_BASE}/api/v1/jobs/${job.id}/video/devices/${switcher.id}/streaming`,
      { headers },
    )
  ).json();
  expect(profiles.some((p) => p.has_secret)).toBe(true);
  expect(JSON.stringify(profiles)).not.toContain('secret-key');

  // Another client adds a profile and removes it again: the open streaming tab follows
  // (graph.device.upsert from the streaming routes).
  const backup = `${API_BASE}/api/v1/jobs/${job.id}/video/devices/${switcher.id}/streaming/backup`;
  expect((await request.put(backup, { headers, data: { platform: 'twitch' } })).status()).toBe(200);
  await expect(page.getByTestId('video-stream-profile')).toHaveCount(2);
  expect((await request.delete(backup, { headers })).status()).toBe(204);
  await expect(page.getByTestId('video-stream-profile')).toHaveCount(1);

  await page.getByTestId('video-tab-validate').click();
  await page.getByTestId('video-validate-refresh').click();
  await expect(page.getByText(/No format conflicts|format differs/i).first()).toBeVisible();

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
});
