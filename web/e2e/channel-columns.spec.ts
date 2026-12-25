import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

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

// A job with a short channel list, opened on the Inputs table at a normal desktop width. The stored
// layout is cleared once up front so each spec starts from the automatic layout.
async function open(page: Page, request: APIRequestContext, width = 1400) {
  await page.setViewportSize({ width, height: 900 });
  await login(page);
  await page.evaluate(() => {
    for (const key of Object.keys(localStorage)) if (key.startsWith('sw_channel_cols')) localStorage.removeItem(key);
  });
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', { title: `Columns ${Date.now()}` });
  const list = await post(request, headers, `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  for (const [n, label] of [[1, 'Kick'], [2, 'Snare'], [3, 'Lead vocal']] as const) {
    await post(request, headers, `/jobs/${job.id}/channel-lists/${list.id}/channels`, { channel_number: n, source_label: label });
  }
  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await expect(page.getByTestId('channel-table')).toBeVisible();
  return job.id as string;
}

const header = (page: Page, label: string) =>
  page.getByTestId('channel-table').locator('th').filter({ hasText: new RegExp(`^\\s*${label}\\s*$`) });
const widthOf = async (page: Page, label: string) => Math.round((await header(page, label).boundingBox())!.width);

test('the automatic layout gives Name room for a name, and the table fits its container', async ({ page, request }) => {
  await open(page, request, 2000); // wide enough for every column at its minimum
  expect(await widthOf(page, 'Name')).toBeGreaterThanOrEqual(150);
  // the compact columns stay compact instead of sharing the space equally
  expect(await widthOf(page, '#')).toBeLessThan(100);
  expect(await widthOf(page, '48V')).toBeLessThan(100);
  const input = page.getByTestId('channel-label').first();
  await expect(input).toHaveValue('Kick');
  // nothing makes the table scroll sideways when there is room
  const [scroll, client] = await page.getByTestId('channel-table').locator('.q-table__middle').first().evaluate((el) => [el.scrollWidth, el.clientWidth]);
  expect(scroll).toBeLessThanOrEqual(client + 2);
});

test('columns can be hidden and the choice is remembered after a reload', async ({ page, request }) => {
  await open(page, request);
  await expect(header(page, 'Notes')).toBeVisible();
  await page.getByTestId('channel-columns').click();
  // required columns cannot be switched off
  await expect(page.getByTestId('channel-col-toggle-name')).toBeDisabled();
  await page.getByTestId('channel-col-toggle-notes').click();
  await page.keyboard.press('Escape');
  await expect(header(page, 'Notes')).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId('channel-table')).toBeVisible();
  await expect(header(page, 'Notes')).toHaveCount(0);
  // the space it freed went to the others: Name is wider than before it was hidden
  expect(await widthOf(page, 'Name')).toBeGreaterThanOrEqual(150);
});

test('a column can be resized by dragging its handle, keeps the width after a reload, and resets', async ({ page, request }) => {
  await open(page, request);
  const before = await widthOf(page, 'Name');
  const handle = page.getByTestId('channel-col-resize-name');
  const box = (await handle.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 40, box.y + box.height / 2, { steps: 4 });
  await page.mouse.move(box.x + box.width / 2 + 80, box.y + box.height / 2, { steps: 4 });
  await page.mouse.up();
  await expect.poll(() => widthOf(page, 'Name')).toBeGreaterThan(before + 60);
  const dragged = await widthOf(page, 'Name');
  await page.reload();
  await expect(page.getByTestId('channel-table')).toBeVisible();
  expect(Math.abs((await widthOf(page, 'Name')) - dragged)).toBeLessThanOrEqual(3);

  // keyboard: a focused handle moves in steps of 10px (40 with Shift)
  await page.getByTestId('channel-col-resize-name').focus();
  await page.keyboard.press('ArrowLeft');
  await expect.poll(() => widthOf(page, 'Name')).toBeLessThan(dragged - 5);

  // double click goes back to the automatic width; Reset layout also brings hidden columns back
  await page.getByTestId('channel-col-resize-name').dblclick();
  await expect.poll(() => widthOf(page, 'Name')).toBeLessThan(dragged - 40);
  await page.getByTestId('channel-columns').click();
  await page.getByTestId('channel-col-toggle-notes').click();
  await expect(header(page, 'Notes')).toHaveCount(0);
  await page.getByTestId('channel-columns-reset').click();
  await expect(header(page, 'Notes')).toBeVisible();
  expect(await widthOf(page, 'Name')).toBeGreaterThanOrEqual(150);
});

test('when the space is too small the table scrolls sideways instead of squeezing Name', async ({ page, request }) => {
  // 1200 is just above the card cut-off (1180); the optional columns push the table past the
  // container so it still proves the table scrolls rather than squeezing Name.
  await open(page, request, 1200);
  await showOptionalColumns(page);
  expect(await widthOf(page, 'Name')).toBeGreaterThanOrEqual(150);
  const [scroll, client] = await page.getByTestId('channel-table').locator('.q-table__middle').first().evaluate((el) => [el.scrollWidth, el.clientWidth]);
  expect(scroll).toBeGreaterThan(client);
  await expect(page.getByTestId('channel-label').first()).toBeVisible();
});

// --- the optional columns: instrument group, colour (picker) and performer ---------------------

type Row = { id: string; attributes: Record<string, unknown> };
async function channelRows(request: APIRequestContext, page: Page, jobId: string): Promise<Row[]> {
  const headers = await authedHeaders(page);
  const lists = (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json()) as Array<{
    channels: Array<{ id: string; channel_number: number; instrument_group: string; color_code: string | null; performer_name: string | null }>;
  }>;
  return lists[0].channels
    .sort((a, b) => a.channel_number - b.channel_number)
    .map((c) => ({ id: c.id, attributes: { instrument_group: c.instrument_group, color_code: c.color_code, performer_name: c.performer_name } }));
}

async function showOptionalColumns(page: Page) {
  await page.getByTestId('channel-columns').click();
  for (const name of ['instrument_group', 'performer_name']) {
    await page.getByTestId(`channel-col-toggle-${name}`).click();
  }
  await page.keyboard.press('Escape');
}

test('colour is visible by default; instrument group and performer are chosen in the Columns menu', async ({ page, request }) => {
  await open(page, request, 2000);
  await expect(header(page, 'Instrument group')).toHaveCount(0);
  await expect(header(page, 'Colour')).toBeVisible();
  await expect(header(page, 'Performer')).toHaveCount(0);
  await showOptionalColumns(page);
  await expect(header(page, 'Instrument group')).toBeVisible();
  await expect(header(page, 'Colour')).toBeVisible();
  await expect(header(page, 'Performer')).toBeVisible();
  // the choice is remembered like any other
  await page.reload();
  await expect(page.getByTestId('channel-table')).toBeVisible();
  await expect(header(page, 'Colour')).toBeVisible();
});

test('instrument group and performer save by themselves', async ({ page, request }) => {
  const jobId = await open(page, request, 2000);
  await showOptionalColumns(page);
  await page.getByTestId('channel-group').first().click();
  await page.getByRole('option', { name: 'Drums' }).click();
  await page.getByTestId('channel-performer').first().fill('Anna');
  await page.getByTestId('channel-performer').first().press('Enter');
  await expect
    .poll(async () => {
      const first = (await channelRows(request, page, jobId))[0].attributes;
      return [first.instrument_group, first.performer_name];
    })
    .toEqual(['drums', 'Anna']);
});

test('the colour column uses a colour picker that stores #rrggbb, and can be cleared', async ({ page, request }) => {
  const jobId = await open(page, request, 2000);
  await showOptionalColumns(page);
  // unset: an empty (dashed) swatch, no text field anywhere in the cell
  const swatch = page.getByTestId('channel-colour').first();
  await expect(swatch).toHaveClass(/channel-swatch--unset/);
  await swatch.click();
  await page.getByTestId('colour-menu').getByRole('button', { name: '#e53935' }).click();
  await page.keyboard.press('Escape');
  await expect.poll(async () => (await channelRows(request, page, jobId))[0].attributes.color_code).toBe('#e53935');
  await expect(swatch).not.toHaveClass(/channel-swatch--unset/);
  await expect(swatch).toHaveCSS('background-color', 'rgb(229, 57, 53)');
  // clear unsets it
  await swatch.click();
  await page.getByTestId('colour-menu').getByRole('button', { name: /clear colour/i }).click();
  await expect.poll(async () => (await channelRows(request, page, jobId))[0].attributes.color_code).toBeNull();
});

test('an old colour name is shown best-effort and is not rewritten', async ({ page, request }) => {
  const jobId = await open(page, request, 2000);
  const headers = await authedHeaders(page);
  const rows = await channelRows(request, page, jobId);
  const res = await request.patch(`${API_BASE}/api/v1/jobs/${jobId}/graph/devices/${rows[1].id}`, {
    headers,
    data: { attributes: { color_code: 'red' }, expected_revision: 1 },
  });
  // (the revision moved on after the first read; fetch it if the guess was wrong)
  if (res.status() === 409) {
    const current = (await res.json()).detail.current;
    await request.patch(`${API_BASE}/api/v1/jobs/${jobId}/graph/devices/${rows[1].id}`, {
      headers,
      data: { attributes: { color_code: 'red' }, expected_revision: current.revision },
    });
  }
  await page.reload();
  await showOptionalColumns(page);
  await expect(page.getByTestId('channel-colour').nth(1)).toHaveCSS('background-color', 'rgb(255, 0, 0)');
  expect((await channelRows(request, page, jobId))[1].attributes.color_code).toBe('red'); // untouched
});

test('the second leg of a stereo pair cannot edit group or colour: it follows the first', async ({ page, request }) => {
  const jobId = await open(page, request, 2000);
  const headers = await authedHeaders(page);
  const lists = (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json()) as Array<{ id: string; channels: Array<{ id: string }> }>;
  const link = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists/${lists[0].id}/console/link`, {
    headers,
    data: { primary_channel_id: lists[0].channels[0].id },
  });
  expect(link.status(), await link.text()).toBeLessThan(300);
  await page.reload();
  await showOptionalColumns(page);
  // Ch 1 is the primary, Ch 2 its secondary leg, Ch 3 is on its own
  await expect(page.getByTestId('channel-colour').nth(0)).toBeEnabled();
  await expect(page.getByTestId('channel-colour').nth(1)).toBeDisabled();
  await expect(page.getByTestId('channel-colour').nth(2)).toBeEnabled();
  // (the test id sits on the select's inner input, which carries the disabled attribute)
  await expect(page.getByTestId('channel-group').nth(1)).toBeDisabled();
  await expect(page.getByTestId('channel-group').nth(0)).toBeEnabled();
});

