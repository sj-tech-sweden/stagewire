import { test, expect } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

// Gear on the plan can be given the look of any "Add gear" preset from the inspector.
test('a placed device offers the look picker and keeps the pick', async ({ page, request }) => {
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, { headers, data: { title: `Look ${Date.now()}` } })
  ).json();
  const device = await (
    await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/audio-devices`, {
      headers,
      data: { name: 'AR2412', device_type: 'analog_stagebox' },
    })
  ).json();
  const placed = await request.patch(`${API_BASE}/api/v1/jobs/${job.id}/graph/devices/${device.id}`, {
    headers,
    data: { canvas_x_cm: 200, canvas_y_cm: 150, expected_revision: device.revision },
  });
  expect(placed.status(), await placed.text()).toBe(200);

  await page.setViewportSize({ width: 1500, height: 900 });
  await page.goto(`/jobs/${job.id}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  await page
    .getByTestId('workspace-table')
    .locator('tbody tr')
    .filter({ has: page.locator('input') })
    .first()
    .locator('td')
    .nth(1)
    .click();

  await expect(page.getByTestId('inspector-panel')).toBeVisible();
  await expect(page.getByTestId('gear-rotation')).toBeVisible();
  const look = page.getByTestId('gear-look');
  await expect(look).toBeVisible();
  await look.click();
  await page.getByRole('option', { name: /Microphone/i }).first().click();
  await expect(look).toHaveValue(/Microphone/i);
});
