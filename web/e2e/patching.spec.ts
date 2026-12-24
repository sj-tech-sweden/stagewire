import { test, expect, APIRequestContext, Locator, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Patching from the device inspector (issue #263, section 6): one exact socket on each end, in
// either direction, written into the channel's chain, so the soft patch grid shows the same socket;
// a taken socket asks "move it here?" and moving works.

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

async function rowWithInputValue(table: Locator, value: string, timeoutMs = 10_000) {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const rows = table.locator('tbody tr:has(input)');
    const count = await rows.count();
    for (let index = 0; index < count; index += 1) {
      const row = rows.nth(index);
      if ((await row.locator('input').first().inputValue().catch(() => null)) === value) return row;
    }
    if (Date.now() > deadline) throw new Error(`No workspace row has an input with value "${value}"`);
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
}

const PORTS = [
  { id: 'in-xlr3', direction: 'in', connector: 'xlr3', count: 8 },
  { id: 'out-xlr3', direction: 'out', connector: 'xlr3', count: 8 },
];
const MIC = [{ id: 'out-xlr3', direction: 'out', connector: 'xlr3', count: 1 }];

// A job with two wired stageboxes and channels each fed by their own mic.
async function seed(page: Page, request: APIRequestContext) {
  await login(page);
  const h = await authedHeaders(page);
  const job = await call(request, h, 'POST', '/jobs', { title: `E2E Patch ${Date.now()}` });
  const api = `/jobs/${job.id}`;
  const list = await call(request, h, 'POST', `${api}/channel-lists`, { name: 'FOH' });
  const box = await call(request, h, 'POST', `${api}/devices`, { name: 'AR2412', device_type: 'analog_stagebox', ports: PORTS });
  const box2 = await call(request, h, 'POST', `${api}/devices`, { name: 'AB168', device_type: 'analog_stagebox', ports: PORTS });
  await call(request, h, 'POST', `${api}/graph/edges`, {
    signal: 'audio', src_device_id: box.id, src_port: 'out-xlr3', dst_device_id: box2.id, dst_port: 'in-xlr3',
  });
  const channel = async (n: number, label: string) => {
    const ch = await call(request, h, 'POST', `${api}/channel-lists/${list.id}/channels`, { channel_number: n, source_label: label });
    const mic = await call(request, h, 'POST', `${api}/devices`, { name: `Mic ${label}`, device_type: 'mic', ports: MIC });
    const graph = await call(request, h, 'GET', `${api}/graph`);
    const node = graph.devices.find((d: { id: string }) => d.id === ch.id);
    await call(request, h, 'PATCH', `${api}/graph/devices/${ch.id}`, {
      attributes: { source_device_id: mic.id }, expected_revision: node.revision,
    });
    return { ch, mic };
  };
  const node = async (id: string) =>
    (await call(request, h, 'GET', `${api}/graph`)).devices.find((d: { id: string }) => d.id === id);
  return { h, api, job, list, box, box2, channel, node };
}

async function inspect(page: Page, jobId: string, name: string) {
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  const row = await rowWithInputValue(page.getByTestId('workspace-table'), name);
  await row.locator('td').nth(1).click();
  await expect(page.getByTestId('inspector-patch-section')).toBeVisible();
}

// Patch a mic into socket `socket` of the inspected stagebox ("Into this device").
async function patchMicInto(page: Page, micName: string, socket: number) {
  const section = page.getByTestId('inspector-patch-section');
  await section.getByTestId('patch-direction').getByText(/^(Into this device|In i den här enheten)$/).click();
  await section.getByTestId('patch-other-side').getByTestId('socket-picker-device').click();
  await page.locator('.q-menu .q-item', { hasText: micName }).click();
  await section.getByTestId('patch-this-side').getByTestId(`socket-picker-socket-${socket}`).click();
  // the mic is the channel's own source, so "For" is that channel without asking
  await expect(section.getByTestId('patch-owner')).toHaveValue(new RegExp(micName.replace('Mic ', '')));
  await section.getByTestId('patch-submit').click();
}

test('the inspector patches a mic into an exact stagebox input, and the soft patch follows', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const s = await seed(page, request);
  const { ch } = await s.channel(1, 'Vox');
  await inspect(page, s.job.id, 'AR2412');

  await patchMicInto(page, 'Mic Vox', 3);
  await expect.poll(async () => (await s.node(ch.id))?.attributes?.dsp_source).toEqual({
    device_id: s.box.id, port_id: 'in-xlr3', socket: 3,
  });
  // the connection list reads in signal order with the socket on the receiving end
  const incoming = page.getByTestId('inspector-connection').filter({ hasText: 'Mic Vox' });
  await expect(incoming).toHaveAttribute('data-direction', 'in');
  await expect(incoming).toContainText(/Mic Vox .*→ AR2412 .*3/);
  // the picker now shows the socket as Ch 1's: not taken while patching for Ch 1 itself, taken for
  // anything else (a plain cable)
  const taken = page.getByTestId('patch-this-side').getByTestId('socket-picker-socket-3');
  await expect(taken).toContainText('Ch 1 Vox');
  await expect(taken).toHaveAttribute('data-taken', 'false');
  await page.getByTestId('patch-owner').click();
  await page.locator('.q-menu .q-item', { hasText: /plain cable|vanlig kabel/ }).click();
  await expect(taken).toHaveAttribute('data-taken', 'true');
});

// Regression: "For" used to be re-derived when a finished patch cleared the other side. Until the
// patch's own graph update arrived, the channel did not yet run through the stagebox, so "For" fell
// back to a plain cable and the socket just patched read as taken (flaky in CI). Holding back the
// job socket's messages makes that window permanent: "For" must stay the channel regardless.
test('a finished patch keeps "For" on its channel even before the graph update arrives', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const s = await seed(page, request);
  await s.channel(1, 'Vox');
  await inspect(page, s.job.id, 'AR2412');
  let hold = false;
  await page.routeWebSocket(/\/ws\/jobs\//, (ws) => {
    const server = ws.connectToServer();
    server.onMessage((message) => {
      if (!hold) ws.send(message);
    });
  });
  await page.reload();
  await page.getByTestId('mode-toggle').getByText(/^(all gear|all utrustning)$/i).click();
  const row = await rowWithInputValue(page.getByTestId('workspace-table'), 'AR2412');
  await row.locator('td').nth(1).click();
  await expect(page.getByTestId('inspector-patch-section')).toBeVisible();

  hold = true;
  await patchMicInto(page, 'Mic Vox', 3);
  await expect(page.getByText(/^(Patched|Patchat)/)).toBeVisible();
  await expect(page.getByTestId('patch-owner')).toHaveValue(/Vox/);
  const socket = page.getByTestId('patch-this-side').getByTestId('socket-picker-socket-3');
  await expect(socket).toContainText('Ch 1 Vox');
  await expect(socket).toHaveAttribute('data-taken', 'false');
});

