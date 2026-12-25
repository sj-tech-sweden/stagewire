import { test, expect, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Offline show-day reading (issue #380). One flow covers:
// - opening a job online saves a copy on the device (IndexedDB), including screens nobody opened
//   (the mic plan answer is fetched in the background);
// - "Keep offline" pins the job;
// - with the network gone, the start page lists the saved jobs instead of the server's list, and
//   the job opens from the copy: banner with the copy's time, view-only, the channel list there;
// - the crew share view shows its own copy with the same banner;
// - nothing is sent while offline or on reconnect, and reconnecting reloads fresh data;
// - signing out removes every saved copy.
// The dev server (the e2e stack) has no service worker, so "offline" here starts from a page that
// is already loaded and moves within the app; the app shell itself offline (the installed app
// opening with no network) needs the production build's service worker and is not covered here.
// The keep rules (±10 days, last 5 opened, pinned) are pinned in e2e/unit/offlineRules.spec.ts.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function savedKeys(page: Page, jobId: string): Promise<string[]> {
  return page.evaluate(
    (id) =>
      new Promise<string[]>((resolve) => {
        const open = indexedDB.open('stagewire-offline');
        open.onsuccess = () => {
          const db = open.result;
          if (!db.objectStoreNames.contains('responses')) return resolve([]);
          const req = db.transaction('responses').objectStore('responses').index('scope').getAll(id);
          req.onsuccess = () => resolve(req.result.map((r: { key: string }) => r.key));
          req.onerror = () => resolve([]);
        };
        open.onerror = () => resolve([]);
      }),
    jobId,
  );
}

async function savedCount(page: Page): Promise<number> {
  return page.evaluate(
    () =>
      new Promise<number>((resolve) => {
        const open = indexedDB.open('stagewire-offline');
        open.onsuccess = () => {
          const db = open.result;
          if (!db.objectStoreNames.contains('responses')) return resolve(0);
          const tx = db.transaction(['responses', 'jobs']);
          let total = 0;
          let left = 2;
          for (const name of ['responses', 'jobs']) {
            const req = tx.objectStore(name).count();
            req.onsuccess = () => {
              total += req.result;
              left -= 1;
              if (!left) resolve(total);
            };
          }
        };
        open.onerror = () => resolve(-1);
      }),
  );
}

// Move inside the single-page app without loading a document (there is no network to load from).
async function goInApp(page: Page, path: string) {
  await page.evaluate((to) => {
    window.history.pushState(null, '', to);
    window.dispatchEvent(new PopStateEvent('popstate'));
  }, path);
}

test('a job opened online can be read offline from the saved copy, read-only, and sign-out clears it', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const title = `Offline ${Date.now()}`;
  const today = new Date().toISOString().slice(0, 10);
  const job = await (await request.post(`${API_BASE}/api/v1/jobs`, { headers, data: { title, event_date: `${today}T18:00:00` } })).json();
  const list = await (await request.post(`${API_BASE}/api/v1/jobs/${job.id}/channel-lists`, { headers, data: { name: 'FOH' } })).json();
  await request.post(`${API_BASE}/api/v1/jobs/${job.id}/channel-lists/${list.id}/channels`, {
    headers,
    data: { channel_number: 1, source_label: 'Lead vox' },
  });
  const { token: shareToken } = await (await request.post(`${API_BASE}/api/v1/jobs/${job.id}/share`, { headers })).json();

  // Online, all in one document (the dev server cannot serve a page's code offline, so every page
  // the offline part opens is opened here first): the start page, the job's channel lists, the
  // crew view, and back to the job.
  await page.goto('/');
  await goInApp(page, `/jobs/${job.id}?view=lists`);
  const table = page.getByTestId('channel-table');
  await expect(table.locator('tbody tr')).toHaveCount(1);
  // the background fetch saved the mic plan too, though its tab was never opened
  await expect.poll(() => savedKeys(page, job.id), { timeout: 20_000 }).toContain(`/jobs/${job.id}/mic-plan/${list.id}`);
  await goInApp(page, `/jobs/${job.id}/view?token=${shareToken}`);
  await expect(page.getByText(title).first()).toBeVisible();
  await expect.poll(() => savedKeys(page, job.id)).toContain(`/jobs/${job.id}/mobile-view?token=${shareToken}`);
  await goInApp(page, '/');
  await expect(page.getByTestId('job-search')).toBeVisible();
  await goInApp(page, `/jobs/${job.id}?view=lists`);
  await expect(table.locator('tbody tr')).toHaveCount(1);

  await page.getByTestId('keep-offline').click();
  await expect(page.getByTestId('keep-offline')).toHaveAttribute('aria-pressed', 'true');

  // --- offline ---
  const writes: string[] = [];
  page.on('request', (r) => {
    if (r.method() !== 'GET' && r.url().includes('/api/v1/')) writes.push(`${r.method()} ${r.url()}`);
  });
  await page.context().setOffline(true);
  await goInApp(page, '/');
  const saved = page.getByTestId('saved-jobs');
  await expect(saved).toBeVisible();
  await expect(page.getByTestId('offline-banner')).toBeVisible();
  const entry = saved.getByTestId('saved-job').filter({ hasText: title });
  await expect(entry).toContainText('Kept offline');
  await entry.click();

  // the job from the copy: banner with the time, view-only, the list as it was
  await expect(page.getByTestId('offline-banner')).toContainText(/Offline: showing the copy from \d{1,2}[:.]\d{2}/);
  await expect(page.locator('body')).toHaveClass(/sw-view-only/);
  await page.getByTestId('mode-tab-lists').click();
  await expect(table.locator('tbody tr')).toHaveCount(1);
  await expect(table.locator('tbody tr').first().locator('input[value="Lead vox"]')).toHaveCount(1);

  // the crew view's own copy
  await goInApp(page, `/jobs/${job.id}/view?token=${shareToken}`);
  await expect(page.getByText(title).first()).toBeVisible();
  await expect(page.getByTestId('offline-banner')).toContainText('Offline: showing the copy from');

  // back online: the page reloads with fresh data and nothing was sent
  await goInApp(page, `/jobs/${job.id}`);
  await expect(page.getByTestId('offline-banner')).toBeVisible();
  await page.context().setOffline(false);
  await expect(page.getByTestId('offline-banner')).toHaveCount(0);
  await expect(page.getByTestId('job-header').getByRole('heading', { level: 1 })).toContainText(title);
  await expect(page.locator('body')).not.toHaveClass(/sw-view-only/);
  expect(writes).toEqual([]);

  // sign-out removes every saved copy
  expect(await savedCount(page)).toBeGreaterThan(0);
  await page.getByRole('button', { name: /admin@stagewire\.test/i }).click();
  await page.getByText(/log out/i).click();
  await expect(page).toHaveURL(/login/);
  await expect.poll(() => savedCount(page)).toBe(0);
});
