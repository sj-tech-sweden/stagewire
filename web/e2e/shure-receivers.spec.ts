import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Shure wireless receivers (issue #198) are edited from the consolidated channel dialog. These
// specs mirror wwb/mic-plan: seed a job, a channel list and a wireless channel through the graph
// API, then drive the dialog's Shure fields. The routing is asserted through GET /shure-routing,
// which also carries the graph-resolved receiver-output -> mixer-strip edges (backfill).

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

type Routing = {
  receivers: Array<{ device_id: string; name: string; model: string; ip: string; channel_count: number }>;
  channels: Array<{
    channel_id: string;
    channel_number: number;
    receiver_id: string;
    receiver_channel: number;
    name_mode: string;
    static_label: string;
    path_edge_ids: string[];
    resolved: boolean;
  }>;
};

// Holds a Playwright-intercepted job socket so a test can inject a server->page frame
// Structural type only.
type InjectableSocket = { send: (message: string) => void } | null;

async function getRouting(
  request: APIRequestContext,
  headers: Record<string, string>,
  jobId: string,
  listId: string,
): Promise<Routing> {
  const res = await request.get(
    `${API_BASE}/api/v1/jobs/${jobId}/graph/lists/${listId}/shure-routing`,
    { headers },
  );
  expect(res.status()).toBeLessThan(300);
  return (await res.json()) as Routing;
}

async function seed(request: APIRequestContext, headers: Record<string, string>) {
  const job = await post(request, headers, '/jobs', { title: `Shure E2E ${Date.now()}` });
  const list = await post(request, headers, `/jobs/${job.id}/graph/lists`, { name: 'FOH' });
  const channel = await post(request, headers, `/jobs/${job.id}/graph/lists/${list.id}/channels`, {
    channel_number: 1,
    source_label: 'Vox 1',
    input_type: 'wireless',
  });
  return {
    jobId: job.id as string,
    listId: list.id as string,
    channelId: channel.id as string,
  };
}

async function addReceiver(
  request: APIRequestContext,
  headers: Record<string, string>,
  jobId: string,
  listId: string,
  name: string,
) {
  return post(request, headers, `/jobs/${jobId}/graph/lists/${listId}/shure/receivers`, {
    name,
    model: 'ULXD4Q',
    ip: '192.168.10.50',
    rf_band: 'G50',
    channel_count: 2,
    dante: false,
    encryption: false,
  });
}

// A receiver bound through the dialog is written by POST /shure/connect, which runs backfill so
// the derived channel_sources edge exists. Poll until both the binding and that edge are visible.
async function waitForBoundChannel(
  request: APIRequestContext,
  headers: Record<string, string>,
  jobId: string,
  listId: string,
  channelId: string,
  receiverId?: string,
) {
  await expect
    .poll(
      async () => {
        const routing = await getRouting(request, headers, jobId, listId);
        const ch = routing.channels.find((c) => c.channel_id === channelId);
        return !!(
          ch &&
          ch.receiver_id &&
          (!receiverId || ch.receiver_id === receiverId) &&
          ch.path_edge_ids.length > 0
        );
      },
      { timeout: 20_000 },
    )
    .toBe(true);
  const routing = await getRouting(request, headers, jobId, listId);
  return { routing, channel: routing.channels.find((c) => c.channel_id === channelId)! };
}

test('binds a Shure receiver and sets a static CHAN_NAME on a phone viewport', async ({
  page,
  request,
}) => {
  // The whole flow runs at a 375x800 phone viewport: the dialog maximizes (§10) and its content
  // scrolls, and every Shure field must stay reachable by tap. Sign in FIRST at the default
  // desktop size: the app header hides the email-labelled user menu below `gt-xs`, so login()
  // can never find its "signed in" marker on a phone viewport.
  await login(page);
  await page.setViewportSize({ width: 375, height: 800 });
  const headers = await authedHeaders(page);
  const { jobId, listId, channelId } = await seed(request, headers);
  const receiver = await addReceiver(request, headers, jobId, listId, 'Shure Rack A');

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await expect(page.getByTestId('channel-cards')).toBeVisible();

  await page.getByTestId('channel-edit-open').first().click();
  await expect(page.getByTestId('channel-edit-dialog')).toBeVisible();

  const receiverSelect = page.getByTestId('shure-receiver');
  await receiverSelect.scrollIntoViewIfNeeded();
  await receiverSelect.click();
  await page.getByRole('option', { name: /Shure Rack A/ }).click();

  await page.getByTestId('shure-receiver-channel-1').click();

  const modeSelect = page.getByTestId('shure-name-mode');
  await modeSelect.scrollIntoViewIfNeeded();
  await modeSelect.click();
  // Pick by label, not a global nth(): the dialog now has several selects (presets,
  // Stockwire) whose options would otherwise shift the index.
  await page.getByRole('option', { name: 'Static patch label' }).click();

  const labelInput = page.getByTestId('shure-static-label');
  await labelInput.scrollIntoViewIfNeeded();
  await labelInput.fill('HH 1');

  await page.getByTestId('channel-edit-save').click();

  const { channel } = await waitForBoundChannel(
    request,
    headers,
    jobId,
    listId,
    channelId,
    receiver.id as string,
  );
  expect(channel.receiver_channel).toBe(1);
  expect(channel.name_mode).toBe('static_patch');
  expect(channel.static_label).toBe('HH 1');
  expect(channel.resolved).toBe(true);
  expect(channel.path_edge_ids.length).toBeGreaterThan(0);

  // The same read-only receiver hint is rendered on the phone card, with no sideways scrolling.
  await page.reload();
  await expect(page.getByTestId('channel-cards')).toBeVisible();
  const hint = page.getByTestId('shure-receiver-hint-1');
  await expect(hint).toBeVisible();
  await expect(hint).toContainText('Shure Rack A');
  await expect(hint).toContainText('ch 1');
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
});

test('a receiver can be added from the channel dialog and bound to the channel', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, channelId } = await seed(request, headers);

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await expect(page.getByTestId('channel-table')).toBeVisible();

  await page.getByTestId('channel-edit-open').first().click();
  await expect(page.getByTestId('channel-edit-dialog')).toBeVisible();

  // Create the receiver through the inline "Add receiver" dialog instead of the API.
  await page.getByTestId('shure-receiver-add').click();
  await expect(page.getByTestId('shure-receiver-dialog')).toBeVisible();
  await page.getByTestId('shure-receiver-name').fill('Rack B');
  await page.getByTestId('shure-receiver-model').fill('ULXD4Q');
  await page.getByTestId('shure-receiver-ip').fill('192.168.10.51');
  await page.getByTestId('shure-receiver-band').fill('G50');
  await page.getByTestId('shure-receiver-count').fill('2');
  await page.getByTestId('shure-receiver-save').click();
  await expect(page.getByTestId('shure-receiver-dialog')).toBeHidden();

  // The new receiver is selected locally (and slot 1 pre-filled); fill() waits until the slot
  // input is enabled, i.e. until a receiver id is chosen.
  await page.getByTestId('shure-receiver-channel-1').click();
  await page.getByTestId('shure-name-mode').click();
  await page.getByRole('option', { name: 'Static patch label' }).click();
  await page.getByTestId('shure-static-label').fill('BP 2');
  await page.getByTestId('channel-edit-save').click();

  const { routing, channel } = await waitForBoundChannel(
    request,
    headers,
    jobId,
    listId,
    channelId,
  );
  expect(routing.receivers.some((r) => r.device_id === channel.receiver_id && r.name === 'Rack B')).toBe(true);
  expect(channel.receiver_channel).toBe(1);
  expect(channel.name_mode).toBe('static_patch');
  expect(channel.static_label).toBe('BP 2');
  expect(channel.path_edge_ids.length).toBeGreaterThan(0);
});

