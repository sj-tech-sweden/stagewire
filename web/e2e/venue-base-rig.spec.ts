import { test, expect, Page, APIRequestContext } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';
import { resolve } from 'path';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function createJob(request: APIRequestContext, headers: Record<string, string>) {
  const res = await request.post(`${API_BASE}/api/v1/jobs`, {
    headers,
    data: { title: `E2E Base Rig Job ${Date.now()}` },
  });
  expect(res.ok()).toBeTruthy();
  return (await res.json()).id as string;
}

test('venue base rig can be edited on the canvas and persists', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);

  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Base Rig ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  expect(venueRes.status()).toBe(201);
  const venue = await venueRes.json();

  await page.goto(`/venues/${venue.id}/base-rig`);
  await expect(page.getByText('No devices yet')).toBeVisible();

  // Seed one device through the "Add gear" dropdown. The rig canvas is a Konva surface (a device
  // can't be picked by clicking its label), so select it from the "All gear" DOM table, then rename
  // it in the inspector on the Stage (canvas) tab. Edits commit through the incremental graph route
  // (no separate "Save" step).
  await page.getByRole('button', { name: 'Add gear' }).click();
  await page.getByTestId('add-gear-speaker_main').click();
  await page.getByRole('tab', { name: 'All gear' }).click();
  const mainRow = page
    .getByTestId('workspace-table')
    .locator('tr')
    .filter({ has: page.locator('input[value="Main speaker"]') });
  // Click a non-name cell (the name cell stops propagation so it keeps edit focus) to select the row.
  await mainRow.locator('td').nth(1).click();
  await page.getByRole('tab', { name: 'Stage' }).click();
  // the venue rig uses the job's inspector (#267): its name field saves on change (Enter / blur)
  const nameInput = page.getByTestId('inspector-name');
  await expect(nameInput).toHaveValue('Main speaker');
  await nameInput.fill('House L/R');
  await nameInput.press('Enter');
  // Edits commit immediately through the incremental graph route (no separate "Save" step), so the
  // rig is already stored venue-owned. The PATCH is fire-and-forget from the input handler, so poll
  // the API until the rename has actually landed rather than reading it race-prone right after fill().
  await expect
    .poll(async () => {
      const g = await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}/graph`, { headers })).json();
      return g.devices.map((d: { name: string }) => d.name);
    })
    .toEqual(['House L/R']);

  // It persists across a reload: the renamed device shows up in the "All gear" table.
  await page.reload();
  await page.getByRole('tab', { name: 'All gear' }).click();
  await expect(page.locator('input[value="House L/R"]')).toBeVisible();
});

test('assigning a venue clones its base rig onto the job', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);

  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Clone Rig ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  const venue = await venueRes.json();

  await request.put(`${API_BASE}/api/v1/venues/${venue.id}/graph`, {
    headers,
    data: {
      devices: [
        {
          // A fresh id per run keeps the test idempotent: a fixed UUID would collide with the row
          // left behind by any previous run and trip the graph_devices primary-key constraint.
          id: crypto.randomUUID(),
          domain: 'audio',
          kind: 'speaker',
          name: 'House Stagebox',
          attributes: {},
          ports: [],
        },
      ],
      edges: [],
    },
  });

  const jobId = await createJob(request, headers);
  const assign = await request.put(`${API_BASE}/api/v1/jobs/${jobId}/venue`, {
    headers,
    data: { venue_id: venue.id },
  });
  expect(assign.ok()).toBeTruthy();

  const jobGraph = await (
    await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })
  ).json();
  expect(jobGraph.devices).toHaveLength(1);
  expect(jobGraph.devices[0].name).toBe('House Stagebox');
  expect(jobGraph.devices[0].venue_id).toBeNull();
});

test('venue fixture library is managed through the base rig and stays venue-scoped', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);

  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Venue Lib ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  expect(venueRes.status()).toBe(201);
  const venue = await venueRes.json();

  await page.goto(`/venues/${venue.id}/base-rig`);

  // Open the fixture library from the base rig header and add a type.
  await page.getByRole('button', { name: 'Fixture library' }).click();
  await expect(page.getByTestId('library-type-name')).toBeVisible();
  await page.getByTestId('library-type-name').fill('House Spot');
  await page.getByTestId('library-add-type').click();

  // It shows up in the dialog...
  await expect(page.getByTestId('library-type').filter({ hasText: 'House Spot' })).toBeVisible();

  // ...and is stored venue-owned (job_id null, venue_id set) via the venue endpoint.
  const types = await (
    await request.get(`${API_BASE}/api/v1/venues/${venue.id}/fixture-types`, { headers })
  ).json();
  expect(types).toHaveLength(1);
  expect(types[0].name).toBe('House Spot');
  expect(types[0].venue_id).toBe(venue.id);
  expect(types[0].job_id).toBeNull();

  // The same type never leaks into a separate job's library.
  const jobId = await createJob(request, headers);
  const jobTypes = await (
    await request.get(`${API_BASE}/api/v1/jobs/${jobId}/fixture-types`, { headers })
  ).json();
  expect(jobTypes).toHaveLength(0);
});

test('venue channel list reuses the editor and imports a Wireless Workbench file', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);

  // A venue owns its own channel list (and its wireless channels) via the venue graph routes.
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Venue Lists ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  expect(venueRes.status()).toBe(201);
  const venue = await venueRes.json();

  const list = await (
    await request.post(`${API_BASE}/api/v1/venues/${venue.id}/graph/lists`, {
      headers,
      data: { name: 'House RF' },
    })
  ).json();
  await request.post(`${API_BASE}/api/v1/venues/${venue.id}/graph/lists/${list.id}/channels/batch`, {
    headers,
    data: [{ channel_number: 1, source_label: 'Vox', input_type: 'wireless' }],
  });

  // The list is stored venue-owned (job_id null, venue_id set).
  const rig = await (
    await request.get(`${API_BASE}/api/v1/venues/${venue.id}/graph`, { headers })
  ).json();
  const cl = rig.devices.find((d: { kind: string }) => d.kind === 'channel_list');
  expect(cl).toBeTruthy();
  expect(cl.job_id).toBeNull();
  expect(cl.venue_id).toBe(venue.id);

  // The same editor the jobs use drives the venue rig; the Wireless Workbench import lands the
  // coordinated frequency onto the venue's wireless channel.
  await page.goto(`/venues/${venue.id}/base-rig`);
  // The channel-list editor is reached via the "Channel lists" mode tab (the same editor the jobs use).
  await page.getByRole('tab', { name: 'Channel lists' }).click();
  await page.getByTestId('channel-list-editor').waitFor();
  await page.getByRole('tab', { name: 'House RF' }).waitFor();

  await page.getByTestId('venue-import-menu').click();
  await page.getByTestId('import-wwb').click();
  await page.getByTestId('wwb-file').setInputFiles(resolve(__dirname, 'fixtures/wwb_vox.shw'));
  const row = page.getByTestId('wwb-map-row').first();
  await row.waitFor();
  await page.getByTestId('wwb-map-confirm').click();
  await expect(page.getByTestId('wwb-map-confirm')).toBeHidden();

  const after = await (
    await request.get(`${API_BASE}/api/v1/venues/${venue.id}/graph`, { headers })
  ).json();
  // Channel-list channels are stored as graph devices with kind "channel"; their source label and the
  // imported frequency live in `attributes` (not top-level fields), so query by attributes.source_label.
  const channel = after.devices.find(
    (d: { kind: string; attributes?: { source_label?: string } }) =>
      d.kind === 'channel' && d.attributes?.source_label === 'Vox',
  );
  expect(channel?.attributes?.wireless_frequency_mhz).toBe(559.825);
});

test('audience corners can be typed in as coordinates and persist', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: {
      name: `E2E Audience Points ${Date.now()}`,
      venue_width_cm: 1000,
      venue_height_cm: 800,
      audience_polygon: [[100, 100], [500, 100], [500, 400]],
    },
  });
  const venue = await venueRes.json();

  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByTestId('audience-edit-points').click();
  const rows = page.getByTestId('polygon-point-row');
  await expect(rows).toHaveCount(3);
  // a fourth corner, then move it to a measured spot
  await page.getByTestId('polygon-add-point').click();
  await expect(rows).toHaveCount(4);
  await rows.nth(3).locator('input').nth(0).fill('100');
  await rows.nth(3).locator('input').nth(1).fill('400');
  await page.getByTestId('polygon-save').click();

  await expect
    .poll(async () => {
      const res = await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers });
      return (await res.json()).audience_polygon;
    })
    .toEqual([[100, 100], [500, 100], [500, 400], [100, 400]]);
});

test('the canvas has rulers, a measure tool and distance guides', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Measure ${Date.now()}`, venue_width_cm: 1000, venue_height_cm: 800 },
  });
  const venue = await venueRes.json();
  await page.goto(`/venues/${venue.id}/base-rig`);
  await expect(page.getByTestId('tool-rulers')).toBeVisible();
  await expect(page.getByTestId('tool-measure')).toBeVisible();
  await expect(page.getByTestId('tool-distances')).toBeVisible();
});

