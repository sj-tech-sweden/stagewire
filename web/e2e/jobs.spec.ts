import { test, expect } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test('create a production job from the UI', async ({ page }) => {
  await login(page);

  const title = `E2E Show ${Date.now()}`;
  const venue = `E2E Hall ${Date.now()}`;
  await page.getByRole('button', { name: /new job/i }).click();

  const dialog = page.locator('.q-dialog');
  await dialog.locator('input').nth(0).fill(title);

  // The venue is a searchable picker; typing a name that does not match offers a "create" action.
  await dialog.locator('.q-select input').fill(venue);
  // Wait for the venue to exist and be linked to the form before submitting: the venue is shown in
  // the picker as soon as it is created, but the form only holds its id once the response returns.
  const venueCreated = page.waitForResponse((r) => r.request().method() === 'POST' && /\/venues$/.test(r.url()));
  await dialog.getByRole('button', { name: /create new venue/i }).click();
  await venueCreated;
  await expect(dialog.getByText(venue)).toBeVisible();
  // The venue list stays expanded after creating a venue and covers the Create button. Clicking
  // the dialog heading closes it without dismissing the dialog.
  await dialog.getByText('New production job').click();

  // The dialog also holds an inline "Create new venue …" button; match the job's own "Create"
  // exactly so the inline venue action isn't picked up by the same selector.
  // one request makes the job already linked to the venue (it used to be a create plus a PUT)
  const created = page.waitForResponse((r) => r.request().method() === 'POST' && /\/jobs$/.test(r.url()));
  await dialog.getByRole('button', { name: 'Create', exact: true }).click();
  const response = await created;
  expect(response.request().postDataJSON().venue_id).toBeTruthy();
  expect((await response.json()).venue_name).toBe(venue);

  // The venue name legitimately appears in two places on the job (the job card and the venue
  // field), so scope to the first match instead of failing strict mode.
  await expect(page.getByText(title).first()).toBeVisible();
  await expect(page.getByText(venue).first()).toBeVisible();
});

test('jobs can be searched and are listed newest first, a page at a time', async ({ page, request }) => {
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const tag = `findme-${Date.now()}`;
  for (const n of [1, 2]) {
    await request.post(`${API_BASE}/api/v1/jobs`, { headers, data: { title: `${tag} job ${n}` } });
  }
  await page.goto('/');
  // the newest job is at the top without any scrolling through older ones
  await expect(page.getByText(`${tag} job 2`)).toBeVisible();
  await page.getByTestId('job-search').fill(tag);
  await expect(page.getByText(`${tag} job 1`)).toBeVisible();
  await expect(page.getByTestId('jobs-footer')).toContainText('2');
  await page.getByTestId('job-search').fill('no-such-job-anywhere');
  await expect(page.getByText(`${tag} job 1`)).toHaveCount(0);
});

test('the jobs list renders the event date as YYYY-MM-DD HH:mm (locale-independent)', async ({ page, request }) => {
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };

  const title = `Datumtest ${Date.now()}`;
  const eventDate = '2026-11-17T14:30:00+00:00';
  const created = await (
    await request.post(`${API_BASE}/api/v1/jobs`, {
      headers,
      data: { title, event_date: eventDate },
    })
  ).json();

  await page.goto('/');

  // Switch to Swedish to prove the rendering is fixed (YYYY-MM-DD HH:mm) and NOT localized to
  // sv-SE. The switcher saves the language to the shared admin account, so restore English in
  // finally: other specs in the run expect it. We must NOT reload in between: on reload the app
  // re-resolves the locale from the stored preferred_language.
  try {
    // Wait for the save to land: the switcher's PUT is fire-and-forget, so without this the restore
    // below could race it and leave Swedish stored on the shared account.
    const saved = page.waitForResponse(
      (r) => r.request().method() === 'PUT' && /\/auth\/me$/.test(r.url()),
    );
    await page.getByTestId('language-switcher').click();
    await page.getByTestId('lang-sv').click();
    await saved;

    const item = page.locator('.q-item', { hasText: title });
    // The read-only display formats as YYYY-MM-DD HH:mm in the viewer's local time (matching the
    // picker). Compute the expected string the same way in the browser so the assertion is
    // timezone-independent.
    const expected = await page.evaluate((iso) => {
      const dt = new Date(iso);
      const pad = (n) => String(n).padStart(2, '0');
      return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())} ${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
    }, created.event_date);
    await expect(item).toContainText(expected);
    // A 12-hour marker must never appear (fixed 24h format).
    await expect(item).not.toContainText(/AM|PM/i);
  } finally {
    await request.put(`${API_BASE}/api/v1/auth/me`, { headers, data: { preferred_language: 'en' } });
  }
});