// Phase 3 (issue #198): stand in for a Link utility that answers a Shure LAN discovery
// probe. There is no stored-results GET for Shure, so the UI relies entirely on the
// `shure.discovery.result` observer event (mirrors video-setup.spec.ts' FakeLink).
// Like a protocol-27 Link it sends `shure.discover.progress` first and echoes what it scanned;
// a single typed IP only "finds" a device at that IP (the manual-add Check). With `hold`, the
// result waits for `window.__releaseShure()`, so a test can look at the progress first.
// `window.__shureRanges` records the range text each request carried.
async function fakeShureLink(page: Page, token: string, devices: object[], hold = false) {
  await page.evaluate(
    ({ url, token, devices, hold }) => {
      const w = window as unknown as {
        __shureWs?: WebSocket;
        __shureRanges?: string[];
        __releaseShure?: () => void;
      };
      const ws = new WebSocket(
        `${url}/api/v1/ws/sync-utilities?token=${encodeURIComponent(token)}`,
      );
      w.__shureWs = ws;
      w.__shureRanges = [];
      ws.onmessage = (event) => {
        const message = JSON.parse(event.data);
        if (message.type !== 'shure.discover') return;
        const requestId = message.payload.request_id;
        const ranges = String(message.payload.ranges || '');
        w.__shureRanges!.push(ranges);
        const labels = ranges ? [ranges] : ['192.168.1.0/24'];
        const total = ranges && !ranges.includes('/') && !ranges.includes('-') ? 1 : 254;
        const found = (devices as { ip: string }[]).filter(
          (d) => total === 254 || d.ip === ranges,
        );
        const send = (type: string, payload: object) =>
          ws.send(JSON.stringify({ type, payload: { request_id: requestId, kind: 'shure', ...payload } }));
        send('shure.discover.progress', { ranges: labels, scanned: Math.floor(total / 2), total, found: 0 });
        const finish = () =>
          send('shure.discover.result', { devices: found, ranges: labels, scanned: total, total });
        if (hold) w.__releaseShure = finish;
        else finish();
      };
    },
    { url: API_BASE.replace(/^http/, 'ws'), token, devices, hold },
  );
  // Wait until the fake Link is actually registered, otherwise a fast discover request
  // is published into an empty utility room and the result never comes back.
  await page.waitForFunction(
    () => (window as unknown as { __shureWs?: WebSocket }).__shureWs?.readyState === WebSocket.OPEN,
  );
}