test('measuring helpers: shortest link, neighbour gaps, ticks and stair treads', async ({ page }) => {
  await login(page);
  const out = await page.evaluate(async () => {
    const m = await import('/src/utils/plotMeasure.js');
    const f = await import('/src/utils/plotFrame.js');
    const a = { x: 0, y: 0, w: 100, h: 50 };
    const b = { x: 300, y: 10, w: 100, h: 50 };
    const link = m.shortestLink(a, b);
    // a bench between the stage's left edge and another item, on the same row
    const gaps = m.neighbourGaps({ x: 100, y: 100, w: 180, h: 40 }, [
      { kind: 'item', points: m.rectPolygon({ x: 400, y: 90, w: 50, h: 60 }) },
      { kind: 'stage', points: m.rectPolygon({ x: 0, y: 0, w: 1000, h: 600 }) },
    ]);
    const bySide = Object.fromEntries(gaps.map((g) => [g.side, g.cm]));
    const treads = f.stairTreads({ x: 0, y: 0, w: 100, h: 90, steps: 3, dir: 'front' });
    return {
      linkCm: link.cm,
      bySide,
      tick: [m.tickStep(0.1), m.tickStep(2)],
      fmt: [m.formatLength(85), m.formatLength(125)],
      treadYs: treads.map((t) => t.y),
    };
  });
  expect(out.linkCm).toBe(200);
  // left: stage edge 100 away; right: the other item 120 away; up/down: stage edges
  expect(out.bySide).toMatchObject({ left: 100, right: 120, up: 100, down: 460 });
  expect(out.tick).toEqual([500, 50]);
  expect(out.fmt).toEqual(['85 cm', '1.25 m']);
  expect(out.treadYs).toEqual([0, 30, 60]);
});

