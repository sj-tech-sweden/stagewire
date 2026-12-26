import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE, placeWithoutChannels } from './helpers';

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

async function seed(page: Page, request: APIRequestContext) {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', {
    title: `E2E Presets ${Date.now()}`,
    venue_width_cm: 1000,
    venue_height_cm: 600,
    stage_width_cm: 600,
    stage_height_cm: 300,
  });
  return { jobId: job.id as string, headers };
}

async function elements(request: APIRequestContext, headers: Record<string, string>, jobId: string) {
  const graph = await (
    await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })
  ).json();
  return graph.devices.filter((d: { kind: string }) => d.kind === 'plot_element');
}

test('presets are grouped by category and a placed one keeps its own overrides', async ({
  page,
  request,
}) => {
  const { jobId, headers } = await seed(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);

  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  // every category has a header; the menu scrolls instead of hiding the later ones
  const menu = page.locator('.q-menu').last();
  for (const header of [
    'Percussion & drums',
    'Guitars & bass',
    'Keys & electronic',
    'Vocals & speech',
    'Brass, winds & strings',
    'Monitoring & technical',
    'Generic',
  ]) {
    await expect(menu).toContainText(header);
  }
  // the poly()-based icons must actually have geometry in the browser (a malformed path starts
  // with "M" but renders nothing), not just in Konva
  for (const id of ['laptop_tracks', 'lectern', 'keyboard', 'camera_position']) {
    const bbox = await page
      .getByTestId(`add-preset-${id}`)
      .locator('svg path')
      .evaluate((el: SVGPathElement) => ({ w: el.getBBox().width, h: el.getBBox().height }));
    expect(bbox.w, id).toBeGreaterThan(0);
    expect(bbox.h, id).toBeGreaterThan(0);
  }
  await page.getByTestId('add-preset-drum_kit').click();
  await placeWithoutChannels(page);

  await expect
    .poll(async () => (await elements(request, headers, jobId))[0]?.attributes?.preset_id)
    .toBe('drum_kit');
  const [item] = await elements(request, headers, jobId);
  expect(item.attributes.element_type).toBe('drum_kit');
  expect(item.attributes.color).toBe('#F5A623');
  expect(item.attributes.scale).toBe(1);
  expect(item.attributes.stack_order).toBe(1);
  // the icon is drawn on the canvas (one preset item)
  await expect(page.getByTestId('workspace-canvas')).toHaveAttribute('data-preset-icons', '1');

  // an override changes only this instance, never the catalogue
  await page.getByTestId('element-scale').fill('2');
  await page.getByTestId('element-scale').press('Enter');
  await expect
    .poll(async () => (await elements(request, headers, jobId))[0]?.attributes?.width_cm)
    .toBe(240);
  expect((await elements(request, headers, jobId))[0].attributes.scale).toBe(2);
});

test('stacking is a visual z-order the user controls from the inspector', async ({
  page,
  request,
}) => {
  const { jobId, headers } = await seed(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);

  // a desk (basic shape) first, then a laptop preset on top of it
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-object-table').click();
  // wait for the desk to land before placing the laptop: nextStackOrder() reads graph.devices, so
  // firing both creates back-to-back would give them the same stack_order on a slow CI worker
  await expect.poll(async () => (await elements(request, headers, jobId)).length).toBe(1);
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-preset-laptop_tracks').click();
  await placeWithoutChannels(page);

  await expect.poll(async () => (await elements(request, headers, jobId)).length).toBe(2);
  const rows = await elements(request, headers, jobId);
  const desk = rows.find((r) => r.attributes.element_type === 'table');
  const laptop = rows.find((r) => r.attributes.preset_id === 'laptop_tracks');
  expect(laptop.attributes.stack_order).toBeGreaterThan(desk.attributes.stack_order);

  const canvas = page.getByTestId('workspace-canvas');
  const order = () => canvas.getAttribute('data-stack-ids');
  await expect.poll(order).toContain(desk.id);
  expect((await order()).indexOf(desk.id)).toBeLessThan((await order()).indexOf(laptop.id));

  // send the laptop to the back: the desk is now drawn last (in front)
  await page.getByTestId('element-send-to-back').click();
  await expect.poll(async () =>
    (await elements(request, headers, jobId)).find((r) => r.id === laptop.id)?.attributes?.stack_order,
  ).toBeLessThan(desk.attributes.stack_order);
  await expect.poll(order).toBeTruthy();
  expect((await order()).indexOf(laptop.id)).toBeLessThan((await order()).indexOf(desk.id));
});