const DISCOVERED = [
  {
    identifier: '192.168.1.77',
    ip: '192.168.1.77',
    model: 'ULXD4Q',
    rf_band: 'G50',
    firmware: '1.2.3',
    channel_count: 4,
  },
];

test('a discovered Shure receiver can be added in one tap from the channel dialog', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const utility = await post(request, headers, '/sync/utilities', {
    name: `Shure link ${Date.now()}`,
  });
  const { jobId, listId } = await seed(request, headers);

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await fakeShureLink(page, utility.token, DISCOVERED);
  await expect(page.getByTestId('channel-table')).toBeVisible();
  await page.getByTestId('channel-edit-open').first().click();
  await expect(page.getByTestId('channel-edit-dialog')).toBeVisible();
  await page.getByTestId('shure-receiver-add').click();
  await expect(page.getByTestId('shure-receiver-dialog')).toBeVisible();

  // This dialog has no utility prop, so choose the Link utility to scan through.
  await page.getByTestId('shure-discovery-utility').click();
  await page.getByRole('option', { name: new RegExp(utility.name) }).click();
  await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes('/sync/shure/discover') && r.request().method() === 'POST',
    ),
    page.getByTestId('shure-discovery-scan').click(),
  ]);
  const row = page.getByTestId('shure-discovery-192.168.1.77');
  await expect(row).toBeVisible();
  await expect(row).toContainText('ULXD4Q');
  await expect(row).toContainText('G50');
  await expect(row).toContainText('4 ch');

  await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes('/shure/receivers') && r.request().method() === 'POST',
    ),
    page.getByTestId('shure-discovery-add-192.168.1.77').click(),
  ]);
  await expect(page.getByTestId('shure-receiver-dialog')).toBeHidden();

  const routing = await getRouting(request, headers, jobId, listId);
  expect(
    routing.receivers.some(
      (r) => r.model === 'ULXD4Q' && r.name.includes('192.168.1.77') && r.channel_count === 4,
    ),
  ).toBe(true);

  // Reopening the dialog keeps the scan results and marks the unit as already added.
  await page.getByTestId('shure-receiver-add').click();
  await expect(page.getByTestId('shure-discovery-added-192.168.1.77')).toBeVisible();
  await page.evaluate(() => (window as unknown as { __shureWs?: WebSocket }).__shureWs?.close());
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});