// Issue #322. One flow covering: the Move channels dialog previews a move (dry run) before it is
// applied, the applied move shows up live in a second tab, a row dragged by its grip with the
// mouse moves too, the same dialog works by tap on a phone-width viewport (where the channels are
// cards), and on a touch screen a quick swipe on the grip moves nothing while a held finger
// drags. The move rules (shifts, pairs, the console's stereo inputs) are pinned down in
// api/tests/test_channel_move.py, the press rules in e2e/unit/rowDrag.spec.ts.
test('channels are moved to another number from the Move channels dialog, live and on a phone', async ({ page, request }) => {
  const jobId = await open(page, request);
  const headers = await authedHeaders(page);
  const numbers = async () => {
    const lists = (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json()) as Array<{
      channels: Array<{ source_label: string; channel_number: number }>;
    }>;
    return Object.fromEntries(lists[0].channels.map((c) => [c.source_label, c.channel_number]));
  };
  const other = await page.context().newPage();
  await other.setViewportSize({ width: 1400, height: 900 });
  await other.goto(`/jobs/${jobId}/workspace?view=lists`);
  await expect(other.getByTestId('channel-table')).toBeVisible();

  await page.getByTestId('move-channels').click();
  await page.getByTestId('move-channels-pick').click();
  // role=option: on a phone the options open as a dialog rather than a menu
  await page.getByRole('option', { name: /Lead vocal/ }).click();
  await page.keyboard.press('Escape');
  // the number field says what it is (a duplicate i18n key once labelled it "Fed from")
  const dialog = page.getByTestId('move-channels-dialog');
  await expect(dialog).toContainText('Move to channel #');
  await expect(dialog).not.toContainText('Fed from');
  await page.getByTestId('move-channels-target').fill('1');
  await expect(page.getByTestId('move-channels-preview')).toContainText('Lead vocal → Ch 1');
  await expect(page.getByTestId('move-channels-preview')).toContainText('2 other channels');
  expect(await numbers()).toEqual({ Kick: 1, Snare: 2, 'Lead vocal': 3 }); // the preview wrote nothing
  await page.getByTestId('move-channels-apply').click();
  await expect.poll(numbers).toEqual({ 'Lead vocal': 1, Kick: 2, Snare: 3 });
  // the dialog closes after the move (until it has, its backdrop would catch the drag below)
  await expect(page.getByTestId('move-channels-dialog')).toBeHidden();
  // the other tab follows without a reload
  await expect(other.getByTestId('channel-label').first()).toHaveValue('Lead vocal');
  await other.close();

  // drag Snare (Ch 3) by its grip onto Ch 1 with the mouse: it takes Ch 1, the others shift down
  const handles = page.getByTestId('channel-drag-handle');
  await handles.nth(2).scrollIntoViewIfNeeded();
  const from = (await handles.nth(2).boundingBox())!;
  const onto = (await handles.nth(0).boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(onto.x + onto.width / 2, onto.y + onto.height / 2, { steps: 8 });
  await page.mouse.up();
  await expect.poll(numbers).toEqual({ Snare: 1, 'Lead vocal': 2, Kick: 3 });

  // phone width: cards instead of the table, the same dialog by tap
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByTestId('channel-cards')).toBeVisible();
  await page.getByTestId('move-channels').click();
  await page.getByTestId('move-channels-pick').click();
  await page.getByRole('option', { name: /Kick/ }).click();
  await page.keyboard.press('Escape');
  await page.getByTestId('move-channels-target').fill('1');
  await expect(page.getByTestId('move-channels-preview')).toBeVisible();
  await page.getByTestId('move-channels-apply').click();
  await expect.poll(numbers).toEqual({ Kick: 1, Snare: 2, 'Lead vocal': 3 });
  await expect(page.getByTestId('move-channels-dialog')).toBeHidden();
  // the name on a card is an input (q-input puts the test id on the <input> itself), so its value,
  // not the card's text, shows the new order
  await expect(page.getByTestId('channel-card').first().getByTestId('channel-card-label')).toHaveValue('Kick');

  // Touch on the grip. Playwright has no touch drag, so the pointer events a finger sends are
  // dispatched at the point (as a browser would, on the element under the finger). A taller phone
  // keeps all three cards on screen, so both ends of the drag have an element under them.
  await page.setViewportSize({ width: 390, height: 1400 });
  await expect(page.getByTestId('channel-drag-handle').nth(2)).toBeInViewport();
  const touch = (type: string, x: number, y: number) =>
    page.evaluate(
      ([type, x, y]) => {
        const at = document.elementFromPoint(x as number, y as number)!;
        const init = { bubbles: true, cancelable: true, pointerId: 7, pointerType: 'touch', isPrimary: true };
        at.dispatchEvent(new PointerEvent(type as string, { ...init, clientX: x as number, clientY: y as number }));
      },
      [type, x, y],
    );
  const centre = async (i: number) => {
    const box = (await page.getByTestId('channel-drag-handle').nth(i).boundingBox())!;
    return [box.x + box.width / 2, box.y + box.height / 2] as const;
  };
  // a quick swipe that starts on Lead vocal's grip is a scroll: nothing is picked up or moved
  const [lx, ly] = await centre(2);
  const [kx, ky] = await centre(0);
  await touch('pointerdown', lx, ly);
  await touch('pointermove', lx, ly - 40);
  await touch('pointermove', kx, ky);
  await touch('pointerup', kx, ky);
  await expect(page.locator('.row-drag-source')).toHaveCount(0);
  expect(await numbers()).toEqual({ Kick: 1, Snare: 2, 'Lead vocal': 3 });
  // held still, the finger picks the card up; dragged onto Ch 1 it takes that number
  await touch('pointerdown', lx, ly);
  await expect(page.getByTestId('channel-card').nth(2)).toHaveClass(/row-drag-source/);
  await touch('pointermove', kx, ky);
  await expect(page.getByTestId('channel-card').first()).toHaveClass(/row-drag-before/);
  await touch('pointerup', kx, ky);
  await expect.poll(numbers).toEqual({ 'Lead vocal': 1, Kick: 2, Snare: 3 });

  // Issue #334: pick Kick and Snare on their cards and rename them "Tom 1", "Tom 2" in one go.
  // The preview writes nothing; Lead vocal, not picked, keeps its name.
  await page.getByTestId('select-rows').click();
  await page.getByTestId('row-pick').nth(1).click();
  await page.getByTestId('row-pick').nth(2).click();
  await page.getByTestId('bulk-edit-open').click();
  await page.getByTestId('bulk-rename-toggle').click(); // renaming is opt-in
  await page.getByTestId('bulk-prefix').fill('Tom');
  await expect(page.getByTestId('bulk-new-name')).toHaveText(['Tom 1', 'Tom 2']);
  expect(await numbers()).toEqual({ 'Lead vocal': 1, Kick: 2, Snare: 3 });
  await page.getByTestId('bulk-apply').click();
  await expect.poll(numbers).toEqual({ 'Lead vocal': 1, 'Tom 1': 2, 'Tom 2': 3 });
  await expect(page.getByTestId('bulk-rows-dialog')).toBeHidden();

  // setting a column offers the same choices as one row: the Type column's list (not free text)
  // and the colour swatches
  const column = async (key: string) => {
    const lists = (await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists`, { headers })).json()) as Array<{
      channels: Array<Record<string, unknown>>;
    }>;
    return Object.fromEntries(lists[0].channels.map((c) => [c.source_label as string, c[key] ?? null]));
  };
  const setColumn = async (label: RegExp) => {
    await page.getByTestId('bulk-edit-open').click();
    await page.getByTestId('bulk-set-toggle').click();
    await page.getByTestId('bulk-field').click();
    await page.getByRole('option', { name: label }).click();
  };
  await setColumn(/^Type$/);
  await page.getByTestId('bulk-value').click();
  await page.getByRole('option', { name: 'DI' }).click();
  await page.getByTestId('bulk-apply').click();
  await expect(page.getByTestId('bulk-rows-dialog')).toBeHidden();
  await expect.poll(() => column('input_type')).toMatchObject({ 'Tom 1': 'di', 'Tom 2': 'di' });
  await setColumn(/^Colour$/);
  await page.getByTestId('bulk-rows-dialog').getByRole('button', { name: 'Choose colour' }).click();
  await page.getByRole('button', { name: '#e53935' }).click();
  await page.keyboard.press('Escape');
  await page.getByTestId('bulk-apply').click();
  await expect(page.getByTestId('bulk-rows-dialog')).toBeHidden();
  await expect.poll(() => column('color_code')).toMatchObject({ 'Tom 1': '#e53935', 'Tom 2': '#e53935' });
  expect((await column('color_code'))['Lead vocal']).not.toBe('#e53935');
  // the mic / device column uses the Mic / device picker, and each channel gets its own device
  // (a typed name makes one per channel, as picking it on each row does)
  await setColumn(/^Mic \/ device$/);
  await page.getByTestId('bulk-value').click();
  await page.keyboard.type('Beta 91');
  await page.getByRole('option', { name: /Beta 91/ }).first().click();
  await page.getByTestId('bulk-apply').click();
  await expect(page.getByTestId('bulk-rows-dialog')).toBeHidden();
  await expect.poll(() => column('device')).toMatchObject({ 'Tom 1': 'Beta 91', 'Tom 2': 'Beta 91' });
  const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
  expect(graph.devices.filter((d: { name: string }) => d.name === 'Beta 91')).toHaveLength(2);
});
