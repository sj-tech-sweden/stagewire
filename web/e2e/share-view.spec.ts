import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { changePrinter, hasBlack, plugInPrinter, takeLabels } from './labelPrinter';
import { ensureAdmin, login, API_BASE, enableStockwire } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function post(
  request: APIRequestContext,
  headers: Record<string, string>,
  path: string,
  data: object,
) {
  const res = await request.post(`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

test('a crew member opens the read-only mobile view with a share token and no login', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share E2E ${Date.now()}` })).id;
  await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Stagebox A',
    kind: 'stagebox',
    attributes: { network_ip: '192.168.1.10', network_vlan: 120 },
  });

  // A logged-in user mints the share token; it is the only credential the crew view needs.
  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  expect(share.status()).toBe(200);
  const { token } = await share.json();
  expect(token).toBeTruthy();

  // The crew member lands straight on the view — no session, no login redirect.
  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  const list = page.getByTestId('share-device-list');
  await expect(list).toBeVisible();
  await expect(page.getByText('Stagebox A')).toBeVisible();
  // Network metadata is surfaced read-only inside the expanded device detail.
  await page.locator('.q-expansion-item', { hasText: 'Stagebox A' }).click();
  await expect(page.getByText('192.168.1.10')).toBeVisible();

  // No editing affordances leak into the read-only view.
  await expect(page.getByTestId('inspector-name')).toHaveCount(0);
});

test('the crew view stays readable on a phone in light mode', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share Light ${Date.now()}` })).id;
  await post(request, headers, `/jobs/${jobId}/graph/devices`, { domain: 'audio', name: 'Light Mic', kind: 'mic' });
  const { token } = await (await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers })).json();

  // a crew phone set to light, with the app's own mode saved as light too
  await page.evaluate(() => localStorage.setItem('sw_theme_mode', 'light'));
  await page.emulateMedia({ colorScheme: 'light' });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  const name = page.getByTestId('share-device-list').getByText('Light Mic');
  await expect(name).toBeVisible();
  // regression: the page is dark but its list followed light mode, drawing white under white text
  await expect(page.locator('body')).toHaveClass(/body--dark/);
  const contrast = await name.evaluate((el) => {
    const lum = (c: string) => {
      const [r, g, b] = (c.match(/\d+(\.\d+)?/g) || []).map(Number);
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    let bgEl: HTMLElement | null = el as HTMLElement;
    let bg = 'rgba(0, 0, 0, 0)';
    while (bgEl && /rgba\(0, 0, 0, 0\)|transparent/.test(bg)) {
      bg = getComputedStyle(bgEl).backgroundColor;
      bgEl = bgEl.parentElement;
    }
    return Math.abs(lum(getComputedStyle(el).color) - lum(bg));
  });
  expect(contrast).toBeGreaterThan(100);
  // a switch of the phone's own setting while the page is open does not undo it
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(page.locator('body')).toHaveClass(/body--dark/);
});

// The share flow end to end on one job: the workspace makes a QR + link, the link opens the
// read-only view, and the same view without a token or with a forged one refuses (two tests until
// they were merged: the same job, only the URL differed).
test('the workspace shares a QR + link for the crew view, which refuses a missing or forged token', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share E2E ${Date.now()}` })).id;

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('open-share').click();
  await page.getByTestId('share-create').click();
  await expect(page.getByTestId('share-qr')).toBeVisible();
  const link = await page.getByTestId('share-link').inputValue();
  expect(link).toContain(`/jobs/${jobId}/view?token=`);

  // Following the generated link opens the read-only view.
  await page.goto(link);
  await expect(page.getByTestId('share-device-list')).toBeVisible();

  // No token at all.
  await page.goto(`/jobs/${jobId}/view`);
  await expect(page.getByTestId('share-error')).toBeVisible();

  // A tampered token.
  await page.goto(`/jobs/${jobId}/view?token=not-a-real-token`);
  await expect(page.getByTestId('share-error')).toBeVisible();
  await expect(page.getByTestId('share-device-list')).toHaveCount(0);
});

