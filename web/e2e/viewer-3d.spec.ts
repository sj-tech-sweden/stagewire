import { test, expect, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// #269 phase 4: every object's place in 3D (elevation, own height, pitch, roll) is edited in the
// inspector and shown in the read-only 3D view, which follows edits live.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

test('a venue opens in 3D with its surfaces and placed objects, and a speaker can be laid on its side', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await (
    await request.post(`${API_BASE}/api/v1/venues`, {
      headers,
      data: { name: `E2E 3D ${Date.now()}`, venue_width_cm: 1000, venue_height_cm: 800, ceiling_height_cm: 600, stage_deck_height_cm: 100 },
    })
  ).json();
  const main = crypto.randomUUID();
  const put = await request.put(`${API_BASE}/api/v1/venues/${venue.id}/graph`, {
    headers,
    data: {
      devices: [
        {
          id: main,
          domain: 'other',
          kind: 'plot_element',
          name: 'Main',
          attributes: { element_type: 'speaker_main', label: 'Main', width_cm: 60, height_cm: 60 },
          canvas_x_cm: 100,
          canvas_y_cm: 100,
          ports: [],
        },
      ],
      edges: [],
    },
  });
  expect(put.status(), await put.text()).toBeLessThan(300);

  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByTestId('open-3d').click();
  const viewer = page.getByTestId('viewer-3d');
  await expect(viewer).toHaveAttribute('data-webgl', /true|false/);
  // ground, deck and roof (derived from the flat fields), and the one speaker
  await expect(viewer).toHaveAttribute('data-surfaces', '3');
  await expect(viewer).toHaveAttribute('data-objects', '1');
  await page.getByTestId('viewer-3d-dialog').getByRole('button', { name: 'Close', exact: true }).click();
  await expect(page.getByTestId('viewer-3d-dialog')).toHaveCount(0);

  // lay it on its side through the graph (the inspector writes the same columns) and it is stored
  const graph = await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}/graph`, { headers })).json();
  const node = graph.devices.find((d: { id: string }) => d.id === main);
  const patched = await request.patch(`${API_BASE}/api/v1/venues/${venue.id}/graph/devices/${main}`, {
    headers,
    data: { canvas_roll: 90, canvas_pitch: -20, canvas_elevation_cm: 0, expected_revision: node.revision },
  });
  expect(patched.status(), await patched.text()).toBe(200);
  // the plot-element view still reads the old shape: tilt = pitch, mount height = centre (0 + 30)
  const elements = await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}/graph`, { headers })).json();
  const lifted = elements.devices.find((d: { id: string }) => d.id === main);
  expect([lifted.canvas_roll, lifted.canvas_pitch, lifted.canvas_elevation_cm]).toEqual([90, -20, 0]);

  // Stockwire 3D models (#418): the API's answer is mocked here (resolution and the file proxy are
  // covered in api/tests/test_stockwire_models3d.py, the drawing in e2e/unit/modelLibrary.spec.ts)
  const asked: string[] = [];
  await page.route('**/api/v1/stockwire/product-models?*', (route) => {
    asked.push(new URL(route.request().url()).searchParams.get('ids') || '');
    return route.fulfill({ json: { enabled: true, models: { '501': { base: 'speaker', turn: 0 } } } });
  });

  // with the view open, an object added elsewhere (here: through the API) shows up live
  await page.getByTestId('open-3d').click();
  await expect(page.getByTestId('viewer-3d')).toHaveAttribute('data-objects', '1');
  const added = await request.post(`${API_BASE}/api/v1/venues/${venue.id}/graph/devices`, {
    headers,
    data: {
      domain: 'audio',
      kind: 'speaker',
      name: 'Sub',
      canvas_x_cm: 400,
      canvas_y_cm: 500,
      stockwire_product_id: '501',
      expected_revision: 1,
    },
  });
  expect(added.status(), await added.text()).toBe(201);
  const viewer3d = page.getByTestId('viewer-3d');
  await expect(viewer3d).toHaveAttribute('data-objects', '2');
  // its Stockwire product is asked for once it is on the plot, and drawn as its model; the
  // toggle puts the box back, also for the main speaker, which has a model without Stockwire
  await expect.poll(() => asked).toEqual(['501']);
  await expect(page.getByTestId('viewer-3d-models')).toBeVisible();
  if ((await viewer3d.getAttribute('data-webgl')) === 'true') {
    await expect(viewer3d).toHaveAttribute('data-models', '2');
    await page.getByTestId('viewer-3d-models').click();
    await expect(viewer3d).toHaveAttribute('data-models', '0');
    await expect(viewer3d).toHaveAttribute('data-objects', '2');
  }
  // ready-made camera spots, and the view saved as a picture
  await page.getByTestId('viewer-3d-camera').click();
  await page.getByTestId('viewer-3d-camera-foh').click();
  await expect(viewer3d).toHaveAttribute('data-camera', 'foh');
  if ((await viewer3d.getAttribute('data-webgl')) === 'true') {
    await page.getByTestId('viewer-3d-camera').click();
    const download = page.waitForEvent('download');
    await page.getByTestId('viewer-3d-snapshot').click();
    expect((await download).suggestedFilename()).toMatch(/ 3D \d{4}-\d{2}-\d{2} \d{2}-\d{2}\.png$/);
  }
});

