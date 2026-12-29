import { test, expect, APIRequestContext, Locator, Page } from '@playwright/test';
import { ensureAdmin, login, enableStockwire, showStockwireDisabled, API_BASE, placeWithoutChannels, toggleOverlay } from './helpers';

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

const dataRows = (page: Page) =>
  page.getByTestId('workspace-table').locator('tbody tr').filter({ has: page.locator('input') });

// The table fills in after the graph has loaded (and a virtualised table renders only some rows),
// so a single look can miss the row on a slow run: keep looking until it shows up.
async function rowWithInputValue(table: Locator, value: string, timeoutMs = 10_000) {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const rows = table.locator('tbody tr:has(input)');
    const count = await rows.count();
    for (let index = 0; index < count; index += 1) {
      const row = rows.nth(index);
      const input = row.locator('input').first();
      if ((await input.inputValue().catch(() => null)) === value) return row;
    }
    if (Date.now() > deadline) throw new Error(`No workspace row has an input with value "${value}"`);
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
}

// The canvas needs a moment after a fit, a resize or an inspector opening before its zoom and
// position are final (the zoom attribute follows the click, the host resizes through a
// ResizeObserver). Specs that turn centimetres into mouse positions must wait for that, or the
// pointer lands off target on a slow machine: read until the value is unchanged for several
// consecutive reads.
async function stable<T>(read: () => Promise<T>, rounds = 4, intervalMs = 120, timeoutMs = 8000): Promise<T> {
  const deadline = Date.now() + timeoutMs;
  let last = JSON.stringify(await read());
  let same = 0;
  let value = await read();
  while (Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
    value = await read();
    const now = JSON.stringify(value);
    same = now === last ? same + 1 : 0;
    last = now;
    if (same >= rounds) return value;
  }
  return value;
}

// Fit the plot, wait for it to settle, and return the canvas box and zoom to derive pixels from cm.
async function canvasGeometry(page: Page, { fit = true }: { fit?: boolean } = {}) {
  const canvas = page.getByTestId('workspace-canvas');
  if (fit) await page.getByTestId('canvas-fit').click();
  await canvas.scrollIntoViewIfNeeded();
  // The map keeps FIT_MARGIN_PX of air around the venue (#274), so the venue's (0, 0) sits that far
  // in from the canvas corner: return the box of the venue itself, so cm * zoom lands on screen.
  const MARGIN = 32;
  return stable(async () => {
    const raw = (await canvas.boundingBox())!;
    return {
      box: { x: raw.x + MARGIN, y: raw.y + MARGIN, width: raw.width - 2 * MARGIN, height: raw.height - 2 * MARGIN },
      zoom: Number(await canvas.getAttribute('data-zoom')),
    };
  });
}

// Fit the plot and read the zoom it settled on, so pixel positions can be derived from cm.
async function fittedZoom(page: Page) {
  return (await canvasGeometry(page)).zoom;
}

async function seedGraph(page: Page, request: APIRequestContext) {
  // CI seeds the stockwire integration disabled; enable it so the stockwire-dependent UI under test is present.
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Workspace ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const mic = await post(request, headers, `${g}/devices`, {
    domain: 'audio',
    name: 'Lead mic',
    ports: [{ id: 'out', direction: 'out', signal: 'audio', connector: 'xlr3' }],
    stockwire_product_id: '4242',
    stockwire_product_name: 'SM58',
    stockwire_booked: false,
  });
  const box = await post(request, headers, `${g}/devices`, {
    domain: 'audio',
    name: 'Stagebox',
    ports: [{ id: 'in', direction: 'in', signal: 'audio', connector: 'xlr3', channels: 32 }],
  });
  await post(request, headers, `${g}/edges`, {
    signal: 'audio',
    src_device_id: mic.id,
    src_port: 'out',
    dst_device_id: box.id,
    dst_port: 'in',
  });
  return { jobId, headers, mic, box };
}

test('the workspace opens as a canvas with the stage and venue; only placed gear is on the plot', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId, headers, mic } = await seedGraph(page, request);
  const frameLoaded = page.waitForResponse((res) => res.url().endsWith(`/jobs/${jobId}/power-outlets`));
  await page.goto(`/jobs/${jobId}/workspace`);
  await frameLoaded;

  await expect(page.getByTestId('workspace-canvas')).toBeVisible();
  const graphOf = async () => (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
  await expect(page.getByTestId('place-gear')).toHaveCount(2);
  expect((await graphOf()).devices.every((d: { canvas_x_cm: number | null }) => d.canvas_x_cm === null)).toBe(true);

  await page.getByTestId('place-gear').filter({ hasText: 'Lead mic' }).click();
  await expect(page.getByTestId('place-gear')).toHaveCount(1);
  await expect
    .poll(async () => (await graphOf()).devices.find((d: { id: string }) => d.id === mic.id).canvas_x_cm)
    .not.toBeNull();

  await toggleOverlay(page, 'layer-coverage');
  await toggleOverlay(page, 'layer-outlets');
  await page.getByTestId('canvas-fit').click();

  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  await expect(page.getByTestId('workspace-table')).toBeVisible();
  await expect(dataRows(page)).toHaveCount(2);
  await expect(page.getByRole('button', { name: /request to add to stockwire job booking/i })).toBeVisible();

  const kept = (await graphOf()).devices.find((d: { id: string }) => d.id === mic.id);
  expect(kept.stockwire_product_id).toBe('4242');
});

test('the patch drawer lists connections per domain and the inspector shows the trace', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId } = await seedGraph(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);

  const table = page.getByTestId('patch-table');
  await expect(table.getByText('Lead mic')).toBeVisible();
  await expect(table.getByText('Stagebox')).toBeVisible();

  // a device in the drawer is edited from there: its name opens the inspector
  await page.getByTestId('patch-edit-from').first().click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Lead mic');
  await page.getByTestId('patch-tab-power').click();
  await expect(page.getByText(/no connections in this domain yet|inga kopplingar/i)).toBeVisible();

  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  await dataRows(page).first().locator('td').nth(1).click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Lead mic');
});

test('the inspector shows a Network & Control panel for AVL devices and hides it for power', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId, headers, mic } = await seedGraph(page, request);
  // a power device has no networked control panel
  const power = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'power',
    name: 'Distro',
    kind: 'distro',
  });
  await page.goto(`/jobs/${jobId}/workspace`);

  // Open the audio device (AVL domain) in the inspector.
  await page.getByTestId('patch-edit-from').first().click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Lead mic');
  await expect(page.getByTestId('network-panel')).toBeVisible();

  // Set the network fields.
  await page.getByTestId('network-panel').click();
  const ip = page.getByTestId('network-ip');
  await ip.fill('192.168.1.50');
  await ip.press('Enter');
  await page.getByTestId('network-subnet').fill('255.255.255.0');
  await page.getByTestId('network-subnet').press('Enter');
  await page.getByTestId('network-vlan').fill('120');
  await page.getByTestId('network-vlan').press('Enter');

  // The quick-launch link points at the device's management page.
  const launch = page.getByTestId('network-open-webui');
  await expect(launch).toBeVisible();
  await expect(launch).toHaveAttribute('href', 'http://192.168.1.50');

  // Protocols are a multiselect; picking Dante persists the whole list.
  await page.getByTestId('network-protocols').click();
  const danteItem = page.locator('.q-menu .q-item', { hasText: 'Dante' });
  // Wait for the dropdown options to be ready before clicking, otherwise the click can land before
  // the menu item is rendered (slower on a busy database, e.g. later in the suite) and the selection
  // is silently dropped.
  await danteItem.first().waitFor({ state: 'visible' });
  await danteItem.first().click();
  // close the select popup
  await page.keyboard.press('Escape');

  // Backend holds the AVL network metadata on the device attributes. Re-fetch on every poll tick
  // (a single snapshot taken before the async saves settle would never observe the final state).
  await expect
    .poll(async () => {
      const g = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
      return g.devices.find((d: { id: string }) => d.id === mic.id).attributes;
    }, { timeout: 10_000 })
    .toMatchObject({ network_ip: '192.168.1.50', network_subnet: '255.255.255.0', network_vlan: 120, network_protocols: ['dante'] });

  // Switching to the power device hides the panel entirely.
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  await dataRows(page).filter({ hasText: 'Distro' }).locator('td').nth(1).click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Distro');
  await expect(page.getByTestId('network-panel')).toHaveCount(0);
});


test('layer toggles and the catalog drawer open', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId } = await seedGraph(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);

  await page.getByTestId('layer-audio').click();
  await page.getByTestId('layer-audio').click();
  await expect(page.getByTestId('phase-L1')).toBeVisible();

  await page.getByTestId('open-catalog').click();
  await expect(page.getByTestId('catalog-search')).toBeVisible();
  // The drawer's availability controls render once the catalog loads (date-range support is
  // reported by Stockwire, so the legacy "not available" hint is intentionally absent).
  await expect(page.getByTestId('catalog-instock-only')).toBeVisible();
});

test('on a phone the list becomes cards and the catalog is full screen', async ({ page, request }) => {
  const { jobId } = await seedGraph(page, request);
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();

  await expect(page.getByTestId('workspace-table')).toHaveCount(0);
  await expect(page.getByText('Lead mic').first()).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);

  // On a phone the catalog button lives in the header's "more" menu (labelled entries).
  await page.getByTestId('header-more-menu').click();
  await page.getByTestId('more-open-catalog').click();
  // the catalog opens with an animation: measure it once it is on screen (measured straight after
  // the click, the box could still be missing, which failed in CI)
  const search = page.getByTestId('catalog-search');
  await expect(search).toBeVisible();
  await expect
    .poll(async () => {
      const box = await search.boundingBox();
      return !!box && box.x >= 0 && box.x + box.width <= 390;
    })
    .toBe(true);
});

async function seedPair(page: Page, request: APIRequestContext) {
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Connect ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const mic = await post(request, headers, `${g}/devices`, {
    domain: 'audio',
    name: 'Lead mic',
    canvas_x_cm: 100,
    canvas_y_cm: 100,
    ports: [{ id: 'out', direction: 'out', signal: 'audio', connector: 'xlr3' }],
  });
  const box = await post(request, headers, `${g}/devices`, {
    domain: 'audio',
    name: 'Stagebox',
    canvas_x_cm: 500,
    canvas_y_cm: 100,
    ports: [{ id: 'in', direction: 'in', signal: 'audio', connector: 'xlr3', channels: 32 }],
  });
  return { jobId, headers, mic, box };
}

const graphOf = async (request: APIRequestContext, headers: Record<string, string>, jobId: string) =>
  (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();

test('dragging from one device to another with the connect tool creates a connection', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId, headers } = await seedPair(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toBeVisible();

  await page.getByTestId('connect-tool').click();
  const { box, zoom } = await canvasGeometry(page);
  // the top-left of each device box is at (cm * zoom). 15 px in is inside both boxes: the stagebox
  // is the 60x30 cm default, and "Lead mic" now matches the 26x26 cm microphone preset.
  const from = { x: box.x + 100 * zoom + 15, y: box.y + 100 * zoom + 15 };
  const to = { x: box.x + 500 * zoom + 15, y: box.y + 100 * zoom + 15 };
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move((from.x + to.x) / 2, from.y, { steps: 5 });
  await page.mouse.move(to.x, to.y, { steps: 5 });
  await page.mouse.up();

  await expect
    .poll(async () => (await graphOf(request, headers, jobId)).edges.length)
    .toBe(1);
  const edge = (await graphOf(request, headers, jobId)).edges[0];
  expect(edge).toMatchObject({ signal: 'audio', src_port: 'out', dst_port: 'in' });
});

test('catalog items can be dragged onto the canvas and cases are picked from a list', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId, headers } = await seedPair(page, request);
  await page.route('**/api/v1/stockwire/catalog/search*', (route) =>
    route.fulfill({
      json: {
        items: [
          { id: 7, name: 'Dragged Spot', category: 'Moving lights', manufacturer: 'Elation', available_qty: 3, booked: false, booked_qty: 0, width_cm: '120,00', depth_cm: '45,5', height_cm: '80,00', weight_kg: '5,550' },
        ],
        total: 1,
        facets: { category: { 'Moving lights': 1 }, manufacturer: { Elation: 1 } },
        availability: { date_range_supported: false },
      },
    }),
  );
  await page.route('**/api/v1/stockwire/catalog/cases', (route) =>
    route.fulfill({ json: { items: [{ id: 55, name: 'Rack case', asset_tag: 'C-55', child_count: 2 }] } }),
  );
  await page.route('**/api/v1/stockwire/catalog/cases/55/children', (route) =>
    route.fulfill({
      json: {
        items: [
          { id: 551, product: { id: 1, name: 'Receiver A', category: 'Wireless audio' } },
          { id: 552, product: { id: 1, name: 'Receiver B', category: 'Wireless audio' } },
        ],
      },
    }),
  );
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('open-catalog').click();
  await expect(page.getByTestId('catalog-item')).toHaveCount(1);

  const canvas = page.getByTestId('workspace-canvas');
  await page.getByTestId('catalog-item').dragTo(canvas, { targetPosition: { x: 400, y: 300 } });
  await expect
    .poll(async () => (await graphOf(request, headers, jobId)).devices.map((d: { name: string }) => d.name))
    .toContain('Dragged Spot');
  const dropped = (await graphOf(request, headers, jobId)).devices.find(
    (d: { name: string }) => d.name === 'Dragged Spot',
  );
  expect(dropped).toMatchObject({ domain: 'lighting', stockwire_product_id: '7' });
  // the map draws it at the product's real footprint: Stockwire's width x depth, and its height is
  // the device's own vertical size (#269 phase 4)
  expect(dropped.attributes.width_cm).toBe(120);
  expect(dropped.attributes.depth_cm).toBe(45.5);
  expect(dropped.size_z_cm).toBe(80);
  expect(dropped.attributes).not.toHaveProperty('height_cm');
  // the catalog wrote them with a decimal comma ("120,00", "45,5", "5,550"): read, not dropped
  expect(dropped.attributes.weight_kg).toBe(5.55);
  // drop point (400, 300) px at the canvas zoom, relative to the stage (32 px of air around the
  // venue, #274) and snapped to the 10 cm grid
  const zoom = await fittedZoom(page);
  expect(Math.abs(dropped.canvas_x_cm - (400 - 32) / zoom)).toBeLessThanOrEqual(10);
  expect(Math.abs(dropped.canvas_y_cm - (300 - 32) / zoom)).toBeLessThanOrEqual(10);

  await page.getByText(/add a case with its contents|lägg till en case med innehåll/i).click();
  await page.getByTestId('case-select').click();
  await page.getByRole('option', { name: /rack case/i }).click();
  await page.getByRole('button', { name: /add case and contents|lägg till case/i }).click();
  await expect
    .poll(async () => (await graphOf(request, headers, jobId)).devices.filter((d: { case_parent_id: string | null }) => d.case_parent_id).length)
    .toBe(2);
});

test('the phase chips use the rating of the power sources', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Phase ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const source = await post(request, headers, `${g}/devices`, {
    domain: 'power',
    kind: 'source',
    name: 'Mains',
    attributes: { rating_amps: 32 },
    ports: [{ id: 'out', direction: 'out', signal: 'power', max_connections: 4 }],
  });
  const load = await post(request, headers, `${g}/devices`, {
    domain: 'lighting',
    name: 'Wash',
    attributes: { power_w: 6000 },
    ports: [{ id: 'in', direction: 'in', signal: 'power' }],
  });
  await post(request, headers, `${g}/edges`, {
    signal: 'power',
    src_device_id: source.id,
    src_port: 'out',
    dst_device_id: load.id,
    dst_port: 'in',
    phase: 'L1',
  });
  await page.goto(`/jobs/${jobId}/workspace`);
  const chip = page.getByTestId('phase-L1');
  await expect(chip).toContainText('6000 W');
  await expect(chip).toHaveClass(/bg-warning/);
});