test('the Shure settings scan shows the range and progress, and finds receivers on the Link LAN', async ({
  page,
  request,
}) => {
  // Covers: an empty range scans the Link's own network; a typed range is sent to the Link;
  // while scanning, the range and "x of y addresses" progress show; afterwards a summary says
  // what was scanned; the results list the receiver.
  await login(page);
  const headers = await authedHeaders(page);
  const utility = await post(request, headers, '/sync/utilities', {
    name: `Shure settings link ${Date.now()}`,
  });

  await page.goto('/sync-utilities');
  await fakeShureLink(page, utility.token, DISCOVERED, true);
  await page.getByTestId(`sync-utility-menu-${utility.id}`).click();
  await page.getByTestId(`sync-settings-${utility.id}`).click();
  // Audio is the default section, so the Shure discovery panel is visible there.
  await expect(page.getByTestId('shure-discovery-panel')).toBeVisible();
  await page.getByTestId('shure-discovery-ranges').fill('192.168.1.0/24');
  await page.getByTestId('shure-discovery-scan').click();
  const progress = page.getByTestId('shure-discovery-progress');
  await expect(progress).toContainText('192.168.1.0/24');
  await expect(progress).toContainText('127 of 254');
  expect(
    await page.evaluate(() => (window as unknown as { __shureRanges: string[] }).__shureRanges),
  ).toEqual(['192.168.1.0/24']);
  await page.evaluate(() => (window as unknown as { __releaseShure: () => void }).__releaseShure());
  await expect(page.getByTestId('shure-discovery-192.168.1.77')).toBeVisible();
  await expect(page.getByTestId('shure-discovery-192.168.1.77')).toContainText('ULXD4Q');
  await expect(progress).toBeHidden();
  await expect(page.getByTestId('shure-discovery-summary')).toContainText('192.168.1.0/24 (254');
  // Without a job there is nowhere to add a receiver, so no manual form here.
  await expect(page.getByTestId('shure-manual-toggle')).toHaveCount(0);
  await page.evaluate(() => (window as unknown as { __shureWs?: WebSocket }).__shureWs?.close());
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});

test('a receiver the scan does not find can be added by hand from the job Link settings', async ({
  page,
  request,
}) => {
  // Covers: the manual form in the job's Link settings; Check scans only that IP through the
  // Link and fills in the model, band and channel count it reports; an IP where nothing answers
  // says so but still allows the add; Add creates the receiver on the list.
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const utility = await post(request, headers, '/sync/utilities', {
    name: `Shure manual link ${Date.now()}`,
  });
  const { jobId, listId } = await seed(request, headers);
  await post(request, headers, '/sync/assignments', {
    utility_id: utility.id,
    job_id: jobId,
    list_id: listId,
  });

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await fakeShureLink(page, utility.token, DISCOVERED);
  await page.getByTestId('console-tab-profile').waitFor();
  await page.getByTestId('console-tab-sync').click();
  await page.getByTestId('console-sync-utility').click();
  await page.getByRole('option', { name: utility.name }).click();
  await page.getByTestId(`console-sync-settings-${utility.id}`).click();
  await expect(page.getByTestId('shure-discovery-panel')).toBeVisible();

  await page.getByTestId('shure-manual-toggle').click();
  const ip = page.getByTestId('shure-manual-ip');
  // Nothing answers at this IP: said so, and the form stays usable.
  await ip.fill('10.20.30.40');
  await page.getByTestId('shure-manual-check').click();
  await expect(page.getByTestId('shure-manual-check-result')).toContainText('No receiver answered at 10.20.30.40');
  // The receiver answers at its own IP: model, band and channel count are filled in.
  await ip.fill('192.168.1.77');
  await page.getByTestId('shure-manual-check').click();
  await expect(page.getByTestId('shure-manual-check-result')).toContainText('Found ULXD4Q at 192.168.1.77');
  await expect(page.getByTestId('shure-manual-model')).toHaveValue('ULXD4Q');
  await expect(page.getByTestId('shure-manual-band')).toHaveValue('G50');
  await expect(page.getByTestId('shure-manual-count')).toHaveValue('4');
  expect(
    await page.evaluate(() => (window as unknown as { __shureRanges: string[] }).__shureRanges),
  ).toEqual(['10.20.30.40', '192.168.1.77']);

  await page.getByTestId('shure-manual-name').fill('Rack C');
  await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes('/shure/receivers') && r.request().method() === 'POST',
    ),
    page.getByTestId('shure-manual-add').click(),
  ]);
  await expect(page.getByTestId('shure-manual-form')).toBeHidden();
  const routing = await getRouting(request, headers, jobId, listId);
  expect(
    routing.receivers.some(
      (r) => r.name === 'Rack C' && r.ip === '192.168.1.77' && r.model === 'ULXD4Q' && r.channel_count === 4,
    ),
  ).toBe(true);
  await expect(page.getByTestId('shure-discovery-added-192.168.1.77')).toBeVisible();
  await page.evaluate(() => (window as unknown as { __shureWs?: WebSocket }).__shureWs?.close());
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});

