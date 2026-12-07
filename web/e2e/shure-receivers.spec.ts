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
  receivers: Array<{ device_id: string; name: string; model: string; channel_count: number }>;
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

  const channelInput = page.getByTestId('shure-receiver-channel');
  await channelInput.scrollIntoViewIfNeeded();
  await channelInput.fill('1');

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
  await page.getByTestId('shure-receiver-channel').fill('1');
  await page.getByTestId('shure-name-mode').click();
  await page.getByRole('option').nth(1).click();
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

// Phase 2 (issue #198): built-in + operator-added model/RF-band presets prefill the Add
// receiver form, and a missing one can be added by hand to the global catalog.
test('receiver presets prefill the form and a missing one can be added by hand', async ({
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

  // Both entry points are reachable by tap; the Stockwire picker degrades to a plain
  // typed-name field when the integration is not configured.
  await expect(page.getByTestId('shure-receiver-stockwire')).toBeVisible();
  await expect(page.getByTestId('shure-receiver-add-preset')).toBeVisible();

  // A built-in preset fills model / band / channel count but leaves the name alone.
  await page.getByTestId('shure-receiver-preset').click();
  await page.getByRole('option', { name: /ULXD4Q · G50/ }).click();
  await expect(page.getByTestId('shure-receiver-model')).toHaveValue('ULXD4Q');
  await expect(page.getByTestId('shure-receiver-band')).toHaveValue('G50');
  await expect(page.getByTestId('shure-receiver-count')).toHaveValue('4');

  // A model/band we do not have is added manually, then offered to every job.
  await page.getByTestId('shure-receiver-add-preset').click();
  await expect(page.getByTestId('shure-preset-dialog')).toBeVisible();
  await page.getByTestId('shure-preset-model').fill('MyCustomRX');
  await page.getByTestId('shure-preset-band').fill('Z9');
  await page.getByTestId('shure-preset-count').fill('8');
  await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes('/shure/receiver-presets') && r.request().method() === 'POST',
    ),
    page.getByTestId('shure-preset-save').click(),
  ]);
  await expect(page.getByTestId('shure-preset-dialog')).toBeHidden();
  await expect(page.getByTestId('shure-receiver-model')).toHaveValue('MyCustomRX');
  await expect(page.getByTestId('shure-receiver-band')).toHaveValue('Z9');
  await expect(page.getByTestId('shure-receiver-count')).toHaveValue('8');

  const presets = (await (
    await request.get(`${API_BASE}/api/v1/shure/receiver-presets`, { headers })
  ).json()) as Array<{ model: string; rf_band: string; channel_count: number }>;
  expect(
    presets.some((p) => p.model === 'MyCustomRX' && p.rf_band === 'Z9' && p.channel_count === 8),
  ).toBe(true);

  // Typing an unknown model straight into the preset select opens the same form pre-filled
  // (the @new-value path promised by the hint), and cancelling does not create anything.
  await page.getByTestId('shure-receiver-preset').click();
  await page.keyboard.type('TypedRX');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('shure-preset-dialog')).toBeVisible();
  await expect(page.getByTestId('shure-preset-model')).toHaveValue('TypedRX');
  await page.getByTestId('shure-preset-dialog').getByRole('button', { name: /cancel/i }).click();
  await expect(page.getByTestId('shure-preset-dialog')).toBeHidden();

  // Saving the receiver keeps the preset values.
  await page.getByTestId('shure-receiver-name').fill('Rack C');
  await page.getByTestId('shure-receiver-save').click();
  await expect(page.getByTestId('shure-receiver-dialog')).toBeHidden();
  const routing = await getRouting(request, headers, jobId, listId);
  expect(
    routing.receivers.some((r) => r.name === 'Rack C' && r.model === 'MyCustomRX'),
  ).toBe(true);
});