test('a channel list can be exported from the graph', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Export ${Date.now()}` })).id as string;
  const lst = await post(request, headers, `/jobs/${jobId}/channel-lists`, { name: 'FOH Inputs' });
  await post(request, headers, `/jobs/${jobId}/channel-lists/${lst.id}/channels`, {
    channel_number: 1,
    source_label: 'Kick',
  });
  await post(request, headers, `/jobs/${jobId}/graph/backfill`, {});
  await page.goto(`/jobs/${jobId}/workspace`);

  await page.getByTestId('export-menu').click();
  const download = page.waitForEvent('download');
  await page.getByTestId('export-generic_csv').click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/\.zip$/);
});

test('renaming a channel in the sound editor updates the channel list, and the canvas ignores channels', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Round trip ${Date.now()}` })).id as string;
  const lst = await post(request, headers, `/jobs/${jobId}/channel-lists`, { name: 'FOH Inputs' });
  const channel = await post(request, headers, `/jobs/${jobId}/channel-lists/${lst.id}/channels`, {
    channel_number: 1,
    source_label: 'Kick',
  });

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();
  const row = page.getByTestId('channel-table').locator('tbody tr').filter({ has: page.locator('input') }).first();
  await expect(row.getByTestId('channel-label')).toHaveValue('Kick');
  await row.getByTestId('channel-label').fill('Kick In');
  await row.getByTestId('channel-label').press('Enter');

  await expect
    .poll(async () => {
      const rows = await (
        await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists/${lst.id}/channels`, { headers })
      ).json();
      return rows.find((r: { id: string }) => r.id === channel.id)?.source_label;
    })
    .toBe('Kick In');

  await page.getByTestId('mode-toggle').getByText(/stage plot|scenplan/i).click();
  await page.waitForTimeout(500);
  const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
  const node = graph.devices.find((d: { kind: string }) => d.kind === 'channel');
  expect(node.canvas_x_cm).toBeNull();
});

test('plot elements are drawn on the workspace canvas: dragging moves the element, connecting links it', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Elements ${Date.now()}` })).id as string;
  const element = await post(request, headers, `/jobs/${jobId}/plot-elements`, {
    element_type: 'microphone',
    label: 'Vox mic',
    position_x: 100,
    position_y: 100,
    width_cm: 100,
    height_cm: 50,
  });
  const box = await post(request, headers, `/jobs/${jobId}/devices`, {
    name: 'Stagebox',
    device_type: 'analog_stagebox',
  });
  const graphOf = async () => (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
  const boxNode = (await graphOf()).devices.find((d: { name: string }) => d.name === 'Stagebox');
  await request.patch(`${API_BASE}/api/v1/jobs/${jobId}/graph/devices/${boxNode.id}`, {
    headers,
    data: { canvas_x_cm: 600, canvas_y_cm: 100, expected_revision: boxNode.revision },
  });

  await page.goto(`/jobs/${jobId}/workspace`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toBeVisible();
  // Wait for the graph to finish loading and render the element + box onto the canvas before
  // dragging, otherwise the drag can land before the Konva node exists (slower graph load on a
  // busier database, e.g. later in the suite).
  await expect(canvas).toHaveAttribute('data-canvas-devices', '2');
  const { box: area, zoom } = await canvasGeometry(page);
  // element: top-left (100,100) cm, 100x50 cm -> 80x40 px; grab it near its middle
  const grab = { x: area.x + 100 * zoom + 40, y: area.y + 100 * zoom + 20 };
  await page.mouse.move(grab.x, grab.y);
  await page.mouse.down();
  await page.mouse.move(grab.x + 60, grab.y + 40, { steps: 6 });
  await page.mouse.up();

  await expect
    .poll(async () => {
      const rows = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/plot-elements`, { headers })).json();
      return Math.round(rows.find((r: { id: string }) => r.id === element.id).position_x);
    })
    .toBe(Math.round(100 + 60 / zoom));

  await page.getByTestId('connect-tool').click();
  // Selecting the element may open the inspector column, which narrows the canvas and so changes
  // the fitted zoom: measure again instead of reusing the geometry from before the drag.
  const { box: area2, zoom: zoom2 } = await canvasGeometry(page);
  const movedX = 100 + 60 / zoom;
  const movedY = 100 + 40 / zoom;
  const from = { x: area2.x + movedX * zoom2 + 40 * (zoom2 / zoom), y: area2.y + movedY * zoom2 + 20 * (zoom2 / zoom) };
  const to = { x: area2.x + 600 * zoom2 + 48 * (zoom2 / zoom), y: area2.y + 100 * zoom2 + 20 * (zoom2 / zoom) };
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(to.x, to.y, { steps: 8 });
  await page.mouse.up();

  await expect
    .poll(async () => {
      const rows = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/plot-elements`, { headers })).json();
      return rows.find((r: { id: string }) => r.id === element.id).linked_device_id;
    })
    .toBe(box.id);
});

test('a channel list is built in the channel list editor and ends up in the exports', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Lists ${Date.now()}` })).id as string;
  const box = await post(request, headers, `/jobs/${jobId}/graph/devices`, { domain: 'audio', name: 'Stagebox A' });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  await page.getByTestId('add-list').click();
  await expect(page.getByTestId('list-tab')).toHaveCount(1);
  await page.getByTestId('add-channel').click();
  const row = page.getByTestId('channel-table').locator('tbody tr').filter({ has: page.locator('input') }).first();
  await row.getByTestId('channel-label').fill('Kick');
  await row.getByTestId('channel-label').press('Enter');

  await row.getByTestId('edit-chain').click();
  await page.getByTestId('chain-add-step').click();
  // the patch cell is now icon-only; the chain is summarised in the button's title (route), so assert
  // on the title, not on text content. Selecting the step device uses the option role scoped to the
  // step, the same pattern the console chain tests use (a bare `.q-menu .q-item` match is unreliable
  // for the use-input select).
  const step = page.getByTestId('chain-step').first();
  await step.getByTestId('chain-device').click();
  await page.getByRole('option', { name: 'Stagebox A' }).click();
  await page.getByTestId('chain-save').click();
  await expect(row.getByTestId('edit-chain')).toHaveAttribute('title', /Stagebox A/);

  // the chain is also shown as a signal flow diagram, with a way back to editing it
  await row.getByTestId('show-flow').click();
  await expect(page.getByTestId('chain-flow')).toContainText('Kick');
  await expect(page.getByTestId('chain-flow')).toContainText('Stagebox A');
  await page.getByTestId('flow-edit-chain').click();
  await expect(page.getByTestId('chain-save')).toBeVisible();
  await page.getByTestId('chain-save').click();

  await expect
    .poll(async () => {
      const lists = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json();
      const ch = lists[0]?.channels?.[0];
      return ch && [ch.source_label, ch.patch_points.length];
    })
    .toEqual(['Kick', 1]);
  expect(box.id).toBeTruthy();

  await page.getByTestId('console-tab-buses').click();
  await page.getByTestId('console-new-bus-name').fill('Bus 1');
  await page.getByTestId('console-add-bus').click();
  await expect(page.getByTestId('console-bus')).toHaveCount(1);
});

test('a device is created and edited in the device editor, with ports and camera specs', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Devices ${Date.now()}` })).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();

  await page.getByTestId('new-device').click();
  await page.getByTestId('device-name').fill('PTZ 1');
  await page.getByTestId('device-type').click();
  await page.locator('.q-menu .q-item', { hasText: /^PTZ camera$/ }).click();
  await page.getByTestId('connector-preset').filter({ hasText: /SDI in$/ }).click();
  await page.getByTestId('connector-preset').filter({ hasText: /SDI in$/ }).click();
  await page.getByTestId('connector-preset').filter({ hasText: /Dante$/ }).click();
  await page.getByTestId('add-port').click();
  await page.getByTestId('port-direction').last().click();
  await page.locator('.q-menu .q-item', { hasText: /^Out$/ }).click();
  await page.getByTestId('port-connector').last().click();
  await page.getByTestId('port-connector').last().fill('speakon');
  await page.keyboard.press('Enter');
  await page.getByLabel(/sensor width/i).fill('9.6');
  await page.getByTestId('device-save').click();

  const legacy = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/devices`, { headers })).json())[0];
  await expect.poll(async () => (await legacy())?.device_type).toBe('ptz_camera');
  const created = await legacy();
  expect(created.sensor_width_mm).toBe(9.6);
  // the same preset twice raises the count, a bidirectional connector is stored as an in and an out.
  // A digital-transport preset (Dante) starts unconfigured (count 0): it is a link, not a socket,
  // until the user sets the channel count, so the saved port reads count 0.
  expect(created.ports).toEqual(
    expect.arrayContaining([
      { direction: 'in', connector: 'sdi', count: 2 },
      { direction: 'in', connector: 'dante', count: 0 },
      { direction: 'out', connector: 'dante', count: 0 },
      { direction: 'out', connector: 'speakon', count: 1 },
    ]),
  );
  expect(created.ports).toHaveLength(4);

  await expect(page.getByTestId('device-table').locator('tbody input').first()).toHaveValue('PTZ 1');
  await page.getByTestId('edit-device').click();
  await page.getByLabel(/max.*distance/i).fill('40');
  await page.getByTestId('device-save').click();
  await expect.poll(async () => (await legacy()).max_distance_m).toBe(40);
});

test('dSnake links are added in plain words: what the link is for, not direction and connector', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E dSnake ${Date.now()}` })).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();

  await page.getByTestId('new-device').click();
  await page.getByTestId('device-name').fill('AR2412');
  await page.getByTestId('device-type').click();
  await page.locator('.q-menu .q-item', { hasText: /^Digital stagebox$/ }).click();

  // there is no generic "dSnake" chip any more: the dSnake section is where links are made
  await expect(page.getByTestId('connector-preset').filter({ hasText: /^dSnake$/ })).toHaveCount(0);
  const section = page.getByTestId('dsnake-links');
  await expect(section).toBeVisible();
  await section.getByTestId('dsnake-add-uplink').click();
  await section.getByTestId('dsnake-add-downlink').click();
  await expect(section.getByTestId('dsnake-link')).toHaveCount(2);
  // each link says in words what it is for, and what to cable to it
  await expect(section.getByTestId('dsnake-link').first()).toContainText('Goes to the console or the box before it');
  await expect(section.getByTestId('dsnake-link').nth(1)).toContainText('Expander: for the next box in the chain');
  await expect(section.getByTestId('dsnake-link').nth(1)).toContainText("Its sockets continue after this box's");
  await expect(section.getByTestId('dsnake-name').first()).toHaveValue('dSnake');
  await expect(section.getByTestId('dsnake-name').nth(1)).toHaveValue('dSnake Expander');
  await section.getByTestId('dsnake-max-cable').first().fill('100');
  // the channel counts are always there, per direction as seen from the console, never hidden
  await expect(section.getByTestId('dsnake-count-in').first()).toBeVisible();
  await expect(section.getByTestId('dsnake-count-out').first()).toBeVisible();
  await expect(section.getByTestId('dsnake-link').first()).toContainText('Inputs: stage to console');
  await expect(section.getByTestId('dsnake-link').first()).toContainText('Outputs: console to stage');
  await section.getByTestId('dsnake-count-in').first().fill('24');
  await section.getByTestId('dsnake-count-out').first().fill('12');
  // the links are not repeated as generic connector rows
  await expect(page.getByTestId('port-connector')).toHaveCount(0);
  await page.getByTestId('connector-preset').filter({ hasText: /XLR ×8 in$/ }).click();
  await expect(page.getByTestId('port-connector')).toHaveCount(1);
  await page.getByTestId('device-save').click();

  type Port = { id: string; direction: string; connector: string | null; label: string; role?: string; max_cable_m?: number };
  const ports = async () => {
    const graph = (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json()) as {
      devices: { name: string; ports: Port[] }[];
    };
    return graph.devices.find((d) => d.name === 'AR2412')?.ports ?? [];
  };
  await expect.poll(async () => (await ports()).length).toBeGreaterThan(0);
  const dsnake = (await ports()).filter((p) => p.connector === 'dsnake');
  // each link is an in and an out port carrying its name and role
  expect(dsnake.map((p) => [p.direction, p.label, p.role])).toEqual(
    expect.arrayContaining([
      ['in', 'dSnake', 'uplink'],
      ['out', 'dSnake', 'uplink'],
      ['in', 'dSnake Expander', 'downlink'],
      ['out', 'dSnake Expander', 'downlink'],
    ]),
  );
  expect(dsnake.find((p) => p.label === 'dSnake')?.max_cable_m).toBe(100);
  // inputs and outputs are counted separately: 24 in, 12 out
  const upIn = dsnake.find((p) => p.label === 'dSnake' && p.direction === 'in');
  const upOut = dsnake.find((p) => p.label === 'dSnake' && p.direction === 'out');
  expect([upIn?.channels, upOut?.channels]).toEqual([24, 12]);

  // editing again shows the links as the same two cards, not as four rows
  await page.getByTestId('edit-device').click();
  await expect(page.getByTestId('dsnake-links').getByTestId('dsnake-link')).toHaveCount(2);
  await expect(page.getByTestId('dsnake-links').getByTestId('dsnake-max-cable').first()).toHaveValue('100');
  // the counts come back as they were typed
  await expect(page.getByTestId('dsnake-links').getByTestId('dsnake-count-in').first()).toHaveValue('24');
  await expect(page.getByTestId('dsnake-links').getByTestId('dsnake-count-out').first()).toHaveValue('12');
});

test('a console offers dSnake ports for stagebox chains, not uplinks', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E dSnake mixer ${Date.now()}` })).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();
  await page.getByTestId('new-device').click();
  await page.getByTestId('device-name').fill('GLD-80');
  await page.getByTestId('device-type').click();
  await page.locator('.q-menu .q-item', { hasText: /^Mixer$/ }).click();
  const section = page.getByTestId('dsnake-links');
  await expect(section.getByTestId('dsnake-add-uplink')).toHaveCount(0);
  await expect(section.getByTestId('dsnake-add-downlink')).toContainText('dSnake port');
  await section.getByTestId('dsnake-add-downlink').click();
  await expect(section.getByTestId('dsnake-link')).toContainText('Port for a stagebox chain');
  // the first dSnake port of a console is plain "dSnake": it has no expander until it has a dSnake
  await expect(section.getByTestId('dsnake-name').first()).toHaveValue('dSnake');
  // the channel counts are there from the start, not hidden until something is typed
  await expect(section.getByTestId('dsnake-count-in').first()).toBeVisible();
  await section.getByTestId('dsnake-add-downlink').click();
  await expect(section.getByTestId('dsnake-name').nth(1)).toHaveValue('dSnake Expander');
});

test('fixtures are patched in the lights editor and DMX overlaps are flagged', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Lights ${Date.now()}` })).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(lights|ljus)$/i).click();

  await page.getByTestId('add-fixture').click();
  await expect(page.getByTestId('fixture-table').locator('tbody tr').filter({ has: page.locator('input') })).toHaveCount(1);
  await page.getByTestId('add-fixture').click();
  const rows = page.getByTestId('fixture-table').locator('tbody tr').filter({ has: page.locator('input') });
  await expect(rows).toHaveCount(2);
  await expect(page.getByTestId('dmx-conflict')).toHaveCount(0);

  const legacy = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/fixtures`, { headers })).json()) as {
      dmx_address: number;
      dmx_conflict: boolean;
    }[];
  await expect.poll(async () => (await legacy()).map((f) => f.dmx_address).sort()).toEqual([1, 2]);

  // footprints of 4 on addresses 1 and 2 overlap
  for (const [index, footprint] of [[0, '4'], [1, '4']] as const) {
    const field = rows.nth(index).getByTestId('fixture-footprint');
    await field.fill(footprint);
    await field.press('Enter');
  }
  await expect(page.getByTestId('dmx-conflict')).toHaveCount(2);
  await expect.poll(async () => (await legacy()).every((f) => f.dmx_conflict)).toBe(true);

  const address = rows.nth(1).getByTestId('fixture-dmx_address');
  await address.fill('20');
  await address.press('Enter');
  await expect(page.getByTestId('dmx-conflict')).toHaveCount(0);
});

test('a DMX universe is built in the lights editor with a source, a chain and an imported fixture', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E DMX ${Date.now()}` })).id as string;
  await post(request, headers, `/jobs/${jobId}/graph/audio-devices`, { name: 'Lighting desk', device_type: 'other' });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(lights|ljus)$/i).click();

  const csv = 'universe,address,type,mode,footprint,location,purpose\n1,1,LED wash,8ch,8,Truss 1,Wash A\n1,9,LED wash,8ch,8,Truss 1,Wash B\n';
  await page.getByTestId('import-file').setInputFiles({ name: 'rig.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) });
  await expect(page.getByTestId('fixture-table').locator('tbody tr').filter({ has: page.locator('input') })).toHaveCount(2);

  await page.getByTestId('add-universe').click();
  await expect(page.getByTestId('universe-row')).toHaveCount(1);
  await page.getByTestId('universe-source').click();
  await page.locator('.q-menu .q-item', { hasText: 'Lighting desk' }).click();
  await page.getByTestId('edit-universe-chain').click();
  for (let i = 0; i < 2; i += 1) await page.getByTestId('chain-add-step').click();
  const devices = page.getByTestId('chain-device');
  await devices.nth(0).click();
  await page.locator('.q-menu .q-item', { hasText: 'Wash A' }).click();
  // the device field is clearable now, so its menu can still be closing when the next one opens:
  // wait for it, or both menus list "Wash B"
  await expect(page.locator('.q-menu')).toHaveCount(0);
  await devices.nth(1).click();
  await page.locator('.q-menu .q-item', { hasText: 'Wash B' }).click();
  await page.getByTestId('chain-save').click();

  // the universe is a graph node holding its chain and its source
  const graph = async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json()) as any;
  const universe = async () => (await graph()).devices.find((d: any) => d.kind === 'dmx_universe');
  await expect.poll(async () => (await universe())?.attributes?.steps?.length).toBe(2);
  const desk = (await graph()).devices.find((d: any) => d.name === 'Lighting desk');
  expect((await universe()).attributes.source_device_id).toBe(desk.id);
  await page.getByText(/flow diagram|flödesdiagram/i).click();
  await expect(page.getByText('Wash B').first()).toBeVisible();
});

