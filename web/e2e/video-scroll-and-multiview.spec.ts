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
  const list = await (
    await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/video-lists`, {
      headers,
      data: { name: 'Cams' },
    })
  ).json();
  const deviceResponse = await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/devices/batch`, {
    headers,
    data: [
      { domain: 'video', kind: 'switcher', name: 'ATEM' },
      {
        domain: 'video',
        kind: 'video_input',
        name: 'Cam 1',
        attributes: { list_id: list.id, input_number: 1 },
      },
      {
        domain: 'video',
        kind: 'video_input',
        name: 'Cam 2',
        attributes: { list_id: list.id, input_number: 2 },
      },
      {
        domain: 'video',
        kind: 'video_destination',
        name: 'Aux 1',
        attributes: { list_id: list.id, output_number: 1 },
      },
    ],
  });
  const [device, camOne, camTwo] = await deviceResponse.json();

  await page.goto(`/jobs/${job.id}/workspace?view=video`);
  await page.getByTestId('video-io-card').waitFor();
  await page.getByTestId('video-tab-multiview').click();
  await page.getByTestId('video-multiview-device').click();
  await page.getByRole('option', { name: 'ATEM' }).click();

  await page.getByTestId('video-multiview-add').click();
  await page.getByTestId('video-new-multiview-name').fill('Program feed');
  await page.getByTestId('video-new-multiview-layout').click();
  await page.getByRole('option', { name: 'ATEM 13 (1 large + 12)' }).click();
  // Selecting a real ATEM preset fills the window count automatically.
  await expect(page.getByTestId('video-new-multiview-windows')).toHaveValue('13');
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/video/devices/') && response.request().method() === 'PATCH',
    ),
    page.getByTestId('video-create-multiview').click(),
  ]);
  await expect(page.getByTestId('video-multiview-card')).toHaveCount(1);
  await expect(page.getByTestId('video-multiview-preview-0')).toBeVisible();
  await expect(page.getByTestId('video-multiview-quadrant-0-0').locator('.mv-preview-cell')).toHaveCount(1);
  await expect(page.getByTestId('video-multiview-preview-0').locator('.mv-quad-split')).toHaveCount(3);
  await expect(page.getByTestId('video-multiview-preview-0').locator('.mv-preview-cell')).toHaveCount(13);

  // The bigger preview cells are numbered and clickable; the source picker
  // offers Program/Preview as well as every output on the job.
  // Autofill follows ATEM's default: Preview, Program, then the job's inputs.
  await page.getByTestId('video-multiview-autofill-0').click();
  await expect(page.getByTestId('video-window-source-label-0-0')).toHaveText('Preview');
  await expect(page.getByTestId('video-window-source-label-0-1')).toHaveText('Program');
  await expect(page.getByTestId('video-window-source-label-0-2')).toHaveText('Cam 1');

  // Derived labels follow renames in the channel list; hand-typed ones do not.
  const camOneGraph = await (
    await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })
  ).json();
  const camOneRevision = camOneGraph.devices.find((d) => d.id === camOne.id).revision;
  const renameResponse = await request.patch(`${API_BASE}/api/v1/jobs/${job.id}/graph/devices/${camOne.id}`, {
    headers,
    data: { name: 'Cam 1 renamed', expected_revision: camOneRevision },
  });
  expect(renameResponse.ok()).toBeTruthy();
  await expect(page.getByTestId('video-window-source-label-0-2')).toHaveText('Cam 1 renamed');
  await page.getByTestId('video-window-label-0-3').fill('Operator label');
  await page.getByTestId('video-window-label-0-3').press('Tab');
  const camTwoRevision = camOneGraph.devices.find((d) => d.id === camTwo.id).revision;
  await request.patch(`${API_BASE}/api/v1/jobs/${job.id}/graph/devices/${camTwo.id}`, {
    headers,
    data: { name: 'Cam 2 renamed', expected_revision: camTwoRevision },
  });
  await expect(page.getByTestId('video-window-label-0-3')).toHaveValue('Operator label');

  await page.getByTestId('video-preview-window-0-0').click();
  await expect(page.getByTestId('windowPickerDialog')).toBeVisible();
  await expect(page.getByTestId('video-pick-program')).toBeVisible();
  await expect(page.getByTestId('video-pick-preview')).toBeVisible();
  await page.getByTestId('video-source-tab-outputs').click();
  await expect(page.getByText('Aux 1', { exact: true })).toBeVisible();
  await page.getByTestId('video-source-tab-special').click();
  await page.getByTestId('video-pick-program').click();
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/video/devices/') && response.request().method() === 'PATCH',
    ),
    page.getByTestId('video-picker-save').click(),
  ]);
  await expect(page.getByTestId('video-window-source-label-0-0')).toHaveText('Program');

  const config = await (
    await request.get(`${API_BASE}/api/v1/jobs/${job.id}/video/devices/${device.id}/config`, {
      headers,
    })
  ).json();
  expect(config.multiviews).toHaveLength(1);
  expect(config.multiviews[0].name).toBe('Program feed');
  expect(config.multiviews[0].layout).toBe('atem-13');
  expect(config.multiviews[0].windows).toHaveLength(13);
  expect(config.multiviews[0].windows[0].source).toBe('program');
  expect(config.multiviews[0].windows[1].source).toBe('program');
  expect(config.multiviews[0].windows[2].source).toBe(`device:${camOne.id}`);

  // Changing the preset on an existing MultiView resizes its window list.
  await page.getByTestId('video-layout-0').click();
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().includes('/video/devices/') && response.request().method() === 'PATCH',
    ),
    page.getByRole('option', { name: 'ATEM 4 (4 large)' }).click(),
  ]);
  await expect(page.getByTestId('video-window-count-0')).toHaveValue('4');

  // A reload must not lose the auto-saved MultiView.
  await page.reload();
  await page.getByTestId('video-io-card').waitFor();
  await page.getByTestId('video-tab-multiview').click();
  await expect(page.getByTestId('video-multiview-card')).toHaveCount(1);
  await expect(page.getByTestId('video-window-count-0')).toHaveValue('4');

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
});
