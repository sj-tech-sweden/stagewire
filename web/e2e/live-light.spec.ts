import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ADMIN, ensureAdmin, login, API_BASE } from './helpers';

// Live light in the 3D view: a mode's 3D layout is set from a preset in the fixture library, and
// with the toggle on the job's linked Link (a fake in the page, protocol 40) is asked to listen to
// every universe the fixtures are patched on; the levels it sends light the beams.

test.beforeAll(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function call(request: APIRequestContext, method: 'post' | 'patch', headers: Record<string, string>, path: string, data: object) {
  const res = await request[method](`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

// What the fake console sends: universe 1 has four Dimmer+RGB pars (1, 5, 9, 13), universe 2 two
// 16-bit moving heads (1 and 10: pan, pan fine, tilt, tilt fine, dimmer, R, G, B, W).
function show(universe: number): number[] {
  const levels = new Array(512).fill(0);
  if (universe === 1) {
    const colours = [
      [255, 0, 40],
      [255, 120, 0],
      [0, 80, 255],
      [180, 0, 255],
    ];
    colours.forEach((rgb, i) => {
      levels[i * 4] = 255;
      levels[i * 4 + 1] = rgb[0];
      levels[i * 4 + 2] = rgb[1];
      levels[i * 4 + 3] = rgb[2];
    });
  } else {
    // heads tilted a third of the way to the front, panned a little in towards the centre
    [
      [140, 0, 80, 0, 255, 0, 0, 0, 255],
      [116, 0, 80, 0, 255, 0, 160, 255, 80],
    ].forEach((ch, i) => ch.forEach((v, k) => (levels[i * 9 + k] = v)));
  }
  return levels;
}

async function fakeLink(page: Page, token: string) {
  await page.evaluate(
    ({ url, token, frames }) => {
      const w = window as unknown as { __liveWs?: WebSocket; __watched?: number[][]; __rates?: number[] };
      const ws = new WebSocket(`${url}/api/v1/ws/sync-utilities?token=${encodeURIComponent(token)}`);
      w.__liveWs = ws;
      w.__watched = [];
      w.__rates = [];
      ws.onopen = () =>
        ws.send(
          JSON.stringify({
            type: 'sync.hello',
            payload: { platform: 'e2e', version: '41', console_model: '', capabilities: { protocol: 41, lighting_monitor: true } },
          }),
        );
      // the last watch: like a real Link, the whole universe again every few seconds (its keyframe),
      // so a frame never goes stale between the view's renewals (every 10 s) on a slow machine
      let current: { job_id: string; context: string; universes: { universe: number }[] } | null = null;
      const send = () => {
        if (!current || ws.readyState !== WebSocket.OPEN) return;
        for (const u of current.universes) {
          const sources = [{ kind: 'sacn', name: 'FOH desk', ip: '10.0.0.9', priority: 100 }];
          ws.send(
            JSON.stringify({
              type: 'lighting.monitor.frame',
              payload: { job_id: current.job_id, context: current.context, universe: u.universe, sources, fight: false, levels: frames[u.universe] },
            }),
          );
        }
      };
      setInterval(send, 2000);
      ws.onmessage = (event) => {
        const message = JSON.parse(event.data);
        if (message.type !== 'lighting.monitor' || message.payload.action !== 'watch') return;
        const p = message.payload;
        w.__watched!.push(p.universes.map((u: { universe: number }) => u.universe));
        w.__rates!.push(p.rate);
        current = p;
        send();
      };
    },
    { url: API_BASE.replace(/^http/, 'ws'), token, frames: { 1: show(1), 2: show(2) } },
  );
  await page.waitForFunction(() => (window as unknown as { __liveWs?: WebSocket }).__liveWs?.readyState === WebSocket.OPEN);
}

test('fixtures light up in the 3D view from what the linked Link hears', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const utility = await call(request, 'post', headers, '/sync/utilities', { name: `Live link ${Date.now()}` });
  const job = await call(request, 'post', headers, '/jobs', {
    title: `Live light ${Date.now()}`,
    venue_width_cm: 1400,
    venue_height_cm: 1200,
    stage_width_cm: 1000,
    stage_height_cm: 600,
  });
  await call(request, 'post', headers, '/lighting/links', { utility_id: utility.id, job_id: job.id });

  const par = await call(request, 'post', headers, `/jobs/${job.id}/fixture-types`, { name: 'LED Par', manufacturer: 'Acme' });
  const parMode = await call(request, 'post', headers, `/jobs/${job.id}/fixture-types/${par.id}/modes`, { name: '4ch', footprint: 4 });
  const spot = await call(request, 'post', headers, `/jobs/${job.id}/fixture-types`, { name: 'Wash head', manufacturer: 'Acme' });
  const spotMode = await call(request, 'post', headers, `/jobs/${job.id}/fixture-types/${spot.id}/modes`, { name: '9ch', footprint: 9 });
  // the heads' layout through the API (the par's is set through the dialog below)
  await call(request, 'patch', headers, `/jobs/${job.id}/fixture-types/${spot.id}/modes/${spotMode.id}`, {
    visual: {
      channels: ['pan', 'pan_fine', 'tilt', 'tilt_fine', 'dimmer', 'red', 'green', 'blue', 'white'].map((attribute, i) => ({ offset: i + 1, attribute })),
      beam_deg: 14,
    },
  });
  for (let i = 0; i < 4; i += 1) {
    await call(request, 'post', headers, `/jobs/${job.id}/fixtures`, {
      device_name: `Par ${i + 1}`,
      fixture_type_id: par.id,
      fixture_mode_id: parMode.id,
      universe: 1,
      dmx_address: 1 + i * 4,
    });
  }
  for (let i = 0; i < 2; i += 1) {
    await call(request, 'post', headers, `/jobs/${job.id}/fixtures`, {
      device_name: `Head ${i + 1}`,
      fixture_type_id: spot.id,
      fixture_mode_id: spotMode.id,
      universe: 2,
      dmx_address: 1 + i * 9,
    });
  }
  // a fixture with no layout stays dark, and is named in the status line
  await call(request, 'post', headers, `/jobs/${job.id}/fixtures`, { device_name: 'Blinder', fixture_type: 'Blinder', universe: 3, dmx_address: 1, footprint: 2 });

  // Place them: pars on a front truss tipped down at the stage, heads hung over it.
  const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json();
  const place: Record<string, object> = {
    'Par 1': { canvas_x_cm: 200, canvas_y_cm: 750, canvas_elevation_cm: 550, canvas_pitch: 40 },
    'Par 2': { canvas_x_cm: 400, canvas_y_cm: 750, canvas_elevation_cm: 550, canvas_pitch: 40 },
    'Par 3': { canvas_x_cm: 600, canvas_y_cm: 750, canvas_elevation_cm: 550, canvas_pitch: 40 },
    'Par 4': { canvas_x_cm: 800, canvas_y_cm: 750, canvas_elevation_cm: 550, canvas_pitch: 40 },
    'Head 1': { canvas_x_cm: 250, canvas_y_cm: 150, canvas_elevation_cm: 600 },
    'Head 2': { canvas_x_cm: 750, canvas_y_cm: 150, canvas_elevation_cm: 600 },
    Blinder: { canvas_x_cm: 500, canvas_y_cm: 50, canvas_elevation_cm: 0 },
  };
  for (const node of graph.devices) {
    const where = place[node.name];
    if (!where) continue;
    await call(request, 'patch', headers, `/jobs/${job.id}/graph/devices/${node.id}`, { ...where, expected_revision: node.revision });
  }

  // The par's layout from a preset in the fixture library.
  await page.goto(`/jobs/${job.id}?view=lights`);
  await page.getByTestId('open-library').click();
  await page.getByTestId('library-type').filter({ hasText: 'LED Par' }).click();
  await page.getByTestId('library-mode-visual').first().click();
  await page.getByTestId('fixture-visual-preset-drgb').click();
  await expect(page.getByTestId('fixture-visual-row')).toHaveCount(4);
  // a preset longer than the mode can't be picked
  await expect(page.getByTestId('fixture-visual-preset-head16')).toHaveClass(/disabled/);
  // a moving head's direction is only asked for a mode that pans or tilts
  await expect(page.getByTestId('fixture-visual-head')).toHaveCount(0);
  // the par's white is warm: set by hand, like ranges and pixel cells
  await page.getByText('Colour temperature', { exact: true }).click();
  await page.getByLabel('White (K)').fill('3200');
  await page.getByTestId('fixture-visual-save').click();
  await expect
    .poll(async () => {
      const types = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/fixture-types`, { headers })).json();
      const visual = types.find((t: { id: string }) => t.id === par.id).modes[0].visual;
      return [...visual.channels.map((c: { attribute: string }) => c.attribute), visual.white_k];
    })
    .toEqual(['dimmer', 'red', 'green', 'blue', 3200]);

  // Another type's layouts from the bundled QLC+ library: its modes come with it, pixel cells too.
  const bar = await call(request, 'post', headers, `/jobs/${job.id}/fixture-types`, { name: 'Sky bar' });
  await page.keyboard.press('Escape');
  await page.reload();
  await page.getByTestId('open-library').click();
  await page.getByTestId('library-type').filter({ hasText: 'Sky bar' }).click();
  await page.getByRole('combobox', { name: 'Fill 3D layouts from the QLC+ library' }).locator('visible=true').fill('boomtone sky');
  await page.getByRole('option', { name: /Sky bar 288 LED/ }).click();
  const barModes = async () =>
    (await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/fixture-types`, { headers })).json()).find(
      (t: { id: string }) => t.id === bar.id,
    ).modes;
  await expect.poll(async () => (await barModes()).find((m: { name: string }) => m.name === '24 channels')?.visual.cells?.length).toBe(8);
  // a second fill would replace layouts the type now has: asked first, and cancel keeps them
  await expect(page.getByText('3D layouts filled from BoomToneDJ Sky bar 288 LED')).toBeVisible();
  const qlcBox = page.getByRole('combobox', { name: 'Fill 3D layouts from the QLC+ library' }).locator('visible=true');
  await qlcBox.click();
  await qlcBox.pressSequentially('sky bar 288');
  await expect(qlcBox).toHaveAttribute('aria-expanded', 'true');
  await page.getByRole('option', { name: /Sky bar 288 LED/ }).click();
  const replaceDialog = page.getByRole('dialog').filter({ hasText: 'Replace the 3D layouts?' });
  await expect(replaceDialog).toBeVisible();
  await replaceDialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByText('Replace the 3D layouts?')).toHaveCount(0);
  const barMode = (await barModes()).find((m: { name: string }) => m.name === '24 channels');
  await call(request, 'post', headers, `/jobs/${job.id}/fixtures`, {
    device_name: 'Bar 1',
    fixture_type_id: bar.id,
    fixture_mode_id: barMode.id,
    universe: 2,
    dmx_address: 100,
  });
  const barNode = (await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json()).devices.find(
    (d: { name: string }) => d.name === 'Bar 1',
  );
  await call(request, 'patch', headers, `/jobs/${job.id}/graph/devices/${barNode.id}`, {
    canvas_x_cm: 500,
    canvas_y_cm: 600,
    canvas_elevation_cm: 0,
    expected_revision: barNode.revision,
  });
  await page.keyboard.press('Escape');

  await page.goto(`/jobs/${job.id}`);
  await fakeLink(page, utility.token);
  await page.getByTestId('open-3d').click();
  const viewer = page.getByTestId('viewer-3d');
  await expect(viewer).toHaveAttribute('data-webgl', /true|false/);
  await page.getByTestId('viewer-3d-live').click();
  // asked once for the universes with a layout (3 has none, so it is not watched)
  await expect.poll(() => page.evaluate(() => (window as unknown as { __watched: number[][] }).__watched[0])).toEqual([1, 2]);
  expect(await page.evaluate(() => (window as unknown as { __rates: number[] }).__rates[0])).toBe(10);
  const status = page.getByTestId('viewer-3d-live-status');
  await expect(status).toContainText('Live on U1, U2 · fixtures drawn: 7');
  await expect(status).toContainText('dark, because they have no mode: 1 × Blinder.');
  if ((await viewer.getAttribute('data-webgl')) === 'true') {
    // Detail follows the device and the rig unless one level is picked (utils/frameRate.js; its
    // rules are in unit/frameRate.spec.ts). Picked High: every pool light, shadows from 8 beams.
    await expect(viewer).toHaveAttribute('data-detail', /^(high|medium|low)$/);
    await page.getByTestId('viewer-3d-detail').click();
    await page.getByTestId('viewer-3d-detail-high').click();
    await expect(viewer).toHaveAttribute('data-detail', 'high');
    await expect(viewer).toHaveAttribute('data-shadow-casters', '8');
    // the frame-rate readout shows what it chose, and stays on for this browser
    await page.getByTestId('viewer-3d-detail').click();
    await page.getByTestId('viewer-3d-stats-toggle').click();
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('viewer-3d-stats')).toContainText('High detail');
    await expect(page.getByTestId('viewer-3d-stats')).toContainText('updates/s');
    expect(await page.evaluate(() => [localStorage.getItem('sw.viewDetail'), localStorage.getItem('sw.viewStats')])).toEqual(['high', 'true']);
    // the pars look alike: drawn as instances (4 or more of one size)
    await expect(viewer).not.toHaveAttribute('data-instanced', '0');
    await expect(viewer).toHaveAttribute('data-live', '7');
    // the brightest beams light the stage for real (the pool has 8 lights; the 6 lit fixtures
    // get one each, the bar is dark: the console sends it nothing)
    await expect(viewer).toHaveAttribute('data-live-lit', '6');
    // How smooth depends on the device (protocol 41): the view asks Link for as many updates a
    // second as it draws frames, from 10 up to 30, and says what it chose. The thresholds are pinned
    // in unit/frameRate.spec.ts; here the request reaches Link and the view reports its choice.
    await expect(viewer).toHaveAttribute('data-update-rate', /^(10|15|20|30)$/);
    await expect(viewer).not.toHaveAttribute('data-pixel-ratio', '0');
    // a look that holds still stays lit between Link's keyframes: unit/fixtureVisual.spec.ts
    // ("a frame older than the stale limit is not drawn")
  }
  // a co-editor clears the pars' layout: the view follows without a reload (4 fewer drawn)
  await call(request, 'patch', headers, `/jobs/${job.id}/fixture-types/${par.id}/modes/${parMode.id}`, { visual: null });
  await expect(status).toContainText('fixtures drawn: 3');
  // and names them, with the way to the library
  await expect(status).toContainText('4 × LED Par (4ch)');
  await page.getByTestId('viewer-3d-live-library').click();
  const dark = page.getByTestId('library-type').filter({ hasText: 'LED Par' });
  await expect(dark.getByTestId('library-type-no-layout')).toBeVisible();
  // that type is open already, at the button that sets it
  await expect(dark.getByTestId('library-mode-visual')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('library-type')).toHaveCount(0);
  // the haze slider is there for everyone (it only changes this browser's view)
  await expect(page.getByTestId('viewer-3d-haze')).toBeVisible();

  // Record what the Link hears, save it on the job, and play it back with no desk or Link
  const record = page.getByTestId('viewer-3d-record');
  await record.click();
  await expect(record).toContainText('Stop recording (0:01)');
  await record.click();
  const saveDialog = page.getByRole('dialog').filter({ hasText: 'Save the recording' });
  await saveDialog.getByRole('textbox').fill('Opening song');
  await saveDialog.getByRole('button', { name: 'OK' }).click();
  await expect
    .poll(async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/lighting/recordings`, { headers })).json()).map((r: { name: string; universes: number[] }) => `${r.name} ${r.universes}`))
    // only U2 is watched now: the pars on U1 lost their layout above
    .toEqual(['Opening song 2']);
  await page.getByTestId('viewer-3d-live').click();
  await expect(status).toHaveCount(0);
  await page.getByTestId('viewer-3d-recordings').click();
  await page.getByTestId('viewer-3d-recording').filter({ hasText: 'Opening song' }).click();
  await expect(page.getByTestId('viewer-3d-playing')).toContainText('Playing Opening song');
  // the heads are lit from the recording (the pars have no layout now, the bar got nothing)
  if ((await viewer.getAttribute('data-webgl')) === 'true') await expect(viewer).toHaveAttribute('data-live-lit', '2');
  await page.getByTestId('viewer-3d-play-stop').click();
  await expect(page.getByTestId('viewer-3d-playing')).toHaveCount(0);

  // Simple looks: the rig lit from a look set here, no desk; every patched fixture is drawn, the
  // blinder with no layout too, and live light goes off.
  await page.getByTestId('viewer-3d-looks').click();
  const lookStatus = page.getByTestId('viewer-3d-look-status');
  await expect(lookStatus).toContainText('Look: Warm wash · fixtures drawn: 8');
  await expect(page.getByTestId('viewer-3d-live-status')).toHaveCount(0);
  await expect(page.getByTestId('look-group')).toHaveCount(3); // pars, heads, bars
  if ((await viewer.getAttribute('data-webgl')) === 'true') await expect(viewer).toHaveAttribute('data-live', '8');
  await page.getByTestId('look-builtin-party').click();
  await expect(lookStatus).toContainText('Look: Party');
  // the heads aimed at a spot by tapping it in the view
  await page.getByTestId('look-aim-heads').click();
  await expect(page.getByTestId('viewer-3d-picking')).toBeVisible();
  if ((await viewer.getAttribute('data-webgl')) === 'true') {
    const box = await viewer.boundingBox();
    await viewer.click({ position: { x: box!.width / 2, y: box!.height * 0.6 } });
    await expect(page.getByTestId('viewer-3d-picking')).toHaveCount(0);
    await expect(lookStatus).toContainText('Look: Custom');
    await expect(page.locator('[data-testid="look-group"][data-kind="moving_head"]')).toHaveAttribute('data-position', 'point');
    await page.getByTestId('look-builtin-party').click();
  } else {
    await page.getByTestId('look-aim-heads').click();
  }
  // an edit makes it a look of its own, which can be saved and picked again
  await page.getByTestId('look-colour-par').nth(3).click();
  await expect(lookStatus).toContainText('Look: Custom');
  // white at a colour temperature (tungsten here) is a colour like any other
  await page.getByTestId('look-white-bar').first().click();
  await page.getByTestId('look-name').fill('Opening');
  await page.getByTestId('look-save').click();
  await expect(lookStatus).toContainText('Look: Opening');
  // saved on the job, not in this browser: the crew gets it
  const saved = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/lighting/looks`, { headers })).json();
  expect(saved.map((l: { name: string }) => l.name)).toEqual(['Opening']);
  expect(saved[0].data.groups.bar.colour).toBe('#ffa757');
  // closing the panel keeps the look on, with the drop lines hidden; "Lights off" ends it
  await page.getByTestId('look-close').click();
  await expect(page.getByTestId('look-saved')).toHaveCount(0);
  await expect(lookStatus).toContainText('Look: Opening');
  await expect(viewer).toHaveAttribute('data-guides', 'hidden');
  await page.getByTestId('viewer-3d-look-off').click();
  await expect(lookStatus).toHaveCount(0);
  await expect(viewer).toHaveAttribute('data-guides', 'shown');
  // a tap on a fixture, dark or lit, names it and its patch (from above, searching the view for one)
  if ((await viewer.getAttribute('data-webgl')) === 'true') {
    await page.getByTestId('viewer-3d-camera').click();
    await page.getByTestId('viewer-3d-camera-top').click();
    await expect(viewer).toHaveAttribute('data-camera', 'top');
    const box = (await viewer.boundingBox())!;
    const info = page.getByTestId('aim-fixture-patch');
    search: for (let y = 0.1; y < 0.95; y += 0.05) {
      for (let x = 0.05; x < 0.97; x += 0.03) {
        await page.mouse.click(box.x + box.width * x, box.y + box.height * y);
        if (await info.count()) break search;
      }
    }
    await expect(info).toHaveText(/^Universe [123], address \d+(–\d+)?$/);
    await expect(page.getByTestId('aim-fixture-info')).toContainText('Turn on live light or a look to aim it here.');
    await expect(page.getByTestId('aim-pick')).toHaveCount(0);
    await page.getByTestId('aim-back').click();
  }
  // stand-in people on the stage, kept per browser
  await page.getByTestId('viewer-3d-people').click();
  if ((await viewer.getAttribute('data-webgl')) === 'true') await expect(viewer).toHaveAttribute('data-people', /^[2-5]$/);
  expect(await page.evaluate(() => localStorage.getItem('sw.standIns'))).toBe('true');
  await page.getByTestId('viewer-3d-people').click();
  await expect(viewer).toHaveAttribute('data-people', '0');
  await page.getByTestId('viewer-3d-looks').click();
  await expect(page.getByTestId('look-saved')).toHaveText(/Opening/);
  await expect(lookStatus).toContainText('Look: Opening');

  // on a phone the panel is a sheet under the scene: swiping its bar down closes it, the look stays
  await page.setViewportSize({ width: 412, height: 915 });
  const handle = page.getByTestId('viewer-3d-sheet-handle');
  await expect(handle).toBeVisible();
  const grip = (await handle.boundingBox())!;
  await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
  await page.mouse.down();
  await page.mouse.move(grip.x + grip.width / 2, grip.y + 30, { steps: 3 });
  await page.mouse.move(grip.x + grip.width / 2, grip.y + 120, { steps: 3 });
  await page.mouse.up();
  await expect(page.getByTestId('look-saved')).toHaveCount(0);
  await expect(lookStatus).toContainText('Look: Opening');
});


test("GDTF Share: the organisation's own login in Settings turns on the search in the fixture library", async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, 'post', headers, '/jobs', { title: `GDTF ${Date.now()}` });
  await call(request, 'post', headers, `/jobs/${job.id}/fixture-types`, { name: 'Spot' });
  try {
    // the form waits for the saved login: it would replace what was typed before it arrived
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route('**/api/v1/settings/gdtf-share', async (route) => {
      if (route.request().method() === 'GET') await held;
      await route.continue();
    });
    await page.goto('/settings');
    await page.getByTestId('settings-tab-gdtf').click();
    await expect(page.getByTestId('gdtf-share-user')).toBeDisabled();
    release();
    await page.getByTestId('gdtf-share-user').fill('acme');
    await page.getByTestId('gdtf-share-password').fill('s3cret');
    await page.getByTestId('gdtf-share-enabled').click();
    await page.getByTestId('gdtf-share-save').click();
    // the password is kept, never sent back
    await expect(page.getByTestId('gdtf-share-password')).toHaveValue('');
    await expect(page.getByText('A password is saved')).toBeVisible();
    await expect(page.getByTestId('powered-by-gdtf')).toBeVisible();

    await page.goto(`/jobs/${job.id}?view=lights`);
    await page.getByTestId('open-library').click();
    await page.getByTestId('library-type').filter({ hasText: 'Spot' }).click();
    await expect(page.getByRole('combobox', { name: 'Fill modes and 3D layouts from GDTF Share' })).toBeVisible();
    await expect(page.getByTestId('powered-by-gdtf')).toBeVisible();
  } finally {
    const res = await request.put(`${API_BASE}/api/v1/settings/gdtf-share`, { headers, data: { enabled: false, user: '' } });
    expect(res.status()).toBe(200);
  }
});

// Stagewire Console (a program on the lighting computer) signs in with a code that a person allows
// here, and then feeds the 3D view itself: no Link is linked to this job.
test('a console connects with a code and lights the 3D view without a Link', async ({ page, request }) => {
  const started = await request.post(`${API_BASE}/api/v1/auth/devices/start`, { data: { name: 'Console on FOH' } });
  const device = await started.json();
  const collect = () => request.post(`${API_BASE}/api/v1/auth/devices/collect`, { data: { device_code: device.device_code } });
  expect((await collect()).status()).toBe(202);

  // the console opens this address in the browser: sign in first, then straight to the question
  await page.goto(device.path);
  await expect(page).toHaveURL(/login/);
  await page.locator('input[type="email"]').fill(ADMIN.email);
  await page.locator('input[type="password"]').fill(ADMIN.password);
  await page.getByRole('button', { name: /sign in/i }).click();
  await expect(page.getByTestId('connect-page')).toContainText('Connect Console on FOH?');
  await expect(page.getByTestId('connect-code')).toContainText(device.user_code);
  await page.getByTestId('connect-allow').click();
  await expect(page.getByTestId('connect-done')).toContainText('Console on FOH is connected');
  const session = await collect();
  expect(session.status()).toBe(200);
  const token = (await session.json()).access_token as string;
  // the code works once
  expect((await collect()).status()).toBe(404);

  const headers = { Authorization: `Bearer ${token}` };
  const job = await call(request, 'post', headers, '/jobs', { title: `Console light ${Date.now()}`, stage_width_cm: 1000, stage_height_cm: 600 });
  // Nobody sets a 3D layout here: Stagewire knows this fixture from the QLC+ library, and fills it in
  // when live light starts (api known_layouts.py)
  const par = await call(request, 'post', headers, `/jobs/${job.id}/fixture-types`, { name: 'Tricolor Mini Par', manufacturer: 'CLF' });
  const mode = await call(request, 'post', headers, `/jobs/${job.id}/fixture-types/${par.id}/modes`, { name: '4 channel', footprint: 4 });
  await call(request, 'post', headers, `/jobs/${job.id}/fixtures`, {
    device_name: 'Par 1', fixture_type_id: par.id, fixture_mode_id: mode.id, universe: 1, dmx_address: 1,
  });
  const node = (await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json()).devices[0];
  await call(request, 'patch', headers, `/jobs/${job.id}/graph/devices/${node.id}`, {
    canvas_x_cm: 500, canvas_y_cm: 300, canvas_elevation_cm: 500, expected_revision: node.revision,
  });

  await page.goto(`/jobs/${job.id}`);
  await page.getByTestId('open-3d').waitFor();
  // the console, played by the page: it says hello, and sends light only once it is asked to
  await page.evaluate(
    ({ url, levels }) => {
      const w = window as unknown as { __wanted: number };
      w.__wanted = 0;
      const ws = new WebSocket(url);
      const say = (type: string, payload: object) => ws.send(JSON.stringify({ type, payload }));
      ws.onopen = () => {
        say('lighting.console.hello', { name: 'FOH desk' });
        setInterval(() => say('lighting.console.hello', { name: 'FOH desk' }), 10_000);
      };
      ws.onmessage = (event) => {
        if (JSON.parse(event.data).type !== 'lighting.console.wanted') return;
        w.__wanted += 1;
        if (w.__wanted === 1) setInterval(() => say('lighting.console.frame', { universe: 1, sources: [], fight: false, levels }), 1000);
      };
    },
    { url: `${API_BASE.replace(/^http/, 'ws')}/api/v1/ws/jobs/${job.id}?token=${encodeURIComponent(token)}`, levels: show(1) },
  );
  await expect
    .poll(async () => (await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/lighting/console`, { headers })).json()).name)
    .toBe('FOH desk');
  await page.getByTestId('open-3d').click();
  expect(await page.evaluate(() => (window as unknown as { __wanted: number }).__wanted)).toBe(0);
  await page.getByTestId('viewer-3d-live').click();
  const status = page.getByTestId('viewer-3d-live-status');
  await expect(status).toContainText('Live on U1');
  await expect(status).toContainText('straight from FOH desk');
  await expect(status).not.toContainText('dark');
  const viewer = page.getByTestId('viewer-3d');
  if ((await viewer.getAttribute('data-webgl')) === 'true') await expect(viewer).toHaveAttribute('data-live-lit', '1');
});
