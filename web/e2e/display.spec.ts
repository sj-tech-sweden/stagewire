import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Display screens (issue #199). The screen is a browser that never logs in: it shows a pairing code,
// an operator claims that code from the job's Displays page, and the screen then renders the view
// the server sends. Preset and banner changes must reach it without a reload.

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

test('an unpaired screen shows a code and QR, is claimed by an operator, and then updates live', async ({
  page,
  browser,
  request,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', { title: `Showday ${Date.now()}` });
  const list = await post(request, headers, `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  await post(request, headers, `/jobs/${job.id}/channel-lists/${list.id}/channels`, {
    channel_number: 1,
    source_label: 'Vox 1',
    performer_name: 'Anna',
  });

  // the screen: a fresh browser context that has never logged in
  const screenContext = await browser.newContext();
  const screen = await screenContext.newPage();
  await screen.goto('/display');
  await expect(screen.getByTestId('display-code')).toHaveText(/^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$/);
  await expect(screen.getByTestId('display-qr')).toBeVisible();
  const code = ((await screen.getByTestId('display-code').textContent()) ?? '').trim();

  // the operator claims it from the job's Displays page (the code is prefilled from the URL)
  await page.goto(`/jobs/${job.id}/displays?code=${code}`);
  await page.getByTestId('claim-name').fill('Stage Left RF');
  await page.getByTestId('claim-submit').click();
  await expect(page.getByTestId('screen-card')).toHaveCount(1);
  await expect(page.getByTestId('screen-name')).toHaveText('Stage Left RF');

  // the screen switches to its view without a reload, with the planned performer on it
  await expect(screen.getByTestId('display-grid')).toBeVisible();
  await expect(screen.getByTestId('display-widget-mic_board')).toContainText('Anna');
  await expect(screen.getByTestId('display-widget-changeover')).toBeVisible();

  // a preset change from the operator reaches the screen live
  const [{ id }] = await (
    await request.get(`${API_BASE}/api/v1/display/screens?job_id=${job.id}`, { headers })
  ).json();
  const switched = await request.patch(`${API_BASE}/api/v1/display/screens/${id}?job_id=${job.id}`, {
    headers,
    data: { preset_id: 'line_check' },
  });
  expect(switched.status()).toBe(200);
  await expect(screen.getByTestId('display-widget-line_check')).toBeVisible();

  // the per-screen language: set from the Displays page, it re-translates the screen live
  await expect(screen.getByTestId('display-grid')).toBeVisible();
  await expect(screen.locator('html')).not.toHaveAttribute('lang', 'sv');
  await page.getByTestId('screen-language').click();
  await page.getByRole('option', { name: 'Svenska' }).click();
  await expect(screen.locator('html')).toHaveAttribute('lang', 'sv');
  // the operator's own saved preference is untouched by a screen's language
  expect(await page.evaluate(() => localStorage.getItem('sw_locale'))).not.toBe('sv');

  // a banner reaches the screen live too
  await post(request, headers, '/display/screens/banner', {
    job_id: job.id,
    text: '10 min hold',
    tone: 'warn',
  });
  await expect(screen.getByTestId('display-banner')).toContainText('10 min hold');

  await screenContext.close();
});

test('the Displays page fits a phone without sideways scrolling', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', { title: `Showday phone ${Date.now()}` });
  await page.setViewportSize({ width: 375, height: 780 });
  await page.goto(`/jobs/${job.id}/displays`);
  await expect(page.getByTestId('job-displays-page')).toBeVisible();
  await expect(page.getByTestId('no-screens')).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test('the job workspace links to its Displays page', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', { title: `Showday link ${Date.now()}` });
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/jobs/${job.id}/workspace`);
  await page.getByTestId('open-displays').click();
  await expect(page).toHaveURL(new RegExp(`/jobs/${job.id}/displays`));
  await expect(page.getByTestId('job-displays-page')).toBeVisible();
});