// Phase 6 (issue #198): wireless_receiver is a first-class device type. Creating one from
// the Device Editor must produce a VALID Shure row (attributes.shure + out{n}/rf{n} ports),
// not a half-valid generic device.
test('a wireless receiver can be created from the Device Editor as a valid Shure row', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId } = await seed(request, headers);

  await page.goto(`/jobs/${jobId}/workspace?view=devices`);
  await page.getByTestId('new-device').click();
  await page.getByTestId('device-name').fill('Rack from devices');
  await page.getByTestId('device-type').click();
  await page.locator('.q-menu .q-item', { hasText: /^Wireless receiver$/ }).click();
  await expect(page.getByTestId('shure-receiver-device')).toBeVisible();
  await page.getByTestId('shure-device-model').fill('ULXD4Q');
  await page.getByTestId('shure-device-ip').fill('192.168.20.50');
  await page.getByTestId('shure-device-band').fill('G50');
  await page.getByTestId('shure-device-count').fill('4');
  await page.getByTestId('device-save').click();

  await expect
    .poll(async () => {
      const graph = (await (
        await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })
      ).json());
      const rx = (graph.devices || []).find((d) => d.name === 'Rack from devices');
      return rx?.attributes?.shure?.model;
    })
    .toBe('ULXD4Q');

  const graph = (await (
    await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })
  ).json());
  const rx = graph.devices.find((d) => d.name === 'Rack from devices');
  expect(rx.kind).toBe('wireless_receiver');
  expect(rx.attributes.shure.channel_count).toBe(4);
  expect(rx.attributes.shure.ip).toBe('192.168.20.50');
  expect(rx.ports.map((p) => p.id)).toContain('out4');
  expect(rx.ports.map((p) => p.id)).toContain('rf4');
});

// Phase 7 (issue #198): the slot button row shows which channels already occupy each
// receiver slot and defaults a new binding to the next free one.
test('receiver slot buttons show occupancy and default to the next free slot', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, channelId } = await seed(request, headers);
  const receiver = await addReceiver(request, headers, jobId, listId, 'Rack A');
  const ch2 = await post(
    request,
    headers,
    `/jobs/${jobId}/graph/lists/${listId}/channels`,
    { channel_number: 2, source_label: 'Vox 2', input_type: 'wireless' },
  );
  // Slot 1 is already taken by the first channel.
  await post(request, headers, `/jobs/${jobId}/graph/lists/${listId}/shure/connect`, {
    channel_id: channelId,
    receiver_id: receiver.id,
    receiver_channel: 1,
    static_label: 'HH 1',
  });

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await page.getByTestId('channel-edit-open').nth(1).click();
  await expect(page.getByTestId('shure-receiver-slots')).toBeHidden();
  await page.getByTestId('shure-receiver').click();
  await page.getByRole('option', { name: /Rack A/ }).click();
  await expect(page.getByTestId('shure-receiver-slots')).toBeVisible();
  await expect(page.getByTestId('shure-receiver-channel-1')).toBeDisabled();
  await expect(page.getByTestId('shure-receiver-channel-1')).toContainText('Vox 1');
  await expect(page.getByTestId('shure-receiver-channel-2')).toBeEnabled();
  await page.getByTestId('channel-edit-save').click();

  await expect
    .poll(async () => {
      const routing = await getRouting(request, headers, jobId, listId);
      return routing.channels.find((c) => c.channel_id === ch2.id)?.receiver_channel;
    })
    .toBe(2);
});

