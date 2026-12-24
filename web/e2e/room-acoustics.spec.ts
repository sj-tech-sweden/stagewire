import { test, expect, Page, APIRequestContext } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Acoustics over roofs and floors (#269, phase 3): room modes of a room that is not a box are solved
// in the background and arrive through the acoustics.ready event; the level map follows the canvas
// level picker and can add reflections; a speaker mounted into the roof is warned about.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function call(request: APIRequestContext, headers: Record<string, string>, method: string, path: string, data?: object) {
  const res = await request.fetch(`${API_BASE}/api/v1${path}`, { method, headers, data });
  expect(res.status(), `${method} ${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

const rect = (x: number, y: number, w: number, h: number) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];

// A small gable-roofed hall with a balcony: not a box, so its modes need the numerical solve. Small
// so the solve takes seconds, not a minute. The balcony height differs per run: solved modes are
// cached by geometry, so a room some earlier run already solved would skip the "computing" state.
const BALCONY_CM = 220 + Math.floor(Math.random() * 60);
// The gable hall, with its ridge at `ridgeCm`. Solved modes are cached by room shape on the server,
// so a test that must see the solve start uses a ridge of its own (see uniqueRidge): with the shared
// shape, another test running alongside may already have solved it and "computing" never shows.
const gable = (ridgeCm = 550) => [
  { id: 'ground', kind: 'floor', name: 'Ground floor', polygon: rect(0, 0, 800, 600), heights_cm: [0, 0, 0, 0], material: 'wood_floor' },
  { id: 'balcony', kind: 'floor', name: 'Balcony', polygon: rect(0, 450, 800, 150), heights_cm: [BALCONY_CM, BALCONY_CM, BALCONY_CM, BALCONY_CM], material: 'carpet' },
  { id: 'west', kind: 'roof', name: 'West pitch', polygon: rect(0, 0, 400, 600), heights_cm: [400, ridgeCm, ridgeCm, 400], material: 'metal' },
  { id: 'east', kind: 'roof', name: 'East pitch', polygon: rect(400, 0, 400, 600), heights_cm: [ridgeCm, 400, 400, ridgeCm], material: 'metal' },
];
const SURFACES = gable();
// a ridge between 5.01 and 5.99 m that no earlier run or other test is likely to have solved
const uniqueRidge = () => 501 + Math.floor(Math.random() * 99);

async function gableVenue(page: Page, request: APIRequestContext, surfaces = SURFACES) {
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await call(request, headers, 'POST', '/venues', {
    name: `E2E Gable ${Date.now()}`,
    venue_width_cm: 800,
    venue_height_cm: 600,
    stage_x_cm: 0,
    stage_y_cm: 0,
  });
  await call(request, headers, 'PATCH', `/venues/${venue.id}`, { surfaces });
  await call(request, headers, 'PUT', `/venues/${venue.id}/graph`, {
    devices: [
      {
        id: crypto.randomUUID(),
        domain: 'other',
        kind: 'plot_element',
        name: 'Main',
        attributes: { element_type: 'speaker_main', label: 'Main', coverage_angle_h: 90, sensitivity_db: 98, mount_height_cm: 250 },
        canvas_x_cm: 400,
        canvas_y_cm: 60,
        canvas_rotation: 180,
        ports: [],
      },
      {
        id: crypto.randomUUID(),
        domain: 'other',
        kind: 'plot_element',
        name: 'Sub',
        attributes: { element_type: 'speaker_sub', label: 'Sub L' },
        canvas_x_cm: 40,
        canvas_y_cm: 40,
        ports: [],
      },
    ],
    edges: [],
  });
  return { venueId: venue.id as string, headers };
}

test('a room that is not a box gets its modes solved in the background and shown when ready', async ({ page, request }) => {
  test.setTimeout(150_000);
  const { venueId } = await gableVenue(page, request, gable(uniqueRidge()));
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/venues/${venueId}/base-rig`);
  await page.getByTestId('open-acoustics').click();

  // first open: the solve starts and the dialog says so (no box modes in the meantime)
  await expect(page.getByTestId('acoustics-computing')).toBeVisible();
  // then, without a reload, the acoustics.ready event brings the solved modes in
  await expect(page.getByTestId('acoustics-numeric')).toBeVisible({ timeout: 120_000 });
  await expect(page.getByTestId('acoustics-computing')).toBeHidden();
  await expect(page.getByTestId('mode-n1')).toContainText('Mode 1');
  await expect(page.getByTestId('acoustics-subs')).toContainText('Sub L');

  // a solved mode paints its pressure pattern, like a box mode
  await page.getByTestId('mode-n1').click();
  await expect(page.getByTestId('acoustics-pressure')).toBeVisible();
});

