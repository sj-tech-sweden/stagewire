import { test, expect, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Roofs and floors (#269, phase 2): the surfaces editor in the venue dialog and the level picker on
// the plot. The geometry itself is unit-tested (e2e/unit/surfaces.spec.ts) and validated by the API.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

const rect = (x: number, y: number, w: number, h: number) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
const VENUE = {
  venue_width_cm: 2000,
  venue_height_cm: 3000,
  stage_x_cm: 500,
  stage_y_cm: 100,
  stage_width_cm: 1000,
  stage_height_cm: 600,
  ceiling_height_cm: 700,
  stage_deck_height_cm: 100,
};

// Screen position (relative to the plan canvas) of a venue-cm point, from the canvas's own zoom and
// pan (geometry-canvas data-zoom / data-offset).
async function planPoint(page: Page, x: number, y: number) {
  const host = page.getByTestId('geometry-canvas');
  const zoom = Number(await host.getAttribute('data-zoom'));
  const [ox, oy] = (await host.getAttribute('data-offset'))!.split(',').map(Number);
  // whole pixels, as a real click lands
  return { x: Math.round(ox + x * zoom), y: Math.round(oy + y * zoom) };
}

async function openVenue(page: Page, name: string) {
  await page.goto('/venues');
  await page.getByText(name, { exact: true }).click();
  await expect(page.getByTestId('surfaces-panel')).toBeVisible();
}

test('a venue starts from its derived surfaces, takes presets, and saves them', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Surfaces ${Date.now()}`;
  const venue = await (await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } })).json();

  await openVenue(page, name);
  // nothing drawn: ground, deck and roof worked out from the fields
  await expect(page.getByTestId('surfaces-derived-chip')).toHaveCount(3);
  await page.getByTestId('surfaces-start').click();
  await expect(page.getByTestId('surface-row')).toHaveCount(3);

  await page.getByTestId('surfaces-add').click();
  await page.getByTestId('surfaces-preset-gable').click();
  await page.getByTestId('surfaces-add').click();
  await page.getByTestId('surfaces-preset-balcony').click();
  // the flat roof became two pitches, and a balcony was added: 5 rows
  await expect(page.getByTestId('surface-row')).toHaveCount(5);

  // the section view draws the profiles where the cut crosses them
  await page.getByTestId('venue-view').getByText('Section').click();
  await expect(page.getByTestId('section-canvas')).toBeVisible();
  await expect.poll(async () => Number(await page.getByTestId('section-canvas').getAttribute('data-profiles'))).toBeGreaterThan(3);

  // raise the balcony to 400 cm with its height field
  const balcony = page.locator('[data-surface-id="balcony"]');
  // QInput puts the test id on the native input itself
  const height = balcony.getByTestId('surface-height');
  await height.fill('400');
  await height.press('Tab');

  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByTestId('surfaces-panel')).toBeHidden();

  const saved = await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers })).json();
  expect(saved.surfaces.map((s: { id: string }) => s.id).sort()).toEqual(
    ['balcony', 'deck', 'ground', 'roof-left', 'roof-right'],
  );
  const stored = saved.surfaces.find((s: { id: string }) => s.id === 'balcony');
  expect(stored.heights_cm).toEqual([400, 400, 400, 400]);
  expect(stored.absorption).toBe(0.3); // carpet, filled by the API from the material
});

test('the walls get a material per side, or none for an open-air site', async ({ page, request }) => {
  // tall enough that the material menu of a lower wall opens on screen: at 720 px its last option
  // ("Custom") can land below the window, where Playwright cannot scroll a fixed-position menu
  await page.setViewportSize({ width: 1280, height: 1100 });
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Walls ${Date.now()}`;
  const venue = await (await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } })).json();

  await openVenue(page, name);
  const walls = page.getByTestId('venue-wall');
  // a rectangular footprint: four sides, named by where they stand on the plan
  await expect(walls).toHaveCount(4);
  await expect(walls.nth(0)).toHaveAttribute('data-side', 'top');
  await expect(walls.nth(0)).toContainText('20.0 m');
  // the back wall is a curtain, the right one a custom absorption
  await walls.nth(0).getByTestId('venue-wall-material').click();
  await page.locator('.q-menu .q-item', { hasText: 'Heavy curtain' }).click();
  // the first menu fades out for a moment; wait, or "Custom" matches in both menus (seen in CI)
  await expect(page.locator('.q-menu')).toHaveCount(0);
  await walls.nth(1).getByTestId('venue-wall-material').click();
  await page.locator('.q-menu .q-item', { hasText: /^Custom$/ }).click();
  const absorption = walls.nth(1).getByTestId('venue-wall-absorption');
  await absorption.fill('0.4');
  await absorption.press('Tab');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByTestId('surfaces-panel')).toBeHidden();
  const saved = async () => (await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers })).json());
  expect((await saved()).wall_sides).toEqual([
    { material: 'curtain', absorption: 0.5 },
    { material: 'custom', absorption: 0.4 },
  ]);

  // open air: no walls, and the 3D view starts with them hidden
  await openVenue(page, name);
  await page.getByTestId('venue-has-walls').click();
  await expect(walls).toHaveCount(0);
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByTestId('surfaces-panel')).toBeHidden();
  expect((await saved()).has_walls).toBe(false);
  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByTestId('open-3d').click();
  await expect(page.getByTestId('viewer-3d-walls')).toHaveAttribute('aria-checked', 'false');
});

