import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Channel templates (issue #323): a plot item brings its channels to the channel list. The rules
// for where they go (empty rows first, stereo pairs, new numbers) are pinned by pytest
// (test_channel_allocation.py, test_place_plot_item.py); these tests cover what only the browser
// shows: the add/duplicate dialog, the delete question and the company-wide editor with live sync.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

type Headers = Record<string, string>;

async function authedHeaders(page: Page): Promise<Headers> {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function post(request: APIRequestContext, headers: Headers, path: string, data: object) {
  const res = await request.post(`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

type Channel = { id: string; channel_number: number; source_label: string };
type Element = { id: string; element_type: string; linked_channel_ids: string[] | null };

test('adding, duplicating and deleting a drum kit fills and frees the channel list', async ({
  page,
  request,
}) => {
  // Covers: the variant picker (Jazz instead of the default), the dry-run numbers with empty rows
  // from a mixer import reused first, a duplicate starting on the original's variant with a channel
  // unticked, delete with its channels (the default) and with "keep", a performer's default vocal,
  // Cancel on a phone adding nothing, and the "Patch this channel…" offer after an add (#333).
  // Also the selection shared by the plot and the list (issue #324): the kit selected on the plot
  // lights its rows, a row picks its item back on the plot (inspector on a desktop, outline only on
  // a phone), and stereo partners light together. And "Follow console" (issue #339): the channel
  // in PAFL, sent by Link as `mixer.selection` on the job socket (injected here; Link and the API
  // side are pinned by pytest), moves the selection.
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', {
    title: `E2E Plot templates ${Date.now()}`,
    venue_width_cm: 1000,
    venue_height_cm: 600,
    stage_width_cm: 600,
    stage_height_cm: 300,
  });
  const list = await post(request, headers, `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  // a mixer import's empty rows ("Ch N") with one real channel among them
  for (let n = 1; n <= 8; n += 1) {
    await post(request, headers, `/jobs/${job.id}/channel-lists/${list.id}/channels`, {
      channel_number: n,
      source_label: n === 2 ? 'Lead Vox' : `Ch ${n}`,
    });
  }
  const channels = async () => {
    const lists = await (
      await request.get(`${API_BASE}/api/v1/jobs/${job.id}/channel-lists`, { headers })
    ).json();
    return Object.fromEntries(
      (lists[0].channels as Channel[]).map((c) => [c.channel_number, c.source_label]),
    );
  };
  const elements = async () =>
    (await (
      await request.get(`${API_BASE}/api/v1/jobs/${job.id}/plot-elements`, { headers })
    ).json()) as Element[];

  // the job socket stays connected to the server; the test only adds what Link would cause
  let jobSocket: { send: (message: string) => void } | null = null;
  await page.routeWebSocket(/\/ws\/jobs\//, (ws) => {
    jobSocket = ws;
    ws.connectToServer();
  });
  const pafl = (numbers: number[]) =>
    jobSocket!.send(JSON.stringify({ type: 'mixer.selection', payload: { list_id: list.id, numbers } }));
  await page.goto(`/jobs/${job.id}/workspace`);
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-preset-drum_kit').click();
  const dialog = page.getByTestId('place-item-dialog');
  await expect(dialog).toBeVisible();
  await page.getByTestId('place-item-variant').click();
  await page.locator('.q-menu .q-item', { hasText: /^Jazz/ }).click();
  await expect(page.getByTestId('place-item-channel')).toHaveCount(3);
  // Kick and Snare take the empty rows 1 and 3 (2 is Lead Vox); OH takes 5/6 (odd/even)
  const numbers = page.getByTestId('place-item-number');
  await expect(numbers.nth(0)).toContainText('1');
  await expect(numbers.nth(1)).toContainText('3');
  await expect(numbers.nth(2)).toContainText('5/6');
  await expect(page.getByTestId('place-item-summary')).toContainText('4');
  await page.getByTestId('place-item-confirm').click();
  await expect(dialog).toBeHidden();

  await expect
    .poll(channels)
    .toEqual({ 1: 'Kick', 2: 'Lead Vox', 3: 'Snare', 4: 'Ch 4', 5: 'OH L', 6: 'OH R', 7: 'Ch 7', 8: 'Ch 8' });
  await expect.poll(async () => (await elements())[0]?.linked_channel_ids?.length).toBe(4);
  // the new channels show in the list editor without a reload
  await expect(page.getByTestId('element-inspector')).toBeVisible();

  // shared selection (#324): the kit, selected on the plot, lights rows 1, 3, 5 and 6 in the list
  const kitId = (await elements())[0].id;
  const canvas = page.getByTestId('workspace-canvas');
  const tabs = page.getByTestId('mode-toggle').getByRole('tab');
  await expect(canvas).toHaveAttribute('data-selected', kitId);
  await tabs.filter({ hasText: 'Sound' }).click();
  const rows = page.getByTestId('channel-table').locator('tbody tr');
  const lit = page.getByTestId('channel-table').locator('tbody tr.channel-row--lit');
  await expect(lit).toHaveCount(4);
  await expect(rows.nth(1)).not.toHaveClass(/channel-row--lit/);
  // ... and the same four in the console's soft patch and the mic plan (show-only there)
  await page.getByTestId('console-tab-patch').click();
  await expect(page.locator('[data-testid="console-patch-card"].lit')).toHaveCount(4);
  await page.getByTestId('console-tab-micplan').click();
  await expect(page.locator('[data-testid="micplan-channels"] .mic-cell--lit')).toHaveCount(4);
  await page.getByTestId('console-tab-inputs').click();
  // a row of no item lights only itself, and the kit's inspector closes rather than go stale
  await page.getByTestId('channel-label').nth(1).click();
  await expect(lit).toHaveCount(1);
  await expect(page.getByTestId('element-inspector')).toBeHidden();
  // OH R (row 6) belongs to the kit: the whole kit lights, and the plot shows it selected
  await page.getByTestId('channel-label').nth(5).click();
  await expect(lit).toHaveCount(4);
  // a row's own controls are not a pick: ticking 48V on Lead Vox keeps the kit lit
  await rows.nth(1).locator('.q-checkbox').first().click();
  await expect(lit).toHaveCount(4);
  // following the console is off by default: a PAFL changes nothing
  const follow = page.getByTestId('follow-console');
  await expect(follow).toHaveAttribute('aria-checked', 'false');
  pafl([2]);
  await expect(rows.nth(1)).not.toHaveClass(/channel-row--lit/);
  await expect(lit).toHaveCount(4);
  // on: Lead Vox in PAFL lights only its row; OH L lights the kit (and picks it for the plot)
  await follow.click();
  await expect(follow).toHaveAttribute('aria-checked', 'true');
  pafl([2]);
  await expect(lit).toHaveCount(1);
  await expect(rows.nth(1)).toHaveClass(/channel-row--lit/);
  pafl([5]);
  await expect(lit).toHaveCount(4);
  // nothing (or several inputs) in PAFL clears it
  pafl([]);
  await expect(lit).toHaveCount(0);
  pafl([5]);
  await expect(lit).toHaveCount(4);
  // a pick by hand turns following off, so the console no longer moves it
  await page.getByTestId('channel-label').nth(5).click();
  await expect(follow).toHaveAttribute('aria-checked', 'false');
  pafl([2]);
  await expect(lit).toHaveCount(4);
  await expect(rows.nth(1)).not.toHaveClass(/channel-row--lit/);
  await tabs.filter({ hasText: 'Stage plot' }).click();
  await expect(canvas).toHaveAttribute('data-selected', kitId);
  await expect(page.getByTestId('element-inspector')).toBeVisible();

  // a duplicate asks again, on Jazz; without OH it takes the next empty rows (4 and 7)
  await page.getByTestId('device-duplicate').click();
  await expect(dialog).toBeVisible();
  await expect(page.getByTestId('place-item-variant')).toHaveValue(/^Jazz/);
  await page.getByTestId('place-item-tick-2').click();
  await expect(numbers.nth(1)).toContainText('7');
  await page.getByTestId('place-item-confirm').click();
  await expect.poll(async () => (await elements()).length).toBe(2);
  await expect.poll(async () => (await channels())[4]).toBe('Kick');
  expect((await channels())[7]).toBe('Snare');

  // delete the copy (selected after the duplicate): "delete the channels too" is the default
  await page.getByTestId('device-remove').click();
  const question = page.locator('.q-dialog').filter({ hasText: /2 channel/ });
  await expect(question).toBeVisible();
  await question.getByRole('button', { name: 'Remove device' }).click();
  await expect.poll(async () => (await elements()).length).toBe(1);
  await expect
    .poll(channels)
    .toEqual({ 1: 'Kick', 2: 'Lead Vox', 3: 'Snare', 5: 'OH L', 6: 'OH R', 8: 'Ch 8' });

  // a performer brings its vocal (the default variant) into the last empty row; deleted with
  // "keep", the channel stays in the list. Lead Vox (2) is patched into a stagebox first, so the
  // new channel is offered "Patch this channel…" (#333): the ripple dialog with only Vocal in it,
  // stepping Lead Vox's In 2 on to In 3 (rows in between are not touched)
  const box = await post(request, headers, `/jobs/${job.id}/devices`, {
    name: 'SB1',
    device_type: 'analog_stagebox',
    ports: [{ id: 'in-xlr3', direction: 'in', connector: 'xlr3', count: 16 }],
  });
  const leadVox = ((await (
    await request.get(`${API_BASE}/api/v1/jobs/${job.id}/channel-lists`, { headers })
  ).json())[0].channels as Channel[]).find((c) => c.channel_number === 2)!;
  const chain = await request.put(`${API_BASE}/api/v1/jobs/${job.id}/graph/channels/${leadVox.id}/chain`, {
    headers,
    data: { steps: [{ device_id: box.id, in_port: 'in-xlr3', in_socket: 2 }] },
  });
  expect(chain.status(), await chain.text()).toBeLessThan(300);
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-object-performer').click();
  await expect(dialog).toBeVisible();
  await page.getByTestId('place-item-confirm').click();
  await expect.poll(async () => (await channels())[8]).toBe('Vocal');
  await page.getByTestId('ripple-placed-offer').click();
  const ripple = page.getByTestId('ripple-dialog');
  await expect(ripple.getByTestId('ripple-fixed-rows')).toContainText('8 Vocal');
  await expect(ripple.getByTestId('ripple-row')).toHaveCount(1);
  await expect(ripple.getByTestId('ripple-cell')).toHaveText(['3']);
  await ripple.getByTestId('ripple-apply').click();
  await expect(ripple).toBeHidden();
  const vocalPoints = async () => {
    const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/graph`, { headers })).json();
    const vocal = graph.devices.find(
      (d: { kind: string; attributes: Record<string, unknown> }) =>
        d.kind === 'channel' && d.attributes.channel_number === 8,
    );
    return (vocal?.attributes?.points || []).map((p: Record<string, unknown>) => [p.device_id, p.in_socket]);
  };
  await expect.poll(vocalPoints).toEqual([[box.id, 3]]);
  await page.getByTestId('device-remove').click();
  const one = page.locator('.q-dialog').filter({ hasText: /1 channel/ });
  await one.getByText('Keep the channels (unlink them)').click();
  await one.getByRole('button', { name: 'Remove device' }).click();
  await expect.poll(async () => (await elements()).length).toBe(1);
  expect((await channels())[8]).toBe('Vocal');

  // A performer can take channels the list already has instead of new ones: the named rows on no
  // item are offered (not "Ch 4" and the like, which are filled anyway), and picking one switches
  // the dialog to no new channels. The pick order is the item's channel order.
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-object-performer').click();
  await expect(dialog).toBeVisible();
  await page.getByTestId('place-item-existing').click();
  const free = page.locator('.q-menu .q-item');
  await expect(free).toHaveText(['2 Lead Vox', '8 Vocal']);
  await free.filter({ hasText: '8 Vocal' }).click();
  await free.filter({ hasText: '2 Lead Vox' }).click();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('place-item-variant')).toHaveValue('No channels');
  await page.getByTestId('place-item-confirm').click();
  await expect(dialog).toBeHidden();
  const byNumber = Object.fromEntries(
    ((await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/channel-lists`, { headers })).json())[0]
      .channels as Channel[]).map((c) => [c.channel_number, String(c.id)]),
  );
  await expect
    .poll(async () => (await elements()).find((e) => e.element_type === 'performer')?.linked_channel_ids?.map(String))
    .toEqual([byNumber[8], byNumber[2]]);
  // no channel was added for it
  expect(Object.keys(await channels())).toHaveLength(6);
  await expect(page.getByTestId('element-channel-row')).toHaveText([/8\s*Vocal/, /2\s*Lead Vox/]);
  await page.getByTestId('device-remove').click();
  const two = page.locator('.q-dialog').filter({ hasText: /2 channel/ });
  await two.getByText('Keep the channels (unlink them)').click();
  await two.getByRole('button', { name: 'Remove device' }).click();
  await expect.poll(async () => (await elements()).length).toBe(1);

  // on a phone the dialog fills the screen; Cancel adds nothing
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-preset-drum_kit').click();
  await expect(dialog).toBeVisible();
  // (polled: the dialog grows in with an animation)
  await expect.poll(async () => (await dialog.boundingBox())?.width).toBeGreaterThan(380);
  await expect(page.getByTestId('place-item-confirm')).toBeInViewport();
  await page.getByTestId('place-item-tick-0').click();
  await page.getByTestId('place-item-cancel').click();
  await expect(dialog).toBeHidden();
  // a channel unticked last time starts ticked again on the next open (same variant)
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-preset-drum_kit').click();
  await expect(page.getByTestId('place-item-tick-0')).toHaveAttribute('aria-checked', 'true');
  await page.getByTestId('place-item-cancel').click();
  await expect(dialog).toBeHidden();
  await expect.poll(async () => (await elements()).length).toBe(1);

  // shared selection on a phone: the list is cards; a tapped card lights the kit's four channels and
  // the plot then points the kit out (a hint, not a selection) without covering it with the sheet
  await tabs.filter({ hasText: 'Sound' }).click();
  const cards = page.getByTestId('channel-card');
  await cards.first().locator('.text-caption').first().click();
  await expect(page.locator('[data-testid="channel-card"].channel-row--lit')).toHaveCount(4);
  await tabs.filter({ hasText: 'Stage plot' }).click();
  await expect(canvas).toHaveAttribute('data-hint', kitId);
  await expect(canvas).toHaveAttribute('data-selected', '');
  await expect(page.getByTestId('element-inspector')).toBeHidden();
  // and back to the list: still lit
  await tabs.filter({ hasText: 'Sound' }).click();
  await expect(page.locator('[data-testid="channel-card"].channel-row--lit')).toHaveCount(4);
});