test('the inspector edits elevation, height, pitch and roll of a placed object', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `E2E Place ${Date.now()}`, venue_width_cm: 1000, venue_height_cm: 600, stage_width_cm: 600, stage_height_cm: 300 },
    })
  ).json();
  await request.post(`${API_BASE}/api/v1/jobs/${job.id}/plot-elements`, {
    headers,
    data: { element_type: 'speaker_main', position_x: 200, position_y: 0, width_cm: 60, height_cm: 60 },
  });
  await page.goto(`/jobs/${job.id}/workspace`);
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

  // empty = the type's default, shown as the placeholder (a main at the old 2 m centre)
  await expect(page.getByTestId('place-elevation')).toHaveValue('');
  await expect(page.getByTestId('place-elevation')).toHaveAttribute('placeholder', '170');
  for (const [id, value] of [['place-elevation', '0'], ['place-size-z', '45'], ['place-pitch', '-30'], ['place-roll', '90']]) {
    await page.getByTestId(id).fill(value);
    await page.getByTestId(id).press('Enter');
  }
  await expect
    .poll(async () => {
      const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json();
      const d = graph.devices.find((x: { kind: string }) => x.kind === 'plot_element');
      return [d.canvas_elevation_cm, d.size_z_cm, d.canvas_pitch, d.canvas_roll];
    })
    .toEqual([0, 45, -30, 90]);
  // a roll out of range is clamped to what the API allows
  await page.getByTestId('place-roll').fill('400');
  await page.getByTestId('place-roll').press('Enter');
  await expect(page.getByTestId('place-roll')).toHaveValue('180');
});

test('the lacquer of a drum kit gets a colour in the inspector, and loses it again', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `E2E Colour ${Date.now()}`, venue_width_cm: 1000, venue_height_cm: 600, stage_width_cm: 600, stage_height_cm: 300 },
    })
  ).json();
  await request.post(`${API_BASE}/api/v1/jobs/${job.id}/plot-elements`, {
    headers,
    data: { element_type: 'drum_kit', position_x: 200, position_y: 0, width_cm: 180, height_cm: 150 },
  });
  await page.goto(`/jobs/${job.id}/workspace`);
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
  await page.mouse.click(area.x + 290 * zoom, area.y + 75 * zoom);

  const stored = async () => {
    const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json();
    return graph.devices.find((x: { kind: string }) => x.kind === 'plot_element').attributes.model_color;
  };
  const field = page.getByTestId('place-model-colour');
  const usual = await field.inputValue(); // the model's own, so the field shows what is drawn
  expect(usual).toMatch(/^#[0-9a-f]{6}$/i);
  await field.fill('#7a2633');
  await field.press('Enter');
  await expect.poll(stored).toBe('#7a2633');
  await field.fill(usual);
  await field.press('Enter');
  await expect.poll(stored).toBe('');
});