test('coordinate fields accept calculations', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: {
      name: `E2E Calc ${Date.now()}`,
      venue_width_cm: 1000,
      venue_height_cm: 800,
      audience_polygon: [[100, 100], [500, 100], [500, 400]],
    },
  });
  const venue = await venueRes.json();

  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByTestId('audience-edit-points').click();
  const first = page.getByTestId('polygon-point-row').first();
  // measured from the stage edge: 1200 - 350 + 2 m = 1050
  await first.locator('input').nth(0).fill('1200-350+2m');
  await first.locator('input').nth(1).fill('-50');
  await first.locator('input').nth(1).blur();
  await page.getByTestId('polygon-save').click();

  await expect
    .poll(async () => {
      const res = await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers });
      return (await res.json()).audience_polygon[0];
    })
    .toEqual([1050, -50]);
});

test('calculator and outline-distance helpers', async ({ page }) => {
  await login(page);
  const out = await page.evaluate(async () => {
    const calc = await import('/src/utils/calc.js');
    const m = await import('/src/utils/plotMeasure.js');
    const stage = m.rectPolygon({ x: 0, y: 0, w: 600, h: 400 });
    const bench = { x: 100, y: 550, w: 180, h: 40 };
    return {
      calc: ['1200-350', '(420+60)/2', '2m+35', '-50', '2*(3', 'abc'].map((s) => calc.evalExpression(s)),
      // straight line up from a bench in front of the stage to the stage edge
      benchUp: m.neighbourGaps(bench, [{ kind: 'stage', points: stage }]).find((g) => g.side === 'up'),
      // a bench beside the stage: the straight guide is horizontal, never a diagonal
      beside: m
        .neighbourGaps({ x: 700, y: 100, w: 40, h: 40 }, [{ kind: 'stage', points: stage }])
        .map((g) => [g.side, g.cm]),
    };
  });
  expect(out.calc).toEqual([850, 240, 235, -50, null, null]);
  expect(out.benchUp).toMatchObject({ cm: 150, kind: 'stage', from: [expect.any(Number), 550] });
  expect(out.beside).toEqual([['left', 100]]);
});

