import { test, expect } from '@playwright/test';
import { API_BASE, ensureAdmin, login } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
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
  await request.post(`${API_BASE}/api/v1/sync/assignments`, {
    headers,
    data: { utility_id: utility.id, job_id: job.id, list_id: list.id },
  });

  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await page.getByTestId('console-tab-profile').waitFor();
  await page.getByTestId('console-tab-sync').click();

  // Every pushed utility gets its own status badge, stats and settings action.
  await expect(page.getByTestId('console-sync-status-badge')).toBeVisible();
  await expect(page.getByTestId('console-sync-stats')).toBeVisible();
  await expect(
    page.getByTestId(`console-sync-settings-${utility.id}`),
  ).toBeEnabled();

  await page.getByTestId(`console-sync-settings-${utility.id}`).click();
  await expect(page.getByTestId('console-sync-settings-url')).toBeVisible();
  await page.getByTestId('console-sync-settings-url').fill('http://127.0.0.1:8080');
  await page.getByTestId('console-sync-settings-save').click();
  await expect(page.getByTestId('console-sync-settings-url')).toBeHidden();

  await page.getByTestId('console-sync-manage').click();
  await expect(page).toHaveURL(new RegExp(`/sync-utilities\\?utility=${utility.id}`));
  await expect(page.getByTestId('sync-settings-ms-url')).toBeVisible();

  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
});