test('patching onto a taken socket asks to move it, and moving takes it over', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const s = await seed(page, request);
  const kick = await s.channel(1, 'Kick');
  const snare = await s.channel(2, 'Snare');
  await call(request, s.h, 'PUT', `${s.api}/channels/${kick.ch.id}/soft-patch`, {
    device_id: s.box.id, port_id: 'in-xlr3', socket: 4,
  });
  await inspect(page, s.job.id, 'AR2412');

  // cancelling keeps Kick where it is
  await patchMicInto(page, 'Mic Snare', 4);
  await expect(page.getByText(/is used by Ch 1 Kick|används av Ch 1 Kick/)).toBeVisible();
  await page.getByTestId('patch-move-ok').getByRole('button', { name: 'Cancel' }).click();
  expect((await s.node(kick.ch.id)).attributes.dsp_source?.socket).toBe(4);

  await page.getByTestId('inspector-patch-section').getByTestId('patch-submit').click();
  await page.getByTestId('patch-move-ok').getByRole('button').last().click();
  await expect.poll(async () => (await s.node(snare.ch.id))?.attributes?.dsp_source?.socket).toBe(4);
  expect((await s.node(kick.ch.id)).attributes.dsp_source).toBeFalsy();
});

test('the patch section works on a phone', async ({ page, request }) => {
  const s = await seed(page, request);
  const { ch } = await s.channel(1, 'Vox');
  // the workspace table is cards on a phone: open the inspector wide, then narrow the screen
  await page.setViewportSize({ width: 1400, height: 900 });
  await inspect(page, s.job.id, 'AR2412');
  await page.setViewportSize({ width: 390, height: 844 });
  const section = page.getByTestId('inspector-patch-section');
  await expect(section).toBeVisible(); // the resize re-renders the inspector
  await patchMicInto(page, 'Mic Vox', 6);
  await expect.poll(async () => (await s.node(ch.id))?.attributes?.dsp_source?.socket).toBe(6);
  // nothing in the section is wider than the screen
  const box = await section.boundingBox();
  expect(box!.x + box!.width).toBeLessThanOrEqual(390 + 1);
});