test('cameras and projectors show their views in 3D, say what is missing, and take a preset', async ({ page, request }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title: `E2E Optics ${Date.now()}`, venue_width_cm: 1000, venue_height_cm: 600, stage_width_cm: 600, stage_height_cm: 300 },
    })
  ).json();
  const api = async (path: string, data: object) => {
    const res = await request.post(`${API_BASE}/api/v1/jobs/${job.id}${path}`, { headers, data });
    expect(res.status(), await res.text()).toBeLessThan(300);
    return res.json();
  };
  // devices with no optics at all, like a job's gear before anyone filled them in
  const projector = await api('/graph/audio-devices', { name: 'Beamer', device_type: 'projector' });
  const camera = await api('/graph/audio-devices', { name: 'Cam body', device_type: 'camera' });
  // a 3 m screen with a 1.69 m picture at the front, the projector 4+ m back aiming at it
  await api('/plot-elements', { element_type: 'screen', label: 'Screen', position_x: 150, position_y: 20, width_cm: 300, depth_cm: 20, height_cm: 169 });
  await api('/plot-elements', { element_type: 'projector', label: 'Proj', position_x: 270, position_y: 440, width_cm: 80, depth_cm: 60, linked_device_id: projector.id });
  await api('/plot-elements', { element_type: 'camera', label: 'Cam', position_x: 600, position_y: 450, width_cm: 40, depth_cm: 30, linked_device_id: camera.id });

  await page.goto(`/jobs/${job.id}/workspace`);
  await page.getByTestId('open-3d').click();
  const viewer = page.getByTestId('viewer-3d');
  await expect(viewer).toHaveAttribute('data-objects', '3');
  expect(Number(await viewer.getAttribute('data-walls'))).toBeGreaterThan(0);
  // neither can be drawn yet, and each says why
  const rows = page.getByTestId('view-row');
  await expect(rows).toHaveCount(2);
  await expect(page.getByTestId('view-missing')).toHaveCount(2);
  await expect(rows.filter({ hasText: 'Proj' })).toContainText('Throw ratio, shortest');
  await page.getByTestId('viewer-3d-dialog').getByRole('button', { name: 'Close', exact: true }).click();

  // select the projector on the plan and give its device a preset from the inspector
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toHaveAttribute('data-canvas-devices', '3');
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
  // inside the 80 × 60 cm projector even with the ruler's offset
  await page.mouse.click(area.x + 320 * zoom, area.y + 480 * zoom);
  await expect(page.getByTestId('element-device')).toBeVisible();
  const optics = page.getByTestId('optics-section');
  await expect(optics).toHaveAttribute('data-kind', 'projector');
  await expect(optics.getByTestId('optics-hint')).toBeVisible();
  await optics.getByTestId('optics-preset').click();
  await page.getByRole('option', { name: /Standard zoom/ }).click();
  await expect(optics.getByTestId('optics-hint')).toHaveCount(0);
  await expect(optics.getByTestId('optics-throw_ratio_min')).toHaveValue('1.2');

  // now its throw lands on the screen, which a 1.2–1.9 lens can fill from there
  await page.getByTestId('open-3d').click();
  const proj = rows.filter({ hasText: 'Proj' });
  await expect(proj).toHaveAttribute('data-target', 'object');
  await expect(proj).toHaveAttribute('data-status', 'fits');
  expect(Number(await proj.getAttribute('data-distance'))).toBeGreaterThan(3.6);
  await expect(proj).toContainText('Screen');
  // at its widest (1.2) and on the floor the image is bigger than the screen and runs onto the
  // floor and the wall behind: a spill, named
  await expect(proj).toHaveAttribute('data-spill', 'true');
  await expect(proj.getByTestId('view-warning')).toContainText(/spills/);

  // aim it from the 3D view: zoom in and lift it so the image sits on the screen
  await proj.getByTestId('view-aim').click();
  const aim = page.getByTestId('aim-panel');
  await expect(aim).toHaveAttribute('data-kind', 'projector');
  // the Standard zoom preset has 15 % vertical shift and none sideways
  await expect(aim.getByTestId('aim-shiftV')).toBeVisible();
  await expect(aim.getByTestId('aim-shiftH')).toHaveCount(0);
  for (const [field, value] of [['zoom', '1.9'], ['elevation', '60']]) {
    const input = aim.getByTestId(`aim-${field}-input`);
    await input.fill(value);
    await input.press('Enter');
  }
  await page.getByTestId('aim-back').click();
  await expect(proj).toHaveAttribute('data-spill', '');
  await expect(proj).toHaveAttribute('data-keystone-v', '0.0');
  await expect(proj.getByTestId('view-keystone')).toContainText(/no keystone/i);
  await expect(proj).toContainText('throw 1.90:1');
  // turned 5° sideways it needs horizontal keystone, which costs pixels but is within its 30°
  await proj.getByTestId('view-aim').click();
  await aim.getByTestId('aim-yaw-input').fill('-5');
  await aim.getByTestId('aim-yaw-input').press('Enter');
  await page.getByTestId('aim-back').click();
  await expect.poll(async () => Number(await proj.getAttribute('data-keystone-h'))).toBeGreaterThan(4);
  expect(Number(await proj.getAttribute('data-kept'))).toBeLessThan(100);
  await expect(proj.getByTestId('view-warning')).toHaveCount(0);
  // the aim was saved on the plot item, like a plan edit
  const saved = async () =>
    ((await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json()).devices as any[]).find(
      (d) => d.attributes?.label === 'Proj',
    );
  await expect.poll(async () => (await saved())?.canvas_rotation).toBe(355);
  const node = await saved();
  expect([node.canvas_elevation_cm, node.attributes.throw_ratio]).toEqual([60, 1.9]);

  // look through it, and back
  await proj.getByTestId('view-look-through').click();
  await expect(viewer).toHaveAttribute('data-through', /.+/);
  await page.getByTestId('viewer-3d-orbit').click();
  await expect(viewer).toHaveAttribute('data-through', '');
  // hiding the walls takes them out of the scene's hit test too
  await page.getByTestId('viewer-3d-walls').click();
  await expect(proj).toHaveAttribute('data-status', 'fits');

  // on a phone the list goes under the scene, still with its look-through button (reopened at
  // phone width, after closing the inspector's bottom sheet, as a phone user would)
  await page.getByTestId('viewer-3d-dialog').getByRole('button', { name: 'Close', exact: true }).click();
  await page.setViewportSize({ width: 390, height: 800 });
  await page.getByRole('button', { name: 'Close inspector' }).click();
  await page.getByTestId('open-3d').click();
  const list = page.locator('.views-panel');
  await expect(list).toHaveClass(/views-panel--below/);
  const [scene, panel] = [(await viewer.boundingBox())!, (await list.boundingBox())!];
  expect(panel.y).toBeGreaterThanOrEqual(scene.y + scene.height - 1);
  expect(panel.width).toBeLessThanOrEqual(390);
  await expect(proj.getByTestId('view-look-through')).toBeVisible();
});