test('the level map follows the canvas level and can add reflections', async ({ page, request }) => {
  const { venueId } = await gableVenue(page, request);
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/venues/${venueId}/base-rig`);
  await page.getByTestId('open-acoustics').click();
  await expect(page.getByTestId('acoustics-level')).toContainText('lowest floor');

  const reflected = page.waitForRequest((req) => req.url().includes('/coverage-level') && req.url().includes('reflections=true'));
  await page.getByTestId('acoustics-reflections').click();
  await reflected;
  await page.getByTestId('acoustics-dialog').getByRole('button', { name: 'Close', exact: true }).click();

  // the canvas level picker sets the level both maps are drawn for
  const onBalcony = page.waitForRequest((req) => req.url().includes('/coverage-level') && req.url().includes('level=balcony'));
  await page.getByTestId('tool-level').click();
  await page.getByTestId('tool-level-balcony').click();
  await page.getByTestId('open-acoustics').click();
  await onBalcony;
  await expect(page.getByTestId('acoustics-level')).toContainText('Listening on Balcony');
});

test('an object reaching above the roof over it is warned about in its inspector', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, headers, 'POST', '/jobs', {
    title: `E2E Roof ${Date.now()}`,
    venue_width_cm: 1000,
    venue_height_cm: 600,
    stage_width_cm: 600,
    stage_height_cm: 300,
  });
  await call(request, headers, 'PATCH', `/jobs/${job.id}`, { venue_ceiling_height_cm: 300 });
  await call(request, headers, 'POST', `/jobs/${job.id}/plot-elements`, {
    element_type: 'speaker_main',
    position_x: 200,
    position_y: 0,
    width_cm: 60,
    height_cm: 60,
    mount_height_cm: 250,
  });
  await page.goto(`/jobs/${job.id}/workspace`);
  // select the speaker on the canvas (as acoustics.spec.ts does): its middle is at (230, 30)
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toHaveAttribute('data-canvas-devices', '1');
  await page.getByTestId('canvas-fit').click();
  await canvas.scrollIntoViewIfNeeded();
  let area = (await canvas.boundingBox())!;
  let zoom = Number(await canvas.getAttribute('data-zoom'));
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

  // the old mount height (2.5 m to the centre of a 60 cm cabinet) is now its bottom at 2.2 m
  await expect(page.getByTestId('place-elevation')).toHaveValue('220');
  await expect(page.getByTestId('above-roof')).toHaveCount(0);
  await page.getByTestId('place-elevation').fill('260');
  await page.getByTestId('place-elevation').press('Enter');
  // its top (2.6 + 0.6 m) is above the 3 m roof
  await expect(page.getByTestId('above-roof')).toContainText('3.20 m');
  await expect(page.getByTestId('above-roof')).toContainText('3.00 m');
});

test('an open acoustics dialog follows a change of the room shape', async ({ page, request }) => {
  // regression: the dialog reloaded its modes on a ceiling or sub change only, so after a roof edit
  // it kept the old room's modes (and picking one answered "Not a mode of this room")
  test.setTimeout(150_000);
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await call(request, headers, 'POST', '/venues', {
    name: `E2E Reshape ${Date.now()}`,
    venue_width_cm: 800,
    venue_height_cm: 600,
    ceiling_height_cm: 500,
    stage_x_cm: 0,
    stage_y_cm: 0,
  });
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByTestId('open-acoustics').click();
  // a plain box: its modes come from the formula
  await expect(page.getByTestId('mode-1-0-0')).toBeVisible();

  // someone else makes it a gable hall while the dialog stays open. The change reaches the page only
  // over the venue socket, and an event sent before that socket has connected is lost (no replay),
  // which happened under a loaded CI run. So repeat the (idempotent) write until the dialog follows.
  await expect(async () => {
    await call(request, headers, 'PATCH', `/venues/${venue.id}`, { surfaces: SURFACES });
    await expect(page.getByTestId('mode-1-0-0')).toHaveCount(0, { timeout: 3000 });
  }).toPass({ timeout: 20_000 });
  await expect(page.getByTestId('acoustics-computing').or(page.getByTestId('acoustics-numeric'))).toBeVisible();
});
