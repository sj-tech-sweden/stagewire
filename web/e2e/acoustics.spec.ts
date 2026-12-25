import { test, expect, Page, APIRequestContext } from '@playwright/test';
import { ensureAdmin, login, API_BASE, toggleOverlay } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function post(request: APIRequestContext, headers: Record<string, string>, path: string, data: object) {
  const res = await request.post(`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

async function seed(page: Page, request: APIRequestContext, mainRotation = 180) {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', {
    title: `E2E Acoustics ${Date.now()}`,
    venue_width_cm: 1000,
    venue_height_cm: 600,
    stage_width_cm: 600,
    stage_height_cm: 300,
  });
  // a main facing down the venue (rotation 180 unless a test needs it unrotated) and a sub in the corner
  await post(request, headers, `/jobs/${job.id}/plot-elements`, {
    element_type: 'speaker_main',
    position_x: 200,
    position_y: 0,
    width_cm: 60,
    height_cm: 60,
    rotation: mainRotation,
    coverage_angle_h: 90,
    sensitivity_db: 98,
    rated_power_w: 400,
    mount_height_cm: 250,
  });
  await post(request, headers, `/jobs/${job.id}/plot-elements`, {
    element_type: 'speaker_sub',
    label: 'Sub L',
    position_x: 0,
    position_y: 0,
  });
  return { jobId: job.id as string, headers };
}

test('the speaker coverage layer shows the level summary and the acoustics dialog lists room modes', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId, headers } = await seed(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);

  // the layer reports the average level and how much of the area reaches the target
  await toggleOverlay(page, 'layer-coverage');
  await expect(page.getByTestId('coverage-stats')).toContainText(/dB/);

  await page.getByTestId('open-acoustics').click();
  await expect(page.getByTestId('acoustics-dialog')).toBeVisible();
  await expect(page.getByTestId('acoustics-level-summary')).toBeVisible();

  // no ceiling height yet: the dialog asks for it, and saving it fills the mode list
  await expect(page.getByTestId('acoustics-missing-ceiling')).toBeVisible();
  await page.getByTestId('acoustics-ceiling').fill('300');
  await page.getByTestId('acoustics-ceiling-save').click();
  // 10 m long: the lowest mode is the length axial, c / 2L = 17.2 Hz
  await expect(page.getByTestId('mode-1-0-0')).toContainText('17.2 Hz');
  await expect(page.getByTestId('acoustics-subs')).toContainText('Sub L');
  const job = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}`, { headers })).json();
  expect(job.venue_ceiling_height_cm).toBe(300);

  // picking a mode paints where it is loud and where it is silent
  await page.getByTestId('mode-1-0-0').click();
  await expect(page.getByTestId('acoustics-pressure')).toBeVisible();
  const painted = await page.getByTestId('acoustics-pressure').evaluate((el: HTMLCanvasElement) => el.width > 0);
  expect(painted).toBe(true);

  // a higher target level lowers the share of the area that reaches it
  const before = await page.getByTestId('acoustics-level-summary').innerText();
  await page.getByTestId('acoustics-target').fill('125');
  await page.getByTestId('acoustics-target').press('Enter');
  await expect(page.getByTestId('acoustics-level-summary')).not.toHaveText(before);
  // the target level is the job's own setting (so the PDF report uses it), not a browser's
  await expect
    .poll(async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}`, { headers })).json()).target_spl_db)
    .toBe(125);
});

test('the acoustic inputs of a speaker can be typed in its inspector and are saved', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  // unrotated: the canvas turns an element about its top-left corner, so its box is where the click goes
  const { jobId, headers } = await seed(page, request, 0);
  await page.goto(`/jobs/${jobId}/workspace`);
  // Speakers are plot elements, which the gear table leaves out: select the main speaker on the
  // canvas. It is 60 x 60 cm with its top-left at (200, 0), so (230, 30) is its middle.
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toHaveAttribute('data-canvas-devices', '2');
  await page.getByTestId('canvas-fit').click();
  await canvas.scrollIntoViewIfNeeded();
  let area = (await canvas.boundingBox())!;
  let zoom = Number(await canvas.getAttribute('data-zoom'));
  // the fit settles over a few frames: read the geometry again until it stops moving
  await expect
    .poll(async () => {
      const next = { box: (await canvas.boundingBox())!, zoom: Number(await canvas.getAttribute('data-zoom')) };
      const settled = next.zoom === zoom && next.box.x === area.x && next.box.y === area.y;
      area = next.box;
      zoom = next.zoom;
      return settled;
    })
    .toBe(true);
  await page.mouse.click(area.x + 230 * zoom, area.y + 30 * zoom);

  await page.getByTestId('place-pitch').fill('12');
  await page.getByTestId('place-pitch').press('Enter');
  await page.getByTestId('speaker-sensitivity').fill('101');
  await page.getByTestId('speaker-sensitivity').press('Enter');

  await expect
    .poll(async () => {
      const res = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/plot-elements`, { headers });
      const speakers = (await res.json()).filter((e: { element_type: string }) => e.element_type === 'speaker_main');
      return [speakers[0]?.tilt_deg, speakers[0]?.sensitivity_db];
    })
    .toEqual([12, 101]);

  // out-of-range input is clamped to what the API allows instead of being saved as typed
  await page.getByTestId('place-pitch').fill('120');
  await page.getByTestId('place-pitch').press('Enter');
  await expect
    .poll(async () => {
      const res = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/plot-elements`, { headers });
      return (await res.json()).find((e: { element_type: string }) => e.element_type === 'speaker_main')?.tilt_deg;
    })
    .toBe(90);
});

test('a venue keeps its ceiling height and a job inherits it', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await post(request, headers, '/venues', {
    name: `E2E Ceiling ${Date.now()}`,
    venue_width_cm: 1200,
    venue_height_cm: 800,
    ceiling_height_cm: 450,
  });
  const job = await post(request, headers, '/jobs', { title: `E2E Ceiling Job ${Date.now()}` });
  const assigned = await request.put(`${API_BASE}/api/v1/jobs/${job.id}/venue`, {
    headers,
    data: { venue_id: venue.id },
  });
  expect((await assigned.json()).venue_ceiling_height_cm).toBe(450);

  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/jobs/${job.id}/workspace`);
  await page.getByTestId('open-acoustics').click();
  // the ceiling is known, so the dialog goes straight to the modes
  await expect(page.getByTestId('acoustics-missing-ceiling')).toHaveCount(0);
  await expect(page.getByTestId('acoustics-modes')).toBeVisible();
});