test('a keyboard-wedge scan opens the matched inspector and signal-flow diagram', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  await page.setViewportSize({ width: 390, height: 844 });
  const jobId = (await post(request, headers, '/jobs', { title: `Share E2E ${Date.now()}` })).id;
  const mic = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Lead Mic',
    kind: 'mic',
    ports: [{ id: 'out', direction: 'out', label: 'Mic out', connector: 'XLR3' }],
  });
  const stagebox = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Stagebox A',
    kind: 'stagebox',
    ports: [
      { id: 'in', direction: 'in', label: 'Box in', connector: 'XLR3' },
      { id: 'out', direction: 'out', label: 'Box out', connector: 'XLR3' },
    ],
    attributes: {
      stockwire_asset_code: 'ASSET-123',
      stockwire_asset_tag: 'TAG-123',
      stockwire_asset_serial: 'SN-123',
      stockwire_asset_barcode: 'BAR-123',
      stockwire_asset_qr_code: 'QR-123',
      stockwire_asset_rfid: 'RFID-123',
    },
    stockwire_device_id: 'SW-DEV-456',
  });
  const wedge = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Monitor Wedge',
    kind: 'speaker',
    ports: [{ id: 'in', direction: 'in', label: 'Wedge in', connector: 'XLR3' }],
  });
  const list = await post(request, headers, `/jobs/${jobId}/graph/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Ch 1',
    kind: 'channel',
    attributes: { list_id: list.id, channel_number: 1, source_device_id: mic.id },
  });
  await post(request, headers, `/jobs/${jobId}/graph/edges?force=true`, {
    signal: 'audio',
    src_device_id: mic.id,
    src_port: 'out',
    dst_device_id: stagebox.id,
    dst_port: 'in',
    channels: 1,
  });
  await post(request, headers, `/jobs/${jobId}/graph/edges?force=true`, {
    signal: 'audio',
    src_device_id: stagebox.id,
    src_port: 'out',
    dst_device_id: channel.id,
    dst_port: 'in',
    channels: 1,
    attributes: {
      chain: channel.id,
      position: 0,
      patch_label: 'Vocal feed',
      connector: 'XLR3',
    },
  });
  await post(request, headers, `/jobs/${jobId}/graph/edges?force=true`, {
    signal: 'audio',
    src_device_id: channel.id,
    src_port: 'out',
    dst_device_id: wedge.id,
    dst_port: 'in',
    channels: 1,
    attributes: { patch_label: 'Monitor send', connector: 'XLR3' },
  });

  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  await expect(page.getByTestId('share-device-list')).toBeVisible();

  // Switch to the scan tab and feed a code through the keyboard-wedge input.
  await page.getByTestId('share-tab-scan').click();
  await expect(page.getByTestId('share-scan')).toBeVisible();
  const result = page.getByTestId('share-scan-result');
  const inspectorName = page.getByTestId('inspector-name');
  // the last one is a box label's QR (issue #335): a crew-view link naming the box
  const labelLink = `http://localhost/jobs/${jobId}/view?token=x&device=${stagebox.id}`;
  const scanCodes = ['ASSET-123', 'SW-DEV-456', 'TAG-123', 'SN-123', 'BAR-123', 'QR-123', 'RFID-123', labelLink];
  for (const [index, code] of scanCodes.entries()) {
    if (index > 0) {
      await page.keyboard.press('Escape');
      await expect(inspectorName).toBeHidden();
    }
    await page.getByTestId('share-scan').locator('input').fill(code);
    await page.getByTestId('share-scan').locator('input').press('Enter');
    await expect(result).toBeVisible();
    await expect(result).toContainText(code);
    await expect(result).toContainText('Stagebox A');
    await expect(inspectorName).toHaveValue('Stagebox A');

    if (index === 0) {
      const flow = page.getByTestId('signal-flow-diagram');
      await expect(flow).toBeVisible();
      await expect(flow).toContainText('Lead Mic');
      await expect(flow).toContainText('Monitor Wedge');
      await expect(flow).toContainText('Vocal feed');
      await expect(flow).toContainText('Monitor send');
      await expect(flow).toContainText('XLR3');
      const dimensions = await flow.evaluate((element) => {
        const scrollable = element.querySelector('.dmx-flow-scroll');
        return {
          clientWidth: scrollable.clientWidth,
          scrollWidth: scrollable.scrollWidth,
          documentWidth: document.documentElement.scrollWidth,
          viewportWidth: document.documentElement.clientWidth,
        };
      });
      expect(dimensions.scrollWidth).toBeGreaterThan(dimensions.clientWidth);
      expect(dimensions.documentWidth).toBeLessThanOrEqual(dimensions.viewportWidth);
    }
  }
});

test('a product ID scan lets crew choose between matching devices', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share scan choice ${Date.now()}` })).id;
  const first = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Stagebox A',
    kind: 'stagebox',
    stockwire_product_id: 'PRODUCT-77',
    stockwire_product_name: 'Stagebox',
  });
  const second = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Stagebox B',
    kind: 'stagebox',
    stockwire_product_id: 'PRODUCT-77',
    stockwire_product_name: 'Stagebox',
  });
  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  await page.getByTestId('share-tab-scan').click();
  await page.getByTestId('share-scan').locator('input').fill('PRODUCT-77');
  await page.getByTestId('share-scan').locator('input').press('Enter');

  const candidates = page.getByTestId('share-scan-candidates');
  await expect(candidates).toBeVisible();
  await expect(candidates.getByTestId(`scan-match-${first.id}`)).toBeVisible();
  await expect(candidates.getByTestId(`scan-match-${second.id}`)).toBeVisible();
  await expect(page.getByTestId('inspector-name')).toHaveCount(0);

  await candidates.getByTestId(`scan-match-${second.id}`).click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Stagebox B');
});

test('a workspace user can bind a Stockwire asset to a device and see it read-only', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Bind E2E ${Date.now()}` })).id;
  await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Stagebox A',
    kind: 'stagebox',
  });

  await page.goto(`/jobs/${jobId}/workspace`);

  // Open the device in the inspector from the workspace table (a lone device has no patch edges).
  // The table rows are keyed by kind (e.g. "stagebox"), not the device name.
  await page.getByTestId('mode-toggle').getByText(/all gear|all utrustning/i).click();
  const row = page
    .getByTestId('workspace-table')
    .locator('tbody tr')
    .filter({ hasText: 'stagebox' })
    .first();
  await row.locator('td').nth(1).click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Stagebox A');
  await expect(page.getByTestId('stockwire-asset-panel')).toBeVisible();

  // Bind a Stockwire asset (the integration is off in e2e, so the code is stored locally).
  await page.getByTestId('bind-open').click();
  await expect(page.getByTestId('bind-code')).toBeVisible();
  await page.getByTestId('bind-code').fill('ASSET-XYZ');
  await page.getByTestId('bind-confirm').click();
  await expect(page.getByTestId('bind-result')).toBeVisible();

  // Close the dialog; the inspector now shows the bound asset and an unbind action.
  await page.getByTestId('bind-dismiss').click();
  await expect(page.getByTestId('stockwire-asset-panel')).toContainText('ASSET-XYZ');
  await expect(page.getByTestId('bind-unbind')).toBeVisible();

  // The crew view reflects the binding read-only.
  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  await expect(page.getByTestId('share-device-list')).toBeVisible();
  // The bound asset code is surfaced inside the expanded device detail in the crew view.
  await page.locator('.q-expansion-item', { hasText: 'Stagebox A' }).click();
  await expect(page.getByText('ASSET-XYZ')).toBeVisible();

  // Scanning the bound code on the crew view locates the device (the High fix: lookup by the
  // scanned code, not the resolved Stockwire id).
  await page.getByTestId('share-tab-scan').click();
  await expect(page.getByTestId('share-scan')).toBeVisible();
  await page.getByTestId('share-scan').locator('input').fill('ASSET-XYZ');
  await page.getByTestId('share-scan').locator('input').press('Enter');
  const result = page.getByTestId('share-scan-result');
  await expect(result).toBeVisible();
  await expect(result).toContainText('Stagebox A');
});