test('the fixture library is managed in the lights editor and its modes set the footprint', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Library ${Date.now()}` })).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(lights|ljus)$/i).click();

  await page.getByTestId('open-library').click();
  await page.getByTestId('library-type-name').fill('LED wash');
  await page.getByTestId('library-add-type').click();
  await page.getByTestId('library-type').first().click();
  for (const [name, footprint] of [['16ch', '16'], ['8ch', '8']]) {
    await page.getByTestId('library-mode-name').fill(name);
    await page.getByTestId('library-mode-footprint').fill(footprint);
    await page.getByTestId('library-add-mode').click();
    await expect(page.getByTestId('library-mode').filter({ has: page.locator(`input[value="${name}"]`) })).toHaveCount(1);
  }
  await page.keyboard.press('Escape');

  await page.getByTestId('add-fixture').click();
  const row = page.getByTestId('fixture-table').locator('tbody tr').filter({ has: page.locator('input') }).first();
  await row.getByTestId('fixture-fixture_type').click();
  await page.locator('.q-menu .q-item', { hasText: 'LED wash' }).click();
  await expect
    .poll(async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/fixtures`, { headers })).json())[0]?.fixture_type)
    .toBe('LED wash');
  await row.getByTestId('fixture-channel_mode').click();
  await page.locator('.q-menu .q-item', { hasText: '16ch' }).click();

  const legacy = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/fixtures`, { headers })).json())[0];
  await expect.poll(async () => (await legacy())?.footprint).toBe(16);
  expect((await legacy()).fixture_type).toBe('LED wash');
  await expect(row.getByTestId('fixture-footprint')).toHaveValue('16');

  // an own fixture, sent by Stagewire Console, shows up while the library is open and is copied into the job
  await page.getByTestId('open-library').click();
  await expect(page.getByTestId('library-type')).toHaveCount(1);
  const name = `Pixel bar ${Date.now()}`;
  const visual = { channels: [], cells: [[{ offset: 1, attribute: 'red' }], [{ offset: 4, attribute: 'red' }]], shape: 'bar' };
  // the live room is joined once the list was read, so send it until it shows
  await expect
    .poll(async () => {
      await request.put(`${API_BASE}/api/v1/lighting/own-fixtures`, {
        headers,
        data: { manufacturer: 'Home made', name, modes: [{ name: '2 cells', footprint: 6, visual }], replace: true },
      });
      return page.getByTestId('own-fixtures').count();
    })
    .toBe(1);
  await page.getByTestId('own-fixtures').click();
  const own = page.getByTestId('own-fixture').filter({ hasText: name });
  await own.getByTestId('own-fixture-use').click();
  await expect(page.getByTestId('library-type').filter({ hasText: name })).toHaveCount(1);
  await own.getByTestId('own-fixture-delete').click();
  await page.locator('.q-dialog').last().getByRole('button', { name: /delete|ta bort/i }).last().click();
  await expect(own).toHaveCount(0);
  await expect(page.getByTestId('library-type').filter({ hasText: name })).toHaveCount(1);
});

test('a fixture type is imported from Stockwire into the library', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Import ${Date.now()}` })).id as string;
  await page.route('**/api/v1/stockwire/products*', (route) =>
    route.fulfill({ json: { items: [{ id: 91, name: 'Wash Pro 300', sku: 'WP300', manufacturer: 'Acme', category: 'Lights' }], total: 1 } }),
  );
  let imported: { product_id?: string } | null = null;
  await page.route(`**/api/v1/jobs/${jobId}/fixture-types/from-stockwire`, (route) => {
    imported = route.request().postDataJSON();
    return route.fulfill({
      status: 201,
      json: { id: '00000000-0000-0000-0000-000000000001', job_id: jobId, name: 'Wash Pro 300', manufacturer: 'Acme', source: 'stockwire', modes: [] },
    });
  });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(lights|ljus)$/i).click();
  await page.getByTestId('open-library').click();
  await page.getByLabel(/add type from stockwire|lägg till typ från stockwire/i).fill('wash');
  await page.locator('.q-menu .q-item', { hasText: 'Wash Pro 300' }).click();
  await expect.poll(() => imported?.product_id).toBe('91');
  await expect(page.getByText(/added wash pro 300|lade till wash pro 300/i)).toBeVisible();
});

test('a video list is built in the video editor: inputs, outputs and a patch chain', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Video ${Date.now()}` })).id as string;
  await post(request, headers, `/jobs/${jobId}/graph/audio-devices`, { name: 'Switcher A', device_type: 'switcher' });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^video$/i).click();

  await page.getByTestId('add-video-list').click();
  await expect(page.getByTestId('video-list-tab')).toHaveCount(1);
  await page.getByTestId('add-video-input').click();
  const row = page.getByTestId('video-video_input-table').locator('tbody tr').filter({ has: page.locator('input') }).first();
  await row.getByTestId('video-name').fill('Cam 1');
  await row.getByTestId('video-name').press('Enter');

  await row.getByTestId('edit-video-chain').click();
  await page.getByTestId('chain-add-step').click();
  await page.getByTestId('chain-device').first().click();
  await page.locator('.q-menu .q-item', { hasText: 'Switcher A' }).click();
  // the connector field offers the shared list; a name that is not in it is added to the list
  await page.getByTestId('chain-connector').click();
  const kind = `Neon plug ${String(Date.now()).slice(-5)}`;
  await page.keyboard.type(kind);
  await page.keyboard.press('Enter');
  // Picking a brand-new connector is asynchronous: the field adds the kind to the shared list and
  // only then commits the value to the step. Wait for that to land before saving, otherwise a slower
  // (busy-database) run can save an empty connector while the kinds.add() roundtrip is still in flight.
  await expect
    .poll(async () => {
      const kindsResp = (await (await request.get(`${API_BASE}/api/v1/connector-kinds`, { headers })).json()) as {
        label: string;
      }[];
      return kindsResp.some((k) => k.label === kind);
    })
    .toBe(true);
  await page.getByTestId('chain-save').click();
  await expect(row.getByTestId('edit-video-chain')).toContainText('Switcher A');
  await row.getByTestId('show-video-flow').click();
  await expect(page.getByTestId('chain-flow')).toContainText('Switcher A');
  await page.keyboard.press('Escape');

  const legacy = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/video-lists`, { headers })).json()) as {
      inputs: { source_label: string; patch_points: { connector: string }[] }[];
      outputs: unknown[];
    }[];
  await expect
    .poll(async () => {
      const input = (await legacy())[0]?.inputs[0];
      return input && [input.source_label, input.patch_points[0]?.connector];
    })
    .toEqual(['Cam 1', kind.toLowerCase().replace(/ /g, '-')]);
  const kinds = (await (await request.get(`${API_BASE}/api/v1/connector-kinds`, { headers })).json()) as { label: string }[];
  expect(kinds.map((k) => k.label)).toContain(kind);

  // Outputs live on their own tab now; switch to it before the output controls are in the DOM.
  await page.getByTestId('video-tab-outputs').click();
  await page.getByTestId('add-video-output').click();
  await expect(page.getByTestId('video-video_output-table').locator('tbody tr').filter({ has: page.locator('input') })).toHaveCount(1);
  await expect.poll(async () => (await legacy())[0]?.outputs.length).toBe(1);
});

test('rigging points and the power tree are built in the rigging editor and fixtures hang and plug in', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Power ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  await post(request, headers, `${g}/fixtures`, { purpose: 'Wash 1', footprint: 8 });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/rigging & power|rigg & ström/i).click();

  await page.getByTestId('add-truss').click();
  await expect(page.getByTestId('truss-card')).toHaveCount(1);
  await page.getByTestId('truss-capacity').fill('250');
  await page.getByTestId('truss-capacity').press('Enter');

  await page.getByTestId('add-power-node').click();
  await page.getByTestId('new-power-name').fill('Mains');
  await page.getByTestId('new-power-feed').click();
  await page.locator('.q-menu .q-item', { hasText: /63 A, 3-phase/ }).click();
  await page.getByTestId('add-output-row').click();
  await page.getByTestId('output-connector').click();
  await page.locator('.q-menu .q-item', { hasText: /^Schuko 16 A$/ }).click();
  await page.getByTestId('create-power-save').click();
  await expect(page.getByTestId('power-node')).toHaveCount(1);

  const legacy = async (path: string) =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/${path}`, { headers })).json()) as any[];
  await expect.poll(async () => (await legacy('rigging-points'))[0]?.weight_capacity_kg).toBe(250);
  await expect.poll(async () => (await legacy('power-nodes'))[0]?.name).toBe('Mains');

  const row = page.getByTestId('load-row').first();
  // Each menu is opened and its option waited for before clicking: the options come from data that
  // has just been saved, and clicking before they render picks nothing.
  await row.getByTestId('load-point').click();
  const pointItem = page.locator('.q-menu .q-item').first();
  await expect(pointItem).toBeVisible();
  await pointItem.click();
  await expect(page.locator('.q-menu')).toHaveCount(0);
  await row.getByTestId('load-node').click();
  const nodeItem = page.locator('.q-menu .q-item', { hasText: 'Mains' });
  await expect(nodeItem).toBeVisible();
  await nodeItem.click();
  await expect
    .poll(async () => {
      const fx = (await legacy('fixtures'))[0];
      return fx && [fx.rigging_point_id !== null, fx.power_node_id !== null, fx.power_connector];
    })
    .toEqual([true, true, 'schuko']);
});

test('fixtures are added in bulk by kind and quantity, and the header offers import, export and PDF reports', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Bulk ${Date.now()}` })).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);

  await expect(page.getByTestId('open-catalog')).toBeVisible();
  await expect(page.getByTestId('import-menu')).toBeVisible();
  await expect(page.getByTestId('open-reports')).toBeVisible();
  await page.getByTestId('open-reports').click();
  await expect(page.locator('.q-dialog')).toBeVisible();
  await page.keyboard.press('Escape');

  await page.getByTestId('mode-toggle').getByText(/^lights$|^ljus$/i).click();
  await page.getByTestId('bulk-fixtures').click();
  await page.getByTestId('bulk-type').first().click();
  await page.keyboard.type('Wash');
  await page.keyboard.press('Enter');
  await page.getByTestId('bulk-footprint').first().fill('16');
  await page.getByTestId('bulk-quantity').first().fill('3');
  await page.getByTestId('bulk-add-kind').click();
  await page.getByTestId('bulk-type').nth(1).click();
  await page.keyboard.type('Spot');
  await page.keyboard.press('Enter');
  await page.getByTestId('bulk-footprint').nth(1).fill('40');
  await page.getByTestId('bulk-quantity').nth(1).fill('2');
  await page.getByTestId('bulk-start').fill('1');
  await expect(page.getByTestId('bulk-total')).toContainText('5');
  await page.getByTestId('bulk-create').click();

  const legacy = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/fixtures`, { headers })).json()) as {
      dmx_address: number;
      universe: number;
      fixture_type: string;
    }[];
  await expect.poll(async () => (await legacy()).map((f) => [f.fixture_type, f.universe, f.dmx_address])).toEqual([
    ['Wash', 1, 1],
    ['Wash', 1, 17],
    ['Wash', 1, 33],
    ['Spot', 1, 49],
    ['Spot', 1, 89],
  ]);
});

test('the power flow takes extension cords, editable breakouts, outlets as sources and plugged devices', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Power flow ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const source = await post(request, headers, `${g}/power-nodes`, {
    name: 'Mains',
    kind: 'source',
    feed_connector: 'cee63_3p',
    rating_amps: 63,
    outputs: [{ connector: 'cee32_3p', count: 1 }],
  });
  await post(request, headers, `${g}/power-nodes`, {
    name: 'Breakout',
    kind: 'breakout',
    parent_id: source.id,
    feed_connector: 'cee32_3p',
    outputs: [{ connector: 'schuko', count: 4 }],
  });
  await post(request, headers, `${g}/audio-devices`, { name: 'Amp', device_type: 'other', power_watts: 600 });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/rigging & power|rigg & ström/i).click();
  await expect(page.getByTestId('power-node')).toHaveCount(2);

  // edit the breakout after creation
  await page.getByTestId('power-node').filter({ hasText: 'Breakout' }).getByTestId('power-edit').click();
  await page.getByTestId('edit-power-name').fill('Breakout FOH');
  await page.getByTestId('edit-power-save').click();
  const legacy = async (path: string) =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/${path}`, { headers })).json()) as any[];
  await expect.poll(async () => (await legacy('power-nodes')).map((n) => n.name).sort()).toEqual(['Breakout FOH', 'Mains']);

  // a skarvsladd goes between the breakout and what feeds it
  await page.getByTestId('power-node').filter({ hasText: 'Breakout' }).getByTestId('power-add-extension').click();
  await page.getByTestId('ext-length').fill('10');
  await page.getByTestId('ext-save').click();
  await expect(page.getByTestId('power-node')).toHaveCount(3);
  await expect(page.getByTestId('power-node').filter({ hasText: /10 m/ })).toHaveCount(1);
  await expect
    .poll(async () => {
      const nodes = await legacy('power-nodes');
      const cord = nodes.find((n) => n.kind === 'extension');
      const breakout = nodes.find((n) => n.name === 'Breakout FOH');
      return cord && breakout && breakout.parent_id === cord.id;
    })
    .toBe(true);

  // the unplugged device is plugged into the breakout in one go
  await expect(page.getByTestId('plug-all')).toContainText('1');
  await page.getByTestId('plug-all-node').click();
  await page.locator('.q-menu .q-item', { hasText: 'Breakout FOH' }).click();
  await page.getByTestId('plug-all-go').click();
  await expect(page.getByTestId('plug-all')).toHaveCount(0);
});

// Also covers issue #322: an item owns several channels, picked in order in the inspector, and
// issue #325: the inspector's Channels section (add by count, reorder, unlink, delete, the list
// toggle) with the plot badge and list following on this client and a second one live.
test('the stage and venue are edited on the canvas, plot objects are added and a performer is linked to a channel', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Plot ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Lead vocal', channel_number: 1 });
  await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Acoustic gtr', channel_number: 2 });
  await page.goto(`/jobs/${jobId}/workspace`);

  await page.getByTestId('edit-stage-venue').click();
  await page.getByTestId('stage-width').fill('12');
  await page.getByTestId('venue-width').fill('20');
  await page.getByTestId('venue-height').fill('15');
  await page.getByTestId('stage-venue-save').click();
  const job = async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}`, { headers })).json()) as Record<string, number>;
  await expect.poll(async () => [(await job()).stage_width_cm, (await job()).venue_width_cm, (await job()).venue_height_cm]).toEqual([1200, 2000, 1500]);

  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-object-performer').click();
  await placeWithoutChannels(page);
  const elements = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/plot-elements`, { headers })).json()) as {
      element_type: string;
      linked_channel_id: string | null;
      linked_channel_ids: string[] | null;
      width_cm: number;
    }[];
  await expect.poll(async () => (await elements()).map((e) => e.element_type)).toEqual(['performer']);
  await expect(page.getByTestId('element-inspector')).toBeVisible();

  // a second client on the same job follows every channel change below live (badge and list)
  const other = await page.context().browser()!.newPage();
  await other.setViewportSize({ width: 1400, height: 900 });
  await login(other);
  await other.goto(`/jobs/${jobId}/workspace`);
  const canvases = [page.getByTestId('workspace-canvas'), other.getByTestId('workspace-canvas')];
  const badgesAre = async (text: string, lines: number) => {
    for (const canvas of canvases) {
      await expect(canvas).toHaveAttribute('data-channel-badges', text);
      await expect(canvas).toHaveAttribute('data-channel-lines', String(lines));
    }
  };

  await page.getByTestId('element-channel').click();
  await page.locator('.q-menu .q-item', { hasText: 'Lead vocal' }).click();
  await expect.poll(async () => (await elements())[0]?.linked_channel_id).not.toBeNull();
  // one channel: a badge, no list under the item (the default from two channels)
  await badgesAre('1 Lead vocal', 0);
  // a second channel on the same performer: the first stays the main one
  await page.getByTestId('element-channel').click();
  await page.locator('.q-menu .q-item', { hasText: 'Acoustic gtr' }).click();
  await expect.poll(async () => (await elements())[0]?.linked_channel_ids?.length).toBe(2);
  const [main, second] = (await elements())[0].linked_channel_ids as string[];
  expect((await elements())[0].linked_channel_id).toBe(main);
  expect(second).not.toBe(main);
  await badgesAre('1–2 Lead vocal', 2);

  // Channels section (issue #325): add two by count, they take 3 and 4 after the list
  const rows = page.getByTestId('element-channel-row');
  await expect(rows).toHaveCount(2);
  await page.getByTestId('element-add-count').fill('2');
  await page.getByTestId('element-add-channels').click();
  await expect(rows).toHaveCount(4);
  await badgesAre('1–4 Lead vocal', 4);
  // reorder: the guitar goes first and names the badge
  await page.getByTestId('element-channel-up').nth(1).click();
  await expect(rows.first()).toContainText('Acoustic gtr');
  await badgesAre('1–4 Acoustic gtr', 4);
  // unlink the last one: it leaves the item but stays in the channel list
  const channelCount = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json())[0].channels.length;
  await page.getByTestId('element-channel-unlink').nth(3).click();
  await expect(rows).toHaveCount(3);
  expect(await channelCount()).toBe(4);
  await badgesAre('1–3 Acoustic gtr', 3);
  // delete the third (asks first): it is gone from the list too
  await page.getByTestId('element-channel-delete').nth(2).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
  await expect(rows).toHaveCount(2);
  await expect.poll(channelCount).toBe(3);
  await badgesAre('1–2 Acoustic gtr', 2);
  // the list under the item can be switched off for this item; the badge stays
  await page.getByTestId('element-channel-list-toggle').click();
  await badgesAre('1–2 Acoustic gtr', 0);
  // "From template…" asks like adding the item (a performer's vocal) and appends to it
  await page.getByTestId('element-add-from-template').click();
  await expect(page.getByTestId('place-item-dialog')).toBeVisible();
  await page.getByTestId('place-item-confirm').click();
  await expect(rows).toHaveCount(3);
  await other.close();

  // gear size is set per device and as a whole
  await page.getByTestId('inspector-width').fill('120');
  await page.getByTestId('inspector-width').press('Enter');
  await expect.poll(async () => (await elements())[0]?.width_cm).toBe(120);

  const specs = page.waitForResponse((res) => res.url().includes('/camera-specs'));
  await toggleOverlay(page, 'layer-camera');
  await specs;
  await toggleOverlay(page, 'layer-projector');
  await toggleOverlay(page, 'layer-coverage');
});