test('the chain editor picks exact sockets on every hop, and a save keeps them', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const s = await seed(page, request);
  const { ch } = await s.channel(1, 'Vox');
  // mic -> AB168 -> AR2412 (In 3, the soft patch) -> strip
  await call(request, s.h, 'PUT', `${s.api}/graph/channels/${ch.id}/chain`, {
    steps: [{ device_id: s.box2.id }, { device_id: s.box.id, in_port: 'in-xlr3', in_socket: 3 }],
  });
  await page.goto(`/jobs/${s.job.id}/workspace?view=lists`);
  await page.getByTestId('show-flow').first().click();
  await page.getByTestId('flow-edit-chain').click();
  const steps = page.getByTestId('chain-step');
  await expect(steps).toHaveCount(2);
  await expect(steps.nth(1).getByTestId('chain-soft-patch-badge')).toContainText('In 3');

  // the socket section opens by itself while nothing is chosen; open it when it is folded
  const openSockets = async (step: Locator) => {
    if (!(await step.getByTestId('chain-in-socket').isVisible())) await step.getByTestId('chain-sockets').click();
  };
  // nothing in the dialog scrolls sideways, and the step's device is a readable field
  const body = page.locator('.dialog-body');
  expect(await body.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  // (the test id sits on the select's search input; the chosen device is the field's shown text)
  await expect(steps.nth(1).locator('.q-field').first()).toContainText('AR2412');
  // with a socket list the pickers replace the free-text port field
  await expect(steps.nth(0).getByTestId('chain-patch_label')).toHaveCount(0);

  // AB168: picking In 7 proposes Out 7 (same number), which can still be changed by hand to Out 2
  await openSockets(steps.nth(0));
  await steps.nth(0).getByTestId('chain-in-socket').getByTestId('socket-picker-socket-7').click();
  await expect(steps.nth(0).getByTestId('chain-sockets')).toContainText(/in .*7 → .*out .*7/i);
  await steps.nth(0).getByTestId('chain-out-socket').getByTestId('socket-picker-socket-2').click();
  await expect(steps.nth(0).getByTestId('chain-sockets')).toContainText(/in .*7 → .*out .*2/i);
  // a hand-picked Out is not overwritten by a later In change
  await steps.nth(0).getByTestId('chain-in-socket').getByTestId('socket-picker-socket-7').click();
  await expect(steps.nth(0).getByTestId('chain-sockets')).toContainText(/out .*2/i);
  // an Out can be taken off again ("No output"), and a later In change does not propose one back
  await steps.nth(0).getByTestId('chain-out-socket').getByTestId('socket-picker-clear').click();
  await expect(steps.nth(0).getByTestId('chain-sockets').locator('.q-item__label--caption')).not.toContainText(/out/i);
  await steps.nth(0).getByTestId('chain-in-socket').getByTestId('socket-picker-socket-7').click();
  await expect(steps.nth(0).getByTestId('chain-sockets').locator('.q-item__label--caption')).not.toContainText(/out/i);
  await steps.nth(0).getByTestId('chain-out-socket').getByTestId('socket-picker-socket-2').click();
  // AR2412 (the last hop) has no Out: it feeds the strip; its In moves from 3 to 4
  await openSockets(steps.nth(1));
  await expect(steps.nth(1).getByTestId('chain-out-socket')).toHaveCount(0);
  await steps.nth(1).getByTestId('chain-in-socket').getByTestId('socket-picker-socket-4').click();
  await page.getByTestId('chain-save').click();

  await expect.poll(async () => (await s.node(ch.id))?.attributes?.dsp_source?.socket).toBe(4);
  const points = [...(await s.node(ch.id)).attributes.points].sort((a, b) => a.position - b.position);
  expect(points.map((p: Record<string, unknown>) => [p.device_id, p.in_socket ?? null, p.out_socket ?? null])).toEqual([
    [s.box2.id, 7, 2],
    [s.box.id, 4, null],
  ]);
  // the labels follow the chosen sockets
  expect(points.map((p: Record<string, unknown>) => p.patch_label)).toEqual(['In 7', 'In 4']);
  // the signal flow reads the same sockets back on each hop (section 7)
  await page.reload();
  await page.getByTestId('show-flow').first().click();
  const flow = page.getByTestId('chain-flow');
  await expect(flow).toContainText(/XLR3 in 7/i);
  await expect(flow).toContainText(/XLR3 out 2/i);
  await expect(flow).toContainText(/XLR3 in 4/i);
  // each cable names both of its ends: AB168 Out 2 -> AR2412 In 4
  await expect(flow.getByTestId('flow-cable-ends').filter({ hasText: 'Out 2 → In 4' })).toHaveCount(1);

  // Ripple patch (#331): Vox's chain steps onto the channels after it, one socket per row on every
  // hop. AB168 has 8 inputs and Vox is on In 7, so only Gtr (In 8) fits: the preview says so and
  // "patch the rows that fit" patches Gtr and leaves Bass as it was.
  const { ch: gtr } = await s.channel(2, 'Gtr');
  const { ch: bass } = await s.channel(3, 'Bass');
  await page.reload();
  await page.getByTestId('ripple-open').first().click();
  const ripple = page.getByTestId('ripple-dialog');
  await expect(ripple.getByTestId('ripple-row')).toHaveCount(2);
  await expect(ripple.getByTestId('ripple-row').first().getByTestId('ripple-cell')).toHaveText(['8', '3', '5']);
  await expect(ripple.getByTestId('ripple-overflow')).toHaveCount(1);
  await expect(ripple.getByTestId('ripple-overflow')).toContainText(/AB168 .*1 .*1 .*2/);
  await expect(ripple.getByTestId('ripple-apply')).toHaveCount(0);
  await ripple.getByTestId('ripple-apply-fit').click();
  await expect(ripple).toBeHidden();
  const hops = async (id: string) =>
    [...((await s.node(id))?.attributes?.points || [])]
      .sort((a, b) => a.position - b.position)
      .map((p: Record<string, unknown>) => [p.device_id, p.in_socket ?? null, p.out_socket ?? null]);
  await expect.poll(() => hops(gtr.id)).toEqual([
    [s.box2.id, 8, 3],
    [s.box.id, 5, null],
  ]);
  expect(await hops(bass.id)).toEqual([]);

  // Add a similar device (#332): rippling on from Gtr runs out on AB168 again; ticking "add another
  // AB168" puts Bass on a new "AB168 (2)" from socket 1, and the rest of the chain goes on as before.
  await page.reload();
  await page.getByTestId('ripple-open').nth(1).click();
  await expect(ripple.getByTestId('ripple-row')).toHaveCount(1);
  await expect(ripple.getByTestId('ripple-overflow')).toHaveCount(1);
  await expect(ripple.getByTestId('ripple-add-similar')).toHaveCount(1);
  await expect(ripple.getByTestId('ripple-add-similar')).toContainText('AB168');
  await ripple.getByTestId('ripple-add-similar').click();
  await expect(ripple.getByTestId('ripple-similar')).toContainText('AB168 (2)');
  await expect(ripple.getByTestId('ripple-overflow')).toHaveCount(0);
  await expect(ripple.getByTestId('ripple-row').first().getByTestId('ripple-cell')).toHaveText(['1', '1', '6']);
  await ripple.getByTestId('ripple-apply').click();
  await expect(ripple).toBeHidden();
  await expect.poll(async () => (await hops(bass.id)).map((h) => h.slice(1))).toEqual([
    [1, 1],
    [6, null],
  ]);
  const [onTwin, onBox] = await hops(bass.id);
  expect(onTwin[0]).not.toBe(s.box2.id);
  expect(onBox[0]).toBe(s.box.id);
  expect((await s.node(onTwin[0] as string))?.name).toBe('AB168 (2)');
});

