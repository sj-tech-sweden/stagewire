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

const venueBody = (name: string) => ({
  name,
  venue_width_cm: 1000,
  venue_height_cm: 600,
  stage_width_cm: 600,
  stage_height_cm: 300,
});

async function plotItems(request: APIRequestContext, headers: Record<string, string>, scope: string) {
  const graph = await (await request.get(`${API_BASE}/api/v1/${scope}/graph`, { headers })).json();
  return graph.devices.filter((d: { kind: string }) => d.kind === 'plot_element');
}

test('the outlet object on a venue base rig creates a real venue outlet, not a plot item', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await post(request, headers, '/venues', venueBody(`E2E Outlet Rig ${Date.now()}`));

  await page.goto(`/venues/${venue.id}/base-rig`);
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-preset-power_drop').click();

  // it shows up in the venue's power outlets (what the power management lists)...
  await expect
    .poll(async () => (await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}/power-outlets`, { headers })).json()).length)
    .toBe(1);
  // ...and does not also leave a duplicate plot item behind
  expect(await plotItems(request, headers, `venues/${venue.id}`)).toHaveLength(0);
});

test('the outlet object in a job workspace creates an outlet on the job venue', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const venue = await post(request, headers, '/venues', venueBody(`E2E Outlet Job Venue ${Date.now()}`));
  const job = await post(request, headers, '/jobs', { title: `E2E Outlet Job ${Date.now()}` });
  const assigned = await request.put(`${API_BASE}/api/v1/jobs/${job.id}/venue`, { headers, data: { venue_id: venue.id } });
  expect(assigned.status(), await assigned.text()).toBeLessThan(300);

  await page.goto(`/jobs/${job.id}/workspace`);
  await page.getByTestId('add-menu').click();
  await page.getByTestId('add-object').click();
  await page.getByTestId('add-preset-power_drop').click();

  await expect
    .poll(async () => (await (await request.get(`${API_BASE}/api/v1/venues/${venue.id}/power-outlets`, { headers })).json()).length)
    .toBe(1);
  expect(await plotItems(request, headers, `jobs/${job.id}`)).toHaveLength(0);
});