test('workspace unbinding clears all Stockwire scan identifiers', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Unbind E2E ${Date.now()}` })).id;
  const device = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Bound Stagebox',
    kind: 'stagebox',
    stockwire_device_id: 'OLD-DEVICE-ID',
    attributes: {
      stockwire_asset_id: 'OLD-ASSET-ID',
      stockwire_asset_code: 'OLD-CODE',
      stockwire_asset_tag: 'OLD-TAG',
      stockwire_asset_serial: 'OLD-SERIAL',
      stockwire_asset_barcode: 'OLD-BARCODE',
      stockwire_asset_qr_code: 'OLD-QR',
      stockwire_asset_rfid: 'OLD-RFID',
      stockwire_asset_description: 'Old asset',
    },
  });

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/all gear|all utrustning/i).click();
  const row = page
    .getByTestId('workspace-table')
    .locator('tbody tr')
    .filter({ hasText: 'stagebox' })
    .first();
  await row.locator('td').nth(1).click();
  const assetPanel = page.getByTestId('stockwire-asset-panel');
  await expect(assetPanel).toContainText('OLD-RFID');

  await page.getByTestId('bind-unbind').click();
  await expect(page.getByTestId('bind-unbind')).toHaveCount(0);
  for (const code of ['OLD-CODE', 'OLD-TAG', 'OLD-SERIAL', 'OLD-BARCODE', 'OLD-QR', 'OLD-RFID']) {
    await expect(assetPanel).not.toContainText(code);
  }

  const response = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers });
  expect(response.status()).toBe(200);
  const updated = (await response.json()).devices.find((item) => item.id === device.id);
  expect(updated.stockwire_device_id).toBeNull();
  for (const key of [
    'stockwire_asset_id',
    'stockwire_asset_code',
    'stockwire_asset_tag',
    'stockwire_asset_serial',
    'stockwire_asset_barcode',
    'stockwire_asset_qr_code',
    'stockwire_asset_rfid',
    'stockwire_asset_description',
  ]) {
    expect(updated.attributes[key]).toBeNull();
  }
});

test('the crew view receives new gear live over the websocket, without a reload', async ({ page, request, context }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share live ${Date.now()}` })).id as string;
  // Seed a device so the crew view has content, then mint a read-only share token.
  await post(request, headers, `/jobs/${jobId}/devices`, { name: 'Stagebox A', device_type: 'stagebox' });
  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  expect(token).toBeTruthy();

  // Crew member opens the read-only view with only the share token (no session).
  const crew = await context.newPage();
  await crew.goto(`/jobs/${jobId}/view?token=${token}`);
  await expect(crew.getByTestId('share-device-list')).toBeVisible();
  await expect(crew.getByText('Stagebox A')).toBeVisible();
  // Wait until the crew socket is actually connected, so the next event is delivered live (the
  // websocket only broadcasts to currently-connected clients, so a post before connect would be missed).
  await expect(crew.locator('[data-socket]').first()).toHaveAttribute('data-socket', 'open');

  // The editor adds another device; the crew view should surface it live, not after a manual refresh.
  await post(request, headers, `/jobs/${jobId}/devices`, { name: 'Monitor Wedge', device_type: 'other' });
  await expect(crew.getByText('Monitor Wedge')).toBeVisible({ timeout: 20000 });
});