// Phase 7 (issue #198): a whole sound list can preset its CHAN_NAME mode, and one or two
// channels can override that default without affecting the rest.
test('a list default CHAN_NAME mode is inherited and can be overridden per channel', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, channelId } = await seed(request, headers);

  const modeOf = async () => {
    const routing = (await getRouting(request, headers, jobId, listId)) as unknown as {
      channels: Array<{
        channel_id: string;
        name_mode: string;
        name_mode_inherited: boolean;
      }>;
    };
    return routing.channels.find((c) => c.channel_id === channelId);
  };

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await page.getByTestId('console-tab-receivers').click();
  await expect(page.getByTestId('shure-list-default-select')).toBeVisible();
  await page.getByTestId('shure-list-default-select').click();
  await page.getByRole('option', { name: 'Static patch label' }).click();

  await expect.poll(async () => (await modeOf())?.name_mode).toBe('static_patch');
  expect((await modeOf())?.name_mode_inherited).toBe(true);

  // The channel editor shows "Use list default" instead of the resolved value.
  await page.getByTestId('console-tab-inputs').click();
  await page.getByTestId('channel-edit-open').first().click();
  await expect(page.getByTestId('shure-name-mode')).toHaveValue('Use list default');
  await page.getByTestId('shure-name-mode').click();
  await page.getByRole('option', { name: 'Off', exact: true }).click();
  await page.getByTestId('channel-edit-save').click();

  await expect.poll(async () => (await modeOf())?.name_mode_inherited).toBe(false);
  expect((await modeOf())?.name_mode).toBe('disabled');
});

// Two SEPARATE pickers: a model preset fills model/channel count/flags, an RF band preset
// fills only the band. Missing values can be added by hand into either global catalog.
test('model and RF band presets are separate and a missing one can be added by hand', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId } = await seed(request, headers);

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await expect(page.getByTestId('channel-table')).toBeVisible();
  await page.getByTestId('channel-edit-open').first().click();
  await expect(page.getByTestId('channel-edit-dialog')).toBeVisible();
  await page.getByTestId('shure-receiver-add').click();
  await expect(page.getByTestId('shure-receiver-dialog')).toBeVisible();

  await expect(page.getByTestId('shure-receiver-stockwire')).toBeVisible();
  await expect(page.getByTestId('shure-receiver-add-model-preset')).toBeVisible();
  await expect(page.getByTestId('shure-receiver-add-band-preset')).toBeVisible();

  // A built-in model fills model + channel count, NOT the band.
  await page.getByTestId('shure-receiver-model-preset').click();
  await page.getByRole('option', { name: 'SLXD4Q+', exact: true }).click();
  await expect(page.getByTestId('shure-receiver-model')).toHaveValue('SLXD4Q+');
  await expect(page.getByTestId('shure-receiver-count')).toHaveValue('4');
  await expect(page.getByTestId('shure-receiver-band')).toHaveValue('');

  // A built-in band fills only the band.
  await page.getByTestId('shure-receiver-band-preset').click();
  await page.getByRole('option', { name: 'G57', exact: true }).click();
  await expect(page.getByTestId('shure-receiver-band')).toHaveValue('G57');
  await expect(page.getByTestId('shure-receiver-model')).toHaveValue('SLXD4Q+');

  // Add a missing model manually (its own catalog).
  await page.getByTestId('shure-receiver-add-model-preset').click();
  await expect(page.getByTestId('shure-preset-dialog')).toBeVisible();
  await page.getByTestId('shure-preset-model').fill('MyCustomRX');
  await page.getByTestId('shure-preset-count').fill('8');
  await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes('/shure/receiver-models') && r.request().method() === 'POST',
    ),
    page.getByTestId('shure-preset-save').click(),
  ]);
  await expect(page.getByTestId('shure-preset-dialog')).toBeHidden();
  await expect(page.getByTestId('shure-receiver-model')).toHaveValue('MyCustomRX');
  await expect(page.getByTestId('shure-receiver-count')).toHaveValue('8');

  // Add a missing band manually (the other catalog).
  await page.getByTestId('shure-receiver-add-band-preset').click();
  await expect(page.getByTestId('shure-preset-dialog')).toBeVisible();
  await page.getByTestId('shure-preset-band').fill('Z9');
  await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes('/shure/rf-bands') && r.request().method() === 'POST',
    ),
    page.getByTestId('shure-preset-save').click(),
  ]);
  await expect(page.getByTestId('shure-preset-dialog')).toBeHidden();
  await expect(page.getByTestId('shure-receiver-band')).toHaveValue('Z9');
  await expect(page.getByTestId('shure-receiver-model')).toHaveValue('MyCustomRX');

  const models = (await (
    await request.get(`${API_BASE}/api/v1/shure/receiver-models`, { headers })
  ).json()) as Array<{ model: string; channel_count: number }>;
  expect(models.some((m) => m.model === 'MyCustomRX' && m.channel_count === 8)).toBe(true);
  const bands = (await (
    await request.get(`${API_BASE}/api/v1/shure/rf-bands`, { headers })
  ).json()) as Array<{ code: string }>;
  expect(bands.some((b) => b.code === 'Z9')).toBe(true);

  // Saving the receiver keeps the picked values.
  await page.getByTestId('shure-receiver-name').fill('Rack C');
  await page.getByTestId('shure-receiver-save').click();
  await expect(page.getByTestId('shure-receiver-dialog')).toBeHidden();
  const routing = await getRouting(request, headers, jobId, listId);
  expect(
    routing.receivers.some((r) => r.name === 'Rack C' && r.model === 'MyCustomRX'),
  ).toBe(true);
});