test('a set the API refuses says why and stays open', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Surfaces Clash ${Date.now()}`;
  await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } });

  await openVenue(page, name);
  await page.getByTestId('surfaces-start').click();
  // two identical balconies cross each other (neither is above the other)
  for (let i = 0; i < 2; i += 1) {
    await page.getByTestId('surfaces-add').click();
    await page.getByTestId('surfaces-preset-balcony').click();
  }
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText(/without one being above the other/)).toBeVisible();
  await expect(page.getByTestId('surfaces-panel')).toBeVisible();
});

test('the last floor cannot be removed, and the API refuses roofs without a floor', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Surfaces Floor ${Date.now()}`;
  const venue = await (await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } })).json();
  const roofOnly = await request.patch(`${API_BASE}/api/v1/venues/${venue.id}`, {
    headers,
    data: {
      surfaces: [
        { id: 'r', kind: 'roof', polygon: [[0, 0], [2000, 0], [2000, 3000], [0, 3000]], heights_cm: [700, 700, 700, 700], material: 'concrete' },
      ],
    },
  });
  expect(roofOnly.status()).toBe(422);
  expect(await roofOnly.text()).toContain('at least one floor');

  await openVenue(page, name);
  await page.getByTestId('surfaces-start').click();
  const ground = page.locator('[data-surface-id="ground"]').getByTestId('surface-remove');
  // the deck is a floor too, so the ground may still go while it is there ...
  await expect(ground).toBeEnabled();
  await page.locator('[data-surface-id="deck"]').getByTestId('surface-remove').click();
  // ... but not once it is the only one
  await expect(ground).toBeDisabled();
});

test('the plot ghosts items on other levels and keeps the level picker per venue', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const surfaces = [
    { id: 'ground', kind: 'floor', name: 'Ground floor', polygon: rect(0, 0, 2000, 3000), heights_cm: [0, 0, 0, 0], material: 'concrete' },
    { id: 'balcony', kind: 'floor', name: 'Balcony', polygon: rect(0, 2000, 2000, 1000), heights_cm: [350, 350, 350, 350], material: 'carpet' },
  ];
  const venue = await (
    await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name: `E2E Levels ${Date.now()}`, ...VENUE, surfaces } })
  ).json();
  const device = (name: string, level: string | null) =>
    request.post(`${API_BASE}/api/v1/venues/${venue.id}/graph/devices`, {
      headers,
      // stage-relative: (100, 2300) is under the balcony (venue y 2400)
      data: { domain: 'audio', kind: 'speaker', name, canvas_x_cm: 100, canvas_y_cm: 2300, canvas_level: level, expected_revision: 1 },
    });
  expect((await device('Balcony delay', 'balcony')).ok()).toBeTruthy();
  expect((await device('Floor fill', null)).ok()).toBeTruthy();

  await page.goto(`/venues/${venue.id}/base-rig`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(page.getByTestId('tool-level')).toBeVisible();
  await expect(canvas).toHaveAttribute('data-ghosted', '0');

  await page.getByTestId('tool-level').click();
  await page.getByTestId('tool-level-balcony').click();
  await expect(canvas).toHaveAttribute('data-level', 'balcony');
  await expect(canvas).toHaveAttribute('data-ghosted', '1'); // the floor fill

  await page.getByTestId('tool-level').click();
  await page.getByTestId('tool-level-ground').click();
  await expect(canvas).toHaveAttribute('data-ghosted', '1'); // now the balcony delay

  await page.getByTestId('tool-level').click();
  await page.getByTestId('tool-level-all').click();
  await expect(canvas).toHaveAttribute('data-ghosted', '0');
});