test('an admin edits a channel template and another open editor follows live', async ({
  page,
  browser,
  request,
}) => {
  // The set is company-wide app state: this test edits only the DJ rig (no other test uses it)
  // and resets everything to the defaults when it ends, pass or fail.
  await login(page);
  const headers = await authedHeaders(page);
  const other = await browser.newPage();
  try {
    await login(other);
    for (const p of [page, other]) {
      await p.goto('/settings');
      await p.getByTestId('settings-tab-templates').click();
      await p.getByTestId('channel-templates-item').click();
      await p.locator('.q-menu .q-item', { hasText: /^DJ/ }).click();
    }
    const name = `Club ${Date.now()}`;
    await page.getByTestId('channel-template-variant-name').first().fill(name);
    await page.getByTestId('channel-template-add-channel').first().click();
    await page.getByTestId('channel-template-channel-name').last().fill('Booth mic');
    await page.getByTestId('channel-templates-save').click();

    // the server has it, and the other editor shows it without a reload
    await expect
      .poll(async () => {
        const set = await (
          await request.get(`${API_BASE}/api/v1/settings/channel-templates`, { headers })
        ).json();
        const dj = set.items.find((i: { item_type: string }) => i.item_type === 'dj_rig');
        return [dj.variants[0].name, dj.variants[0].channels.at(-1).name];
      })
      .toEqual([name, 'Booth mic']);
    await expect(other.getByTestId('channel-template-variant-name').first()).toHaveValue(name);

    // with unsaved edits the other editor keeps its draft and is told a save happened elsewhere
    await other.getByTestId('channel-template-variant-name').first().fill('Draft');
    await page.getByTestId('channel-template-variant-name').first().fill(`${name} 2`);
    await page.getByTestId('channel-templates-save').click();
    await expect(other.getByText('Another admin saved the channel templates')).toBeVisible();
    await expect(other.getByTestId('channel-template-variant-name').first()).toHaveValue('Draft');
  } finally {
    await request.delete(`${API_BASE}/api/v1/settings/channel-templates`, { headers });
    await other.close();
  }
});