test('a step device can be cleared and a new local device typed in its place', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const s = await seed(page, request);
  const { ch } = await s.channel(1, 'Vox');
  await call(request, s.h, 'PUT', `${s.api}/graph/channels/${ch.id}/chain`, {
    steps: [{ device_id: s.box2.id }, { device_id: s.box.id, in_port: 'in-xlr3', in_socket: 3 }],
  });
  await page.goto(`/jobs/${s.job.id}/workspace?view=lists`);
  await page.getByTestId('show-flow').first().click();
  await page.getByTestId('flow-edit-chain').click();
  const first = page.getByTestId('chain-step').nth(0);
  const deviceField = first.locator('.q-field').first();
  await expect(deviceField).toContainText('AB168');

  // the clear button empties the step; Save waits until it has a device again
  await deviceField.hover();
  await deviceField.getByRole('button', { name: /clear/i }).click();
  await expect(deviceField).not.toContainText('AB168');
  await expect(page.getByTestId('chain-save')).toBeDisabled();

  // typing a name that is not a device offers to create it, a plain Stagewire device
  await first.getByTestId('chain-device').fill('Snake 16');
  await page.getByTestId('chain-device-create').click();
  await expect(deviceField).toContainText('Snake 16');
  await page.getByTestId('chain-save').click();

  await expect
    .poll(async () => {
      const graph = await call(request, s.h, 'GET', `${s.api}/graph`);
      const snake = graph.devices.find((d: { name: string }) => d.name === 'Snake 16');
      const node = graph.devices.find((d: { id: string }) => d.id === ch.id);
      const points = [...(node?.attributes?.points || [])].sort((a, b) => a.position - b.position);
      return snake ? points.map((p: { device_id: string }) => p.device_id === snake.id) : null;
    })
    .toEqual([true, false]);
});