test('the surfaces editor fits a phone', async ({ page, request }) => {
  // log in at desktop size (the helper waits for the header's account button), then go narrow
  await login(page);
  await page.setViewportSize({ width: 390, height: 844 });
  const headers = await authedHeaders(page);
  const name = `E2E Surfaces Phone ${Date.now()}`;
  await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } });

  await openVenue(page, name);
  await page.getByTestId('surfaces-start').click();
  await page.getByTestId('venue-view').getByText('Section').click();
  const box = await page.getByTestId('section-canvas').boundingBox();
  expect(box!.width).toBeLessThanOrEqual(390);
  // every row's controls stay reachable without scrolling sideways
  const row = await page.getByTestId('surface-row').first().boundingBox();
  expect(row!.x + row!.width).toBeLessThanOrEqual(390);
  const remove = page.getByTestId('surface-remove').first();
  await remove.scrollIntoViewIfNeeded();
  const removeBox = await remove.boundingBox();
  expect(removeBox!.x + removeBox!.width).toBeLessThanOrEqual(390);
});

test('corners can be typed in, and drawn corners snap onto the venue corners', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Surface Corners ${Date.now()}`;
  const venue = await (await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } })).json();

  await openVenue(page, name);
  await page.getByTestId('surfaces-start').click();

  // draw a roof by clicking a few px inside three of the venue's outer corners
  await page.getByTestId('surfaces-add').click();
  await page.getByTestId('surfaces-draw-roof').click();
  await expect(page.getByTestId('surfaces-drawing')).toBeVisible();
  // the existing flat roof would overlap the new one: remove it first
  await page.locator('[data-surface-id="roof"]').getByTestId('surface-remove').click();
  const canvas = page.locator('.canvas-host canvas').first();
  for (const [x, y] of [[30, 30], [1970, 30], [1970, 2970]]) {
    await canvas.click({ position: await planPoint(page, x, y) });
  }
  await page.getByTestId('surfaces-done-drawing').click();

  // the balcony's corners typed in exactly
  await page.getByTestId('surfaces-add').click();
  await page.getByTestId('surfaces-preset-balcony').click();
  await page.locator('[data-surface-id="balcony"]').getByTestId('surface-corners').click();
  const dialog = page.getByTestId('polygon-points-dialog');
  const rows = dialog.getByTestId('polygon-point-row');
  const typed = [[0, 2400], [2000, 2400], [2000, 3000], [0, 3000]];
  for (let i = 0; i < typed.length; i += 1) {
    const inputs = rows.nth(i).locator('input');
    await inputs.nth(0).fill(String(typed[i][0]));
    await inputs.nth(1).fill(String(typed[i][1]));
  }
  await dialog.getByTestId('polygon-save').click();
  await expect(dialog).toBeHidden();

  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByTestId('surfaces-panel')).toBeHidden();
  const saved = await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers })).json();
  const roof = saved.surfaces.find((s: { kind: string }) => s.kind === 'roof');
  expect(roof.polygon).toEqual([[0, 0], [2000, 0], [2000, 3000]]);
  const balcony = saved.surfaces.find((s: { id: string }) => s.id === 'balcony');
  expect(balcony.polygon).toEqual(typed);
  expect(balcony.heights_cm).toEqual([350, 350, 350, 350]);
});

test('a floor can be drawn CAD-style: a typed wall length and angle from the last corner', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Surface CAD ${Date.now()}`;
  const venue = await (await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } })).json();

  await openVenue(page, name);
  await page.getByTestId('surfaces-start').click();
  await page.getByTestId('surfaces-add').click();
  await page.getByTestId('surfaces-draw-floor').click();
  await expect(page.getByTestId('draw-aids')).toBeVisible();

  // the first corner: a click near the venue's top-left corner snaps onto it
  const canvas = page.locator('.canvas-host canvas').first();
  await canvas.click({ position: await planPoint(page, 20, 20) });
  // then three 5 m walls: right, down, left
  await page.getByTestId('draw-length').fill('500');
  for (const angle of ['0', '90', '180']) {
    await page.getByTestId('draw-angle').fill(angle);
    await page.getByTestId('draw-add-corner').click();
  }
  await page.getByTestId('surfaces-done-drawing').click();
  await expect(page.getByTestId('draw-aids')).toBeHidden();

  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByTestId('surfaces-panel')).toBeHidden();
  const saved = await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers })).json();
  const floor = saved.surfaces.find((s: { id: string }) => s.id === 'floor');
  expect(floor.polygon).toEqual([[0, 0], [500, 0], [500, 500], [0, 500]]);
  expect(floor.heights_cm).toEqual([300, 300, 300, 300]);
});