// Typing an unknown model into the MODEL picker opens the new-preset form pre-filled.
test('typing a new model in the model preset picker opens the new-preset form', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId } = await seed(request, headers);

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await expect(page.getByTestId('channel-table')).toBeVisible();
  await page.getByTestId('channel-edit-open').first().click();
  await page.getByTestId('shure-receiver-add').click();
  await expect(page.getByTestId('shure-receiver-dialog')).toBeVisible();

  await page.getByTestId('shure-receiver-model-preset').click();
  await page.keyboard.type('TypedRX');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('shure-preset-dialog')).toBeVisible();
  await expect(page.getByTestId('shure-preset-model')).toHaveValue('TypedRX');
});

// Phase 7 (issue #198): the receiver must be visible in BOTH the signal flow diagram
// (ChainFlowDialog, built from channelFlowTree) and the chain editor (ChainDialog, read-only
// direct line). The derived wireless_tx edge + transmitter/receiver nodes live in the graph.
test('a bound receiver shows in the signal flow diagram and the chain editor', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, channelId } = await seed(request, headers);
  const receiver = await addReceiver(request, headers, jobId, listId, 'Shure Rack A');
  await post(request, headers, `/jobs/${jobId}/graph/lists/${listId}/shure/connect`, {
    channel_id: channelId,
    receiver_id: receiver.id,
    receiver_channel: 1,
  });

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await expect(page.getByTestId('channel-table')).toBeVisible();

  await page.getByTestId('show-flow').first().click();
  await expect(page.getByTestId('chain-flow')).toContainText('Shure Rack A');
  // A short chain keeps a fixed width (1100 px); the dialog only grows when the chain is longer.
  const compactWidth = await page.getByTestId('chain-flow-dialog').locator('.ec-dialog').evaluate((el) => el.offsetWidth);
  expect(compactWidth).toBeLessThanOrEqual(1100);
  await page.keyboard.press('Escape');

  await page.getByTestId('edit-chain').first().click();
  await expect(page.getByTestId('chain-direct')).toContainText('(TX)');
  await expect(page.getByTestId('chain-direct')).toContainText('Shure Rack A');
});

// Regression: the flow dialog was pinned to 900px, so a multi-hop chain scrolled horizontally
// even though the diagram would fit if the popup used more of the screen. A long chain takes the
// width of the viewport instead of forcing an inner scrollbar.
test('a wide signal flow grows with the viewport instead of scrolling in a fixed width', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, channelId } = await seed(request, headers);

  // Four patch hops plus the channel endpoint need 5 * 240px + margins, over 1100px.
  const names = ['Stagebox A', 'Snake B', 'Splitter C', 'Preamp D'];
  const deviceIds: string[] = [];
  for (const name of names) {
    const device = await post(request, headers, `/jobs/${jobId}/devices`, {
      name,
      device_type: 'analog_stagebox',
      ports: [{ direction: 'in', connector: 'xlr3', count: 24 }],
    });
    deviceIds.push(device.id as string);
  }
  for (let i = 0; i < deviceIds.length; i += 1) {
    await post(request, headers, `/jobs/${jobId}/channels/${channelId}/patch-points`, {
      device_id: deviceIds[i],
      position: i,
      connector: 'xlr3',
      patch_label: `In ${i + 1}`,
    });
  }

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await expect(page.getByTestId('channel-table')).toBeVisible();
  await page.getByTestId('show-flow').first().click();
  await expect(page.getByTestId('chain-flow')).toContainText('Preamp D');

  // offsetWidth (not boundingBox) because Quasar's scale-in transition transforms the card while
  // it animates; layout widths are unaffected by that transform.
  const cardWidth = await page.getByTestId('chain-flow-dialog').locator('.ec-dialog').evaluate((el) => el.offsetWidth);
  const overflow = await page
    .locator('.dmx-flow-scroll')
    .evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(cardWidth).toBeGreaterThan(1100);
  expect(overflow).toBe(0);

  // Phone: the dialog is maximized, so a wide diagram scrolls INSIDE it and the card must not
  // keep a desktop width or push the page sideways. Reopen on the narrow viewport so the
  // mobile card list (not the q-table) supplies the show-flow button.
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 375, height: 780 });
  await page.getByRole('button', { name: /signal flow|signalflöde/i }).first().click();
  await expect(page.getByTestId('chain-flow')).toContainText('Preamp D');
  const phoneCardWidth = await page.getByTestId('chain-flow-dialog').locator('.ec-dialog').evaluate((el) => el.offsetWidth);
  expect(phoneCardWidth).toBeLessThanOrEqual(375);
  const pageOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(pageOverflow).toBeLessThanOrEqual(0);
});

