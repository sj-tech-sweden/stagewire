import { test, expect } from '@playwright/test';
import { API_BASE, ensureAdmin, login } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test('video list cards replace the table before it needs sideways scrolling', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `Video scroll ${Date.now()}` },
    })
  ).json();
  const list = await (
    await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/video-lists`, {
      headers,
      data: { name: 'Cams' },
    })
  ).json();
  await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/devices/batch`, {
    headers,
    data: [
      {
        domain: 'video',
        kind: 'video_input',
        name: 'Cam 1',
        attributes: { list_id: list.id, input_number: 1 },
      },
      { domain: 'video', kind: 'switcher', name: 'ATEM' },
    ],
  });

  await page.setViewportSize({ width: 1000, height: 800 });
  await page.goto(`/jobs/${job.id}/workspace?view=video`);
  await expect(page.getByTestId('video-video_input-cards')).toBeVisible();
  await expect(page.getByTestId('video-video_input-table')).toHaveCount(0);

  const overflow = await page.evaluate(() => {
    const card = document.querySelector('[data-testid="video-io-card"]');
    if (!card) return -1;
    return card.scrollWidth - card.clientWidth;
  });
  expect(overflow).toBeLessThanOrEqual(1);

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
});

test('a MultiView can be created manually and persisted', async ({ page, request }) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `Manual MultiView ${Date.now()}` },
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

  await page.goto(`/jobs/${job.id}/workspace?view=video`);
  await page.getByTestId('video-io-card').waitFor();
  await page.getByTestId('video-tab-multiview').click();
  await page.getByTestId('video-multiview-device').click();
  await page.getByRole('option', { name: 'ATEM' }).click();

  await page.getByTestId('video-multiview-add').click();
  await page.getByTestId('video-new-multiview-name').fill('Program feed');
  await page.getByTestId('video-new-multiview-layout').click();
  await page.getByRole('option', { name: '1+7' }).click();
  await page.getByTestId('video-new-multiview-windows').fill('8');
  await page.getByTestId('video-create-multiview').click();
  await expect(page.getByTestId('video-multiview-card')).toHaveCount(1);
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/video/devices/') && response.request().method() === 'PATCH',
    ),
    page.getByTestId('video-multiview-save').click(),
  ]);

  const config = await (
    await request.get(`${API_BASE}/api/v1/jobs/${job.id}/video/devices/${device.id}/config`, {
      headers,
    })
  ).json();
  expect(config.multiviews).toHaveLength(1);
  expect(config.multiviews[0].name).toBe('Program feed');
  expect(config.multiviews[0].layout).toBe('1+7');
  expect(config.multiviews[0].windows).toHaveLength(8);

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
});