test('a device is created from a Stockwire product with its connectors and power inlet', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Product import ${Date.now()}` })).id as string;
  await page.route('**/api/v1/stockwire/products?*', (route) =>
    route.fulfill({ json: { items: [{ id: 55, name: 'Stage box 32', sku: 'SB32', category: 'Audio' }], total: 1 } }),
  );
  await page.route('**/api/v1/stockwire/products/55/device-specs', (route) =>
    route.fulfill({
      json: {
        id: 55,
        name: 'Stage box 32',
        connector_groups: [
          { connector: 'xlr3', direction: 'in', count: 32, signal: 'audio' },
          { connector: 'dante', direction: 'both', count: 1, signal: null },
        ],
        power_inlet: 'iec_c13',
        weight_kg: 14,
        power_watts: 60,
      },
    }),
  );
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^devices$|^enheter$/i).click();
  await page.getByTestId('new-device').click();
  await page.getByTestId('device-from-stockwire').click();
  await page.keyboard.type('stage');
  await page.locator('.q-menu .q-item', { hasText: 'Stage box 32' }).click();
  await expect(page.getByTestId('device-name')).toHaveValue('Stage box 32');
  await expect(page.getByTestId('power-inlet')).toHaveValue('IEC C13');
  await page.getByTestId('device-save').click();

  const legacy = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/devices`, { headers })).json()) as {
      name: string;
      weight_kg: number;
      power_inlet: string;
      stockwire_product_id: string;
      ports: { direction: string; connector: string; count: number }[];
    }[];
  await expect.poll(async () => (await legacy())[0]?.stockwire_product_id).toBe('55');
  const device = (await legacy())[0];
  expect([device.weight_kg, device.power_inlet]).toEqual([14, 'iec_c13']);
  expect(device.ports).toEqual(
    expect.arrayContaining([
      { direction: 'in', connector: 'xlr3', count: 32 },
      { direction: 'in', connector: 'dante', count: 1 },
      { direction: 'out', connector: 'dante', count: 1 },
    ]),
  );
});

test('power inlets show in the device list, a new power connector asks for its rating and the power sheet is a report', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Inlets ${Date.now()}` })).id as string;
  await post(request, headers, `/jobs/${jobId}/graph/audio-devices`, { name: 'Amp', device_type: 'other', power_watts: 500 });
  await page.goto(`/jobs/${jobId}/workspace`);

  await page.getByTestId('mode-toggle').getByText(/^devices$|^enheter$/i).click();
  await expect(page.getByTestId('device-inlet')).toHaveCount(1);
  await expect(page.getByTestId('device-inlet')).toHaveValue('IEC C13');
  await page.getByTestId('device-inlet').click();
  await page.locator('.q-menu .q-item', { hasText: 'Attached cable, Schuko' }).click();
  await expect
    .poll(async () => ((await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/devices`, { headers })).json()) as { power_inlet: string }[])[0]?.power_inlet)
    .toBe('attached_schuko');

  await page.getByTestId('mode-toggle').getByText(/rigging & power|rigg & ström/i).click();
  await page.getByTestId('add-power-node').click();
  const label = `Hubbell ${String(Date.now()).slice(-4)} A`;
  await page.getByTestId('new-power-feed').click();
  await page.keyboard.type(label);
  await page.keyboard.press('Enter');
  const ampsQuestion = page.getByRole('dialog', { name: label }).filter({ hasText: 'Amps per phase' });
  await expect(ampsQuestion.getByRole('textbox')).toHaveValue('16');
  await ampsQuestion.getByRole('textbox').fill('30');
  await ampsQuestion.getByRole('button', { name: 'OK', exact: true }).click();
  const question = page.getByRole('dialog', { name: label }).filter({ hasText: 'Number of phases' });
  const answer = question.getByRole('textbox');
  await expect(answer).toHaveValue('1');
  // an answer that can't be right says why, and the question stays open
  await answer.fill('2');
  await answer.blur();
  await expect(question).toContainText('A power connector has 1 or 3 phases.');
  await expect(question.getByRole('button', { name: 'OK', exact: true })).toBeDisabled();
  await answer.fill('1');
  await question.getByRole('button', { name: 'OK', exact: true }).click();
  const kinds = async () =>
    (await (await request.get(`${API_BASE}/api/v1/connector-kinds`, { headers })).json()) as {
      label: string;
      power: boolean;
      amps: number;
      phases: number;
    }[];
  await expect.poll(async () => (await kinds()).find((k) => k.label === label)).toMatchObject({ power: true, amps: 30, phases: 1 });

  // the list is open until the new connector is chosen, and Escape would only close the list
  await expect(page.locator('.q-menu')).toHaveCount(0);
  await page.keyboard.press('Escape');
  await page.getByTestId('open-reports').click();
  await page.getByRole('combobox', { name: /^template$|^mall$/i }).click();
  await expect(page.locator('.q-menu .q-item', { hasText: /power & cables|ström och kablar/i })).toBeVisible();
});

test('the map fits the page width and the page scrolls; zoomed in, the hand tool and Space pan it', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (
    await post(request, headers, '/jobs', {
      title: `E2E Pan ${Date.now()}`,
      venue_width_cm: 3000,
      venue_height_cm: 4000,
      stage_width_cm: 1000,
      stage_height_cm: 600,
    })
  ).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toBeVisible();
  await page.getByTestId('canvas-fit').click();

  // fitted: no horizontal scroll, the tall map makes the page itself taller (polled: the canvas
  // resizes a moment after the click, and reading it at once flaked)
  await expect.poll(async () => (await canvas.boundingBox())?.height ?? 0).toBeGreaterThan(900);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await canvas.getAttribute('data-pan')).toBe('0,0');

  // zoomed in beyond the fit the map gets its own viewport and the hand tool moves it
  await page.getByLabel('zoom in').click();
  await page.getByLabel('zoom in').click();
  const zoomed = (await canvas.boundingBox())!;
  expect(zoomed.height).toBeLessThan(900);
  await page.getByTestId('hand-tool').click();
  const drag = async () => {
    await page.mouse.move(zoomed.x + 600, zoomed.y + 300);
    await page.mouse.down();
    await page.mouse.move(zoomed.x + 500, zoomed.y + 240, { steps: 5 });
    await page.mouse.up();
  };
  await drag();
  await expect.poll(async () => (await canvas.getAttribute('data-pan'))!.split(',').map(Number)).toEqual([-100, -60]);

  // Space does the same without the tool
  await page.getByTestId('hand-tool').click();
  await page.keyboard.down('Space');
  await page.waitForTimeout(150);
  await drag();
  await page.keyboard.up('Space');
  await expect.poll(async () => (await canvas.getAttribute('data-pan'))!.split(',').map(Number)).toEqual([-200, -120]);

  // Regression: a text field left focused used to swallow Space (typing guard), so the hand never
  // engaged. Pressing the canvas now drops that focus, and Space pans again.
  await page.evaluate(() => {
    const input = document.createElement('input');
    input.id = 'stray-field';
    // fixed, so focusing it does not scroll the page under the mouse coordinates used below
    input.style.position = 'fixed';
    input.style.top = '0';
    document.body.appendChild(input);
    input.focus();
  });
  await page.mouse.click(zoomed.x + 8, zoomed.y + 8);
  expect(await page.evaluate(() => document.activeElement?.id)).not.toBe('stray-field');
  // the pan is clamped at the map edge by now, so drag back the other way
  await page.keyboard.down('Space');
  await page.waitForTimeout(150);
  await page.mouse.move(zoomed.x + 500, zoomed.y + 240);
  await page.mouse.down();
  await page.mouse.move(zoomed.x + 600, zoomed.y + 300, { steps: 5 });
  await page.mouse.up();
  await page.keyboard.up('Space');
  await expect.poll(async () => (await canvas.getAttribute('data-pan'))!.split(',').map(Number)).toEqual([-100, -60]);
});

