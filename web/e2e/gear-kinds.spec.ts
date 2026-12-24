import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE, placeWithoutChannels } from './helpers';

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

async function seed(page: Page, request: APIRequestContext) {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', {
    title: `E2E Gear kinds ${Date.now()}`,
    venue_width_cm: 1000,
    venue_height_cm: 600,
    stage_width_cm: 600,
    stage_height_cm: 300,
  });
  return { jobId: job.id as string, headers };
}

async function nodes(request: APIRequestContext, headers: Record<string, string>, jobId: string) {
  const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
  return graph.devices as { kind: string; name: string; canvas_rotation: number; attributes: Record<string, unknown> }[];
}

test('the gear dropdown places the new kinds, and "Add object" no longer offers them', async ({ page, request }) => {
  const { jobId, headers } = await seed(page, request);
  await page.goto(`/jobs/${jobId}/workspace`);

  // gear: a stagebox makes a stagebox device behind it, a condenser mic a device of its own
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-gear-element').click();
  await page.getByTestId('add-gear-stagebox').click();
  await expect
    .poll(async () => (await nodes(request, headers, jobId)).some((n) => n.kind === 'analog_stagebox'))
    .toBe(true);
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-gear-element').click();
  await page.getByTestId('add-gear-mic_condenser').click();
  await placeWithoutChannels(page);
  await expect
    .poll(async () =>
      (await nodes(request, headers, jobId)).filter((n) => n.kind === 'plot_element').map((n) => n.attributes.element_type),
    )
    .toEqual(expect.arrayContaining(['stagebox', 'mic_condenser']));
  // each kind has its own SVG icon in the dropdown
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-gear-element').click();
  await expect(page.getByTestId('add-gear-speaker_side').locator('svg path')).toHaveCount(1);
  // Escape closes the gear list, then the Add menu
  await page.keyboard.press('Escape');
  await page.keyboard.press('Escape');
  await expect(page.locator('.q-menu')).toHaveCount(0);

  // objects: the mics, speakers and stage I/O presets moved to the gear dropdown
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await expect(page.getByTestId('add-preset-drum_kit')).toBeVisible();
  for (const id of ['stagebox_drop', 'floor_wedge', 'pa_speaker', 'wireless_handheld']) {
    await expect(page.getByTestId(`add-preset-${id}`)).toHaveCount(0);
  }
});

test('an object and a piece of gear can both be turned and brought to the front or back', async ({ page, request }) => {
  const { jobId, headers } = await seed(page, request);
  // a placed gear device, made through the API
  await post(request, headers, `/jobs/${jobId}/graph/devices/batch`, [
    { domain: 'audio', kind: 'analog_stagebox', name: 'Box A', ports: [], canvas_x_cm: 100, canvas_y_cm: 150, canvas_rotation: 0 },
  ]);
  await page.goto(`/jobs/${jobId}/workspace`);

  // the object: a drum kit is selected right after it is added, so its inspector is open
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-preset-drum_kit').click();
  await placeWithoutChannels(page);
  const drums = async () => (await nodes(request, headers, jobId)).find((n) => n.kind === 'plot_element');
  await page.getByTestId('element-rotate-right').click();
  await expect.poll(async () => (await drums())?.canvas_rotation).toBe(90);
  await page.getByTestId('element-rotation').fill('225');
  await page.getByTestId('element-rotation').press('Enter');
  await expect.poll(async () => (await drums())?.canvas_rotation).toBe(225);
  await page.getByTestId('element-send-to-back').click();
  await expect.poll(async () => Number((await drums())?.attributes.stack_order)).toBeLessThan(0);

  // the gear device: the same two controls, under their own ids
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();
  await expect(page.getByTestId('device-editor')).toBeVisible();
  await page.getByTestId('inspect-device').first().click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('Box A');
  const box = async () => (await nodes(request, headers, jobId)).find((n) => n.name === 'Box A');
  await page.getByTestId('gear-rotate-right').click();
  await expect.poll(async () => (await box())?.canvas_rotation).toBe(90);
  // two quick taps while the first save is still on its way (a slow phone link): both must count.
  // Regression: each tap turned from the last *saved* angle and the second save conflicted with our
  // own first one, so a tap was lost (0, not 270). The saves are slowed so the taps always overlap.
  await page.route('**/api/v1/jobs/*/graph/**', async (route) => {
    if (route.request().method() !== 'GET') await new Promise((done) => setTimeout(done, 600));
    await route.continue().catch(() => {});
  });
  await page.getByTestId('gear-rotate-left').click();
  await page.getByTestId('gear-rotate-left').click();
  await expect.poll(async () => (await box())?.canvas_rotation).toBe(270);
  await page.getByTestId('gear-bring-to-front').click();
  await expect.poll(async () => Number((await box())?.attributes.stack_order)).toBeGreaterThan(0);
});
