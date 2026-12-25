import { test, expect, APIRequestContext } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Start a new job from an earlier one (issue #381). One flow covers:
// - "Copy job" on the job list: the dialog offers a title, the venue and the parts, and opens the
//   new job, which has the earlier job's channel list;
// - another user's job list shows the new job without a reload (the instance room);
// - the job a Stockwire deeplink made (linked, nobody has changed it) offers "Start from an earlier
//   job", which fills it in place: it keeps its title, and the banner goes;
// - on a phone, "Copy job" is in the job's menu, and opens the copy in place of the job.
// What is and is never copied (ids, bookings, bindings, venues) is pinned in api/tests/test_job_copy.py.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function post(request: APIRequestContext, headers: Record<string, string>, path: string, data: object) {
  const res = await request.post(`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

test('a job is copied from the job list, shows up live elsewhere, and fills a Stockwire job', async ({ page, browser, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const title = `Returning act ${Date.now()}`;
  const source = await post(request, headers, '/jobs', { title });
  const list = await post(request, headers, `/jobs/${source.id}/channel-lists`, { name: 'FOH' });
  await post(request, headers, `/jobs/${source.id}/channel-lists/${list.id}/channels`, { channel_number: 1, source_label: 'Lead vox' });

  // a second user (here: a second tab) watching the job list
  const watcher = await page.context().newPage();
  await watcher.goto('/');
  await expect(watcher.getByTestId('job-search')).toBeVisible();

  await page.goto('/');
  await page.getByTestId('job-search').fill(title);
  const row = page.locator('.q-item', { hasText: title });
  await expect(row).toHaveCount(1);
  await row.getByTestId('job-copy').click();
  const dialog = page.getByTestId('copy-job-dialog');
  await expect(dialog.getByTestId('copy-job-title')).toHaveValue(`${title} (copy)`);
  // every part is on by default; the venue is kept
  await expect(dialog.getByTestId('copy-job-parts').locator('[aria-checked="true"]')).toHaveCount(8);
  await expect(dialog.getByTestId('copy-job-venue-warning')).toHaveCount(0);
  await dialog.getByText('Another venue').click();
  await expect(dialog.getByTestId('copy-job-venue-warning')).toBeVisible();
  await dialog.getByText(/^Keep the same setup/).click();
  await dialog.getByTestId('copy-job-submit').click();

  await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}/);
  expect(page.url()).not.toContain(source.id);
  await expect(page.getByTestId('job-header').getByRole('heading', { level: 1 })).toContainText(`${title} (copy)`);
  await page.getByTestId('mode-tab-lists').click();
  await expect(page.getByTestId('channel-table').locator('input[value="Lead vox"]')).toHaveCount(1);
  // the other list got it live
  await expect(watcher.locator('.q-item', { hasText: `${title} (copy)` })).toHaveCount(1);
  await watcher.close();

  // the job a Stockwire deeplink made: linked, untouched
  const rental = await post(request, headers, '/jobs', { title: `Rental ${Date.now()}`, stockwire_job_id: `SW-${Date.now()}` });
  await page.goto(`/jobs/${rental.id}?view=lists`);
  const banner = page.getByTestId('start-from-earlier');
  await expect(banner).toBeVisible();
  await banner.getByTestId('start-from-earlier-open').click();
  const fill = page.getByTestId('copy-job-dialog');
  await fill.getByTestId('copy-job-source').click();
  await page.keyboard.type(title);
  // the search has answered: only the earlier job and its copy are offered
  await expect(page.getByRole('option')).toHaveCount(2);
  await page.getByRole('option', { name: new RegExp(`^${title}$`) }).click();
  await fill.getByTestId('copy-job-submit').click();
  await expect(banner).toHaveCount(0);
  await expect(page.getByTestId('job-header').getByRole('heading', { level: 1 })).toContainText(rental.title);
  await expect(page.getByTestId('channel-table').locator('input[value="Lead vox"]')).toHaveCount(1);

  // on a phone the action is in the job menu
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByTestId('header-more-menu').click();
  await page.getByTestId('more-copy-job').click();
  await page.getByTestId('copy-job-submit').click();
  // the page is built again for the copy (not the job it was copied from, still in the old page)
  await expect(page).not.toHaveURL(new RegExp(rental.id));
  await expect(page.getByTestId('job-header').getByRole('heading', { level: 1 })).toContainText(`${rental.title} (copy)`);
  await expect(page.getByTestId('start-from-earlier')).toHaveCount(0);
});
