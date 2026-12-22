import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// The Lights tab's read-only network check (Link protocol 34). A fake Link in the page answers
// `lighting.scan` with a canned scan, echoing the signed context the way Link does; the API turns
// it into the report that reaches this page through the job room.

test.beforeAll(async ({ request }) => {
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

const SCAN = {
  nodes: [
    {
      ip: '10.0.0.50',
      short_name: 'Truss node',
      ports: [
        { index: 1, output: true, out_address: 0, transmitting: true },
        { index: 2, output: true, out_address: 1, transmitting: true },
      ],
    },
  ],
  artnet: [
    { port_address: 0, slots: 512, active: [[1, 8]], sources: [{ ip: '10.0.0.9', name: '', priority: null, fps: 40 }] },
    { port_address: 1, slots: 510, active: [], sources: [{ ip: '10.0.0.9', name: '', priority: null, fps: 40 }] },
  ],
  sacn: [{ universe: 7, slots: 24, active: [], sources: [{ ip: '10.0.0.7', name: 'Viz', priority: 100, fps: 30 }] }],
  listened: { seconds: 1, artnet: true, sacn: true, sacn_universes: [1, 2, 3] },
  warnings: [],
  error: '',
};

async function fakeLightingLink(page: Page, token: string) {
  await page.evaluate(
    ({ url, token, scan }) => {
      const w = window as unknown as {
        __lightWs?: WebSocket;
        __lightAsked?: number[][];
        __lightSet?: object[];
        __identify?: Record<string, unknown>[];
        __monitor?: Record<string, unknown>[];
      };
      const ws = new WebSocket(`${url}/api/v1/ws/sync-utilities?token=${encodeURIComponent(token)}`);
      w.__lightWs = ws;
      w.__lightAsked = [];
      w.__lightSet = [];
      w.__identify = [];
      w.__monitor = [];
      ws.onopen = () =>
        ws.send(
          JSON.stringify({
            type: 'sync.hello',
            payload: { platform: 'e2e', version: '34', console_model: '', capabilities: { protocol: 39, lighting_scan: true, lighting_rdm: true, lighting_rdm_set: true, lighting_identify: true, lighting_monitor: true } },
          }),
        );
      ws.onmessage = (event) => {
        const message = JSON.parse(event.data);
        if (message.type === 'lighting.rdm') {
          // RDM: progress, then the devices on Art-Net 0:0:0 (Universe 1) and 0:0:1 (Universe 2).
          const p = message.payload;
          const send = (type: string, body: object) =>
            ws.send(JSON.stringify({ type, payload: { request_id: p.request_id, job_id: p.job_id, context: p.context, ...body } }));
          send('lighting.rdm.progress', { read: 1, total: 3 });
          send('lighting.rdm.result', {
            ports: [{ node_ip: '10.0.0.50', port_address: 0, devices: 1 }, { node_ip: '10.0.0.50', port_address: 1, devices: 2 }],
            devices: [
              { uid: '4d50:00000001', node_ip: '10.0.0.50', port_address: 0, address: 1, footprint: 8, manufacturer: 'Acme', model: 'Bar 8', personality_name: '8ch', device_hours: 5120, status_messages: [{ type: 'warning', id: 33, text: 'over temperature', data: [85, 0] }] },
              { uid: '4d50:00000002', node_ip: '10.0.0.50', port_address: 1, address: 500, footprint: 16, model: 'Spot' },
              { uid: '4d50:00000003', node_ip: '10.0.0.50', port_address: 1, address: 300, footprint: 20, model: 'Spot' },
            ],
          });
          return;
        }
        if (message.type === 'lighting.rdm.set') {
          // One address change (protocol 36): the device takes it and reads back the new address.
          const p = message.payload;
          w.__lightSet!.push({ uid: p.uid, port_address: p.port_address, address: p.address });
          ws.send(
            JSON.stringify({
              type: 'lighting.rdm.set.result',
              payload: {
                request_id: p.request_id,
                job_id: p.job_id,
                context: p.context,
                uid: p.uid,
                ok: true,
                previous: 300,
                address: p.address,
                footprint: 20,
                node_ip: '10.0.0.50',
              },
            }),
          );
          return;
        }
        if (message.type === 'lighting.monitor') {
          // Live DMX (protocol 39): a whole universe from a console on sACN, then one change.
          const p = message.payload;
          w.__monitor!.push(p);
          if (p.action !== 'watch') return;
          for (const u of p.universes) {
            const levels = new Array(512).fill(0);
            levels[32] = 255;
            const sources = [{ kind: 'sacn', name: 'FOH desk', ip: '10.0.0.9', priority: 100 }];
            const frame = { job_id: p.job_id, context: p.context, universe: u.universe, sources, fight: false };
            ws.send(JSON.stringify({ type: 'lighting.monitor.frame', payload: { ...frame, levels } }));
            ws.send(JSON.stringify({ type: 'lighting.monitor.frame', payload: { ...frame, changes: [[34, 128]] } }));
          }
          return;
        }
        if (message.type === 'lighting.identify') {
          // Identify (protocol 37): running at once, repeating a console heard on Art-Net.
          const p = message.payload;
          w.__identify!.push(p);
          const start = p.action === 'start';
          ws.send(
            JSON.stringify({
              type: 'lighting.identify.status',
              payload: {
                request_id: p.request_id,
                job_id: p.job_id,
                context: p.context,
                active: start,
                universe: start ? p.universe : null,
                address: start ? p.address : null,
                until: start ? Date.now() / 1000 + p.minutes * 60 : null,
                mirrored: start ? 'artnet' : '',
                ended: start ? '' : 'stopped',
              },
            }),
          );
          return;
        }
        if (message.type !== 'lighting.scan') return;
        const p = message.payload;
        w.__lightAsked!.push(p.universes);
        ws.send(
          JSON.stringify({
            type: 'lighting.scan.result',
            payload: { ...scan, request_id: p.request_id, job_id: p.job_id, context: p.context },
          }),
        );
      };
    },
    { url: API_BASE.replace(/^http/, 'ws'), token, scan: SCAN },
  );
  await page.waitForFunction(
    () => (window as unknown as { __lightWs?: WebSocket }).__lightWs?.readyState === WebSocket.OPEN,
  );
}

test('the lighting network check shows what Link heard against the patch', async ({ page, request }) => {
  // Covers (with the RDM read further down): linking the job's lighting to a Link from the picker, the request reaching Link with the planned universes, and the report:
  // a receiving universe fed by a node port, a universe with too few slots naming the fixture past
  // them, a planned universe not heard (not a fault), a heard universe not in the patch, the nodes.
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const utility = await post(request, headers, '/sync/utilities', { name: `Light link ${Date.now()}` });
  const job = await post(request, headers, '/jobs', { title: `Light check ${Date.now()}` });
  await post(request, headers, `/jobs/${job.id}/fixtures`, {
    fixture_type: 'LED bar',
    universe: 1,
    dmx_address: 1,
    footprint: 8,
  });
  await post(request, headers, `/jobs/${job.id}/fixtures`, {
    fixture_type: 'Spot',
    universe: 2,
    dmx_address: 500,
    footprint: 20,
  });
  // No RDM device answers at 2/100: the device found at 2/300 can be set to it.
  await post(request, headers, `/jobs/${job.id}/fixtures`, {
    fixture_type: 'Wash',
    universe: 2,
    dmx_address: 100,
    footprint: 20,
  });
  await post(request, headers, `/jobs/${job.id}/graph/universes`, { name: 'Floor', number: 3 });

  await page.goto(`/jobs/${job.id}?view=lights`);
  await fakeLightingLink(page, utility.token);
  await expect(page.getByTestId('lighting-network')).toBeVisible();
  await expect(page.getByTestId('lighting-network-not-linked')).toBeVisible();
  await page.getByTestId('lighting-network-utility').click();
  await page.getByTestId(`lighting-network-utility-option-${utility.id}`).click();
  await page.getByTestId('lighting-network-link').click();
  const linked = page.getByTestId(`lighting-network-linked-${utility.id}`);
  await expect(linked).toContainText(utility.name);
  await expect(linked).toContainText('Connected');
  await page.getByTestId(`lighting-network-check-${utility.id}`).click();

  await expect(page.getByTestId('lighting-network-status-1')).toHaveText('Receiving');
  await expect(page.getByTestId('lighting-network-universe-1')).toContainText('Truss node port 1');
  await expect(page.getByTestId('lighting-network-status-2')).toHaveText('Too few slots');
  await expect(page.getByTestId('lighting-network-beyond-2')).toContainText('Spot 2/500-519');
  await expect(page.getByTestId('lighting-network-status-3')).toHaveText('Not heard here');
  await expect(page.getByTestId('lighting-network-unplanned')).toContainText('U7');
  await expect(page.getByTestId('lighting-network-node-10.0.0.50')).toContainText('port 2 → U2');
  await expect(page.getByTestId('lighting-network-summary')).toContainText(utility.name);
  const asked = await page.evaluate(() => (window as unknown as { __lightAsked: number[][] }).__lightAsked);
  expect(asked).toEqual([[1, 2, 3]]);

  // RDM: the bar matches, the Spot at 2/500 is set to another footprint, and a device at 2/300 is
  // not in the patch (listed, never guessed to be a fixture).
  await page.getByTestId(`lighting-rdm-read-${utility.id}`).click();
  await expect(page.getByTestId('lighting-rdm-summary')).toContainText('3 RDM devices');
  const fixtures = await request.get(`${API_BASE}/api/v1/jobs/${job.id}/fixtures`, { headers });
  const [bar, spot] = await fixtures.json();
  await expect(page.getByTestId(`lighting-rdm-fixture-${bar.id}`)).toContainText('RDM match');
  await expect(page.getByTestId(`lighting-rdm-fixture-${bar.id}`)).toContainText('Acme Bar 8');
  // health (protocol 38): hours and a warning, on the report and on the lamp check's row
  await expect(page.getByTestId('lighting-rdm-health-4d50:00000001')).toHaveText(/Device 5120 h · warning: over temperature/);
  await page.getByTestId('lamp-check').getByText('Lamp check').click();
  await expect(page.getByTestId(`lamp-health-${bar.id}`)).toContainText('warning: over temperature');
  await expect(page.getByTestId(`lighting-rdm-fixture-${spot.id}`)).toContainText('Other mode');
  await expect(page.getByTestId('lighting-rdm-device-4d50:00000003')).toContainText('Not in patch');

  // Set that stray device's address by RDM: the only fixture without a device on its universe
  // (Wash, 2/100) is offered and preselected; the Link gets the fixture's address, and the
  // read-back outcome shows for everyone on the job.
  await page.getByTestId('lighting-rdm-set-4d50:00000003').click();
  await expect(page.getByTestId('lighting-rdm-set-device')).toContainText('4d50:00000003');
  await expect(page.getByTestId('lighting-rdm-set-target')).toHaveText('Move it from 2/300 to 2/100-119');
  await page.getByTestId('lighting-rdm-set-go').click();
  await expect(page.getByTestId('lighting-rdm-set-result')).toContainText('address changed from 300 to 2/100');
  const set = await page.evaluate(() => (window as unknown as { __lightSet: object[] }).__lightSet);
  expect(set).toEqual([{ uid: '4d50:00000003', port_address: 1, address: 100 }]);

  // One job's lighting per Link: linking the same Link to another job moves it, and this job's
  // tab hears about it live.
  const other = await post(request, headers, '/jobs', { title: `Light other ${Date.now()}` });
  await post(request, headers, '/lighting/links', { utility_id: utility.id, job_id: other.id });
  await expect(linked).toBeHidden();
  await expect(page.getByTestId('lighting-network-not-linked')).toBeVisible();

  // Console export on the same tab: neither fixture is in the QLC+ library, so the summary says
  // 0 of 2 matched and lists them as generic dimmers; the download is a .qxw. MA3 gets an MVR.
  await page.getByTestId('lighting-export-qlc').click();
  await expect(page.getByTestId('lighting-export-matched')).toContainText('0 of 3');
  await expect(page.getByTestId('lighting-export-notes')).toContainText('generic dimmer');
  let download = page.waitForEvent('download');
  await page.getByTestId('lighting-export-download').click();
  expect((await download).suggestedFilename()).toMatch(/^Light_check_\d+\.qxw$/);
  await page.getByTestId('lighting-export-mvr').click();
  await page.getByTestId('lighting-export-first-id').fill('101');
  download = page.waitForEvent('download');
  await page.getByTestId('lighting-export-download').click();
  expect((await download).suggestedFilename()).toMatch(/\.mvr$/);

  await page.evaluate(() => (window as unknown as { __lightWs?: WebSocket }).__lightWs?.close());
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});

test('identify flashes a fixture through the linked Link and stops', async ({ page, request }) => {
  // Covers: identify needs the mode's identify channels (asked once, saved on the mode; here the
  // dimmer plus red/green/blue, since an RGB fixture at colour 0 shows nothing), the Link gets the
  // fixture's universe, address and those channels, everyone sees what is flashing (with the
  // Art-Net note), the channels can be reopened from the banner, and Stop ends it.
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const utility = await post(request, headers, '/sync/utilities', { name: `Identify link ${Date.now()}` });
  const job = await post(request, headers, '/jobs', { title: `Identify ${Date.now()}` });
  const type = await post(request, headers, `/jobs/${job.id}/fixture-types`, { name: 'Wash', manufacturer: 'Acme' });
  const mode = await post(request, headers, `/jobs/${job.id}/fixture-types/${type.id}/modes`, { name: '16ch', footprint: 16 });
  const fixture = await post(request, headers, `/jobs/${job.id}/fixtures`, {
    fixture_type_id: type.id,
    fixture_mode_id: mode.id,
    universe: 3,
    dmx_address: 33,
    location: 'Truss 2',
  });
  await post(request, headers, '/lighting/links', { utility_id: utility.id, job_id: job.id });

  await page.goto(`/jobs/${job.id}?view=lights`);
  await fakeLightingLink(page, utility.token);
  await page.getByTestId('identify-toggle').click();
  await page.getByTestId(`identify-${fixture.id}`).click();
  await expect(page.getByTestId('identify-channel-dialog')).toBeVisible();
  await page.getByTestId('identify-channel-0').fill('2');
  for (let i = 0; i < 3; i += 1) await page.getByTestId('identify-channel-add').click();
  await expect(page.getByTestId('identify-channel-3')).toHaveValue('5');
  await page.getByTestId('identify-level-3').fill('128');
  await page.getByTestId('identify-channel-save').click();

  await expect(page.getByTestId('identify-status')).toContainText('Flashing Wash Truss 2 (3/33)');
  await expect(page.getByTestId('identify-mirror')).toContainText('Art-Net has no priority');
  const sent = await page.evaluate(() => (window as unknown as { __identify: Record<string, unknown>[] }).__identify);
  expect(sent[0]).toMatchObject({
    action: 'start',
    universe: 3,
    address: 33,
    artnet_port_address: 2,
    levels: [
      { offset: 2, value: 255 },
      { offset: 3, value: 255 },
      { offset: 4, value: 255 },
      { offset: 5, value: 128 },
    ],
    minutes: 10,
  });

  await page.getByTestId('identify-edit-channels').click();
  await expect(page.getByTestId('identify-channel-3')).toHaveValue('5');
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('identify-channel-dialog')).toBeHidden();

  await page.getByTestId('identify-stop').click();
  await expect(page.getByTestId('identify-status')).toBeHidden();
  const after = await page.evaluate(() => (window as unknown as { __identify: Record<string, unknown>[] }).__identify);
  expect(after[1]).toMatchObject({ action: 'stop' });

  // Live DMX (#399): watch U3; the whole frame then a change arrive, the fixture's channels are
  // outlined and named, the source shows; Stop tells Link to stop listening.
  await page.getByTestId('dmx-monitor').getByText('Live DMX').click();
  await page.getByTestId('dmx-monitor-pick-3').click();
  await page.getByTestId('dmx-monitor-start').click();
  await expect(page.getByTestId('dmx-monitor-live')).toBeVisible();
  await expect(page.getByTestId('dmx-3-33')).toContainText('255');
  await expect(page.getByTestId('dmx-3-33')).toContainText('Wash Truss 2');
  await expect(page.getByTestId('dmx-3-34')).toContainText('128');
  await expect(page.getByTestId('dmx-monitor-sources-3')).toContainText('sACN FOH desk (10.0.0.9) priority 100');
  await page.getByTestId('dmx-monitor-stop').click();
  await expect
    .poll(async () => page.evaluate(() => (window as unknown as { __monitor: { action: string }[] }).__monitor.map((m) => m.action)))
    .toEqual(['watch', 'stop']);
  const watched = await page.evaluate(() => (window as unknown as { __monitor: Record<string, unknown>[] }).__monitor[0]);
  expect(watched).toMatchObject({ universes: [{ universe: 3, artnet_port_address: 2 }], seconds: 30 });

  await page.evaluate(() => (window as unknown as { __lightWs?: WebSocket }).__lightWs?.close());
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});

test('lamp check marks fixtures OK or faulty, live for everyone on the job', async ({ page, request }) => {
  // Covers (#398): OK and faulty marks with a note, a second tap clears a mark, a second browser
  // sees every change live, a fixture not linked to a Stockwire unit can't be sent, and Start over
  // clears the job's check. Sending itself is covered by api/tests/test_lighting_checks.py.
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', { title: `Lamp check ${Date.now()}` });
  const spot = await post(request, headers, `/jobs/${job.id}/fixtures`, {
    fixture_type: 'Spot',
    location: 'Truss 1',
    universe: 1,
    dmx_address: 1,
  });
  const wash = await post(request, headers, `/jobs/${job.id}/fixtures`, {
    fixture_type: 'Wash',
    location: 'Floor',
    universe: 1,
    dmx_address: 20,
  });

  const other = await page.context().newPage();
  await other.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/jobs/${job.id}?view=lights`);
  await other.goto(`/jobs/${job.id}?view=lights`);
  await page.getByTestId('lamp-check').getByText('Lamp check').click();
  await other.getByTestId('lamp-check').getByText('Lamp check').click();
  await expect(other.getByTestId('lamp-progress')).toContainText('0 of 2 checked');

  await page.getByTestId(`lamp-ok-${spot.id}`).click();
  await page.getByTestId(`lamp-faulty-${wash.id}`).click();
  await page.getByTestId(`lamp-note-${wash.id}`).fill('Fan noise');
  await page.getByTestId(`lamp-note-${wash.id}`).press('Enter');

  await expect(other.getByTestId('lamp-progress')).toContainText('2 of 2 checked · 1 faulty');
  await expect(other.getByTestId(`lamp-note-${wash.id}`)).toHaveValue('Fan noise');
  await expect(other.getByTestId(`lamp-send-${wash.id}`)).toBeDisabled();
  await expect(other.getByTestId(`lamp-row-${wash.id}`)).toContainText('Link the fixture to its Stockwire unit first');

  // a second tap on OK takes the fixture back to unchecked
  await page.getByTestId(`lamp-ok-${spot.id}`).click();
  await expect(other.getByTestId('lamp-progress')).toContainText('1 of 2 checked');
  await other.getByTestId('lamp-unchecked-only').click();
  await expect(other.getByTestId(`lamp-row-${spot.id}`)).toBeVisible();
  await expect(other.getByTestId(`lamp-row-${wash.id}`)).toBeHidden();

  await page.getByTestId('lamp-reset').click();
  await page.locator('.q-dialog').getByRole('button', { name: 'OK', exact: true }).click();
  await expect(other.getByTestId('lamp-progress')).toContainText('0 of 2 checked');
  await other.close();
});

test('identify flashes a fixture tapped on the stage plot', async ({ page, request }) => {
  // Covers: on the plot the identify bar sits above the canvas, and with identify on a tap on a
  // placed fixture both selects it and flashes it through the job's Link.
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const utility = await post(request, headers, '/sync/utilities', { name: `Plot identify ${Date.now()}` });
  const job = await post(request, headers, '/jobs', { title: `Plot identify ${Date.now()}` });
  const type = await post(request, headers, `/jobs/${job.id}/fixture-types`, { name: 'Spot', manufacturer: 'Acme' });
  const mode = await post(request, headers, `/jobs/${job.id}/fixture-types/${type.id}/modes`, { name: '8ch', footprint: 8 });
  const patched = await request.patch(`${API_BASE}/api/v1/jobs/${job.id}/fixture-types/${type.id}/modes/${mode.id}`, {
    headers,
    data: { identify_channels: [{ offset: 1, value: 255 }] },
  });
  expect(patched.status(), await patched.text()).toBeLessThan(300);
  const fixture = await post(request, headers, `/jobs/${job.id}/fixtures`, {
    fixture_type_id: type.id,
    fixture_mode_id: mode.id,
    universe: 1,
    dmx_address: 1,
    location: 'Downstage',
  });
  await post(request, headers, '/lighting/links', { utility_id: utility.id, job_id: job.id });

  await page.goto(`/jobs/${job.id}/workspace`);
  await fakeLightingLink(page, utility.token);
  // place the fixture on the plot (the only unplaced gear), then read where it went
  await page.getByTestId('place-gear').first().click();
  const graphUrl = `${API_BASE}/api/v1/jobs/${job.id}/graph`;
  const placed = async () =>
    ((await (await request.get(graphUrl, { headers })).json()).devices as any[]).find(
      (d) => d.attributes?.fixture_id === fixture.id,
    );
  await expect.poll(async () => (await placed())?.canvas_x_cm ?? null).not.toBeNull();
  const device = await placed();

  await page.getByTestId('identify-toggle').click();
  await expect(page.getByTestId('lighting-identify')).toContainText('Tap a fixture on the plot');
  const canvas = page.getByTestId('workspace-canvas');
  await page.getByTestId('canvas-fit').click();
  await page.waitForTimeout(500);
  const raw = (await canvas.boundingBox())!;
  const zoom = Number(await canvas.getAttribute('data-zoom'));
  const MARGIN = 32;
  // canvas_x/y_cm is the item's top-left corner: aim a little inside it
  await page.mouse.click(raw.x + MARGIN + device.canvas_x_cm * zoom + 15, raw.y + MARGIN + device.canvas_y_cm * zoom + 15);
  await expect(page.getByTestId('inspector-name')).toHaveValue(/Spot/);

  await expect(page.getByTestId('identify-status')).toContainText('Flashing Spot Downstage (1/1)');
  const sent = await page.evaluate(() => (window as unknown as { __identify: Record<string, unknown>[] }).__identify);
  expect(sent[0]).toMatchObject({ action: 'start', universe: 1, address: 1, levels: [{ offset: 1, value: 255 }] });

  await page.getByTestId('identify-stop').click();
  await expect(page.getByTestId('identify-status')).toBeHidden();
  await page.evaluate(() => (window as unknown as { __lightWs?: WebSocket }).__lightWs?.close());
  await request.delete(`${API_BASE}/api/v1/sync/utilities/${utility.id}`, { headers });
});
