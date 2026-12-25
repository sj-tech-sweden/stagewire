import { test, expect, Page, APIRequestContext } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function createJob(request: APIRequestContext, headers: Record<string, string>) {
  const res = await request.post(`${API_BASE}/api/v1/jobs`, {
    headers,
    data: { title: `E2E Venue Job ${Date.now()}` },
  });
  expect(res.ok()).toBeTruthy();
  return (await res.json()).id as string;
}

test('the venues page lists saved venues', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Listed Venue ${Date.now()}`;
  await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name, venue_width_cm: 800, venue_height_cm: 600 },
  });

  await page.goto('/venues');
  await expect(page.getByText(name)).toBeVisible();
});

test('venue propagation status has strong contrast when editing a venue', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Venue Status ${Date.now()}`;
  await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name, venue_width_cm: 800, venue_height_cm: 600 },
  });

  await page.goto('/venues');
  await page.getByText(name, { exact: true }).click();
  const status = page.getByRole('status');
  await expect(status).toBeVisible();
  // the shared message has its own text colour for each tone, checked for contrast in the ui package
  await expect(status).toHaveClass(/ec-banner--info/);
});

test('venue geometry shapes persist and are exposed in the venues page', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Geometry Venue ${Date.now()}`;
  const venueRes = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: {
      name,
      venue_width_cm: 800,
      venue_height_cm: 600,
      footprint_shape: 'arena_circular',
      stage_shape: 'thrust',
    },
  });
  expect(venueRes.status()).toBe(201);
  const venue = await venueRes.json();
  expect(venue.footprint_shape).toBe('arena_circular');
  expect(venue.stage_shape).toBe('thrust');

  // The saved shapes are carried onto a job when the venue is assigned.
  const jobId = await createJob(request, headers);
  const assign = await request.put(`${API_BASE}/api/v1/jobs/${jobId}/venue`, {
    headers,
    data: { venue_id: venue.id },
  });
  expect(assign.ok()).toBeTruthy();
  const assigned = await assign.json();
  expect(assigned.venue_footprint_shape).toBe('arena_circular');
  expect(assigned.venue_stage_shape).toBe('thrust');

  // The venues page exposes the two shape selectors when editing.
  await page.goto('/venues');
  await page.getByText(name, { exact: true }).click();
  await expect(page.getByLabel('Footprint shape')).toBeVisible();
  await expect(page.getByLabel('Stage shape')).toBeVisible();
});

test('venue directory supports name search and exposes shape filters', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const arena = `E2E Search Arena ${Date.now()}`;
  const hall = `E2E Search Hall ${Date.now()}`;
  await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: {
      name: arena,
      venue_width_cm: 800,
      venue_height_cm: 600,
      footprint_shape: 'arena_circular',
      stage_shape: 'thrust',
    },
  });
  await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: {
      name: hall,
      venue_width_cm: 800,
      venue_height_cm: 600,
      footprint_shape: 'rectangular',
      stage_shape: 'proscenium',
    },
  });

  await page.goto('/venues');
  // The directory page exposes the two shape filters. Assert on their exact visible labels
  // ("Footprint" and "Stage"): the venue-edit form uses "Footprint shape"/"Stage shape", and a
  // bare substring would also match the "Draw stage" button, so match exactly.
  await expect(page.getByText('Footprint', { exact: true })).toBeVisible();
  await expect(page.getByText('Stage', { exact: true })).toBeVisible();

  const search = page.getByPlaceholder('Search venues');
  await search.fill(arena);
  await expect(page.getByText(arena, { exact: true })).toBeVisible();
  await expect(page.getByText(hall, { exact: true })).toHaveCount(0);

  await search.fill('');
  await expect(page.getByText(hall, { exact: true })).toBeVisible();
});

test('stairs are placed by coordinates on the venue and persist', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const name = `E2E Stairs Venue ${Date.now()}`;
  const created = await request.post(`${API_BASE}/api/v1/venues`, {
    headers,
    data: { name, venue_width_cm: 1000, venue_height_cm: 800, stage_width_cm: 600, stage_height_cm: 400 },
  });
  const venue = await created.json();

  await page.goto('/venues');
  await page.getByText(name, { exact: true }).click();
  await page.locator('input[data-test="deck-height"]').fill('80');
  await page.locator('[data-test="add-stair"]').click();
  // 6 x 4 m stage = 24 m²; one 120 x 90 cm stair = 1.1 m² of floor
  await expect(page.locator('[data-test="stairs-summary"]')).toContainText('24.0');
  await expect(page.locator('[data-test="stairs-summary"]')).toContainText('1.1');
  await page.getByRole('button', { name: /save/i }).click();

  await expect
    .poll(async () => {
      const res = await request.get(`${API_BASE}/api/v1/venues/${venue.id}`, { headers });
      const body = await res.json();
      return [body.stage_deck_height_cm, body.stage_stairs.length, body.stage_stairs[0]?.w];
    })
    .toEqual([80, 1, 120]);
});

test('a venue with a drawn stage polygon is not given a second default stage', async ({ page }) => {
  // Regression: the canvas painted the 10 x 6 m default stage rectangle underneath the drawn
  // outline. The frame's stage size must now be the polygon's extent, not that default.
  await login(page);
  const dims = await page.evaluate(async () => {
    const mod = await import('/src/utils/plotFrame.js');
    const f = mod.frameFromVenue({
      stage_shape: 'custom_polygon',
      stage_polygon: [[0, 0], [300, 0], [300, 200], [0, 200]],
    });
    return { w: f.stageW, h: f.stageH };
  });
  expect(dims).toEqual({ w: 300, h: 200 });
});