test('the sound editor adds channels and outputs in bulk, sets a stand per channel and syncs gear to Stockwire', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  // Enable the integration so the stockwire-dependent sound-editor controls (sync button) are present.
  await enableStockwire(request);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Sound ${Date.now()}` })).id as string;
  await post(request, headers, `/jobs/${jobId}/graph/lists`, { name: 'FOH' });
  // the pickers list the company's own equipment, with the number of devices as quantity
  await page.route('**/api/v1/stockwire/own-products*', (route) =>
    route.fulfill({
      json: { items: [{ id: 301, name: 'Boom stand', sku: 'BS1', category: 'Stands', device_count: 12 }], total: 1 },
    }),
  );
  await post(request, headers, `/jobs/${jobId}/graph/audio-devices`, { name: 'Wireless pack A', device_type: 'other' });
  let synced = 0;
  await page.route(`**/api/v1/jobs/${jobId}/sync-stockwire`, (route) => {
    synced += 1;
    return route.fulfill({ json: { added: ['Boom stand'], updated: [], removed: [], errors: [] } });
  });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  await page.getByTestId('bulk-channels').click();
  await page.getByTestId('list-bulk-count').fill('4');
  await page.getByTestId('list-bulk-prefix').fill('Tom');
  await page.getByTestId('list-bulk-create').click();
  const lists = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json()) as {
      channels: { channel_number: number; source_label: string; stand_product_name: string | null }[];
      outputs: { name: string; mode: string }[];
    }[];
  await expect.poll(async () => (await lists())[0]?.channels.map((c) => c.source_label)).toEqual(['Tom 1', 'Tom 2', 'Tom 3', 'Tom 4']);

  await page.getByTestId('console-tab-buses').click();
  await page.getByTestId('console-bulk-buses').click();
  await page.getByTestId('list-bulk-count').fill('3');
  await page.getByTestId('list-bulk-prefix').fill('Aux');
  await page.getByTestId('list-bulk-create').click();
  await expect.poll(async () => (await lists())[0]?.outputs.map((o) => o.name)).toEqual(['Aux 1', 'Aux 2', 'Aux 3']);

  // the channel table (with the stand/source pickers) lives on the console's Inputs tab; switching
  // to the Buses tab above hid it, so come back before editing the first channel row
  await page.getByTestId('console-tab-inputs').click();

  const row = page.getByTestId('channel-table').locator('tbody tr').filter({ has: page.locator('input') }).first();
  await row.getByTestId('stand-picker').first().click();
  await page.keyboard.type('boom');
  await expect(page.locator('.q-menu .q-item', { hasText: '×12' })).toBeVisible();
  await page.locator('.q-menu .q-item:not(.text-primary)', { hasText: 'Boom stand' }).click();
  await expect.poll(async () => (await lists())[0]?.channels[0]?.stand_product_name).toBe('Boom stand');

  // the source is picked from what is already in the job (or the own equipment), not typed
  await row.getByTestId('source-picker').first().click();
  await page.keyboard.type('wireless');
  await page.locator('.q-menu .q-item:not(.text-primary)', { hasText: 'Wireless pack A' }).click();
  await expect
    .poll(async () => ((await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json()) as any[])[0]?.channels[0]?.device)
    .toBe('Wireless pack A');

  await page.getByTestId('sync-stockwire').click();
  await expect.poll(() => synced).toBe(1);
  await expect(page.getByText(/1 added|1 tillagda/)).toBeVisible();
});

test('venue power groups and outlets feed the power tree, and gear is plugged into an outlet from the map', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const put = async (path: string, data: object) => {
    const res = await request.put(`${API_BASE}/api/v1${path}`, { headers, data });
    expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
    return res.json();
  };
  const venue = await post(request, headers, '/venues', { name: `Hall ${Date.now()}` });
  const group = await post(request, headers, `/venues/${venue.id}/power-groups`, { name: 'Stage left', rating_amps: 16, phases: 1 });
  await post(request, headers, `/venues/${venue.id}/power-outlets`, {
    name: 'SL 1',
    connector: 'schuko',
    group_id: group.id,
    x_cm: 600,
    y_cm: 200,
  });
  await post(request, headers, `/venues/${venue.id}/power-outlets`, { name: 'SL 2', connector: 'schuko', group_id: group.id, x_cm: 700, y_cm: 200 });
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Venue power ${Date.now()}` })).id as string;
  await put(`/jobs/${jobId}/venue`, { venue_id: venue.id });
  const amp = await post(request, headers, `/jobs/${jobId}/graph/audio-devices`, { name: 'Amp', device_type: 'other', power_watts: 500 });
  await post(request, headers, `/jobs/${jobId}/graph/audio-devices`, { name: 'Rack', device_type: 'other', power_watts: 200 });
  const graphOf = async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json()) as any;
  const ampNode = (await graphOf()).devices.find((d: any) => d.name === 'Amp');
  const patchRes = await request.patch(`${API_BASE}/api/v1/jobs/${jobId}/graph/devices/${ampNode.id}`, {
    headers,
    data: { canvas_x_cm: 300, canvas_y_cm: 200, expected_revision: ampNode.revision },
  });
  expect(patchRes.status()).toBeLessThan(300);

  await page.goto(`/jobs/${jobId}/workspace`);
  const canvas = page.getByTestId('workspace-canvas');
  // the amp (the only placed device) and both outlets must be drawn before the drag starts, or the press lands on empty canvas
  await expect(canvas).toHaveAttribute('data-canvas-devices', '1');
  await expect(canvas).toHaveAttribute('data-outlets', '2');
  // connect tool: drag from the amp (box 60 x 30 cm at 300,200) to the first outlet (600,200).
  // The unplaced-gear tray ("Rack") appears late and pushes the canvas down, so measure after it.
  await page.getByTestId('connect-tool').click();
  await expect(page.getByText('Rack', { exact: true }).first()).toBeVisible();
  const { box, zoom } = await canvasGeometry(page);
  const from = { x: box.x + (300 + 30) * zoom, y: box.y + (200 + 15) * zoom };
  const to = { x: box.x + 600 * zoom, y: box.y + 200 * zoom };
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move((from.x + to.x) / 2, from.y, { steps: 5 });
  await page.mouse.move(to.x, to.y, { steps: 5 });
  await page.mouse.up();

  await expect
    .poll(async () => {
      const graph = await graphOf();
      const node = graph.devices.find((d: any) => d.name === 'Amp');
      const source = graph.devices.find((d: any) => d.id === node.attributes.power_node_id);
      return source && [source.name, node.attributes.power_connector];
    })
    .toEqual(['Stage left', 'schuko']);
  const nodes = (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/power-nodes`, { headers })).json()) as any[];
  expect(nodes.find((n) => n.name === 'Stage left')).toMatchObject({
    rating_amps: 16,
    outputs: [{ connector: 'schuko', count: 2, phase: 'L1' }],
  });
  // the phase chips show what is plugged in: all of it on the group's one phase
  await expect(page.getByTestId('phase-L1')).toContainText('500');
  await expect(page.getByTestId('phase-L2')).toContainText('0 W');

  // the venue power panel lists the groups and outlets and an outlet can be fed from in the tree
  await page.getByTestId('mode-toggle').getByText(/rigging & power|rigg & ström/i).click();
  await page.getByTestId('venue-power').click();
  await expect(page.getByTestId('venue-group')).toHaveCount(1);
  await expect(page.getByTestId('venue-outlet')).toHaveCount(2);
  await page.getByTestId('add-power-node').click();
  await page.getByTestId('new-power-name').fill('Rack distro');
  await page.getByTestId('new-power-parent').click();
  await expect(page.locator('.q-menu .q-item', { hasText: 'SL 2' })).toBeVisible();
});

test('a small stage zooms in far past its fitted view, and the hand tool pans it (#268)', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (
    await post(request, headers, '/jobs', {
      title: `E2E Zoom ${Date.now()}`,
      venue_width_cm: 1000,
      venue_height_cm: 800,
      stage_width_cm: 600,
      stage_height_cm: 400,
    })
  ).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toBeVisible();
  await page.getByTestId('canvas-fit').click();
  const fitted = Number(await canvas.getAttribute('data-zoom'));
  // the zoom used to stop at 2 px/cm, under twice this fit: there was little to pan
  for (let i = 0; i < 12; i += 1) await page.getByLabel('zoom in').click();
  await expect.poll(async () => Number(await canvas.getAttribute('data-zoom'))).toBeGreaterThan(fitted * 5);
  expect(Number(await canvas.getAttribute('data-zoom'))).toBeGreaterThan(2);

  const box = (await canvas.boundingBox())!;
  await page.getByTestId('hand-tool').click();
  await page.mouse.move(box.x + 600, box.y + 300);
  await page.mouse.down();
  await page.mouse.move(box.x + 400, box.y + 200, { steps: 5 });
  await page.mouse.up();
  await expect.poll(async () => (await canvas.getAttribute('data-pan'))!.split(',').map(Number)).toEqual([-200, -100]);
});

test('venue power panel builds a tree of panels, circuits, generators and temporary kit', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await post(request, headers, '/venues', { name: `Hall ${Date.now()}` });
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Power tree ${Date.now()}` })).id as string;
  await request.put(`${API_BASE}/api/v1/jobs/${jobId}/venue`, { headers, data: { venue_id: venue.id } });

  const groups = async () =>
    (await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}/power-groups`, { headers })).json()) as any[];
  const childOf = (parentKind: string) => async () =>
    (await groups()).some((g) => g.kind === parentKind);

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/rigging & power|rigg & ström/i).click();
  await page.getByTestId('venue-power').click();

  // No supply yet, so the only offered root is the incoming mains.
  await page.getByTestId('add-venue-incoming').click();
  await expect.poll(childOf('incoming')).toBe(true);
  // Wait for the supply to show in the panel too, not only on the server. "Add panel" names itself
  // and picks its parent (the supply) from the groups the panel has loaded; clicked before the list
  // reloads, it made a top-level "Panel 1" instead of one under the supply (the flaky failure).
  await expect(page.getByTestId('venue-supply')).toHaveCount(1);
  await expect(page.getByTestId('venue-group')).toHaveCount(1);

  // A panel nests under the incoming supply by default.
  await page.getByTestId('add-venue-group').click();
  await expect.poll(async () => (await groups()).filter((g) => g.kind === 'panel').length).toBe(1);
  const panel = (await groups()).find((g) => g.kind === 'panel')!;
  const incoming = (await groups()).find((g) => g.kind === 'incoming')!;
  const incomingName = incoming.name;

  // The panel row carries its name in a q-input whose `value` attribute is the name (not visible
  // text), so scope the row by that attribute via a CSS :has() rather than a text filter that misses
  // input values. The parent select is a Quasar q-select whose displayed value lives in the
  // focus-target input's `value` attribute, so assert on that (toHaveValue) instead of innerText(),
  // which is empty for a matched option.
  const panelRow = page.locator(
    `[data-testid="venue-group"]:has(input[data-testid="venue-group-name"][value="${panel.name}"])`,
  );
  // Exactly one row carries the panel's name. Two would mean the panel was named from a stale list.
  await expect(panelRow).toHaveCount(1);
  const parentSel = panelRow.getByTestId('venue-group-parent');

  // The panel's parent select shows the supply root by its name, never a raw id (the parent field
  // used to fall back to displaying the UUID when the stored value had no matching option).
  await expect(parentSel).not.toHaveValue(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i);
  await expect(parentSel).toHaveValue(incomingName);

  // A fused circuit is added inside the panel (not as a standalone node).
  await panelRow.getByTestId('add-venue-circuit').click();
  await expect
    .poll(async () => {
      const list = await groups();
      const circuit = list.find((g) => g.kind === 'group');
      return circuit && circuit.parent_id === panel.id;
    })
    .toBe(true);

  // A generator is a second supply root (temporary by default) and shows up in the per-source list.
  await page.getByTestId('add-venue-generator').click();
  await expect.poll(async () => {
    const list = await groups();
    const gen = list.find((g) => g.kind === 'generator');
    return gen && gen.temporary === true;
  }).toBe(true);
  await expect(page.getByTestId('venue-supply')).toHaveCount(2);

  // A breakout (temporary distro) is added via its own button and defaults under the incoming supply.
  await page.getByTestId('add-venue-breakout').click();
  await expect
    .poll(async () => {
      const list = await groups();
      const bo = list.find((g) => g.kind === 'breakout');
      const incoming = list.find((g) => g.kind === 'incoming');
      return bo && incoming && bo.parent_id === incoming.id;
    })
    .toBe(true);

  // The outlet group select only offers circuits (kind 'group'), never a panel or supply, and each
  // circuit option is labelled with the board it hangs under so identically-numbered circuits (1-24)
  // stay distinguishable across different panels.
  await page.getByTestId('add-venue-outlet').click();
  const groupSelect = page.getByTestId('venue-outlet-group');
  await groupSelect.click();
  await expect(page.locator('.q-menu .q-item')).toHaveCount(1);
  const circuit = (await groups()).find((g) => g.kind === 'group')!;
  const circuitPanel = (await groups()).find((g) => g.kind === 'panel')!;
  await expect(page.locator('.q-menu .q-item').first()).toContainText(circuitPanel.name);
  await expect(page.locator('.q-menu .q-item').first()).toContainText(circuit.name);
  await page.keyboard.press('Escape');

  // Another client renames the panel: the open panel follows (power_group.upsert over the job socket).
  const renamed = `Live ${Date.now()}`;
  const res = await request.patch(`${API_BASE}/api/v1/venues/${venue.id}/power-groups/${panel.id}`, {
    headers,
    data: { name: renamed },
  });
  expect(res.status()).toBe(200);
  await expect(page.locator(`input[data-testid="venue-group-name"][value="${renamed}"]`).first()).toBeVisible();
});

test('an outlet is moved on the map and its position is edited in the venue power panel', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await post(request, headers, '/venues', { name: `Hall ${Date.now()}` });
  const outlet = await post(request, headers, `/venues/${venue.id}/power-outlets`, { name: 'SL 1', connector: 'schuko', x_cm: 600, y_cm: 200 });
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Outlet ${Date.now()}` })).id as string;
  await request.put(`${API_BASE}/api/v1/jobs/${jobId}/venue`, { headers, data: { venue_id: venue.id } });
  await post(request, headers, `/jobs/${jobId}/graph/audio-devices`, { name: 'Amp', device_type: 'other' });
  const outletRow = async () =>
    ((await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}/power-outlets`, { headers })).json()) as any[]).find((o) => o.id === outlet.id);

  await page.goto(`/jobs/${jobId}/workspace`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toBeVisible();
  // Wait for the venue's power outlets to finish loading and render their markers on the canvas
  // before clicking, otherwise the click can land on empty canvas (slower outlet load on a busy
  // database, e.g. later in the suite) and the outlet inspector never opens.
  await expect(canvas).toHaveAttribute('data-outlets', '1');
  const first = await canvasGeometry(page);
  // a click on an outlet marker opens it in the inspector
  await page.mouse.click(first.box.x + 600 * first.zoom, first.box.y + 200 * first.zoom);
  await expect(page.getByTestId('outlet-inspector')).toBeVisible();
  // Opening the inspector narrows the map, which changes the fitted zoom and so where the marker
  // is on screen: measure again once it has settled and aim the drag with the new geometry.
  const { box, zoom } = await canvasGeometry(page);
  const from = { x: box.x + 600 * zoom, y: box.y + 200 * zoom };
  await expect(page.getByTestId('outlet-name')).toHaveValue('SL 1');
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 50 * zoom, from.y + 40 * zoom, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => Math.abs((await outletRow()).x_cm - 650) <= 3 && Math.abs((await outletRow()).y_cm - 240) <= 3).toBe(true);

  await page.getByTestId('mode-toggle').getByText(/rigging & power|rigg & ström/i).click();
  await page.getByTestId('venue-power').click();
  await page.getByTestId('venue-outlet-x').fill('300');
  await page.getByTestId('venue-outlet-x').press('Enter');
  await expect.poll(async () => (await outletRow()).x_cm).toBe(300);
});

test('the job details and the Stockwire link are edited in the workspace, the venue question is asked once, and the stage and venue are in metres', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  // Enable the integration so the job details Stockwire-link controls are present.
  await enableStockwire(request);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Job ${Date.now()}` })).id as string;
  let linkedBody: { stockwire_job_id: string | null } | null = null;
  await page.route('**/api/v1/stockwire/rental-jobs*', (route) =>
    route.fulfill({ json: { items: [{ id: 4711, name: 'Summer festival', venue_name: 'Park' }] } }),
  );
  await page.route(`**/api/v1/stockwire/jobs/${jobId}/link`, (route) => {
    linkedBody = route.request().postDataJSON();
    return route.fulfill({ json: { stockwire_job_id: '4711' } });
  });
  await page.goto(`/jobs/${jobId}/workspace`);

  await page.getByTestId('open-job-details').click();
  await page.getByTestId('job-title').fill('Renamed show');
  await page.getByTestId('job-link-existing').click();
  await page.getByTestId('job-link-result').filter({ hasText: 'Summer festival' }).click();
  await expect.poll(() => linkedBody?.stockwire_job_id).toBe('4711');
  await page.getByTestId('job-save').click();
  await expect
    .poll(async () => ((await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}`, { headers })).json()) as { title: string }).title)
    .toBe('Renamed show');
  await expect(page.getByTestId('job-header').getByRole('heading', { level: 1 })).toHaveText('Renamed show');

  await page.getByTestId('edit-stage-venue').click();
  await expect(page.getByLabel(/stage width \(m\)|scenbredd \(m\)/i)).toBeVisible();
  await expect(page.getByLabel(/venue width \(m\)|lokalbredd \(m\)/i)).toBeVisible();

  // #293: sending a job at a venue to Stockwire asks once which Stockwire venue it is; the answer
  // is remembered on the venue, so the second job there goes straight over. The Stockwire side is
  // mocked at the Stagewire API (the backend rules are pinned in api/tests/test_stockwire_venue_sync.py).
  const venueName = `E2E Arena ${Date.now()}`;
  const venueId = (await post(request, headers, '/venues', { name: venueName })).id as string;
  const atVenue = async (title: string) =>
    (await post(request, headers, '/jobs', { title, venue_id: venueId })).id as string;
  const firstJob = await atVenue(`E2E first at venue ${Date.now()}`);
  const secondJob = await atVenue(`E2E second at venue ${Date.now()}`);
  let remembered: string | null = null;
  const venueLinks: unknown[] = [];
  const created: string[] = [];
  await page.route(`**/api/v1/stockwire/venues/${venueId}/match`, (route) =>
    route.fulfill({
      json: remembered
        ? { stockwire_venue_id: remembered, matches: [] }
        : { stockwire_venue_id: null, matches: [{ id: '77', name: venueName.toUpperCase(), city: '' }] },
    }),
  );
  await page.route(`**/api/v1/stockwire/venues/${venueId}/link`, (route) => {
    const body = route.request().postDataJSON();
    venueLinks.push(body);
    remembered = body.stockwire_venue_id;
    return route.fulfill({ json: { id: venueId, name: venueName, stockwire_venue_id: remembered } });
  });
  await page.route('**/api/v1/stockwire/jobs/*/link', (route) => {
    created.push(route.request().url().split('/jobs/')[1].split('/')[0]);
    return route.fulfill({ json: { stockwire_job_id: '900', created: true, venue_question: null } });
  });

  await page.goto(`/jobs/${firstJob}/workspace`);
  await page.getByTestId('open-job-details').click();
  await page.getByTestId('job-create-stockwire').click();
  const question = page.getByTestId('venue-question');
  await expect(question).toBeVisible();
  // the same-name Stockwire venue is offered (and preselected)
  await expect(question).toContainText(venueName.toUpperCase());
  await question.getByTestId('venue-question-save').click();
  await expect.poll(() => created).toEqual([firstJob]);
  expect(venueLinks).toEqual([{ stockwire_venue_id: '77' }]);

  await page.goto(`/jobs/${secondJob}/workspace`);
  await page.getByTestId('open-job-details').click();
  await page.getByTestId('job-create-stockwire').click();
  await expect.poll(() => created).toEqual([firstJob, secondJob]);
  await expect(page.getByTestId('venue-question')).toHaveCount(0);
  expect(venueLinks).toHaveLength(1);

  // The other direction, on a linked job: opening it refreshes from Stockwire, which here reports
  // a cancelled rental job whose venue is not linked yet. The page warns, asks about the venue,
  // and the job details show the rental-owned fields read-only.
  await page.route(`**/api/v1/jobs/${firstJob}`, async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const real = await (await route.fetch()).json();
    return route.fulfill({
      json: { ...real, stockwire_job_id: '900', stockwire_status: 'cancelled', company_name: 'Big Customer' },
    });
  });
  await page.route(`**/api/v1/stockwire/jobs/${firstJob}/refresh`, (route) =>
    route.fulfill({
      json: { changed: false, venue_question: { stockwire_venue_id: '5', name: 'Rental Hall', candidates: [] } },
    }),
  );
  await page.goto(`/jobs/${firstJob}/workspace`);
  await expect(page.getByTestId('stockwire-cancelled')).toBeVisible();
  await expect(page.getByTestId('venue-question')).toContainText('Rental Hall');
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('job-header')).toContainText('Big Customer');
  await page.getByTestId('open-job-details').click();
  await expect(page.getByTestId('job-stockwire-owned')).toBeVisible();
  await expect(page.getByTestId('job-company')).toBeDisabled();
  await expect(page.getByTestId('job-company')).toHaveValue('Big Customer');

  // Settings lists the remembered venue links; unlink forgets one.
  const unlinked: string[] = [];
  await page.route('**/api/v1/stockwire/venue-links', (route) =>
    route.fulfill({
      json: [{ venue_id: venueId, venue_name: venueName, stockwire_venue_id: '77', stockwire_venue_name: 'ARENA' }],
    }),
  );
  await page.route(`**/api/v1/stockwire/venue-links/${venueId}`, (route) => {
    unlinked.push(route.request().method());
    return route.fulfill({ status: 204 });
  });
  await page.goto('/settings');
  await page.getByTestId('settings-tab-stockwire').click();
  const row = page.getByTestId('venue-link-row').filter({ hasText: venueName });
  await expect(row).toContainText('ARENA');
  await row.getByTestId('venue-link-unlink').click();
  await expect(row).toHaveCount(0);
  expect(unlinked).toEqual(['DELETE']);
});

test('bus channels are set on an output chain and a plugged device is unplugged from the inspector', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Bus ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  await post(request, headers, `${g}/lists/${list.id}/outputs`, { name: 'Main', mode: 'lcr_sub' });
  await post(request, headers, `${g}/audio-devices`, { name: 'Sub amp', device_type: 'other', power_watts: 900 });
  const source = await post(request, headers, `${g}/power-nodes`, {
    name: 'Mains',
    kind: 'source',
    feed_connector: 'cee63_3p',
    rating_amps: 63,
    outputs: [{ connector: 'schuko', count: 2 }],
  });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();
  await page.getByTestId('console-tab-buses').click();
  await page.getByTestId('console-bus-edit-chain').first().click();
  await page.getByTestId('chain-add-step').click();
  await page.getByTestId('chain-device').first().click();
  await page.locator('.q-menu .q-item', { hasText: 'Sub amp' }).click();
  await page.getByTestId('chain-bus-channel').click();
  await page.locator('.q-menu .q-item', { hasText: /^Sub$/ }).click();
  await page.getByTestId('chain-save').click();
  const lists = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json()) as {
      outputs: { points: { bus_connector: string | null }[] }[];
    }[];
  await expect.poll(async () => (await lists())[0]?.outputs[0]?.points[0]?.bus_connector).toBe('Sub');

  const graphOf = async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json()) as any;
  const amp = (await graphOf()).devices.find((d: any) => d.name === 'Sub amp');
  const res = await request.put(`${API_BASE}/api/v1/jobs/${jobId}/graph/loads/${amp.id}`, {
    headers,
    data: { power_node_id: source.id, power_connector: 'schuko' },
  });
  expect(res.status()).toBeLessThan(300);
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  const rows = page.getByTestId('workspace-table').locator('tbody tr').filter({ has: page.locator('input') });
  for (let i = 0; i < (await rows.count()); i += 1) {
    await rows.nth(i).locator('td').nth(1).click();
    if ((await page.getByTestId('inspector-name').inputValue()) === 'Sub amp') break;
  }
  await expect(page.getByTestId('plugged-into').first()).toContainText('Mains');
  await page.getByTestId('unplug').first().click();
  await expect
    .poll(async () => (await graphOf()).devices.find((d: any) => d.name === 'Sub amp').attributes.power_node_id ?? null)
    .toBeNull();
});

test('cables are routed on the new map: settings, a drawn cableway and the cable list', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Cables ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Kick' });
  const box = await post(request, headers, `${g}/audio-devices`, { name: 'Stagebox', device_type: 'analog_stagebox' });
  const desk = await post(request, headers, `${g}/audio-devices`, { name: 'Desk', device_type: 'mixer' });
  const chain = await request.put(`${API_BASE}/api/v1${g}/channels/${channel.id}/chain`, {
    headers,
    data: { steps: [{ device_id: box.id }, { device_id: desk.id }] },
  });
  expect(chain.status()).toBe(200);
  const place = async (node: { id: string; revision: number }, x: number, y: number) => {
    const fresh = ((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices.find((d: any) => d.id === node.id);
    const res = await request.patch(`${API_BASE}/api/v1${g}/devices/${node.id}`, {
      headers,
      data: { canvas_x_cm: x, canvas_y_cm: y, expected_revision: fresh.revision },
    });
    expect(res.status()).toBeLessThan(300);
  };
  await place(box, 200, 100);
  await place(desk, 800, 100);

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('canvas-fit').click();
  await page.getByTestId('cable-routing').getByText(/^cables$|^kablar$/i).first().click();
  await expect(page.getByTestId('cable-table')).toContainText('Stagebox');
  await expect(page.getByTestId('cable-table')).toContainText('Desk');

  await page.getByTestId('cable-slack-pct').fill('20');
  await page.getByTestId('cable-slack-pct').press('Enter');
  const plan = async () =>
    ((await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}`, { headers })).json()) as any).cable_plan;
  await expect.poll(async () => (await plan()).settings?.slack_pct).toBe(20);

  // a cableway is drawn with two clicks on the map and saved on the job
  const canvas = page.getByTestId('workspace-canvas');
  await page.getByTestId('draw-cableway').click();
  const { box: area, zoom } = await canvasGeometry(page, { fit: false });
  await page.mouse.click(area.x + 200 * zoom, area.y + 170 * zoom);
  await page.mouse.click(area.x + 830 * zoom, area.y + 170 * zoom);
  await page.getByTestId('finish-cableway').click();
  await expect.poll(async () => (await plan()).cableways?.length).toBe(1);
  await expect(page.getByTestId('cableway')).toHaveCount(1);
  await expect(page.getByTestId('cable-table')).toContainText(/10 m|15 m|7.5 m|5 m/);

  // a cable is rerouted by hand: waypoints are clicked on the map and kept in cable_plan.routes
  const routeOf = async () => Object.values(((await plan()).routes || {}) as Record<string, any>)[0];
  await page.getByTestId('cable-reroute').click();
  await expect(page.getByTestId('reroute-bar')).toBeVisible();
  // Re-fit now that the frame has fully loaded so the click coordinates match the rendered map: a
  // late frame load in a busy-database run can leave the earlier fit stale, and the reroute clicks
  // would then land off the stage and be ignored (no waypoints get added).
  const { box: area2, zoom: zoom2 } = await canvasGeometry(page);
  await page.mouse.click(area2.x + 400 * zoom2, area2.y + 300 * zoom2);
  await expect.poll(async () => (await routeOf())?.waypoints?.length).toBe(1);
  await page.mouse.click(area2.x + 600 * zoom2, area2.y + 300 * zoom2);
  await expect.poll(async () => (await routeOf())?.waypoints?.length).toBe(2);
  expect((await routeOf()).mode).toBe('manual');
  await page.getByTestId('reroute-undo').click();
  await expect.poll(async () => (await routeOf())?.waypoints?.length).toBe(1);
  await page.getByTestId('reroute-done').click();
  await expect(page.getByTestId('reroute-bar')).toBeHidden();

  // hiding takes it off the plot but keeps it in the list; auto route drops the waypoints
  await page.getByTestId('cable-hide').click();
  await expect.poll(async () => (await routeOf())?.hidden).toBe(true);
  await expect(page.getByTestId('cable-table')).toContainText('Stagebox');
  await page.getByTestId('cable-auto-route').click();
  await expect.poll(async () => (await routeOf())?.mode).toBe('auto');
  expect((await routeOf()).waypoints).toEqual([]);
});