// Also issue #335: a stagebox gets labels from the workspace (the PDF itself is pinned down in
// api/tests/test_labels.py), and its QR link (?device=<id>) opens the crew list on that box alone.
test('the crew list shows only real gear, and a box label link shows that box alone', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share filter ${Date.now()}` })).id;
  // A channel list (and its channels) are structural, not gear — they must not appear in the crew list.
  const list = await post(request, headers, `/jobs/${jobId}/graph/lists`, { name: 'FOH' });
  await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'FOH List',
    kind: 'channel_list',
    attributes: { channel_list_id: list.id },
  });
  await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Ch 1',
    kind: 'channel',
    attributes: { list_id: list.id, channel_number: 1 },
  });
  // A real, placed piece of gear is what the crew should see.
  await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Lead Mic',
    kind: 'mic',
    canvas_x_cm: 200,
    canvas_y_cm: 200,
  });

  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  const listPanel = page.getByTestId('share-device-list');
  await expect(listPanel).toBeVisible();
  await expect(listPanel.getByText('Lead Mic')).toBeVisible();
  // Structural nodes are filtered out of the crew gear list.
  await expect(listPanel.getByText('FOH List')).toHaveCount(0);
  await expect(listPanel.getByText('Ch 1')).toHaveCount(0);

  // labels: the box is listed (nothing patched on it yet, so not picked by default)
  const box = await post(request, headers, `/jobs/${jobId}/devices`, {
    name: 'AR2412',
    device_type: 'analog_stagebox',
    ports: [{ id: 'in-xlr3', direction: 'in', connector: 'xlr3', count: 24 }],
  });
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('open-labels').click();
  const row = page.getByTestId('labels-box-row').filter({ hasText: 'AR2412' });
  await expect(row).toContainText('0 of 24');
  await expect(page.getByTestId('labels-download')).toBeDisabled();
  // two ways to print, as in stockwire-rental: a Brother QL over USB, or the PDF
  await expect(page.getByTestId('labels-target')).toContainText('System printer');
  await row.getByTestId('labels-box-pick').click();
  const made = page.waitForResponse((r) => r.url().includes('/labels/pdf'));
  await page.getByTestId('labels-download').click();
  const res = await made;
  expect(res.status()).toBe(200);
  expect(res.headers()['content-type']).toBe('application/pdf');
  await expect(page.getByTestId('labels-dialog')).toBeHidden();

  // the same labels straight to a Brother printer: the roll in the printer picks the roll here
  await plugInPrinter(page, { width: 29, length: 0 });
  await page.reload();
  await page.getByTestId('open-labels').click();
  await row.getByTestId('labels-box-pick').click();
  await expect(page.getByTestId('labels-print')).toBeDisabled();
  await page.getByTestId('labels-connect').click();
  await expect(page.getByTestId('labels-printer')).toContainText('Printer connected');
  await expect(page.getByTestId('labels-roll').getByRole('button', { name: '29 mm' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  // these labels need a continuous roll
  await changePrinter(page, { roll: { width: 29, length: 90 } });
  await page.getByTestId('labels-print').click();
  await expect(page.getByTestId('labels-error')).toContainText('continuous');
  expect(await takeLabels(page)).toEqual([]);
  // what the printer complains about is shown
  await changePrinter(page, { roll: { width: 62, length: 0 }, error: 0x10 });
  await page.getByTestId('labels-print').click();
  await expect(page.getByText(/The printer reports: /)).toBeVisible();
  await expect(page.getByTestId('labels-dialog')).toBeHidden();
  const labels = await takeLabels(page);
  expect(labels.length).toBe(1); // the box label; port strips are only for used sockets
  expect(hasBlack(labels[0])).toBe(true);

  // the box's QR link: that box alone, opened; "Show all" brings the rest back
  await page.goto(`/jobs/${jobId}/view?token=${token}&device=${box.id}`);
  await expect(page.getByTestId('share-box-filter')).toContainText('AR2412');
  await expect(listPanel.getByText('AR2412')).toBeVisible();
  await expect(listPanel.getByText('Lead Mic')).toHaveCount(0);
  await page.getByTestId('share-box-show-all').click();
  await expect(listPanel.getByText('Lead Mic')).toBeVisible();
  await expect(page.getByTestId('share-box-filter')).toHaveCount(0);
  await expect(page).not.toHaveURL(/device=/);
});

test('the crew map reuses the workspace canvas and opens a read-only inspector on tap', async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share map ${Date.now()}` })).id;
  // Place a single piece of gear at the centre of the (default) 1000x600 stage.
  await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Stage Mic',
    kind: 'mic',
    canvas_x_cm: 500,
    canvas_y_cm: 300,
  });

  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  await page.getByTestId('share-tab-map').click();

  // The map is the same Konva canvas the editor uses, with gear drawn on it.
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toBeVisible();
  await expect(canvas).toHaveAttribute('data-canvas-devices', '1');

  // Tap the device to open its read-only inspector. Click by a position relative to the canvas
  // surface (the standalone page can overflow horizontally, so viewport maths would miss).
  const zoom = Number(await canvas.getAttribute('data-zoom'));
  const [panX, panY] = (await canvas.getAttribute('data-pan'))!.split(',').map(Number);
  // 10 cm in from the corner: inside the microphone's 26 x 26 cm preset box, which a device with no
  // size of its own is now drawn at (it used to be the plain 60 x 30 box).
  const rx = panX + 500 * zoom + 10 * zoom;
  const ry = panY + 300 * zoom + 10 * zoom;
  await canvas.click({ position: { x: rx, y: ry } });

  const detail = page.getByTestId('share-map-detail');
  await expect(detail).toBeVisible();
  await expect(detail.getByTestId('inspector-name')).toHaveValue('Stage Mic');
  // Read-only: the edit-details affordance is not offered.
  await expect(detail.getByTestId('inspector-edit-details')).toHaveCount(0);
});

test('the crew device list opens the full read-only inspector', async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share list-inspect ${Date.now()}` })).id;
  const gear = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Stagebox A',
    kind: 'stagebox',
    attributes: {
      stockwire_asset_code: 'ASSET-INSPECTOR',
      stockwire_asset_tag: 'TAG-INSPECTOR',
    },
  });

  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);

  // The list tab is the default; each row has an "open" action that opens the full inspector.
  const listPanel = page.getByTestId('share-device-list');
  await expect(listPanel.getByText('Stagebox A')).toBeVisible();
  await listPanel.getByTestId(`share-device-inspect-${gear.id}`).click();

  // The dialog shows the same read-only inspector the map/patch tabs use (name editable=false).
  const dialog = page.getByTestId('inspector-name');
  await expect(dialog).toBeVisible();
  await expect(dialog).toHaveValue('Stagebox A');
  await expect(page.getByTestId('stockwire-asset-panel')).toBeVisible();
  await expect(page.getByTestId('stockwire-asset-panel')).toContainText('ASSET-INSPECTOR');
  await expect(page.getByTestId('stockwire-asset-panel')).toContainText('TAG-INSPECTOR');
  await expect(page.getByTestId('bind-open')).toHaveCount(0);
});

test('a crew share link can bind and unbind an asset only when the creator allows it', async ({
  page,
  request,
}) => {
  // the asset-binding switch is shown only while Stockwire is on
  await enableStockwire(request);
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Crew asset bind ${Date.now()}` })).id;
  const device = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Stagebox A',
    kind: 'stagebox',
  });

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('open-share').click();
  await page.getByTestId('share-create').click();
  await expect(page.getByTestId('share-qr')).toBeVisible();
  const readOnlyLink = await page.getByTestId('share-link').inputValue();
  const readOnlyToken = new URL(readOnlyLink).searchParams.get('token');
  const readOnlyView = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/mobile-view`, {
    params: { token: readOnlyToken },
  });
  expect((await readOnlyView.json()).can_bind_assets).toBe(false);

  const generatedLinkCanBind = async () => {
    const currentLink = await page.getByTestId('share-link').inputValue();
    if (!currentLink) return false;
    const token = new URL(currentLink).searchParams.get('token');
    if (!token) return false;
    const response = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/mobile-view`, {
      params: { token },
    });
    return response.ok() && (await response.json()).can_bind_assets === true;
  };

  await page.getByTestId('share-allow-asset-binding').click();
  // A setting change hides the shown link; the next one is made with the new setting.
  await expect(page.getByTestId('share-qr')).toHaveCount(0);
  await page.getByTestId('share-create').click();
  await expect.poll(generatedLinkCanBind).toBe(true);
  let link = await page.getByTestId('share-link').inputValue();
  expect(link).not.toBe(readOnlyLink);
  let token = new URL(link).searchParams.get('token');
  let view = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/mobile-view`, {
    params: { token },
  });
  expect((await view.json()).can_bind_assets).toBe(true);

  // The dialog remembers the per-job choice and mints a link with the same capability again.
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('share-qr')).toHaveCount(0);
  await page.getByTestId('open-share').click();
  await page.getByTestId('share-create').click();
  await expect.poll(generatedLinkCanBind).toBe(true);
  link = await page.getByTestId('share-link').inputValue();
  token = new URL(link).searchParams.get('token');
  view = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/mobile-view`, {
    params: { token },
  });
  expect((await view.json()).can_bind_assets).toBe(true);

  await page.goto(link);
  await expect(page.getByTestId('share-device-list')).toBeVisible();
  await page.getByTestId(`share-device-inspect-${device.id}`).click();
  const assetPanel = page.getByTestId('stockwire-asset-panel');
  const bindButton = assetPanel.getByTestId('bind-open');
  await expect(assetPanel).toBeVisible();
  await expect(bindButton).toBeVisible();
  await bindButton.click();
  await page.getByTestId('bind-code').fill('CREW-ASSET-1');
  await page.getByTestId('bind-confirm').click();
  await expect(page.getByTestId('bind-result')).toBeVisible();
  await page.getByTestId('bind-dismiss').click();
  await expect(page.getByTestId('stockwire-asset-panel')).toContainText('CREW-ASSET-1');

  await page.getByTestId('bind-unbind').click();
  await expect(page.getByTestId('bind-open')).toBeVisible();
});