test('scaling a legacy item keeps its own proportions', async ({ page, request }) => {
  const { jobId, headers } = await seed(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);

  // A legacy basic shape (no preset_id) is 160x80; its guessed icon is generic_item (45x45).
  // Scaling must use the stored size, not the guessed preset's default footprint.
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-object-table').click();
  await expect.poll(async () => (await elements(request, headers, jobId)).length).toBe(1);
  await page.getByTestId('element-scale').fill('2');
  await page.getByTestId('element-scale').press('Enter');
  await expect
    .poll(async () => (await elements(request, headers, jobId))[0]?.attributes?.width_cm)
    .toBe(320);
  const [item] = await elements(request, headers, jobId);
  expect(item.attributes.depth_cm).toBe(160);
  expect(item.attributes.scale).toBe(2);
  expect(item.attributes.preset_id ?? '').toBe('');
});

test('a venue base rig places a preset and exposes the same overrides', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name: `E2E Venue presets ${Date.now()}`, venue_width_cm: 800, venue_height_cm: 600 },
  });
  expect(venueRes.status()).toBe(201);
  const venueId = (await venueRes.json()).id as string;

  const rig = async () =>
    (await (await request.get(`${API_BASE}/api/v1/venues/${venueId}/graph`, { headers })).json()).devices;

  await page.goto(`/venues/${venueId}/base-rig`);
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-preset-drum_kit').click();
  await expect.poll(async () => (await rig()).find((d) => d.attributes?.preset_id === 'drum_kit')?.id).toBeTruthy();
  await expect(page.getByTestId('workspace-canvas')).toHaveAttribute('data-preset-icons', '1');

  // select the placed item from the DOM table (a Konva canvas has no pickable label), then edit it
  await page.getByRole('tab', { name: 'All gear' }).click();
  await page
    .getByTestId('workspace-table')
    .locator('tr')
    .filter({ has: page.locator('input[value="Drum kit (full)"]') })
    .locator('td')
    .nth(1)
    .click();
  await page.getByRole('tab', { name: 'Stage' }).click();
  // the venue uses the job's inspector (#267): the same preset block and test ids
  await expect(page.getByTestId('element-preset')).toBeVisible();
  await expect(page.getByTestId('element-color-picker')).toBeVisible();
  await page.getByTestId('element-scale').fill('2');
  await page.getByTestId('element-scale').press('Enter');
  await expect
    .poll(async () => (await rig()).find((d) => d.attributes?.preset_id === 'drum_kit')?.attributes?.width_cm)
    .toBe(240);
});