// One popup holds the calendar and the clock. The date shows in the field as soon as it is picked
// (before any time; this was a test of its own, now folded in here), and the chosen time is saved.
test('the event date and time are chosen together in one picker popup', async ({ page, request }) => {
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));

  const title = `Combined ${Date.now()}`;
  await page.getByRole('button', { name: /new job/i }).click();
  const dialog = page.locator('.q-dialog');
  await dialog.locator('input').nth(0).fill(title);

  const picker = dialog.locator('.q-input', { hasText: /event date|evenemangsdatum/i });
  await picker.getByRole('button', { name: 'Pick a date' }).click();

  // The combined picker opens a single popup holding BOTH the calendar (q-date) and the clock
  // (q-time) — not two separate icon popups.
  await expect(page.locator('.q-date')).toBeVisible();
  await expect(page.locator('.q-time')).toBeVisible();

  const today = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  const expectedDate = `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}`;

  // Pick a date (Today) and a time (14:30 via the clock dial). The q-time needs both an hour and a
  // minute before it emits a complete value, so click hour 14 then minute 30. Both update one field.
  await page.locator('.q-date').getByRole('button', { name: 'Today', exact: true }).first().click();
  // The field puts a space after the date, ready for a time to be typed.
  await expect(picker.locator('input')).toHaveValue(new RegExp(`^${expectedDate} ?$`));

  await page.locator('.q-time .q-time__clock-pos-14').click();
  // The minute ring is labelled in 5-minute steps; pick "30" by its exact text (the position
  // class collides with the hour ring, so match the label instead).
  await page.locator('.q-time').getByText('30', { exact: true }).click();
  // The field now shows date + 24h time once both parts are chosen.
  await expect(picker.locator('input')).toHaveValue(new RegExp(`^${expectedDate} 14:30$`));

  // Close via the popup's Done button and save.
  await page.getByRole('button', { name: 'Done', exact: true }).click();
  await dialog.getByTestId('job-create').click();
  await dialog.waitFor({ state: 'hidden', timeout: 10000 });

  // The persisted event_date carries the chosen time (date + HH:mm), not just the date.
  await expect
    .poll(
      async () => {
        const listings = await (
          await request.get(`${API_BASE}/api/v1/jobs`, {
            headers: { Authorization: `Bearer ${token}` },
          })
        ).json();
        return listings.find((j) => j.title === title)?.event_date ?? '';
      },
      { timeout: 10000 },
    )
    .toMatch(/\d/);
  // The API stores UTC ("…T13:30:00Z" for 14:30 in Stockholm); read it back in the browser's own
  // timezone, where it was picked. Matching "14:30" in the raw string only held on a UTC machine.
  const saved = (
    await (await request.get(`${API_BASE}/api/v1/jobs`, { headers: { Authorization: `Bearer ${token}` } })).json()
  ).find((j) => j.title === title).event_date;
  const local = await page.evaluate((iso) => {
    const d = new Date(iso);
    return `${d.getHours()}:${String(d.getMinutes()).padStart(2, '0')}`;
  }, saved);
  expect(local).toBe('14:30');
});


test('creating a job is safe against a double click and says why it failed', async ({ page, request }) => {
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const count = async (title: string) => {
    const res = await (await request.get(`${API_BASE}/api/v1/jobs?search=${encodeURIComponent(title)}`, { headers })).json();
    return (res.items || res).length;
  };
  const dialog = page.locator('.q-dialog');
  const openWith = async (title: string) => {
    await page.getByRole('button', { name: /new job/i }).click();
    await dialog.getByRole('textbox', { name: 'Title', exact: true }).fill(title);
  };

  // regression: a double click used to send two creates and make the job twice
  const once = `Dbl ${Date.now()}`;
  await openWith(once);
  await dialog.getByTestId('job-create').dblclick();
  await expect(dialog).toBeHidden();
  await expect.poll(() => count(once)).toBe(1);
  await page.waitForTimeout(500);
  expect(await count(once)).toBe(1);

  // the create fails: the dialog stays open and says so
  const failing = `Fail ${Date.now()}`;
  await page.route('**/api/v1/jobs', (route) =>
    route.request().method() === 'POST'
      ? route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Database is down' }) })
      : route.fallback(),
  );
  await openWith(failing);
  await dialog.getByTestId('job-create').click();
  await expect(page.locator('.q-notification', { hasText: 'Database is down' })).toBeVisible();
  await expect(dialog).toBeVisible();
  await page.unroute('**/api/v1/jobs');
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
});

// Deleting a job moves it to the trash (restorable for 30 days). Covers: "Move to trash" in the job
// details goes back to the job list without the "deleted elsewhere" notice, the job leaves the list,
// the Trash dialog lists it with Restore, and restoring brings it back to the list.
test('a job moved to the trash can be restored from the job list', async ({ page, request }) => {
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const title = `Trash me ${Date.now()}`;
  const job = await (await request.post(`${API_BASE}/api/v1/jobs`, { headers, data: { title } })).json();

  await page.goto(`/jobs/${job.id}`);
  await page.getByTestId('open-job-details').click();
  await page.getByTestId('job-move-to-trash').click();
  await page.getByTestId('job-trash-move-confirm').getByRole('button').last().click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByTestId('gone-notice')).toHaveCount(0);
  await page.getByTestId('job-search').fill(title);
  await expect(page.getByText(title)).toHaveCount(0);

  await page.getByTestId('job-trash-open').click();
  const row = page.getByTestId('job-trash-row').filter({ hasText: title });
  await expect(row).toBeVisible();
  await row.getByTestId('job-trash-restore').click();
  await expect(row).toHaveCount(0);
  await page.keyboard.press('Escape');
  // back in the list (the "restored" notice names it too, so look in the list itself)
  await expect(page.getByRole('main').locator('.q-item', { hasText: title })).toBeVisible();
});