test('the crew patch tab shows the full patch list, read-only', async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share patch ${Date.now()}` })).id;

  // Two real pieces of gear, patched together with an audio cable.
  const mic = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Lead Mic',
    kind: 'mic',
    stockwire_product_id: '77',
    ports: [{ id: 'out', direction: 'out', signal: 'audio', connector: 'XLR3' }],
  });
  const wedge = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Monitor Wedge',
    kind: 'speaker',
    stockwire_product_id: '88',
    ports: [{ id: 'in', direction: 'in', signal: 'audio', connector: 'XLR3' }],
  });
  await post(
    request,
    headers,
    `/jobs/${jobId}/graph/edges?force=true`,
    {
      signal: 'audio',
      src_device_id: mic.id,
      src_port: 'out',
      dst_device_id: wedge.id,
      dst_port: 'in',
      channels: 1,
      attributes: { patch_label: 'Stage Left', connector: 'XLR3' },
    },
  );

  await page.route('**/stockwire-assets**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.includes(mic.id)) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [{
            id: 'asset-77',
            product_id: '77',
            asset_tag: 'TAG-77',
            barcode: 'BAR-77',
            qr_code: 'QR-77',
            rfid: 'RFID-77',
          }],
        }),
      });
    } else {
      await route.fulfill({ status: 502, contentType: 'application/json', body: '{}' });
    }
  });

  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, {
    headers,
    params: { allow_asset_binding: true },
  });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);

  // The list detail and its inspector share the same graph snapshot as the patch tab.
  const micRow = page.getByTestId(`share-device-${mic.id}`);
  await micRow.click();
  await expect(micRow.getByTestId('share-patch-points')).toContainText('Stage Left');
  await micRow.getByTestId('share-detail-inspect').click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Lead Mic');
  await expect(page.getByTestId('inspector-connections')).toContainText('Stage Left');
  await page.keyboard.press('Escape');

  // The patch tab renders the full multi-domain patch table, read-only.
  await page.getByTestId('share-tab-patch').click();
  const table = page.getByTestId('patch-table');
  await expect(table).toBeVisible();
  // The connection is listed (from the mic, to the wedge).
  await expect(table.getByText('Lead Mic')).toBeVisible();
  await expect(table.getByText('Monitor Wedge')).toBeVisible();
  await expect(table.getByText('Stage Left')).toBeVisible();
  // Read-only: no per-row delete action is offered.
  await expect(table.getByRole('button', { name: /remove/i })).toHaveCount(0);

  // Tapping a device link selects it and opens its read-only inspector.
  await table.getByRole('button', { name: 'Lead Mic' }).click();
  const detail = page.getByTestId('share-patch-detail');
  await expect(detail).toBeVisible();
  await expect(detail.getByTestId('inspector-name')).toHaveValue('Lead Mic');
  // Read-only: the edit-details affordance is not offered.
  await expect(detail.getByTestId('inspector-edit-details')).toHaveCount(0);

  await detail.getByTestId('bind-open').click();
  await expect(page.getByTestId('bind-product-device')).toBeEnabled();
  await page.getByTestId('bind-product-device').click();
  const assetOption = page.getByRole('option').filter({ hasText: 'TAG-77' });
  await expect(assetOption).toContainText('BAR-77');
  await expect(assetOption).toContainText('QR-77');
  await expect(assetOption).toContainText('RFID-77');
  await assetOption.click();
  await page.getByTestId('bind-confirm').click();
  await expect(page.getByTestId('bind-result')).toContainText('BAR-77');
  await page.getByTestId('bind-dismiss').click();
  await expect(detail.getByTestId('stockwire-asset-panel')).toContainText('RFID-77');

  await table.getByRole('button', { name: 'Monitor Wedge' }).click();
  await expect(detail.getByTestId('inspector-name')).toHaveValue('Monitor Wedge');
  await detail.getByTestId('bind-open').click();
  await expect(page.locator('.ec-banner--danger')).toBeVisible();
  await page.getByTestId('bind-product-device').click();
  await expect(
    page.getByText(/No Stockwire assets found for this product|Inga Stockwire-enheter hittades för denna produkt/),
  ).toBeVisible();
  await expect(page.getByRole('option').filter({ hasText: 'TAG-77' })).toHaveCount(0);
});

test('a channel in the crew patch tab opens as its own device, not a mixer port', async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share channel ${Date.now()}` })).id;

  // A native channel node (not gear) and the mic feeding it.
  const list = await post(request, headers, `/jobs/${jobId}/graph/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `/jobs/${jobId}/graph/lists/${list.id}/channels`, {
    source_label: 'Ch 1',
  });
  const mic = await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Lead Mic',
    kind: 'mic',
    ports: [{ id: 'out', direction: 'out', signal: 'audio', connector: 'XLR3' }],
  });
  await post(
    request,
    headers,
    `/jobs/${jobId}/graph/edges?force=true`,
    {
      signal: 'audio',
      src_device_id: mic.id,
      src_port: 'out',
      dst_device_id: channel.id,
      dst_port: 'in',
      channels: 1,
    },
  );

  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);

  // The channel is filtered out of the gear list (it is not gear)...
  await expect(page.getByTestId('share-device-list').getByText('Ch 1')).toHaveCount(0);
  // ...but is a first-class row in the patch tab, so a crew member can trace it.
  await page.getByTestId('share-tab-patch').click();
  const table = page.getByTestId('patch-table');
  await expect(table).toBeVisible();
  await expect(table.getByText('Ch 1')).toBeVisible();

  // Tapping the channel opens its own device inspector (read-only), proving channels
  // behave as devices here rather than as ports nested under a mixer.
  await table.getByRole('button', { name: 'Ch 1' }).click();
  const detail = page.getByTestId('share-patch-detail');
  await expect(detail).toBeVisible();
  await expect(detail.getByTestId('inspector-name')).toHaveValue('Ch 1');
  await expect(detail.getByTestId('inspector-edit-details')).toHaveCount(0);
});

test('a crew share link carries its creator locale and renders the UI in that language', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share locale ${Date.now()}` })).id;

  // Mint the share link with the creator's locale embedded in the token.
  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, {
    headers,
    params: { locale: 'sv' },
  });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);

  // The view applies the link's locale before it renders: the document language flips to Swedish.
  await expect
    .poll(async () => page.evaluate(() => document.documentElement.lang))
    .toBe('sv');
  // And a localised string is actually shown (not just the lang attribute).
  await expect(page.getByText('Skrivskyddad')).toBeVisible();
});