test('the footprint and the stage get the same drawing aids', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Footprint CAD ${Date.now()}`;
  await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } });
  await openVenue(page, name);
  await page.getByRole('button', { name: 'Draw footprint', exact: true }).click();
  await expect(page.getByTestId('draw-aids')).toBeVisible();
  await page.getByRole('button', { name: 'Draw footprint', exact: true }).click();
  await expect(page.getByTestId('draw-aids')).toBeHidden();
  await page.getByRole('button', { name: 'Draw stage', exact: true }).click();
  await expect(page.getByTestId('draw-aids')).toBeVisible();
});

test('Draw stage starts empty: the first click is the first corner, and stopping early puts it back', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Draw Stage ${Date.now()}`;
  const venue = await (await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } })).json();
  await openVenue(page, name);
  const canvas = page.locator('.canvas-host canvas').first();
  const drawStage = page.getByRole('button', { name: 'Draw stage', exact: true });

  // one click, then stop: fewer than 3 corners, so the rectangular stage comes back
  await drawStage.click();
  await canvas.click({ position: await planPoint(page, 600, 200) });
  await drawStage.click();

  // now a real outline: three corners where clicked (stage-relative: the stage sits at 500, 100).
  // Zoomed in (about 3 cm a pixel; fitted it is 7) so a click lands on the 10 cm grid point meant,
  // near the middle of the venue, which the zoom keeps in view.
  for (let i = 0; i < 4; i += 1) await page.getByTestId('geometry-zoom-in').click();
  await drawStage.click();
  for (const [x, y] of [[800, 1300], [1200, 1300], [1200, 1700]]) {
    await canvas.click({ position: await planPoint(page, x, y) });
  }
  await drawStage.click();
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByTestId('surfaces-panel')).toBeHidden();
  const saved = await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers })).json();
  expect(saved.stage_shape).toBe('custom_polygon');
  expect(saved.stage_polygon).toEqual([[300, 1200], [700, 1200], [700, 1600]]);
});

test('an existing outline is edited by tapping it and dragging the + on an edge', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Edit Outline ${Date.now()}`;
  const venue = await (await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } })).json();
  await openVenue(page, name);
  const canvas = page.locator('.canvas-host canvas').first();

  // tapping the deck's right edge starts editing (the derived surfaces become stored) and selects it
  await canvas.click({ position: await planPoint(page, 1500, 250) });
  await expect(page.getByTestId('surface-row')).toHaveCount(3);
  await expect(page.locator('[data-surface-id="deck"]')).toHaveClass(/surface-selected/);

  // the + in the middle of that edge (1500, 400), dragged out to (1700, 400): a new corner there
  const box = (await canvas.boundingBox())!;
  const from = await planPoint(page, 1500, 400);
  const to = await planPoint(page, 1700, 400);
  await page.mouse.move(box.x + from.x, box.y + from.y);
  await page.mouse.down();
  await page.mouse.move(box.x + to.x, box.y + to.y, { steps: 8 });
  await page.mouse.up();

  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByTestId('surfaces-panel')).toBeHidden();
  const saved = await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers })).json();
  const deck = saved.surfaces.find((s: { id: string }) => s.id === 'deck');
  // a new corner between the edge's two, where it was dropped (fitted, a pixel is ~7 cm, so the
  // 10 cm grid point it lands on may be one off; the snapping itself is unit-tested)
  expect(deck.polygon).toHaveLength(5);
  expect(deck.polygon[1]).toEqual([1500, 100]);
  expect(deck.polygon[3]).toEqual([1500, 700]);
  expect(Math.abs(deck.polygon[2][0] - 1700)).toBeLessThanOrEqual(10);
  expect(Math.abs(deck.polygon[2][1] - 400)).toBeLessThanOrEqual(10);
  expect(deck.heights_cm).toEqual([100, 100, 100, 100, 100]);
});

test('the plan zooms with the wheel and the buttons, and fits again', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Plan Zoom ${Date.now()}`;
  await request.post(`${API_BASE}/api/v1/venues`, { headers, data: { name, ...VENUE } });
  await openVenue(page, name);
  const host = page.getByTestId('geometry-canvas');
  const fitted = Number(await host.getAttribute('data-zoom'));

  await page.getByTestId('geometry-zoom-in').click();
  await expect.poll(async () => Number(await host.getAttribute('data-zoom'))).toBeGreaterThan(fitted);
  const canvas = page.locator('.canvas-host canvas').first();
  await canvas.hover({ position: { x: 50, y: 50 } });
  const before = Number(await host.getAttribute('data-zoom'));
  await page.mouse.wheel(0, -200);
  await expect.poll(async () => Number(await host.getAttribute('data-zoom'))).toBeGreaterThan(before);

  await page.getByTestId('geometry-zoom-fit').click();
  await expect.poll(async () => Number(await host.getAttribute('data-zoom'))).toBeCloseTo(fitted, 5);
});