// Phase 4 (issue #198): the read-only Receivers panel is fed by Link's transient
// shure.status job-room event. There is no polling fallback, so inject the frame on the
// page's own job socket and verify GROUP_CHAN splitting
// plus the explicit snapshot into attributes.shure.observed.
test('the Receivers panel shows live Link telemetry and can save a reading', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId } = await seed(request, headers);
  const receiver = await addReceiver(request, headers, jobId, listId, 'Shure Rack A');

  let jobSocket: InjectableSocket = null;
  await page.routeWebSocket(/\/ws\/jobs\//, (ws) => {
    jobSocket = ws;
    ws.connectToServer();
  });
  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await page.getByTestId('console-tab-receivers').click();
  await expect(page.getByTestId('shure-receivers-panel')).toBeVisible();
  await expect(page.getByTestId('shure-receivers-waiting')).toBeVisible();

  const payload = {
    job_id: jobId,
    utility_id: '00000000-0000-0000-0000-000000000000',
    receivers: [
      {
        device_id: receiver.id,
        ip: '192.168.10.50',
        reachable: true,
        model: 'ULXD4Q',
        rf_band: 'G50',
        firmware: '1.2.3',
        channels: [
          {
            channel: 1,
            frequency_mhz: 614.125,
            group_channel: 'G:12',
            audio_lvl: 42,
            rf_lvl: 90,
            chan_name: 'VOX 1',
            encryption: '',
            dante: 'ON',
          },
        ],
        error: '',
      },
    ],
    names: [],
    error: '',
  };
  await expect.poll(() => Boolean(jobSocket)).toBe(true);
  jobSocket!.send(JSON.stringify({ type: 'shure.status', payload }));

  const row = page.getByTestId(`shure-channel-${receiver.id}-1`);
  await expect(row).toBeVisible();
  await expect(row).toContainText('614.125 MHz');
  await expect(row).toContainText('G'); // GROUP_CHAN "G:12" split into Group G
  await expect(row).toContainText('12'); // and RF channel 12
  await expect(page.getByTestId(`shure-receiver-live-${receiver.id}`)).toContainText('Reachable');

  await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes('/shure-observed') && r.request().method() === 'POST',
    ),
    page.getByTestId(`shure-receiver-save-${receiver.id}`).click(),
  ]);
  await expect(page.getByTestId(`shure-receiver-observed-${receiver.id}`)).toBeVisible();

  type Observed = {
    observed_at: string;
    firmware: string;
    channels: Array<{ group: string; channel_number: string; frequency_mhz: number }>;
  };
  const routing = await getRouting(request, headers, jobId, listId);
  const observed = (routing.receivers[0] as unknown as { observed: Observed }).observed;
  expect(observed.observed_at).toBeTruthy();
  expect(observed.firmware).toBe('1.2.3');
  expect(observed.channels[0].group).toBe('G');
  expect(observed.channels[0].channel_number).toBe('12');
  expect(observed.channels[0].frequency_mhz).toBe(614.125);

  // On phones the dense table becomes stacked cards (§10) but the reading stays reachable.
  await page.setViewportSize({ width: 375, height: 800 });
  await expect(page.getByTestId(`shure-channel-${receiver.id}-1`)).toBeVisible();
  await expect(page.getByTestId(`shure-channel-${receiver.id}-1`)).toContainText('614.125 MHz');
});