test('the crew view has read-only sound, lights and video sheets that update live', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Crew sheets ${Date.now()}` })).id;
  const list = await post(request, headers, `/jobs/${jobId}/channel-lists`, { name: 'FOH' });
  await post(request, headers, `/jobs/${jobId}/channel-lists/${list.id}/channels`, { channel_number: 1, source_label: 'Kick' });
  await post(request, headers, `/jobs/${jobId}/channel-lists/${list.id}/outputs`, { name: 'IEM', mode: 'stereo' });
  await post(request, headers, `/jobs/${jobId}/fixtures`, { device_name: 'Wash 1', universe: 2, dmx_address: 17 });
  await post(request, headers, `/jobs/${jobId}/graph/video-lists`, { name: 'Screens' });
  const { token } = await (await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers })).json();

  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  await page.getByTestId('share-tab-sound').click();
  await expect(page.getByTestId('crew-inputs').getByText('Kick')).toBeVisible();
  await page.getByTestId('crew-sound-tab-buses').click();
  await expect(page.getByTestId('crew-buses').getByText('IEM')).toBeVisible();
  await page.getByTestId('share-tab-lights').click();
  const row = page.getByTestId('crew-universe').getByText('Wash 1');
  await expect(row).toBeVisible();
  await expect(page.getByTestId('crew-lights')).toContainText('Universe 2');
  await page.getByTestId('share-tab-video').click();
  await expect(page.getByTestId('crew-video')).toContainText('Screens');

  // a change made in the editor reaches the open crew view without a reload
  await post(request, headers, `/jobs/${jobId}/fixtures`, { device_name: 'Spot 9', universe: 2, dmx_address: 40 });
  await page.getByTestId('share-tab-lights').click();
  await expect(page.getByTestId('crew-universe').getByText('Spot 9')).toBeVisible();
  // read-only: no editing controls
  await expect(page.getByTestId('crew-lights').getByRole('button')).toHaveCount(0);
});

test('a stale user session in the browser does not bounce the crew view to login', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share E2E ${Date.now()}` })).id;
  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();

  // Leave an expired access token behind and drop the refresh cookie, as on a device whose
  // session lapsed. The startup refresh then fails; that used to redirect to /login once.
  await page.evaluate(() => {
    const b64 = (o: object) => btoa(JSON.stringify(o)).replace(/=+$/, '');
    localStorage.setItem('sw_access_token', `${b64({ alg: 'none' })}.${b64({ exp: 1 })}.x`);
  });
  await page.context().clearCookies();

  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  await expect(page.getByTestId('share-device-list')).toBeVisible();
  await expect(page).not.toHaveURL(/login/);
});

// The lifetime is read straight from the token (a JWT) so the spec checks what the crew link
// really carries, not just what the field shows.
function tokenClaims(link: string): { iat: number; exp?: number } {
  const token = decodeURIComponent(link.split('token=')[1]);
  return JSON.parse(Buffer.from(token.split('.')[1], 'base64url').toString());
}