test('a venue base rig has the speaker level layer and saves its target level on the venue', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await post(request, headers, '/venues', {
    name: `E2E Rig Level ${Date.now()}`,
    venue_width_cm: 1000,
    venue_height_cm: 600,
    ceiling_height_cm: 400,
  });
  // a main speaker in the base rig, facing down the venue
  const put = await request.put(`${API_BASE}/api/v1/venues/${venue.id}/graph`, {
    headers,
    data: {
      devices: [
        {
          id: crypto.randomUUID(),
          domain: 'other',
          kind: 'plot_element',
          name: 'Main',
          attributes: { element_type: 'speaker_main', label: 'Main', coverage_angle_h: 90, sensitivity_db: 98 },
          canvas_x_cm: 200,
          canvas_y_cm: 0,
          canvas_rotation: 180,
          ports: [],
        },
      ],
      edges: [],
    },
  });
  expect(put.status(), await put.text()).toBeLessThan(300);

  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/venues/${venue.id}/base-rig`);
  await toggleOverlay(page, 'layer-coverage');
  await expect(page.getByTestId('coverage-stats')).toContainText(/dB/);

  await page.getByTestId('open-acoustics').click();
  // the ceiling is on the venue, so the modes are listed straight away
  await expect(page.getByTestId('acoustics-modes')).toBeVisible();
  await page.getByTestId('acoustics-target').fill('110');
  await page.getByTestId('acoustics-target').press('Enter');
  await expect
    .poll(async () => (await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers })).json()).target_spl_db)
    .toBe(110);

  // a picked mode is also painted on the venue plan, not only inside the dialog
  await page.getByTestId('mode-1-0-0').click();
  await page.getByTestId('acoustics-dialog').getByRole('button', { name: 'Close', exact: true }).click();
  await expect(page.getByTestId('acoustics-dialog')).toBeHidden();
  await expect(page.getByTestId('mode-stats')).toContainText(/1, 0, 0/);
  await expect(page.getByTestId('workspace-canvas')).toHaveAttribute('data-has-modes', 'true');
});

test('hovering the level map reads the level at that point', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId } = await seed(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);
  await toggleOverlay(page, 'layer-coverage');
  await expect(page.getByTestId('coverage-stats')).toContainText(/dB/);
  await expect(page.getByTestId('workspace-canvas')).toHaveAttribute('data-has-coverage', 'true');

  const box = await page.getByTestId('workspace-canvas').boundingBox();
  await page.mouse.move(box!.x + 260, box!.y + 220);
  await expect(page.getByTestId('coverage-probe')).toContainText(/dB SPL/);
  // moving to another cell changes the readout rather than leaving a stale value
  const before = await page.getByTestId('coverage-probe').innerText();
  await page.mouse.move(box!.x + 420, box!.y + 300);
  await expect(page.getByTestId('coverage-probe')).not.toHaveText(before);
});

test('picking a room mode paints its pressure pattern over the venue plan', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId } = await seed(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);

  await page.getByTestId('open-acoustics').click();
  await page.getByTestId('acoustics-ceiling').fill('300');
  await page.getByTestId('acoustics-ceiling-save').click();
  await expect(page.getByTestId('mode-1-0-0')).toBeVisible();
  await page.getByTestId('mode-1-0-0').click();

  // the same pattern is now an overlay on the plan, not just the small canvas in the dialog
  await page.getByTestId('acoustics-dialog').getByRole('button', { name: 'Close', exact: true }).click();
  await expect(page.getByTestId('acoustics-dialog')).toBeHidden();
  await expect(page.getByTestId('mode-stats')).toContainText(/1, 0, 0/);
  await expect(page.getByTestId('workspace-canvas')).toHaveAttribute('data-has-modes', 'true');

  const box = await page.getByTestId('workspace-canvas').boundingBox();
  await page.mouse.move(box!.x + 260, box!.y + 220);
  await expect(page.getByTestId('coverage-probe')).toContainText(/Mode pressure/);
});