test('the base rig tolerates gear arriving before the venue has loaded', async ({ page, request }) => {
  // Regression: cableRows read the (still null) frame and threw "Cannot read properties of null
  // (reading 'audience')".
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Slow Venue ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  const venue = await venueRes.json();
  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByRole('button', { name: 'Add gear' }).click();
  await page.getByTestId('add-gear-speaker_main').click();

  // reload with the venue request held back so the gear is there first
  await page.route(`**/api/v1/venues/${venue.id}`, async (route) => {
    if (route.request().method() === 'GET') await new Promise((r) => setTimeout(r, 1500));
    await route.continue();
  });
  await page.reload();
  await page.waitForTimeout(2500);
  expect(errors.filter((m) => m.includes("reading 'audience'"))).toEqual([]);
});

test('the base rig canvas has a hand tool and free room around the venue', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Pan ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  const venue = await venueRes.json();
  await page.goto(`/venues/${venue.id}/base-rig`);
  const hand = page.getByTestId('hand-tool');
  await expect(hand).toBeVisible();
  await hand.click();
  // the tool is a toggle: it shows as active (primary colour) once pressed
  await expect(hand).toHaveClass(/bg-primary/);
  await hand.click();
  await expect(hand).not.toHaveClass(/bg-primary/);
});