test('the share dialog sets how long the link lives, and 0 means it never expires', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share E2E ${Date.now()}` })).id;

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('open-share').click();
  await page.getByTestId('share-create').click();
  await expect(page.getByTestId('share-qr')).toBeVisible();
  const field = page.getByTestId('share-lifetime');
  // The hint spells out what 0 means.
  await expect(page.getByText('0 means it never expires.')).toBeVisible();

  // Empty = the server default (a link with an expiry).
  const first = tokenClaims(await page.getByTestId('share-link').inputValue());
  expect(first.exp).toBeTruthy();

  // 2 hours: a new link is minted with exactly that lifetime.
  const before = await page.getByTestId('share-link').inputValue();
  await field.fill('2');
  await expect(page.getByTestId('share-link')).toHaveCount(0);
  await page.getByTestId('share-create').click();
  await expect(page.getByTestId('share-link')).not.toHaveValue(before);
  await expect(page.getByTestId('share-qr')).toBeVisible();
  const two = tokenClaims(await page.getByTestId('share-link').inputValue());
  expect(two.exp! - two.iat).toBe(2 * 3600);

  // 0: never expires, and the dialog warns about it.
  const withExpiry = await page.getByTestId('share-link').inputValue();
  await field.fill('0');
  await expect(page.getByTestId('share-link')).toHaveCount(0);
  await page.getByTestId('share-create').click();
  await expect(page.getByTestId('share-link')).not.toHaveValue(withExpiry);
  await expect(page.getByTestId('share-lifetime-never')).toBeVisible();
  const never = tokenClaims(await page.getByTestId('share-link').inputValue());
  expect(never.exp).toBeUndefined();

  // Out of range: explained, and no link can be made.
  await field.fill('9999');
  await expect(page.getByText('Enter 0 to 720 hours, or leave empty.')).toBeVisible();
  await expect(page.getByTestId('share-create')).toBeDisabled();
});

test('a share link can be revoked from the dialog and then stops working', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Revoke E2E ${Date.now()}` })).id;

  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('open-share').click();
  // Opening the dialog makes no link.
  await expect(page.getByTestId('share-links-empty')).toBeVisible();
  await page.getByTestId('share-create').click();
  await expect(page.getByTestId('share-qr')).toBeVisible();
  const link = await page.getByTestId('share-link').inputValue();
  const token = new URL(link).searchParams.get('token');
  const view = () =>
    request.get(`${API_BASE}/api/v1/jobs/${jobId}/mobile-view`, { params: { token: token! } });
  expect((await view()).status()).toBe(200);

  const rows = page.getByTestId('share-links').locator('.q-item');
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('Made by you');
  await rows.first().getByRole('button', { name: 'Revoke' }).click();
  await expect(page.getByTestId('share-links-empty')).toBeVisible();
  await expect(page.getByTestId('share-qr')).toHaveCount(0);
  expect((await view()).status()).toBe(401);

  // Revoke all also stops links, after a confirm.
  await page.getByTestId('share-create').click();
  await expect(page.getByTestId('share-qr')).toBeVisible();
  const second = new URL(await page.getByTestId('share-link').inputValue()).searchParams.get('token');
  // the new link is in the list, so the empty text below can only come from the revoke
  await expect(rows).toHaveCount(1);
  await page.getByTestId('share-revoke-all').click();
  await page.getByTestId('share-revoke-all-ok').getByRole('button').last().click();
  await expect(page.getByTestId('share-links-empty')).toBeVisible();
  const after = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/mobile-view`, {
    params: { token: second! },
  });
  expect(after.status()).toBe(401);
});

test('the crew map follows the stage frame when the venue is resized while it is open', async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share frame ${Date.now()}` })).id;
  // the crew map only exists once something is placed on it
  await post(request, headers, `/jobs/${jobId}/graph/devices`, {
    domain: 'audio',
    name: 'Stage Mic',
    kind: 'mic',
    canvas_x_cm: 500,
    canvas_y_cm: 300,
  });
  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  await page.getByTestId('share-tab-map').click();
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toBeVisible();
  const before = Number(await canvas.getAttribute('data-zoom'));
  // events only reach a connected socket: wait for the crew socket before the venue changes
  await expect(page.locator('[data-socket]').first()).toHaveAttribute('data-socket', 'open');

  // someone makes the venue three times as wide: the map is fitted to the new frame, with no reload
  const patched = await request.patch(`${API_BASE}/api/v1/jobs/${jobId}`, {
    headers,
    data: { venue_width_cm: 6000 },
  });
  expect(patched.status(), await patched.text()).toBeLessThan(300);
  await expect.poll(async () => Number(await canvas.getAttribute('data-zoom'))).toBeLessThan(before * 0.8);
});