test('a patch point can search Stockwire for a device and a video input takes a Stockwire source', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  // Enable the integration so the stockwire "from Stockwire" chain picker is present.
  await enableStockwire(request);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Search ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const vlist = await post(request, headers, `${g}/video-lists`, { name: 'Cameras' });
  await post(request, headers, `${g}/video-lists/${vlist.id}/inputs`, { source_label: '' });
  await page.route('**/api/v1/stockwire/own-products*', (route) =>
    route.fulfill({ json: { items: [{ id: 88, name: 'Studio camera', sku: 'SC1', category: 'Video > Cameras', device_count: 3 }], total: 1 } }),
  );
  await page.route('**/api/v1/stockwire/products/88/device-specs', (route) =>
    route.fulfill({
      json: { id: 88, name: 'Studio camera', connector_groups: [{ connector: 'sdi', direction: 'out', count: 1, signal: 'video' }], power_inlet: 'iec_c13' },
    }),
  );
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^video$/i).click();

  const row = page.getByTestId('video-video_input-table').locator('tbody tr').filter({ has: page.locator('input') }).first();
  await row.getByTestId('video-source-picker').first().click();
  await page.keyboard.type('studio');
  await page.locator('.q-menu .q-item', { hasText: 'Studio camera' }).click();
  const lists = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/video-lists`, { headers })).json()) as {
      inputs: { source_label: string; stockwire_product_id: string | null }[];
    }[];
  await expect.poll(async () => (await lists())[0]?.inputs[0]?.stockwire_product_id).toBe('88');
  expect((await lists())[0].inputs[0].source_label).toBe('Studio camera');

  // the chain dialog searches Stockwire too: the product becomes a device with its connectors
  await row.getByTestId('edit-video-chain').click();
  await page.getByTestId('chain-add-step').click();
  await page.getByTestId('chain-stockwire').first().click();
  await page.keyboard.type('studio');
  await page.locator('.q-menu .q-item', { hasText: 'Studio camera' }).click();
  await page.getByTestId('chain-save').click();
  await expect
    .poll(async () => {
      const devices = (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/devices`, { headers })).json()) as any[];
      const cam = devices.find((d) => d.name === 'Studio camera');
      return cam && [cam.device_type, cam.ports.length];
    })
    .toEqual(['camera', 1]);
});

test('a plain device such as an LED wall can be hung on a rigging point', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Hang ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  await post(request, headers, `${g}/rigging-points`, { name: 'Truss A', weight_capacity_kg: 500 });
  await post(request, headers, `${g}/audio-devices`, { name: 'LED wall', device_type: 'screen', power_watts: 3500, weight_kg: 120 });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/rigging & power|rigg & ström/i).click();
  await page.getByTestId('load-row').first().getByTestId('load-point').click();
  await page.locator('.q-menu .q-item', { hasText: 'Truss A' }).click();
  await expect(page.getByTestId('truss-load')).toContainText('120');
  await expect(page.getByTestId('load-rigging-status')).toContainText(/Rigging: OK|Rigg: OK/);
  await expect(page.getByTestId('load-power-status')).toContainText(/Power: Unpowered|Ström: Utan ström/);
  const graph = (await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any;
  const wall = graph.devices.find((d: any) => d.name === 'LED wall');
  expect(wall.attributes.rigging_point_id).toBeTruthy();
});

test('an outlet is added straight from the map, creating the venue for the job when it has none', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (
    await post(request, headers, '/jobs', { title: `E2E Map outlet ${Date.now()}`, stage_width_cm: 1000, stage_height_cm: 600 })
  ).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-outlet-map').click();
  await page.getByRole('dialog').getByRole('button', { name: 'Add outlet' }).click();
  await expect(page.getByTestId('outlet-inspector')).toBeVisible();
  const job = async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}`, { headers })).json()) as any;
  await expect.poll(async () => (await job()).venue_id).toBeTruthy();
  expect((await job()).stage_width_cm).toBe(1000);
  const outlets = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/power-outlets`, { headers })).json()) as any[];
  await expect.poll(async () => (await outlets()).length).toBe(1);

  // the venue now exists, so a second outlet needs no question
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-outlet-map').click();
  await expect.poll(async () => (await outlets()).length).toBe(2);
});

test('a speaker is added from the gear menu with its coverage and linked to an output point', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Speaker ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  const out = await post(request, headers, `${g}/lists/${list.id}/outputs`, { name: 'Main L' });
  const amp = await post(request, headers, `${g}/audio-devices`, { name: 'Amp', device_type: 'other' });
  const chain = await request.put(`${API_BASE}/api/v1${g}/outputs/${out.id}/chain`, { headers, data: { steps: [{ device_id: amp.id }] } });
  expect(chain.status()).toBe(200);
  await page.goto(`/jobs/${jobId}/workspace`);

  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-gear-element').click();
  await page.getByTestId('add-gear-speaker_main').click();
  const elements = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/plot-elements`, { headers })).json()) as any[];
  await expect.poll(async () => (await elements())[0]?.element_type).toBe('speaker_main');
  expect([(await elements())[0].coverage_angle_h, (await elements())[0].coverage_distance_m]).toEqual([90, 30]);
  await expect(page.getByTestId('speaker-section')).toBeVisible();

  await page.getByTestId('coverage-distance').fill('45');
  await page.getByTestId('coverage-distance').press('Enter');
  await expect.poll(async () => (await elements())[0]?.coverage_distance_m).toBe(45);
  await page.getByTestId('element-output-point').click();
  await page.locator('.q-menu .q-item', { hasText: 'Main L' }).click();
  await expect.poll(async () => (await elements())[0]?.linked_output_point_id).toBeTruthy();

  // a camera takes (or makes) a camera device
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-gear-element').click();
  await page.getByTestId('add-gear-camera').click();
  await expect.poll(async () => (await elements()).find((e) => e.element_type === 'camera')?.linked_device_id).toBeTruthy();
  await expect(page.getByTestId('camera-section')).toBeVisible();
});

test('the audience area is outlined on the map, saved on the job, cleared and kept on the venue', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Audience ${Date.now()}` })).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  const job = async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}`, { headers })).json()) as any;
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toBeVisible();

  await page.getByTestId('add-menu').click();
  await page.getByTestId('audience-draw').click();
  await expect(page.getByTestId('audience-bar')).toBeVisible();
  await expect(page.getByTestId('audience-finish')).toBeDisabled();
  const box = (await canvas.boundingBox())!;
  for (const [x, y] of [[60, 200], [260, 200], [260, 300]]) {
    await canvas.click({ position: { x: Math.min(x, box.width - 5), y: Math.min(y, box.height - 5) } });
  }
  await expect(page.getByTestId('audience-finish')).toBeEnabled();
  await page.getByTestId('audience-finish').click();
  await expect.poll(async () => (await job()).audience_polygon.length).toBe(3);

  await page.getByTestId('add-menu').click();
  await page.getByTestId('audience-clear').click();
  await expect.poll(async () => (await job()).audience_polygon.length).toBe(0);
});

test('a channel is paired as stereo with its neighbour and a wireless channel keeps pack and frequency', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Stereo ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  await post(request, headers, `${g}/lists/${list.id}/channels`, { channel_number: 1, source_label: 'Piano', input_type: 'wireless' });
  const channels = async () =>
    (((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[])
      .filter((d) => d.kind === 'channel')
      .sort((a, b) => a.attributes.channel_number - b.attributes.channel_number);
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  await page.getByTestId('wireless-pack').fill('Shure P10T');
  await page.getByTestId('wireless-pack').press('Enter');
  // the second edit waits for the first save: both patch the same row, so it needs the new revision
  await expect.poll(async () => (await channels())[0].attributes.wireless_pack).toBe('Shure P10T');
  await page.getByTestId('wireless-frequency-mhz').fill('606.250');
  await page.getByTestId('wireless-frequency-mhz').press('Enter');
  await expect.poll(async () => (await channels())[0].attributes.wireless_pack).toBe('Shure P10T');
  await expect.poll(async () => (await channels())[0].attributes.wireless_frequency_mhz).toBe(606.25);

  // ticking stereo makes the missing partner channel 2 and labels the legs L and R
  await page.getByTestId('channel-stereo').first().click();
  await expect.poll(async () => (await channels()).length).toBe(2);
  await expect.poll(async () => (await channels()).map((c) => c.name)).toEqual(['Piano L', 'Piano R']);
  // stereo_channel is written by the same save but may land a beat later than the names;
  // polling here avoids reading `undefined` on a slow save (a CI flake).
  await expect.poll(async () => (await channels()).map((c) => c.attributes.stereo_channel)).toEqual([2, 1]);
  const both = await channels();
  expect(both.map((c) => c.attributes.stereo_channel)).toEqual([2, 1]);
  // each leg is its own preamp: the new partner does not inherit the first leg's input type, pack
  // or frequency (only name, colour, group and +48V follow the primary)
  expect(both[1].attributes.wireless_pack ?? null).toBeNull();
  await expect(page.getByTestId('stereo-side')).toHaveText([/L/, /R/]);

  await page.getByTestId('channel-stereo').first().click();
  await expect.poll(async () => (await channels()).every((c) => !c.attributes.stereo)).toBe(true);
});

test('a channel list gets a mixer size that fills it with the empty inputs and outputs it is missing', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  // Enable the integration so the mixer (set-mixer) control is present.
  await enableStockwire(request);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Mixer ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  await post(request, headers, `${g}/lists/${list.id}/channels`, { channel_number: 1, source_label: 'Kick' });
  const devices = async () =>
    (((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[]);
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  await expect(page.getByTestId('list-mixer')).toBeVisible();
  await page.getByTestId('set-mixer').click();
  await page.getByTestId('mixer-inputs').fill('4');
  await page.getByTestId('mixer-buses').fill('2');
  await page.getByTestId('mixer-save').click();

  await expect.poll(async () => (await devices()).filter((d) => d.kind === 'channel').length).toBe(4);
  await expect.poll(async () => (await devices()).filter((d) => d.kind === 'output').length).toBe(2);
  const saved = (await devices()).find((d) => d.id === list.id);
  expect([saved.attributes.mixer_inputs, saved.attributes.mixer_buses]).toEqual([4, 2]);
  // the legacy list the Stockwire sync reads carries the same size
  const legacy = (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json()) as any[];
  expect(legacy[0].mixer_inputs).toBe(4);
  await expect(page.getByTestId('list-mixer')).toContainText('4');
});

test('a camera takes its sensor width from a standard size or from the diagonal and aspect ratio', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Sensor ${Date.now()}` })).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();

  await page.getByTestId('new-device').click();
  await page.getByTestId('device-name').fill('Cam A');
  await page.getByTestId('device-type').click();
  await page.locator('.q-menu .q-item', { hasText: /^Camera$/ }).click();
  await expect(page.getByTestId('sensor-calculator')).toBeVisible();

  // a standard size fills the width, the aspect ratio and the diagonal
  await page.getByTestId('sensor-preset').click();
  await page.locator('.q-menu .q-item', { hasText: 'Super 35' }).click();
  await expect(page.getByLabel(/sensor width/i)).toHaveValue('24.9');
  await expect(page.getByTestId('sensor-aspect')).toHaveValue('4:3');

  // or the width is worked out from the spec sheet: 11 mm at 16:9 is about 9.59 mm wide
  await page.getByTestId('sensor-aspect').fill('16:9');
  await page.getByTestId('sensor-diagonal').fill('11');
  await expect(page.getByTestId('sensor-calc-text')).toContainText('9.59');
  await page.getByTestId('sensor-use-calculated').click();
  await expect(page.getByLabel(/sensor width/i)).toHaveValue('9.59');
  await page.getByTestId('device-save').click();

  const legacy = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/devices`, { headers })).json())[0];
  await expect.poll(async () => (await legacy())?.sensor_width_mm).toBeCloseTo(9.59, 2);
});

test('a camera or projector preset fills the device dialog optics', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Optics preset ${Date.now()}` })).id as string;
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();

  await page.getByTestId('new-device').click();
  await page.getByTestId('device-name').fill('PTZ 1');
  await page.getByTestId('device-type').click();
  await page.locator('.q-menu .q-item', { hasText: /^Camera$/ }).click();
  await page.getByTestId('device-camera-preset').click();
  await page.locator('.q-menu .q-item', { hasText: '20x zoom (1/2.8' }).click();
  await expect(page.getByLabel(/sensor width/i)).toHaveValue('5.6');
  await page.getByTestId('device-save').click();
  const legacy = async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/devices`, { headers })).json()) as any[];
  await expect.poll(async () => (await legacy()).find((d) => d.name === 'PTZ 1')?.focal_max_mm).toBeGreaterThan(80);

  await page.getByTestId('new-device').click();
  await page.getByTestId('device-name').fill('Beamer');
  await page.getByTestId('device-type').click();
  await page.locator('.q-menu .q-item', { hasText: /^Projector$/ }).click();
  await page.getByTestId('device-projector-preset').click();
  await page.locator('.q-menu .q-item', { hasText: 'Standard zoom' }).click();
  // the image shape reads as 16:9, and another can be typed the way it is said
  const shape = page.getByRole('combobox', { name: /Image shape/ });
  await expect(shape).toHaveValue('16:9');
  await shape.fill('1.85');
  await shape.press('Enter');
  await expect(page.getByTestId('device-keystone_v_max_deg')).toHaveValue('30');
  await page.getByTestId('device-save').click();
  const graph = async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json()).devices as any[];
  await expect
    .poll(async () => {
      const a = (await graph()).find((d) => d.name === 'Beamer')?.attributes || {};
      return [a.throw_ratio_min, a.throw_ratio_max, a.image_aspect_ratio, a.lens_shift_v_max_pct, a.lens_shift_h_max_pct, a.keystone_v_max_deg];
    })
    .toEqual([1.2, 1.9, 1.85, 15, 0, 30]);
});

test('bulk-added channels can be patched into a device straight away', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Bulk ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  await post(request, headers, `${g}/lists`, { name: 'FOH' });
  await post(request, headers, `${g}/audio-devices`, { name: 'Stagebox A', device_type: 'analog_stagebox' });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  await page.getByTestId('bulk-channels').click();
  await page.getByTestId('list-bulk-device').click();
  await page.locator('.q-menu .q-item', { hasText: 'Stagebox A' }).click();
  await page.getByTestId('list-bulk-create').click();

  const graph = async () => (await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any;
  await expect.poll(async () => (await graph()).devices.filter((d: any) => d.kind === 'channel').length).toBe(8);
  // every new channel has one chain edge into the stagebox
  await expect
    .poll(async () => {
      const data = await graph();
      const box = data.devices.find((d: any) => d.name === 'Stagebox A');
      const channelIds = new Set(data.devices.filter((d: any) => d.kind === 'channel').map((d: any) => d.id));
      return data.edges.filter((e: any) => channelIds.has(e.attributes?.chain) && (e.dst_device_id === box.id || e.src_device_id === box.id)).length;
    })
    .toBe(8);
});

test('the inspector shows how much of a device\'s ports are in use', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Ports ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Kick' });
  const box = await post(request, headers, `${g}/audio-devices`, { name: 'Stagebox P', device_type: 'analog_stagebox' });
  const chain = await request.put(`${API_BASE}/api/v1${g}/channels/${channel.id}/chain`, {
    headers,
    data: { steps: [{ device_id: box.id, connector: 'xlr3' }] },
  });
  expect(chain.status()).toBe(200);
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  await dataRows(page).first().locator('td').nth(1).click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Stagebox P');
  await expect(page.getByTestId('port-usage')).toBeVisible();
  await expect(page.getByTestId('port-usage-row').first()).toContainText(/\d+\/\d+/);

  // the same usage is in the device dialog of the Devices tab, and a Stockwire category as a kind
  // (no translation) is shown as it is
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();
  await page.getByTestId('edit-device').first().click();
  await expect(page.locator('.q-dialog').getByTestId('port-usage')).toBeVisible();
});

test('the device dialog says which weight and power value is in use', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Hints ${Date.now()}` })).id as string;
  await post(request, headers, `/jobs/${jobId}/graph/audio-devices`, { name: 'Amp H', device_type: 'other', weight_kg: 12 });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();
  await page.getByTestId('edit-device').first().click();
  // typed in here for the weight, nothing set for the power
  await expect(page.locator('.q-field', { has: page.getByTestId('device-weight') })).toContainText(/value entered here is in use|värdet som anges här/i);
  await expect(page.locator('.q-field', { has: page.getByTestId('device-power') })).toContainText(/not set|inte angivet/i);
});

