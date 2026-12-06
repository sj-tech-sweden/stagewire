import { test, expect } from '@playwright/test';
import { API_BASE, ensureAdmin, login } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

// A helper to hold a Playwright-intercepted socket so a test can inject a server->page frame.
// Structural type only: the specs are transpiled by Playwright, never type-checked in the build.
type InjectableSocket = { send: (message: string) => void } | null;

test('video template quick-add creates typed ports and the FreeShow editor saves the binding', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `FreeShow bridge ${Date.now()}` },
    })
  ).json();

  await page.goto(`/jobs/${job.id}/workspace?view=devices`);
  await expect(page.getByTestId('device-editor')).toBeVisible();
  await page.getByTestId('video-template-picker').click();
  await page.getByTestId('video-template-freeshow-playback').click();

  // The batch route publishes graph.device.upsert, so the device is live without a refresh.
  await expect
    .poll(async () => {
      const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json();
      return graph.devices.filter((device: { name: string }) => device.name === 'FreeShow Playback Machine').length;
    })
    .toBe(1);
  const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json();
  const device = graph.devices.find((item: { name: string }) => item.name === 'FreeShow Playback Machine');
  expect(device.domain).toBe('video');
  // The typed Port fields survive the POST (the old backend used to drop them).
  expect(device.ports.find((port: { connector: string }) => port.connector === 'ndi')).toMatchObject({
    protocol: 'NDI',
    video_role: 'playback',
    freeshow_output_id: 'PGM',
    stage_layout: 'Stage',
  });
  expect(device.freeshow).toMatchObject({ output_id: 'PGM', stage_layout: 'Stage' });

  // Edit the FreeShow endpoint in DeviceDialog: it is seeded from the read's top-level freeshow,
  // and saving writes attributes.freeshow through the graph PATCH (which merges attributes).
  await page.getByTestId('edit-device').first().click();
  await expect(page.getByTestId('device-name')).toHaveValue('FreeShow Playback Machine');
  await expect(page.getByTestId('freeshow-output-id')).toHaveValue('PGM');
  await expect(page.getByTestId('freeshow-stage-layout')).toHaveValue('Stage');
  await page.getByTestId('freeshow-show-name').fill('Christmas Service');
  await page.getByTestId('device-save').click();

  await expect
    .poll(async () => {
      const current = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json();
      return current.devices.find((item: { id: string }) => item.id === device.id)?.attributes?.freeshow?.show_name;
    })
    .toBe('Christmas Service');

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
});

test('a FreeShow binding typed on a brand-new device is saved', async ({ page, request }) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `FreeShow new device ${Date.now()}` },
    })
  ).json();

  await page.goto(`/jobs/${job.id}/workspace?view=devices`);
  await expect(page.getByTestId('device-editor')).toBeVisible();
  await page.getByTestId('new-device').click();
  await page.getByTestId('device-name').fill('Freeshow Box');
  await page.getByTestId('freeshow-output-id').fill('out-1');
  await page.getByTestId('freeshow-stage-layout').fill('Stage');
  await page.getByTestId('device-save').click();

  // The legacy create route ignores the free-form attributes bag, so the editor writes the
  // binding with a follow-up graph PATCH; it must not be silently dropped.
  await expect
    .poll(async () => {
      const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json();
      return graph.devices.find((item: { name: string }) => item.name === 'Freeshow Box')?.attributes?.freeshow?.output_id;
    })
    .toBe('out-1');

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
});

test('the readiness card renders a freeshow.readiness event from the job socket', async ({
  page,
  request,
}) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `FreeShow readiness ${Date.now()}` },
    })
  ).json();
  // A video list makes the Link tab reachable (its panel lives inside the video card's tabs).
  await request.post(`${API_BASE}/api/v1/jobs/${job.id}/graph/video-lists`, {
    headers,
    data: { name: 'Cams' },
  });

  let jobSocket: InjectableSocket = null;
  await page.routeWebSocket(/\/ws\/jobs\//, (ws) => {
    jobSocket = ws;
    ws.connectToServer();
  });
  await page.goto(`/jobs/${job.id}/workspace?view=video`);
  await page.getByTestId('video-io-card').waitFor();
  await page.getByTestId('video-tab-link').click();

  // Readiness is realtime only: with no report yet the card shows "waiting for Link".
  await expect(page.getByTestId('freeshow-readiness')).toBeVisible();
  await expect(page.getByTestId('freeshow-waiting')).toBeVisible();

  // Inject the report on the page's own job socket (drives the composable's onEvent handler).
  const payload = {
    job_id: job.id,
    utility_id: '00000000-0000-0000-0000-000000000000',
    reachable: true,
    transport: 'http',
    shows: [{ id: 's1', name: 'Sunday' }],
    outputs: [{ id: 'out-1', present: true }],
    variables: 12,
    warnings: [
      { code: 'missing_output', message: 'out-2 is not configured' },
      { code: 'future_code', message: 'Something a newer Link invented' },
    ],
    error: '',
    updated_at: Date.now(),
  };
  await expect.poll(() => Boolean(jobSocket)).toBe(true);
  jobSocket!.send(JSON.stringify({ type: 'freeshow.readiness', payload }));

  await expect(page.getByTestId('freeshow-status-connected')).toBeVisible();
  await expect(page.getByTestId('freeshow-waiting')).toHaveCount(0);
  await expect(page.getByTestId('freeshow-warning')).toHaveCount(2);
  // Known codes get friendly copy; an unknown code (FreeShowWarning.code is a plain string) falls
  // back to the raw message and the raw code instead of being dropped.
  await expect(page.getByTestId('freeshow-warning').first()).toContainText('planned output is missing');
  await expect(page.getByTestId('freeshow-warning').nth(1)).toContainText('Something a newer Link invented');
  await expect(page.getByTestId('freeshow-warning').nth(1)).toContainText('future_code');

  await request.delete(`${API_BASE}/api/v1/jobs/${job.id}`, { headers });
});

test('the Link utilities page shows a freeshow.status health badge', async ({ page, request }) => {
  await login(page);
  const jwt = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${jwt}`, 'Content-Type': 'application/json' };
  const utility = await (
    await request.post(`${API_BASE}/api/v1/sync/utilities`, {
      headers,
      data: { name: `FreeShow link ${Date.now()}` },
    })
  ).json();

  let observerSocket: InjectableSocket = null;
  await page.routeWebSocket(/\/ws\/sync-utilities/, (ws) => {
    observerSocket = ws;
    ws.connectToServer();
  });
  await page.goto('/sync-utilities');
  await expect(page.getByTestId(`sync-utility-${utility.id}`)).toBeVisible();
  await expect.poll(() => Boolean(observerSocket)).toBe(true);
  observerSocket!.send(
    JSON.stringify({
      type: 'freeshow.status',
      payload: {
        utility_id: utility.id,
        job_id: '00000000-0000-0000-0000-000000000000',
        reachable: false,
        warning_count: 2,
        updated_at: Date.now(),
      },
    }),
  );

  const badge = page.getByTestId(`freeshow-utility-badge-${utility.id}`);
  await expect(badge).toBeVisible();
  await expect(badge).toContainText('offline');

  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});
