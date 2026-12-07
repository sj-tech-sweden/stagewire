import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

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

// A Stockwire catalog import is a graph device with the Stockwire category as its `kind` and no
// `device:` legacy ref. The acoustic model only sees plot elements, so it needs converting.
async function seed(page: Page, request: APIRequestContext, deviceExtra: object = {}) {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', {
    title: `E2E Speaker convert ${Date.now()}`,
    venue_width_cm: 1000,
    venue_height_cm: 600,
    stage_width_cm: 600,
    stage_height_cm: 300,
  });
  const device = (
    await post(request, headers, `/jobs/${job.id}/graph/devices/batch`, [
      { domain: 'audio', kind: 'Speakers', name: 'DXS15', ports: [], stockwire_product_id: '9001', ...deviceExtra },
    ])
  )[0];
  return { jobId: job.id as string, device, headers };
}

async function openInspector(page: Page, jobId: string) {
  await page.goto(`/jobs/${jobId}/workspace`);
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();
  await expect(page.getByTestId('device-editor')).toBeVisible();
  await page.getByTestId('inspect-device').first().click();
  await expect(page.getByTestId('inspector-name')).toHaveValue('DXS15');
}

async function elements(request: APIRequestContext, headers: Record<string, string>, jobId: string) {
  const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
  return graph.devices.filter((d: { kind: string }) => d.kind === 'plot_element');
}

test('a DXS15 in the Speakers category is auto-classified as a sub and becomes a speaker on the plot', async ({
  page,
  request,
}) => {
  const { jobId, device, headers } = await seed(page, request);
  await openInspector(page, jobId);

  await page.getByTestId('inspector-convert-speaker').click();
  const dialog = page.getByTestId('speaker-convert-dialog');
  await expect(dialog).toBeVisible();
  // the guess comes from the name, not the (generic) "Speakers" category
  await expect(dialog.getByTestId('convert-target')).toHaveValue(/Sub/);
  await dialog.getByTestId('convert-sensitivity_db').fill('99');
  await dialog.getByTestId('convert-confirm').click();

  // createElement writes the element first and its device link right after; wait for the link
  await expect
    .poll(async () => (await elements(request, headers, jobId))[0]?.attributes?.linked_device_id)
    .toBe(device.id);
  const [element] = await elements(request, headers, jobId);
  expect(element.attributes.element_type).toBe('speaker_sub');
  expect(element.attributes.sensitivity_db).toBe(99);

  // the acoustic model now counts it as a speaker
  const coverage = await (
    await request.get(`${API_BASE}/api/v1/jobs/${jobId}/coverage-level`, { headers })
  ).json();
  expect(coverage.speaker_count).toBe(1);
});

test('the target type can be overridden before converting', async ({ page, request }) => {
  const { jobId, headers } = await seed(page, request);
  await openInspector(page, jobId);

  await page.getByTestId('inspector-convert-speaker').click();
  const dialog = page.getByTestId('speaker-convert-dialog');
  await dialog.getByTestId('convert-target').click();
  await page.getByRole('option', { name: 'Delay speaker', exact: true }).click();
  await dialog.getByTestId('convert-confirm').click();

  await expect
    .poll(async () => (await elements(request, headers, jobId))[0]?.attributes?.element_type)
    .toBe('speaker_delay');
});

test('converting keeps where the device already is on the plan, its turn and its size', async ({ page, request }) => {
  // a Stockwire speaker the user had already laid out: placed, turned and sized
  const { jobId, headers } = await seed(page, request, {
    canvas_x_cm: 300,
    canvas_y_cm: 150,
    canvas_rotation: 90,
    attributes: { width_cm: 55, height_cm: 66 },
  });
  await openInspector(page, jobId);

  await page.getByTestId('inspector-convert-speaker').click();
  await page.getByTestId('speaker-convert-dialog').getByTestId('convert-confirm').click();

  await expect.poll(async () => (await elements(request, headers, jobId)).length).toBe(1);
  const [element] = await elements(request, headers, jobId);
  // not the stage centre, the type's default size or its default 180 degree turn
  expect(element.canvas_x_cm).toBe(300);
  expect(element.canvas_y_cm).toBe(150);
  expect(element.canvas_rotation).toBe(90);
  expect(element.attributes.width_cm).toBe(55);
  expect(element.attributes.height_cm).toBe(66);
});