test('the base rig map is fitted to its column on load, with the free border (#274)', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Fit ${Date.now()}`, venue_width_cm: 3000, venue_height_cm: 1500 },
  });
  const venue = await venueRes.json();
  await page.goto(`/venues/${venue.id}/base-rig`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toBeVisible();
  // the whole map (3000 cm of venue + 200 cm of free border on each side) fits the column, so
  // nothing is cut off or has to scroll under the inspector beside it
  const fits = async () => {
    const box = (await canvas.boundingBox())!;
    const zoom = Number(await canvas.getAttribute('data-zoom'));
    return { zoom, mapWidth: 3400 * zoom, width: box.width };
  };
  await expect.poll(async () => {
    const { mapWidth, width } = await fits();
    return mapWidth <= width + 1 && mapWidth > width - 20;
  }).toBe(true);
  const wide = (await fits()).zoom;

  // a narrower window gives a narrower column: the next load fits that one
  await page.setViewportSize({ width: 1000, height: 900 });
  await page.reload();
  await expect(canvas).toBeVisible();
  await expect.poll(async () => (await fits()).zoom).toBeLessThan(wide);
  const { mapWidth, width } = await fits();
  expect(mapWidth).toBeLessThanOrEqual(width + 1);
});

// Also covers the venue being deleted elsewhere, and opening a venue that no longer exists.
test('outlets placed or moved elsewhere appear on the venue map live', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Outlets ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  const venue = await venueRes.json();
  const url = `${API_BASE}/api/v1/venues/${venue.id}/power-outlets`;
  // The venue socket opens only after the page has loaded, and an event reaches only a connected
  // socket: wait for it (plus the handshake) before another "client" writes.
  const socket = page.waitForEvent('websocket', (ws) => ws.url().includes(`/ws/venues/${venue.id}`));
  await page.goto(`/venues/${venue.id}/base-rig`);
  await socket;
  await page.waitForTimeout(800);
  await expect(page.getByTestId('workspace-canvas')).toHaveAttribute('data-outlets', '0');
  // another client places an outlet: it shows up without a reload (outlet.upsert over the socket)
  const created = await request.post(url, {
    headers,
    data: { name: 'SL 1', connector: 'schuko', x_cm: 100, y_cm: 100 },
  });
  expect(created.status()).toBe(201);
  const outlet = await created.json();
  await expect(page.getByTestId('workspace-canvas')).toHaveAttribute('data-outlets', '1');
  // ... and removing it takes it off the map again (outlet.delete)
  const removed = await request.delete(`${url}/${outlet.id}`, { headers });
  expect(removed.status()).toBe(204);
  await expect(page.getByTestId('workspace-canvas')).toHaveAttribute('data-outlets', '0');

  // Another client deletes the venue (venue.delete): a dialog says so and leads to the venue list,
  // and opening the base rig again shows a not-found notice instead of an empty editor.
  expect((await request.delete(`${API_BASE}/api/v1/venues/${venue.id}`, { headers })).status()).toBe(204);
  await page.getByTestId('gone-leave').click();
  await expect(page).toHaveURL(/\/venues$/);
  await page.goto(`/venues/${venue.id}/base-rig`);
  await expect(page.getByTestId('venue-load-error')).toBeVisible();
});

test('a selected object can be duplicated on the venue map', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Duplicate ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  const venue = await venueRes.json();
  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByRole('button', { name: 'Add gear' }).click();
  await page.getByTestId('add-gear-speaker_main').click();
  // nothing selected yet: the button is disabled
  await expect(page.getByTestId('venue-duplicate')).toBeDisabled();
  await page.getByRole('tab', { name: 'All gear' }).click();
  const row = page
    .getByTestId('workspace-table')
    .locator('tr')
    .filter({ has: page.locator('input[value="Main speaker"]') });
  await row.locator('td').nth(1).click();
  await page.getByRole('tab', { name: 'Stage' }).click();
  await expect(page.getByTestId('venue-duplicate')).toBeEnabled();
  await page.getByTestId('venue-duplicate').click();
  await expect
    .poll(async () => {
      const res = await request.get(`${API_BASE}/api/v1/venues/${venue.id}/graph`, { headers });
      const devices = ((await res.json()).devices || []) as { name: string }[];
      return devices.map((d) => d.name).sort();
    })
    .toEqual(['Main speaker', 'Main speaker copy']);
});

test('an outlet picked on the venue map opens its inspector and edits it', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Outlet inspector ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  const venue = await venueRes.json();
  const url = `${API_BASE}/api/v1/venues/${venue.id}/power-outlets`;
  const created = await request.post(url, {
    headers,
    data: { name: 'SL 1', connector: 'schuko', x_cm: 100, y_cm: 100 },
  });
  const outlet = await created.json();
  await page.goto(`/venues/${venue.id}/base-rig`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toHaveAttribute('data-outlets', '1');

  // The editor keeps 200 cm of free room left of and above the venue (the map is not zoomed in, so
  // it is not panned): the marker sits at (200 + x) cm and (200 + y) cm times the zoom.
  const zoom = Number(await canvas.getAttribute('data-zoom'));
  await canvas.click({ position: { x: (200 + 100) * zoom, y: (200 + 100) * zoom } });
  const inspector = page.getByTestId('outlet-inspector');
  await expect(inspector).toBeVisible();
  await expect(page.getByTestId('outlet-name')).toHaveValue('SL 1');
  // there is no job here, so the job-only "use in this job's power tree" action is not offered
  await expect(page.getByTestId('outlet-use')).toHaveCount(0);

  await page.getByTestId('outlet-name').fill('SL 2');
  await page.getByTestId('outlet-name').blur();
  await expect
    .poll(async () => {
      const list = await (await request.get(url, { headers })).json();
      return list.find((o: { id: string }) => o.id === outlet.id)?.name;
    })
    .toBe('SL 2');
});

test('Update from Stockwire is offered on the base rig and reports the result', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Specs ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  const venue = await venueRes.json();
  let posted = 0;
  await page.route(`**/api/v1/venues/${venue.id}/graph/stockwire-specs`, (route) => {
    posted += 1;
    return route.fulfill({ json: { checked: 3, updated: 3, failed_products: 0 } });
  });
  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByTestId('venue-stockwire-specs').click();
  await expect(page.getByText(/updated 3 devices from stockwire|uppdaterade 3 enheter från stockwire/i)).toBeVisible();
  expect(posted).toBe(1);
});

test('the venue base rig has the console tab and soft patches through it (#267)', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await (
    await request.post(`${API_BASE}/api/v1/venues`, {
      headers,
      data: { name: `E2E Venue Console ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
    })
  ).json();
  const g = `${API_BASE}/api/v1/venues/${venue.id}/graph`;
  const list = await (await request.post(`${g}/lists`, { headers, data: { name: 'House' } })).json();
  await request.post(`${g}/lists/${list.id}/channels/batch`, {
    headers,
    data: [
      { channel_number: 1, source_label: 'Lectern' },
      { channel_number: 2, source_label: 'Choir' },
    ],
  });
  const box = await request.post(`${g}/devices`, {
    headers,
    data: {
      name: 'AR2412',
      domain: 'audio',
      kind: 'analog_stagebox',
      attributes: { device_type: 'analog_stagebox' },
      ports: [
        { id: 'in-xlr3', direction: 'in', connector: 'xlr3', channels: 24 },
        { id: 'out-xlr3', direction: 'out', connector: 'xlr3', channels: 12 },
      ],
    },
  });
  expect(box.status()).toBe(201);

  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByRole('tab', { name: 'Channel lists' }).click();
  // the same console a job's list has, minus the show-only tabs (Link, mic plan, receivers)
  await expect(page.getByTestId('console-panel')).toBeVisible();
  await expect(page.getByTestId('console-tab-sync')).toHaveCount(0);
  await expect(page.getByTestId('console-tab-micplan')).toHaveCount(0);

  await page.getByTestId('console-tab-patch').click();
  await page.getByTestId('console-port').filter({ hasText: 'in-xlr3' }).first().click();
  await page.getByTestId('console-patch-channel').click();
  await page.getByRole('option', { name: /Ch 2/ }).click();
  await page.getByTestId('console-socket-5').click();
  // stored on the venue's channel, through the venue's own console routes
  await expect
    .poll(async () => {
      const lists = await (
        await request.get(`${API_BASE}/api/v1/venues/${venue.id}/channel-lists`, { headers })
      ).json();
      return lists[0].channels.map((c: { dsp_source: { socket: number } | null }) => c.dsp_source?.socket ?? null);
    })
    .toEqual([null, 5]);
});