// Issue #262: the crew map is a fitted, pannable viewport. Gear left of / above the venue and gear
// past its far corner are both on screen after the initial fit, and pan / zoom / fit work.
test('the crew map fits gear at negative coordinates and far corners, and pans, zooms and refits', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  // phone-sized from here on (the login helper looks for the account button, hidden on a phone)
  await page.setViewportSize({ width: 390, height: 844 });
  const jobId = (await post(request, headers, '/jobs', { title: `Share bounds ${Date.now()}` })).id;
  const patched = await request.patch(`${API_BASE}/api/v1/jobs/${jobId}`, {
    headers,
    data: { venue_width_cm: 2000, venue_height_cm: 1500, stage_x_cm: 500, stage_y_cm: 100 },
  });
  expect(patched.status(), await patched.text()).toBeLessThan(300);
  // stage-relative: (-900, -300) is venue (-400, -200); (1800, 1700) is venue (2300, 1800)
  const spots = { 'Tech Closet': [-900, -300], 'Far Rack': [1800, 1700] } as const;
  for (const [name, [x, y]] of Object.entries(spots)) {
    await post(request, headers, `/jobs/${jobId}/graph/devices`, {
      domain: 'audio',
      name,
      kind: 'mixer',
      canvas_x_cm: x,
      canvas_y_cm: y,
    });
  }
  const { token } = await (await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers })).json();
  await page.goto(`/jobs/${jobId}/view?token=${token}`);
  await page.getByTestId('share-tab-map').click();
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toHaveAttribute('data-canvas-devices', '2');

  const view = async () => {
    const zoom = Number(await canvas.getAttribute('data-zoom'));
    const [ox, oy] = (await canvas.getAttribute('data-offset'))!.split(',').map(Number);
    return { zoom, ox, oy };
  };
  // a point just inside a device's top-left corner, in canvas px (stage offset 500, 100 in the venue)
  const spot = (v: { zoom: number; ox: number; oy: number }, [x, y]: readonly [number, number]) => ({
    x: v.ox + (500 + x) * v.zoom + 3,
    y: v.oy + (100 + y) * v.zoom + 3,
  });
  await expect.poll(async () => (await view()).zoom).toBeGreaterThan(0);
  const fitted = await view();
  const box = (await canvas.boundingBox())!;
  for (const at of Object.values(spots)) {
    const p = spot(fitted, at);
    expect(p.x).toBeGreaterThan(0);
    expect(p.y).toBeGreaterThan(0);
    expect(p.x).toBeLessThan(box.width);
    expect(p.y).toBeLessThan(box.height);
  }
  // both corners are tappable straight away: the far one opens its inspector
  await canvas.click({ position: spot(fitted, spots['Far Rack']) });
  await expect(page.getByTestId('share-map-detail').getByTestId('inspector-name')).toHaveValue('Far Rack');

  // drag pans the view (mouse here; Konva handles one-finger touch drags the same way). Measured
  // again: the tap above may have scrolled the page to show the inspector.
  await canvas.scrollIntoViewIfNeeded();
  const here = (await canvas.boundingBox())!;
  await page.mouse.move(here.x + here.width / 2, here.y + here.height / 2);
  await page.mouse.down();
  await page.mouse.move(here.x + here.width / 2 - 60, here.y + here.height / 2 - 40, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => (await view()).ox).not.toBe(fitted.ox);

  // ctrl + wheel (a trackpad pinch) zooms about the pointer
  await page.keyboard.down('Control');
  await page.mouse.wheel(0, -120);
  await page.keyboard.up('Control');
  await expect.poll(async () => (await view()).zoom).toBeGreaterThan(fitted.zoom);

  // the fit button brings back the fitted view
  await page.getByTestId('tool-fit').click();
  await expect.poll(async () => (await view()).zoom).toBeCloseTo(fitted.zoom, 3);
  const refit = await view();
  expect(Math.abs(refit.ox - fitted.ox)).toBeLessThanOrEqual(1);
  expect(Math.abs(refit.oy - fitted.oy)).toBeLessThanOrEqual(1);
});

// Issue #262: preset plot elements render on the crew map, a device drawn through its element is
// not drawn again as a bare box (a tap on the element opens it), and cables are the routed ones.
test('the crew map draws preset elements and routed cables like the editor', async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const jobId = (await post(request, headers, '/jobs', { title: `Share presets ${Date.now()}` })).id;
  const job = `/jobs/${jobId}`;
  const box = await post(request, headers, `${job}/devices`, { name: 'Stagebox', device_type: 'analog_stagebox' });
  const desk = await post(request, headers, `${job}/devices`, { name: 'Desk', device_type: 'mixer' });
  const list = await post(request, headers, `${job}/channel-lists`, { name: 'FOH' });
  const ch = await post(request, headers, `${job}/channel-lists/${list.id}/channels`, { channel_number: 1, source_label: 'Vox' });
  for (const [position, dev, type] of [[0, box, 'analog_stagebox'], [1, desk, 'mixer']] as const) {
    await post(request, headers, `${job}/channels/${ch.id}/patch-points`, {
      position,
      point_type: type,
      device_id: dev.id,
      connector: position === 0 ? 'XLR' : 'Dante',
    });
  }
  const el = (data: object) => post(request, headers, `${job}/plot-elements`, { width_cm: 40, height_cm: 40, ...data });
  await el({ element_type: 'stagebox', position_x: 100, position_y: 100, linked_device_id: box.id });
  await el({ element_type: 'mixer', position_x: 800, position_y: 500, linked_device_id: desk.id });
  // a built-in preset with no linked device (was invisible in the crew view)
  await el({ element_type: 'other', preset_id: 'drum_kit', label: 'Drums', position_x: 400, position_y: 200, width_cm: 120, height_cm: 100 });
  // a cableway along the back of the stage, so the run is routed over it
  const plan = { cableways: [{ id: 'w1', points: [[100, 50], [800, 50]] }], routes: {}, settings: {} };
  const patched = await request.patch(`${API_BASE}/api/v1${job}`, { headers, data: { cable_plan: plan } });
  expect(patched.status(), await patched.text()).toBeLessThan(300);

  const { token } = await (await request.post(`${API_BASE}/api/v1${job}/share`, { headers })).json();
  await page.goto(`${job}/view?token=${token}`);
  await page.getByTestId('share-tab-map').click();
  const canvas = page.getByTestId('workspace-canvas');
  // the three elements, and not the two devices they stand for as bare boxes of their own
  await expect(canvas).toHaveAttribute('data-canvas-devices', '3');
  await expect.poll(async () => Number(await canvas.getAttribute('data-preset-icons'))).toBeGreaterThanOrEqual(3);
  // routed cables are drawn; straight signal lines are not
  await expect.poll(async () => Number(await canvas.getAttribute('data-cables'))).toBeGreaterThanOrEqual(1);
  await expect(canvas).toHaveAttribute('data-links', '0');

  // tapping the stagebox element opens the stagebox (no venue: the stage sits at the origin)
  const zoom = Number(await canvas.getAttribute('data-zoom'));
  const [ox, oy] = (await canvas.getAttribute('data-offset'))!.split(',').map(Number);
  await canvas.click({ position: { x: ox + 120 * zoom, y: oy + 120 * zoom } });
  await expect(page.getByTestId('share-map-detail').getByTestId('inspector-name')).toHaveValue('Stagebox');
});
