import { test, expect } from '@playwright/test';
import { resolve } from 'path';
import { API_BASE, ensureAdmin, login } from './helpers';

// Base scenes are imported per channel list from the job-level Import dropdown,
// then consumed by the matching console exporter.
test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test('import a Mixing Station base for a channel list and export a patched scene', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}` };
  const jobRes = await request.post(`${API_BASE}/api/v1/jobs`, {
    headers,
    data: { title: `Base Import ${Date.now()}` },
  });
  const jobId = (await jobRes.json()).id as string;
  const listId = (
    await (
      await request.post(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, {
        headers,
        data: { name: 'FOH', position: 0 },
      })
    ).json()
  ).id as string;

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await page.getByTestId('channel-list-editor').waitFor();
  await page.getByTestId('import-menu').click();
  await page.getByTestId('import-ms-base').click();
  await expect(page.getByTestId('base-list-select')).toBeVisible();
  await page.getByTestId('base-list-select').click();
  await page.getByRole('option', { name: 'FOH' }).click();
  // through the dialog's own button, so the hidden file input it clicks is checked too (#378)
  const chooser = page.waitForEvent('filechooser');
  await page.getByTestId('base-choose-file').click();
  await (await chooser).setFiles(resolve(__dirname, 'fixtures/mixing_station_base.msz'));
  await page.getByTestId('base-upload').click();
  await expect(page.getByText('Base scene imported')).toBeVisible();
  // The dialog closes on success; the API is the authoritative check.
  const stored = await request.get(
    `${API_BASE}/api/v1/jobs/${jobId}/graph/lists/${listId}/base-files`,
    { headers },
  );
  expect((await stored.json())[0].kind).toBe('mixing_station');

  await page.getByTestId('export-menu').click();
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByTestId('export-mixing_station_scene').click(),
  ]);
  expect(download.suggestedFilename()).toContain('.msz');

  await request.delete(`${API_BASE}/api/v1/jobs/${jobId}`, { headers });
});