test('the device dialog edits the box the gear is drawn with on the stage plot', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Footprint ${Date.now()}` })).id as string;
  // a device made from a Stockwire product arrives with its width and depth as the plot box
  await post(request, headers, `/jobs/${jobId}/graph/audio-devices`, {
    name: 'Wedge',
    device_type: 'monitor',
    width_cm: 60,
    // the depth's old name, still accepted (stored as depth_cm)
    height_cm: 45,
  });
  const nodeOf = async () =>
    ((await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json()) as any).devices.find(
      (d: any) => d.name === 'Wedge',
    );
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();
  await page.getByTestId('edit-device').first().click();
  await expect(page.getByTestId('device-plot-width')).toHaveValue('60');
  await expect(page.getByTestId('device-plot-depth')).toHaveValue('45');
  await page.getByTestId('device-plot-depth').fill('55');
  await page.getByTestId('device-save').click();
  await expect.poll(async () => (await nodeOf()).attributes.depth_cm).toBe(55);
  expect((await nodeOf()).attributes.width_cm).toBe(60);
  // the inspector shows the same box
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  await dataRows(page).first().locator('td').nth(1).click();
  await expect(page.getByTestId('inspector-width')).toHaveValue('60');
  await expect(page.getByTestId('inspector-height')).toHaveValue('55');
});

test('the gear behind a channel or a video input is edited from its list', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  // Enable the integration so the mixer (list-mixer-devices) control is present.
  await enableStockwire(request);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E ListEdit ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Kick' });
  const desk = await post(request, headers, `${g}/audio-devices`, { name: 'Desk', device_type: 'mixer' });
  const put = await request.put(`${API_BASE}/api/v1${g}/channels/${channel.id}/chain`, {
    headers,
    data: { steps: [{ device_id: desk.id }] },
  });
  expect(put.status()).toBe(200);
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  // the console is on the list's mixer card; it opens in the inspector, details in its dialog
  await expect(page.getByTestId('list-mixer-devices')).toContainText('Desk');
  await page.getByTestId('list-mixer-devices').getByTestId('chain-device').first().click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Desk');
  await page.getByTestId('inspector-edit-details').click();
  await expect(page.getByTestId('device-name')).toHaveValue('Desk');
  await page.getByTestId('device-name').fill('Console FOH');
  await page.getByTestId('device-save').click();
  const named = async () =>
    (((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[]).find(
      (d) => d.id === desk.id,
    ).name;
  await expect.poll(named).toBe('Console FOH');
  await expect(page.getByTestId('list-mixer-devices')).toContainText('Console FOH');
});

test('a channel source is a device that opens in the inspector', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Source ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Vox' });
  await post(request, headers, `${g}/audio-devices`, { name: 'SM58 Vox', device_type: 'other' });
  const channelNode = async () =>
    (((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[]).find(
      (d) => d.id === channel.id,
    );
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  // picking a device of the job links it to the channel
  await expect(page.getByTestId('open-source-device')).toHaveCount(0);
  await page.getByTestId('source-picker').click();
  await page.keyboard.type('SM58');
  await page.locator('.q-menu .q-item', { hasText: 'SM58 Vox' }).click();
  await expect.poll(async () => (await channelNode()).attributes.source_device_id).toBeTruthy();
  expect((await channelNode()).attributes.device).toBe('SM58 Vox');

  // and one click opens that device in the inspector, with its details dialog a click away
  await page.getByTestId('open-source-device').click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('SM58 Vox');
  await page.getByTestId('inspector-edit-details').click();
  await expect(page.getByTestId('device-name')).toHaveValue('SM58 Vox');
});

test('each device box in the show flow and each step in the edit flow has an edit button', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E FlowEdit ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Kick' });
  const box = await post(request, headers, `${g}/audio-devices`, { name: 'Stagebox F', device_type: 'analog_stagebox' });
  const put = await request.put(`${API_BASE}/api/v1${g}/channels/${channel.id}/chain`, {
    headers,
    data: { steps: [{ device_id: box.id }] },
  });
  expect(put.status()).toBe(200);
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  // show flow: the box opens the device in the inspector and the flow closes
  await page.getByTestId('show-flow').first().click();
  await page
    .locator('.dmx-flow-node')
    .filter({ hasText: 'Stagebox F' })
    .getByTestId('flow-edit-device')
    .click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Stagebox F');

  // edit flow: a step opens the device dialog on top of the chain dialog
  await page.getByTestId('edit-chain').first().click();
  await page.getByTestId('chain-edit-device').first().click();
  await expect(page.getByTestId('device-name')).toHaveValue('Stagebox F');
});

test('replacing or clearing a source removes the device it created, but not one that is in use', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Orphan ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Vox' });
  const second = await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Gtr' });
  await post(request, headers, `${g}/audio-devices`, { name: 'Mic A', device_type: 'other' });
  await post(request, headers, `${g}/audio-devices`, { name: 'Mic B', device_type: 'other' });
  const names = async () =>
    (((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[])
      .filter((d) => d.name.startsWith('Mic '))
      .map((d) => d.name)
      .sort();
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  const pick = async (row: number, name: string) => {
    const picker = page.getByTestId('source-picker').nth(row);
    // The picker only exists once the channel list has rendered in sound mode; wait for it before
    // interacting (slower render on a busy database can otherwise leave the click hanging).
    await picker.waitFor({ state: 'visible' });
    await picker.click();
    await page.keyboard.type(name);
    // not the "use as typed" row (that one is highlighted): the device already in the job. The
    // picker now renders a job device as its name with an "in this job" caption (no "·" suffix),
    // so select the non-free-text row that carries the name.
    const item = page.locator('.q-menu .q-item:not(.text-primary)', { hasText: name });
    await item.first().waitFor({ state: 'visible' });
    await item.first().click();
  };
  await pick(0, 'Mic A');
  await expect(page.getByTestId('open-source-device')).toHaveCount(1);
  // replacing Mic A with Mic B removes Mic A, which nothing else used
  await pick(0, 'Mic B');
  await expect.poll(names).toEqual(['Mic B']);
  // A device may be the source of more than one channel. The source picker now only offers
  // unassigned devices (the #124 change that keeps it from re-offering an already-linked mic), so
  // the second channel's shared source is set through the same write the picker performs. Keeping
  // Mic B linked to a second channel is what makes the "still in use" branch below real.
  const graph = (await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any;
  const micBId = (graph.devices as any[]).find((d: any) => d.name === 'Mic B')?.id;
  const ch1Node = (graph.devices as any[]).find((d: any) => d.kind === 'channel' && d.name === 'Gtr');
  await request.patch(`${API_BASE}/api/v1${g}/devices/${ch1Node.id}`, {
    headers,
    data: { attributes: { device: 'Mic B', source_device_id: micBId }, expected_revision: ch1Node.revision },
  });
  // clearing the first channel must keep Mic B, which the second channel still uses
  await page.getByRole('button', { name: /clear|rensa/i }).first().click();
  await expect(page.getByTestId('open-source-device')).toHaveCount(1);
  expect(await names()).toEqual(['Mic B']);
  void second;
});

test('a stereo linebox feeds two channels, one output each, and drops out of the picker when both are used', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Stereo DI ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  for (const label of ['Kb L', 'Kb R', 'Vox']) await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: label });
  const xlr = { direction: 'out', signal: 'audio', connector: 'xlr3' };
  const name = `Linebox ${Date.now()}`;
  const linebox = await post(request, headers, `${g}/devices`, {
    domain: 'audio',
    kind: 'di',
    name,
    ports: [{ id: 'out-l', label: 'L', ...xlr }, { id: 'out-r', label: 'R', ...xlr }],
  });
  const outputs = async () => {
    const graph = (await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any;
    const channel = (id: string) => (graph.devices as any[]).find((d) => d.id === id)?.attributes.channel_number;
    return Object.fromEntries(
      (graph.edges as any[])
        .filter((e) => e.attributes.channel_source && e.src_device_id === linebox.id)
        .map((e) => [channel(e.attributes.channel_id), e.src_port]),
    );
  };
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  const open = async (row: number) => {
    // the previous menu fades out first, so its items are not clicked by mistake
    await expect(page.locator('.q-menu')).toHaveCount(0);
    const picker = page.getByTestId('source-picker').nth(row);
    await picker.waitFor({ state: 'visible' });
    await picker.click();
    await page.keyboard.type(name);
  };
  const jobItem = page.locator('.q-menu .q-item:not(.text-primary)', { hasText: name });
  for (const row of [0, 1]) {
    await open(row);
    await jobItem.first().click();
    await expect(page.getByTestId('source-output')).toHaveCount(row + 1);
  }
  // L and R by channel order, on the server and in the pickers
  await expect.poll(outputs).toEqual({ 1: 'out-l', 2: 'out-r' });
  // (QSelect puts the test id on its inner input, which carries the shown label as its value)
  const shown = page.getByTestId('source-output');
  await expect(shown.nth(0)).toHaveValue('L');
  await expect(shown.nth(1)).toHaveValue('R');

  // both outputs are used: the third channel is not offered it
  await open(2);
  await expect(page.locator('.q-menu')).toBeVisible();
  await expect(jobItem).toHaveCount(0);
  await page.keyboard.press('Escape');

  // swapping: channel 1 takes R, channel 2 moves to the output left over
  await page.getByTestId('source-output').nth(0).click();
  await page.locator('.q-menu .q-item', { hasText: /^R$/ }).click();
  await expect.poll(outputs).toEqual({ 1: 'out-r', 2: 'out-l' });
  await expect(shown.nth(1)).toHaveValue('L');
});

test('on a phone every channel is a card with its kind, source, stand, connector, wireless fields and notes', async ({ page, request }) => {
  await login(page);
  await page.setViewportSize({ width: 390, height: 800 });
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Phone ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `${g}/lists/${list.id}/channels`, {
    channel_number: 1,
    source_label: 'Lead',
    input_type: 'wireless',
    connector: 'xlr3',
    phantom_power: true,
    stand_type: 'Boom',
  });
  const node = async () =>
    (((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[]).find(
      (d) => d.id === channel.id,
    );
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  // the summary line says what is set without opening anything
  const card = page.getByTestId('channel-card').first();
  await expect(card).toContainText(/wireless|trådlöst/i);
  await expect(card).toContainText('48V');
  await expect(card).toContainText('Boom');

  // the same editors as the table are under Details
  await card.getByTestId('channel-card-details').click();
  await card.getByLabel(/bodypack|beltpack|fick|bältespaket/i).fill('Shure P10T');
  await card.getByLabel(/bodypack|beltpack|fick|bältespaket/i).press('Enter');
  await expect.poll(async () => (await node()).attributes.wireless_pack).toBe('Shure P10T');
  // Notes open the shared markdown editor; fill it and save.
  await card.getByTestId('channel-edit-notes').click();
  await page.getByTestId('markdown-editor-input').fill('Hand over at soundcheck');
  await page.getByTestId('markdown-editor-save').click();
  await expect.poll(async () => (await node()).notes).toBe('Hand over at soundcheck');
  const box = await page.getByTestId('channel-cards').boundingBox();
  expect(box && box.x >= 0 && box.x + box.width <= 390).toBe(true);
});

test('on a tablet the channel list is cards in two columns, not a sideways-scrolling table', async ({ page, request }) => {
  await login(page);
  // 1100px is wider than a phone/md but below the ~1180px the default table columns need, so it
  // would only scroll sideways — cards replace it up to that cut-off.
  await page.setViewportSize({ width: 1100, height: 900 });
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Tablet ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  await post(request, headers, `${g}/lists/${list.id}/channels`, { channel_number: 1, source_label: 'Lead' });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  await expect(page.getByTestId('channel-cards')).toBeVisible();
  await expect(page.getByTestId('channel-table')).toHaveCount(0);
  const card = page.getByTestId('channel-card').first();
  // Two columns on a tablet: header on the left, details on the right. Details stay collapsed so a
  // long channel list doesn't become a very tall page of fully expanded cards.
  await expect(card.locator('.col-sm-5')).toHaveCount(1);
  await expect(card.locator('.col-sm-7')).toHaveCount(1);
  await expect(card.getByTestId('channel-card-details')).toHaveClass(/q-expansion-item--collapsed/);

  // At md and up the table comes back.
  await page.setViewportSize({ width: 1280, height: 900 });
  await expect(page.getByTestId('channel-cards')).toHaveCount(0);
  await expect(page.getByTestId('channel-table')).toBeVisible();
});

test('on a phone lights and video rows are cards with every editor, and power loads stack', async ({ page, request }) => {
  await login(page);
  await page.setViewportSize({ width: 390, height: 800 });
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Phone2 ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  await post(request, headers, `${g}/fixtures`, { purpose: 'Wash 1', footprint: 8, fixture_type: 'MAC Aura' });
  const vlist = await post(request, headers, `${g}/video-lists`, { name: 'Cameras' });
  await post(request, headers, `${g}/video-lists/${vlist.id}/inputs`, { source_label: 'Cam 1', connector: 'sdi' });
  await post(request, headers, `${g}/rigging-points`, { name: 'Truss A', weight_capacity_kg: 500 });
  await post(request, headers, `${g}/power-nodes`, {
    name: 'Mains',
    kind: 'source',
    feed_connector: 'cee63_3p',
    rating_amps: 63,
    outputs: [{ connector: 'cee32_3p', count: 1 }],
  });
  const graphNow = async () => (await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any;
  const noSideScroll = async (testId: string) => {
    const box = await page.getByTestId(testId).first().boundingBox();
    expect(box && box.x >= 0 && box.x + box.width <= 390).toBe(true);
  };
  await page.goto(`/jobs/${jobId}/workspace`);

  // lights: the card has the fixture's state and the editors under Details
  await page.getByTestId('mode-toggle').getByText(/^(lights|ljus)$/i).click();
  const fixture = page.getByTestId('fixture-card').first();
  await expect(fixture).toContainText('MAC Aura');
  await expect(fixture).toContainText('8 ch');
  await fixture.getByText(/^details$|^detaljer$/i).click();
  await fixture.getByLabel(/location|plats/i).fill('Truss 2');
  await fixture.getByLabel(/location|plats/i).press('Tab');
  await expect
    .poll(async () => (await graphNow()).devices.find((d: any) => d.kind === 'fixture')?.attributes.location)
    .toBe('Truss 2');
  await noSideScroll('fixture-cards');

  // video: the card says what the input is and has source, type, connector and notes under Details
  await page.getByTestId('mode-toggle').getByText(/^(video)$/i).click();
  const input = page.getByTestId('video-card').first();
  await expect(input.locator('input').first()).toHaveValue('Cam 1');
  await expect(input).toContainText(/sdi/i);
  await input.getByText(/^details$|^detaljer$/i).click();
  await input.getByTestId('video-edit-notes').click();
  await page.getByTestId('markdown-editor-input').fill('Wide shot');
  await page.getByTestId('markdown-editor-save').click();
  await expect
    .poll(async () => (await graphNow()).devices.find((d: any) => d.kind === 'video_input')?.notes)
    .toBe('Wide shot');
  await noSideScroll('video-video_input-cards');

  // power: a load is stacked, so its three pickers are as wide as the phone, not squeezed
  await page.getByTestId('mode-toggle').getByText(/rigging & power|rigg & ström/i).click();
  const row = page.getByTestId('load-row').first();
  await expect(row).toBeVisible();
  for (const id of ['load-point', 'load-node', 'load-connector']) {
    const box = await row.getByTestId(id).locator('xpath=ancestor::*[contains(@class,"q-field")][1]').boundingBox();
    expect(box && box.width > 250 && box.x >= 0 && box.x + box.width <= 390).toBe(true);
  }
});

test('a passive device (no power inlet) has no plug or connector picker in the rigging loads', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Passive ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  await post(request, headers, `${g}/rigging-points`, { name: 'Truss A', weight_capacity_kg: 500 });
  await post(request, headers, `${g}/power-nodes`, { name: 'Mains', kind: 'source', feed_connector: 'cee63_3p', rating_amps: 63, outputs: [{ connector: 'cee32_3p', count: 1 }] });
  await post(request, headers, `${g}/audio-devices`, { name: 'Passive DI', device_type: 'di', power_inlet: 'none', weight_kg: 4 });
  await post(request, headers, `${g}/audio-devices`, { name: 'Active amp', device_type: 'other', power_inlet: 'iec_c13', weight_kg: 8, power_watts: 400 });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/rigging & power|rigg & ström/i).click();
  const passive = page.getByTestId('load-row').filter({ hasText: 'Passive DI' });
  const active = page.getByTestId('load-row').filter({ hasText: 'Active amp' });
  await expect(active).toBeVisible();
  await expect(passive).toBeVisible();
  // the active one keeps all three pickers; the passive one only has the hang point
  await expect(active.getByTestId('load-node')).toBeVisible();
  await expect(active.getByTestId('load-connector')).toBeVisible();
  await expect(passive.getByTestId('load-point')).toBeVisible();
  await expect(passive.getByTestId('load-node')).toHaveCount(0);
  await expect(passive.getByTestId('load-connector')).toHaveCount(0);
  await expect(passive.getByTestId('load-power-status')).toHaveCount(0);
  // and it is not counted as an unplugged load to be plugged in
  await expect(page.getByTestId('plug-all')).toContainText(/: 1(?!\d)/);
});

test('when the stockwire integration is disabled, every stockwire control is hidden but the settings tab stays', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  // Disabled for this page only: switching the real setting off would hit tests running alongside.
  await showStockwireDisabled(page);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Disabled ${Date.now()}` })).id as string;
  await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Lead mic',
    stockwire_product_id: '4242',
    stockwire_product_name: 'SM58',
    stockwire_booked: false,
  });
  await page.goto(`/jobs/${jobId}/workspace`);

  // Job header buttons are gone entirely (v-if removes them from the DOM, so count is 0).
  await expect(page.getByTestId('open-catalog')).toHaveCount(0);
  await expect(page.getByTestId('open-availability')).toHaveCount(0);
  await expect(page.getByTestId('open-in-stockwire')).toHaveCount(0);

  // Table mode: the stockwire column (booking status / linked product) is dropped and the
  // "request to add" action is hidden.
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  await expect(page.getByTestId('workspace-table')).toBeVisible();
  await expect(page.locator('th', { hasText: /stockwire/i })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /request to add to stockwire job booking/i })).toHaveCount(0);

  // Device creation: the "from Stockwire" picker is removed.
  await page.getByTestId('mode-toggle').getByText(/^devices$|^enheter$/i).click();
  await page.getByTestId('new-device').click();
  await expect(page.getByTestId('device-from-stockwire')).toHaveCount(0);

  // The Settings stockwire tab must remain reachable so the integration can be re-enabled.
  await page.goto('/settings');
  await expect(page.getByTestId('settings-tab-stockwire')).toBeVisible();
});