test('the venue inspector is the job one: it patches a cable into an exact socket (#267)', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await (
    await request.post(`${API_BASE}/api/v1/venues`, {
      headers,
      data: { name: `E2E Venue inspector ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
    })
  ).json();
  const g = `${API_BASE}/api/v1/venues/${venue.id}/graph`;
  const device = async (name: string, kind: string, ports: object[]) =>
    (
      await request.post(`${g}/devices`, {
        headers,
        data: { name, domain: 'audio', kind, attributes: { device_type: kind }, ports, canvas_x_cm: 100, canvas_y_cm: 100 },
      })
    ).json();
  const box = await device('AR2412', 'analog_stagebox', [
    { id: 'in-xlr3', direction: 'in', connector: 'xlr3', channels: 24 },
  ]);
  await device('Mic Vox', 'mic', [{ id: 'out-xlr3', direction: 'out', connector: 'xlr3', channels: 1 }]);

  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByRole('tab', { name: 'All gear' }).click();
  await page
    .getByTestId('workspace-table')
    .locator('tr')
    .filter({ has: page.locator('input[value="AR2412"]') })
    .locator('td')
    .nth(1)
    .click();
  await page.getByRole('tab', { name: 'Stage' }).click();
  const section = page.getByTestId('inspector-patch-section');
  await expect(section).toBeVisible();
  await section.getByTestId('patch-direction').getByText(/^(Into this device|In i den här enheten)$/).click();
  await section.getByTestId('patch-other-side').getByTestId('socket-picker-device').click();
  await page.locator('.q-menu .q-item', { hasText: 'Mic Vox' }).click();
  await section.getByTestId('patch-this-side').getByTestId('socket-picker-socket-3').click();
  await section.getByTestId('patch-owner').click();
  await page.locator('.q-menu .q-item', { hasText: /plain cable|vanlig kabel/ }).click();
  await section.getByTestId('patch-submit').click();

  // the cable is on the venue's graph, on socket 3 of the box, and listed in the inspector
  await expect
    .poll(async () => {
      const rows = await (
        await request.get(`${g}/sockets`, { headers, params: { device_id: box.id } })
      ).json();
      const row = rows.find((r: { port_id: string; socket: number }) => r.port_id === 'in-xlr3' && r.socket === 3);
      return row?.occupants?.length || 0;
    })
    .toBe(1);
  await expect(page.getByTestId('inspector-connection').filter({ hasText: 'Mic Vox' })).toBeVisible();
});

test('the base rig still opens where reading saved view options throws', async ({ page, request }) => {
  // regression: the reflections option was read from localStorage unguarded during setup, so a
  // browser that blocks storage access could not open the base rig at all
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await (
    await request.post(`${API_BASE}/api/v1/venues`, {
      headers,
      data: { name: `E2E Blocked Storage ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
    })
  ).json();
  await page.addInitScript(() => {
    const read = Storage.prototype.getItem;
    Storage.prototype.getItem = function (key: string) {
      if (key.startsWith('sw_ws_')) throw new DOMException('blocked', 'SecurityError');
      return read.call(this, key);
    };
  });
  await page.goto(`/venues/${venue.id}/base-rig`);
  await expect(page.getByTestId('workspace-canvas')).toBeVisible();
  await expect(page.getByTestId('open-acoustics')).toBeVisible();
});
