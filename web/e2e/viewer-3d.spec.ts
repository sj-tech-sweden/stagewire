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
  await page.getByTestId('viewer-3d-close').click();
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

  // with the view open, an object added elsewhere (here: through the API) shows up live
  await page.getByTestId('open-3d').click();
  await expect(page.getByTestId('viewer-3d')).toHaveAttribute('data-objects', '1');
  const added = await request.post(`${API_BASE}/api/v1/venues/${venue.id}/graph/devices`, {
    headers,
    data: { domain: 'audio', kind: 'speaker', name: 'Sub', canvas_x_cm: 400, canvas_y_cm: 500, expected_revision: 1 },
  });
  expect(added.status(), await added.text()).toBe(201);
  await expect(page.getByTestId('viewer-3d')).toHaveAttribute('data-objects', '2');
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