// A product with no power inlet in its spec is passive source gear (a mic, a stand) and defaults to
// "No power"; a powered product keeps its inlet from the spec. (Two tests until they were merged:
// the same job and dialog flow, only the product differed.)
test('a device from Stockwire gets No power when passive and keeps the inlet from the spec when powered', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Power inlet ${Date.now()}` })).id as string;
  const products = [
    { id: 58, name: 'Mic 58', sku: 'M58', category: 'Microphones' },
    { id: 59, name: 'Active Speaker', sku: 'AS', category: 'Speakers' },
  ];
  await page.route('**/api/v1/stockwire/products?*', (route) => {
    const q = (new URL(route.request().url()).searchParams.get('search') || '').toLowerCase();
    const items = products.filter((p) => !q || p.name.toLowerCase().includes(q));
    return route.fulfill({ json: { items, total: items.length } });
  });
  await page.route('**/api/v1/stockwire/products/58/device-specs', (route) =>
    route.fulfill({
      json: {
        id: 58,
        name: 'Mic 58',
        connector_groups: [{ connector: 'xlr3', direction: 'in', count: 1, signal: 'audio' }],
        weight_kg: 0.3,
      },
    }),
  );
  await page.route('**/api/v1/stockwire/products/59/device-specs', (route) =>
    route.fulfill({
      json: {
        id: 59,
        name: 'Active Speaker',
        connector_groups: [{ connector: 'xlr3', direction: 'in', count: 1, signal: 'audio' }],
        power_inlet: 'iec_c13',
        power_watts: 350,
      },
    }),
  );
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^devices$|^enheter$/i).click();

  const addFromStockwire = async (typed: string, name: string, inlet: string) => {
    await page.getByTestId('new-device').click();
    await page.getByTestId('device-from-stockwire').click();
    await page.keyboard.type(typed);
    await page.locator('.q-menu .q-item', { hasText: name }).click();
    await expect(page.getByTestId('device-name')).toHaveValue(name);
    await expect(page.getByTestId('power-inlet')).toHaveValue(inlet);
    await page.getByTestId('device-save').click();
    await expect(page.getByTestId('device-name')).toHaveCount(0);
  };
  // no power inlet in the spec: passive source gear
  await addFromStockwire('mic', 'Mic 58', 'No power (passive)');
  // a power inlet in the spec: kept
  await addFromStockwire('active', 'Active Speaker', 'IEC C13');

  const inletOf = async (name: string) =>
    (
      (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/devices`, { headers })).json()) as {
        name: string;
        power_inlet: string;
      }[]
    ).find((d) => d.name === name)?.power_inlet;
  await expect.poll(() => inletOf('Mic 58'), { timeout: 20000 }).toBe('none');
  await expect.poll(() => inletOf('Active Speaker'), { timeout: 20000 }).toBe('iec_c13');
});

// Setting a mixer from Stockwire mints one placeable mixer device linked to the list, with its I/O
// ports from the product spec (the ports were a test of their own, with the same flow, until merged).
test('setting a mixer auto-creates a placeable mixer device linked to the channel list, with its I/O ports', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  // Enable the integration BEFORE the SPA loads, so the stockwire picker (v-if on isEnabled) is present.
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Mixer auto ${Date.now()}` })).id as string;
  const lst = await post(request, headers, `/jobs/${jobId}/graph/lists`, { name: 'FOH' });
  await page.route('**/api/v1/stockwire/own-products*', (route) =>
    route.fulfill({ json: { items: [{ id: 77, name: 'Yamaha QL1', sku: 'QL1', category: 'Mixers' }], total: 1 } }),
  );
  await page.route('**/api/v1/stockwire/categories*', (route) => route.fulfill({ json: { items: [], total: 0 } }));
  // The product's device spec carries its inputs and outputs as connector groups.
  await page.route('**/api/v1/stockwire/products/77/device-specs', (route) =>
    route.fulfill({
      json: {
        id: 77,
        name: 'Yamaha QL1',
        connector_groups: [
          { connector: 'xlr3', direction: 'in', count: 16, signal: 'audio' },
          { connector: 'xlr3', direction: 'out', count: 8, signal: 'audio' },
        ],
        power_inlet: 'iec_c13',
        weight_kg: 22,
        power_watts: 180,
      },
    }),
  );
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();
  await page.getByTestId('set-mixer').first().click();
  await expect(page.getByTestId('mixer-dialog')).toBeVisible();
  await page.getByTestId('mixer-picker').click();
  await page.keyboard.type('yamaha');
  await page.locator('.q-menu .q-item', { hasText: 'Yamaha QL1' }).click();
  await page.getByTestId('mixer-inputs').fill('6');
  await page.getByTestId('mixer-buses').fill('2');
  await page.getByTestId('mixer-save').click();

  // A mixer device is minted and linked back to the list (so it is not recreated); it starts
  // unplaced, i.e. it shows in the gear list and can be dragged onto the map.
  const graph = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json()) as {
      devices: {
        id: string;
        name: string;
        kind: string;
        sound_list_id: string | null;
        canvas_x_cm: number | null;
        ports: { connector: string; direction: string }[];
      }[];
    };
  await expect
    .poll(async () => (await graph()).devices.find((d) => d.kind === 'mixer' && d.sound_list_id === lst.id), { timeout: 20000 })
    .toBeTruthy();
  await expect
    .poll(async () => (await graph()).devices.find((d) => d.kind === 'mixer')?.canvas_x_cm, { timeout: 20000 })
    .toBeNull();
  // its inputs and outputs come from the product spec
  await expect
    .poll(async () => {
      const mixer = (await graph()).devices.find((d) => d.kind === 'mixer' && d.sound_list_id === lst.id);
      const keys = (mixer?.ports || []).map((p) => `${p.connector}:${p.direction}`);
      return keys.includes('xlr3:in') && keys.includes('xlr3:out');
    }, { timeout: 20000 })
    .toBe(true);
  // Saving the mixer again must not mint a second device (regression: the link must survive the
  // create response so the re-save finds the existing one instead of duplicating it).
  await page.getByTestId('set-mixer').first().click();
  await expect(page.getByTestId('mixer-dialog')).toBeVisible();
  await page.getByTestId('mixer-save').click();
  await expect
    .poll(async () => (await graph()).devices.filter((d) => d.kind === 'mixer' && d.sound_list_id === lst.id).length, { timeout: 20000 })
    .toBe(1);
});

test('a passive source like a microphone gets one default XLR out port from the catalog', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E Mic default ${Date.now()}` })).id as string;
  // A passive mic in the rental catalog carries no connectors of its own, so it should default to one XLR out.
  await page.route('**/api/v1/stockwire/catalog/search*', (route) =>
    route.fulfill({
      json: {
        items: [{ id: 201, name: 'SM58', sku: 'SM58', category: 'Microphones', manufacturer: 'Shure', available_qty: 3 }],
        total: 1,
        facets: { category: { Microphones: 1 }, manufacturer: { Shure: 1 } },
      },
    }),
  );
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('open-catalog').click();
  await expect(page.getByTestId('catalog-search')).toBeVisible();
  await page.getByTestId('catalog-item').first().click();
  await page.getByTestId('catalog-add').click();

  const graph = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json()) as {
      devices: { name: string; ports: { connector: string; direction: string }[] }[];
    };
  await expect
    .poll(async () => {
      const mic = (await graph()).devices.find((d) => d.name === 'SM58');
      if (!mic) return false;
      const keys = mic.ports.map((p) => `${p.connector}:${p.direction}`);
      return keys.length === 1 && keys[0] === 'xlr3:out';
    }, { timeout: 20000 })
    .toBe(true);
});

test('assigning a mic as a channel source auto-patches its XLR-out to the channel input', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  // The source picker (StockwireProductPicker) only renders when the integration is enabled, so the
  // UI under test exists; enable it explicitly rather than relying on global state.
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E AutoPatch ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  // The channel's input is digital (Dante): per the crew-view design, a channel-list input reaches
  // the mixer even when it arrives by Dante/AES50/MADI/Slink, so the auto-edge's destination port is
  // the channel's actual input type, not a hard-coded analogue XLR.
  const channel = await post(request, headers, `${g}/lists/${list.id}/channels`, {
    source_label: 'Vox',
    connector: 'dante',
  });
  // A passive mic with a default XLR output to feed the channel from.
  const mic = await post(request, headers, `${g}/devices`, {
    domain: 'audio',
    name: 'Lead Mic',
    kind: 'mic',
    ports: [{ id: 'out-xlr3', direction: 'out', signal: 'audio', connector: 'xlr3', channels: 1 }],
  });

  const graphOf = async () =>
    (await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any;
  const channelNode = async () =>
    (await graphOf()).devices.find((d: any) => d.id === channel.id) as any;

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  // pick the mic as the channel's source via the in-job device picker
  const picker = page.getByTestId('source-picker');
  await picker.waitFor({ state: 'visible' });
  await picker.click();
  await page.keyboard.type('Lead Mic');
  // select the in-job device, not the "use as typed" freetext row
  const item = page.locator('.q-menu .q-item', { hasText: 'Lead Mic ·' });
  await item.first().waitFor({ state: 'visible' });
  await item.first().click();

  // the source is linked (existing behaviour) ...
  await expect.poll(async () => (await channelNode()).attributes.source_device_id).toBe(mic.id);
  // ... and the mic's XLR-out is auto-patched into the channel's real input connector.
  await expect
    .poll(async () => {
      const edge = (await graphOf()).edges.find(
        (e: any) =>
          e.signal === 'audio' &&
          e.src_device_id === mic.id &&
          e.dst_device_id === channel.id,
      );
      if (!edge) return null;
      return { src_port: edge.src_port, dst_port: edge.dst_port };
    })
    .toMatchObject({ src_port: expect.stringMatching(/xlr/i), dst_port: 'in' });

  // re-patching to a different mic re-points the cable rather than stacking a second one
  const mic2 = await post(request, headers, `${g}/devices`, {
    domain: 'audio',
    name: 'Second Mic',
    kind: 'mic',
    ports: [{ id: 'out-xlr3', direction: 'out', signal: 'audio', connector: 'xlr3', channels: 1 }],
  });
  await picker.waitFor({ state: 'visible' });
  await picker.click();
  await page.keyboard.type('Second Mic');
  const item2 = page.locator('.q-menu .q-item', { hasText: 'Second Mic ·' });
  await item2.first().waitFor({ state: 'visible' });
  await item2.first().click();
  await expect
    .poll(async () => {
      const edges = (await graphOf()).edges.filter(
        (e: any) =>
          e.signal === 'audio' &&
          e.dst_device_id === channel.id,
      );
      return edges.map((e: any) => e.src_device_id).sort();
    })
    .toEqual([mic2.id].sort());
});

test('a channel opens its own inspector from the channel-list editor', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E ChInspect ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Vox' });

  // The channel is its own entity: opening it from the editor must show the channel's own
  // inspector (name, not a port of the mixer), consistent with the crew/patch views.
  const channelName = async () =>
    ((((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[]).find(
      (d: any) => d.id === channel.id,
    ) as any).name;

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(sound|ljud)$/i).click();

  await page.getByTestId('open-channel-device').click();
  await expect(page.getByTestId('inspector-name')).toHaveValue(await channelName());
});

test('a mixer lists its channels and opens one as its own device', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E MixerCh ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  await post(request, headers, `${g}/audio-devices`, {
    name: 'Console FOH',
    device_type: 'mixer',
    sound_list_id: list.id,
  });
  await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Vox' });

  // Find and select the mixer in the workspace so its inspector opens. The name lives in an
  // <input> value (not text), so locate the row via that input and click a non-input cell.
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  const mixerRow = await rowWithInputValue(page.getByTestId('workspace-table'), 'Console FOH');
  await mixerRow.locator('td').nth(1).click();

  // The mixer's channels are surfaced as their own entities (subdevices), not buried ports.
  const channels = page.getByTestId('mixer-channels');
  await expect(channels).toBeVisible();
  const chItem = channels.getByText('Vox').first();
  await chItem.click();

  // Clicking a channel opens that channel's own inspector.
  await expect(page.getByTestId('inspector-name')).toHaveValue(
    ((((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[]).find(
      (d: any) => d.kind === 'channel',
    ) as any).name,
  );
});

test('the connect-to-device picker offers real gear only, not channels or buses', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `E2E ConnectTargets ${Date.now()}` })).id as string;
  const g = `/jobs/${jobId}/graph`;
  // A mixer this device connects *from*, a second piece of real gear (valid target), and a
  // channel + a bus (virtual nodes that must NOT appear as patch targets).
  await post(request, headers, `${g}/devices`, { domain: 'audio', name: 'FOH Mixer', kind: 'mixer' });
  await post(request, headers, `${g}/devices`, { domain: 'audio', name: 'Wedge L', kind: 'speaker' });
  const list = await post(request, headers, `${g}/lists`, { name: 'FOH' });
  await post(request, headers, `${g}/lists/${list.id}/channels`, { source_label: 'Ch 1' });
  await post(request, headers, `${g}/devices`, {
    domain: 'audio',
    name: 'Bus 1',
    kind: 'channel_list',
    attributes: { list_id: list.id },
  });

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  const mixerRow = await rowWithInputValue(page.getByTestId('workspace-table'), 'FOH Mixer');
  await mixerRow.locator('td').nth(1).click();

  // Open the "to device" connection picker.
  await page.getByTestId('connect-to-device').click();
  const menu = page.locator('.q-menu');
  // Real gear is offered...
  await expect(menu.getByText('Wedge L')).toBeVisible();
  // ...and it is the ONLY option: the source mixer (FOH Mixer), the channel (Ch 1) and the bus
  // (Bus 1) are all excluded — channels/buses are virtual nodes, never patch targets.
  await expect(menu.locator('.q-item')).toHaveCount(1);
});

test('opening the inspector refits the map to its narrower column instead of cropping to the stage', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId } = await seedGraph(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);
  const before = await canvasGeometry(page);
  // selecting a device opens the inspector column, which makes the map column narrower
  await page.getByTestId('patch-edit-from').first().click();
  await expect(page.getByTestId('inspector-panel')).toBeVisible();
  const after = await canvasGeometry(page, { fit: false });
  expect(after.box.width).toBeLessThan(before.box.width);
  // the zoom follows the width, so the whole venue still fits (it used to keep the old zoom and
  // show only the top-left part, the stage, until the next selection)
  expect(after.zoom).toBeLessThan(before.zoom);
  expect(after.zoom * (before.box.width / before.zoom)).toBeLessThanOrEqual(after.box.width + 2);
  // closing it hands the width back and the map grows again
  await page.getByTestId('inspector-close').click();
  const closed = await canvasGeometry(page, { fit: false });
  expect(closed.zoom).toBeGreaterThan(after.zoom);
});

test('a selected object can be duplicated from the inspector and with Ctrl+D', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId } = await seedGraph(page, request);
  const headers = await authedHeaders(page);
  const names = async () => {
    const res = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers });
    return ((await res.json()).devices as { name: string }[]).map((d) => d.name).filter((n) => n.startsWith('Lead mic'));
  };
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  await dataRows(page).first().locator('td').nth(1).click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Lead mic');

  // the button copies it and selects the copy
  await page.getByTestId('device-duplicate').click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Lead mic copy');
  await expect.poll(names).toEqual(['Lead mic', 'Lead mic copy']);

  // Ctrl+D does the same for the selected copy (a copy of a copy)
  await page.getByTestId('device-duplicate').focus();
  await page.keyboard.press('Control+d');
  await expect.poll(async () => (await names()).length).toBe(3);
});




test('Update from Stockwire reports how many devices were filled in', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const { jobId } = await seedGraph(page, request);
  // The fill itself runs server-side against Stockwire (pytest covers it); here the browser flow:
  // the header button posts to the job route and the result is reported, in both outcomes.
  let reply = { checked: 1, updated: 1, failed_products: 0 };
  let posted = 0;
  await page.route(`**/api/v1/jobs/${jobId}/graph/stockwire-specs`, (route) => {
    posted += 1;
    return route.fulfill({ json: reply });
  });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('stockwire-specs').click();
  await expect(page.getByText(/updated 1 devices from stockwire|uppdaterade 1 enheter från stockwire/i)).toBeVisible();
  reply = { checked: 1, updated: 0, failed_products: 2 };
  await page.getByTestId('stockwire-specs').click();
  await expect(page.getByText(/nothing to update|inget att uppdatera/i)).toBeVisible();
  await expect(page.getByText(/2 products could not be read|2 produkter kunde inte läsas/i)).toBeVisible();
  expect(posted).toBe(2);
});
