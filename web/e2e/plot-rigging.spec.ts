import { test, expect, APIRequestContext } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Rigging on the stage plot (issue #383). One flow covers:
// - a rigging point without a shape is not drawn (the Rigging layer is on by default and empty);
// - "Show on plot" on a truss card with no shape starts the truss tool; two clicks on the plot draw
//   it and select it; the selection shows on the Rigging & power tab too;
// - the truss is drawn in its capacity colour (3 x 30 kg on 100 kg = near), with a tie to each of
//   its two placed loads, and its load against capacity while selected; the inspector lists the
//   three loads, the unplaced one as not on the plot (it is never placed for the user);
// - lowering the capacity in the inspector turns it red (over);
// - dragging an end moves it (saved as the shape);
// - the 3D view hangs it; "Remove from plot" takes it off and leaves the rigging point;
// - the plot's Rigging tool makes a new hang point with one click.
// The rules are unit-tested in e2e/unit/plotRigging.spec.ts, the report layer in
// api/tests/test_report_rigging_layer.py.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function call(request: APIRequestContext, headers: Record<string, string>, method: 'post' | 'put' | 'patch', path: string, data: object) {
  const res = await request[method](`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

test('a truss is drawn on the plot with its loads and capacity colour', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const job = await call(request, headers, 'post', '/jobs', { title: `E2E Rigging plot ${Date.now()}` });
  const g = `/jobs/${job.id}/graph`;
  const truss = await call(request, headers, 'post', `${g}/rigging-points`, { name: 'Front truss', weight_capacity_kg: 100, trim_height_cm: 650 });
  await call(request, headers, 'post', `${g}/rigging-points`, { name: 'Spare point', weight_capacity_kg: 500 });
  for (const name of ['Spot 1', 'Spot 2', 'Spot 3']) {
    await call(request, headers, 'post', `${g}/audio-devices`, { name, device_type: 'other', weight_kg: 30 });
  }
  const devices = async () => ((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[];
  for (const name of ['Spot 1', 'Spot 2', 'Spot 3']) {
    const spot = (await devices()).find((d) => d.name === name);
    await call(request, headers, 'put', `${g}/loads/${spot.id}`, { rigging_point_id: truss.id });
  }
  // two of the three are on the plot
  for (const [name, x] of [['Spot 1', 100], ['Spot 2', 400]] as const) {
    const node = (await devices()).find((d) => d.name === name);
    await call(request, headers, 'patch', `${g}/devices/${node.id}`, { canvas_x_cm: x, canvas_y_cm: 400, expected_revision: node.revision });
  }

  await page.goto(`/jobs/${job.id}?view=canvas`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toHaveAttribute('data-canvas-devices', '2');
  await expect(page.getByTestId('overlay-chip-rigging')).toBeVisible();
  await expect(canvas).toHaveAttribute('data-rigging', '');

  // Show on plot for a truss with no shape: the truss tool, for that rigging point
  await page.getByTestId('mode-tab-power').click();
  const card = page.getByTestId('truss-card').filter({ has: page.locator('input[value="Front truss"]') });
  await card.getByTestId('truss-show-on-plot').click();
  await expect(page.getByTestId('rigging-draw-bar')).toBeVisible();
  await page.getByTestId('canvas-fit').click();
  const box = (await canvas.boundingBox())!;
  const a = { x: box.x + box.width * 0.15, y: box.y + box.height * 0.12 };
  const b = { x: box.x + box.width * 0.6, y: box.y + box.height * 0.12 };
  await page.mouse.click(a.x, a.y);
  await page.mouse.click(b.x, b.y);
  await expect(page.getByTestId('rigging-draw-bar')).toBeHidden();
  await expect(canvas).toHaveAttribute('data-rigging', 'Front truss:near');
  await expect(canvas).toHaveAttribute('data-selected', truss.id);
  const shape = async () => (await devices()).find((d) => d.id === truss.id).attributes.plot_shape;
  await expect.poll(async () => (await shape())?.points?.length).toBe(2);
  expect((await shape()).kind).toBe('line');
  // still the one rigging point (no second one made), and the other point is not drawn
  expect((await devices()).filter((d) => d.kind === 'rigging_point')).toHaveLength(2);
  await expect(canvas).toHaveAttribute('data-rigging-ties', '2');
  await expect(canvas).toHaveAttribute('data-rigging-loads', '90 / 100 kg');

  const inspector = page.getByTestId('rigging-inspector').first();
  await expect(inspector.getByTestId('rigging-hung-load')).toHaveCount(3);
  await expect(inspector.getByTestId('rigging-hung-unplaced')).toHaveCount(1);
  await expect(canvas).toHaveAttribute('data-canvas-devices', '2');

  // overloaded: red
  const capacity = inspector.getByTestId('rigging-inspector-capacity');
  await capacity.fill('80');
  await capacity.press('Enter');
  await capacity.blur();
  await expect(canvas).toHaveAttribute('data-rigging', 'Front truss:over');
  await expect(canvas).toHaveAttribute('data-rigging-loads', '90 / 80 kg');

  // the first end dragged 100 px down (the inspector took width from the plot, so read where the
  // handles are now: canvas pixels, from the stage's corner)
  const before = (await shape()).points;
  await expect(canvas).toHaveAttribute('data-rigging-handles', /\d+,\d+\|\d+,\d+/);
  const [hx, hy] = (await canvas.getAttribute('data-rigging-handles'))!.split('|')[0].split(',').map(Number);
  const now = (await canvas.boundingBox())!;
  const [px, py] = (await canvas.getAttribute('data-offset'))!.split(',').map(Number);
  const end = { x: now.x + hx + px, y: now.y + hy + py };
  await page.mouse.move(end.x, end.y);
  await page.mouse.down();
  await page.mouse.move(end.x, end.y + 50, { steps: 4 });
  await page.mouse.move(end.x, end.y + 100, { steps: 4 });
  await page.mouse.up();
  await expect.poll(async () => (await shape()).points[0][1]).toBeGreaterThan(before[0][1] + 20);
  expect((await shape()).points[1]).toEqual(before[1]);

  // picked on the plot, picked on the tab
  await page.getByTestId('mode-tab-power').click();
  await expect(card).toHaveAttribute('data-selected', 'true');
  await page.getByTestId('mode-tab-canvas').click();

  // hung in 3D
  await page.getByTestId('open-3d').click();
  await expect(page.getByTestId('viewer-3d')).toHaveAttribute('data-rigging', '1');
  await page.getByTestId('viewer-3d-dialog').getByRole('button', { name: 'Close', exact: true }).click();

  // off the plot again; the rigging point and its loads stay
  await expect(canvas).toHaveAttribute('data-selected', truss.id);
  await page.getByTestId('rigging-inspector').first().getByTestId('rigging-inspector-remove-shape').click();
  await expect(canvas).toHaveAttribute('data-rigging', '');
  await expect(canvas).toHaveAttribute('data-rigging-ties', '0');
  expect((await devices()).filter((d) => d.kind === 'rigging_point')).toHaveLength(2);

  // a new hang point straight from the plot's Rigging tool: one click makes it and places it
  await page.getByTestId('inspector-close').first().click();
  await page.getByTestId('add-menu').click();
  await page.getByTestId('rig-place-point').click();
  await expect(page.locator('.q-menu')).toHaveCount(0);
  const spot = (await canvas.boundingBox())!;
  await page.mouse.click(spot.x + spot.width * 0.3, spot.y + spot.height * 0.1);
  await expect(canvas).toHaveAttribute('data-rigging', 'Hang point 3:unrated');
  const made = (await devices()).find((d) => d.name === 'Hang point 3');
  expect(made.attributes.plot_shape.kind).toBe('point');
  await expect(canvas).toHaveAttribute('data-selected', made.id);
});