test('a saved plot without preset fields still renders (backward compatibility)', async ({
  page,
  request,
}) => {
  const { jobId, headers } = await seed(page, request);
  // a legacy plot element, exactly like plots saved before presets existed
  await post(request, headers, `/jobs/${jobId}/plot-elements`, {
    element_type: 'performer',
    label: 'Singer',
    width_cm: 60,
    height_cm: 60,
  });
  await page.goto(`/jobs/${jobId}/workspace`);
  await expect(page.getByTestId('workspace-canvas')).toBeVisible();
  // the legacy item still gets a readable icon via the auto-guess, with neutral stack order
  await expect(page.getByTestId('workspace-canvas')).toHaveAttribute('data-preset-icons', '1');
  const [item] = await elements(request, headers, jobId);
  expect(item.attributes.preset_id ?? '').toBe('');
  expect(item.attributes.stack_order ?? 0).toBe(0);

  // a performer gets a role for the 3D view (the pose and what they hold), standing by default
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-object-performer').click();
  const add = page.getByRole('dialog', { name: 'Add Performer' });
  await add.getByRole('button', { name: 'Add' }).click();
  await expect.poll(async () => (await elements(request, headers, jobId)).length).toBe(2);
  const role = page.getByTestId('performer-role');
  await expect(role).toHaveValue('Standing');
  await role.click();
  await page.getByRole('option', { name: 'Guitarist' }).click();
  await expect
    .poll(async () => (await elements(request, headers, jobId)).map((e) => e.attributes?.performer_role ?? '').sort())
    .toEqual(['', 'guitar']);
  // and a look of their own, to tell them apart: each field keeps the ones set before
  await page.getByTestId('performer-look').click();
  await page.getByTestId('performer-look-hair_style').click();
  await page.getByRole('option', { name: 'Ponytail' }).click();
  await page.getByTestId('performer-look-glasses').click();
  await expect
    .poll(async () => (await elements(request, headers, jobId)).find((e) => e.attributes?.performer_role === 'guitar')?.attributes?.performer_look)
    .toEqual({ hair_style: 'ponytail', glasses: true });
  // A choir is one item. It starts on three area mics; how many mics is a choice, down to one mic
  // per singer for the headcount typed in the dialog. Its headcount and rows are its own fields,
  // and the 3D view draws that many singers.
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-object-choir').click();
  const addChoir = page.getByRole('dialog', { name: 'Add Choir' });
  await expect(addChoir.getByTestId('place-item-channel')).toHaveText([/Choir L/, /Choir C/, /Choir R/]);
  await addChoir.getByTestId('place-item-singers').fill('10');
  await addChoir.getByTestId('place-item-variant').click();
  await page.getByRole('option', { name: /^One mic per singer/ }).click();
  await expect(addChoir.getByTestId('place-item-channel')).toHaveCount(10);
  await expect(addChoir.getByTestId('place-item-channel').last()).toContainText('Choir 10');
  await addChoir.getByRole('button', { name: 'Add' }).click();
  await expect(page.getByTestId('element-channel-row')).toHaveCount(10);
  await expect(page.getByTestId('choir-count')).toHaveValue('10');
  await page.getByTestId('choir-rows').fill('3');
  await page.getByTestId('choir-rows').press('Tab');
  await expect
    .poll(async () => {
      const choir = (await elements(request, headers, jobId)).find((e) => e.attributes?.element_type === 'choir');
      return [choir?.attributes?.choir_count, choir?.attributes?.choir_rows];
    })
    .toEqual([10, 3]);
  // the rows behind the first stand on choir steps unless turned off (saved on the item)
  await expect(page.getByTestId('choir-steps')).toHaveAttribute('aria-checked', 'true');
  await page.getByTestId('choir-steps').click();
  await expect
    .poll(async () => (await elements(request, headers, jobId)).find((e) => e.attributes?.element_type === 'choir')?.attributes?.choir_steps)
    .toBe(false);
  await page.getByTestId('choir-steps').click();
  await expect
    .poll(async () => (await elements(request, headers, jobId)).find((e) => e.attributes?.element_type === 'choir')?.attributes?.choir_steps)
    .toBe(true);
  // both performers are drawn as people in 3D, and the choir as its ten singers
  await page.getByTestId('open-3d').click();
  const viewer = page.getByTestId('viewer-3d');
  await expect(viewer).toBeVisible();
  if ((await viewer.getAttribute('data-webgl')) === 'true') {
    await expect(viewer).toHaveAttribute('data-performers', '2');
    await expect(viewer).toHaveAttribute('data-singers', '10');
  }
});