test('a step added to a mic chain goes between the mic and the soft-patched hop', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const s = await seed(page, request);
  const { ch } = await s.channel(1, 'Vox');
  await call(request, s.h, 'PUT', `${s.api}/graph/channels/${ch.id}/chain`, {
    steps: [{ device_id: s.box.id, in_port: 'in-xlr3', in_socket: 3 }],
  });
  await page.goto(`/jobs/${s.job.id}/workspace?view=lists`);
  await page.getByTestId('show-flow').first().click();
  await page.getByTestId('flow-edit-chain').click();
  const steps = page.getByTestId('chain-step');
  await expect(steps).toHaveCount(1);
  await page.getByTestId('chain-add-step').click();
  await expect(steps).toHaveCount(2);
  // the new, empty step is first; the soft-patched AR2412 stays last, next to the strip
  await expect(steps.nth(1).getByTestId('chain-soft-patch-badge')).toContainText('In 3');
  await expect(steps.nth(0).getByTestId('chain-soft-patch-badge')).toHaveCount(0);
});

// The network patch panel used to do nothing visible when a link failed; it now says why.
test('a failed network link is reported instead of doing nothing', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, headers, 'POST', '/jobs', { title: `E2E Net error ${Date.now()}` });
  const port = (id: string, direction: string) => ({ id, name: id, connector: 'dante', direction });
  await call(request, headers, 'POST', `/jobs/${job.id}/graph/devices/batch`, [
    { domain: 'audio', kind: 'stagebox', name: 'Box A', ports: [port('d-out', 'out')] },
    { domain: 'audio', kind: 'mixer', name: 'Desk B', ports: [port('d-in', 'in')] },
  ]);
  await page.route('**/network-join', (route) =>
    route.fulfill({ status: 500, json: { detail: 'Switch is full' } }),
  );
  await page.goto(`/jobs/${job.id}/workspace`);
  const panel = page.getByTestId('network-patch-panel');
  for (const [select, name] of [['network-transmitter', 'Box A'], ['network-receiver', 'Desk B']]) {
    // the options come from the graph, which may still be loading: retry the pick until it sticks
    await expect(async () => {
      await panel.getByTestId(select).click();
      await page.getByRole('option', { name }).click({ timeout: 2000 });
      await expect(panel.getByTestId(select)).toHaveValue(name);
    }).toPass();
  }
  await panel.getByTestId('network-add-to-network').click();
  await expect(page.locator('.q-notification', { hasText: 'Switch is full' })).toBeVisible();
});
