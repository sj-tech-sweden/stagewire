import { test, expect } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// The job header (title/venue/date + action buttons) must stay readable at tablet and
// narrow-desktop widths: the title block may not be crushed into a sliver by the buttons.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

for (const width of [420, 700, 900, 1100]) {
  test(`job header keeps a readable title at ${width}px`, async ({ page, request }) => {
    // Log in at the default size first: the login helper waits for the account button, which is
    // hidden on phone-width screens.
    await login(page);
    await page.setViewportSize({ width, height: 800 });
    const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
    const res = await request.post(`${API_BASE}/api/v1/jobs`, {
      headers: { Authorization: `Bearer ${token}` },
      data: { title: `Header ${Date.now()}` },
    });
    const job = await res.json();
    await page.goto(`/jobs/${job.id}/workspace`);
    // The job's name is the header title (it was the word "Workspace").
    const title = page.getByTestId('job-header').getByRole('heading', { level: 1 });
    await expect(title).toHaveText(job.title);
    // A crushed title is ~50px wide; the 18rem basis keeps it well above that.
    expect((await title.boundingBox())!.width).toBeGreaterThan(150);
    // No horizontal page scroll.
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  });
}

// Phones: secondary actions live in one menu whose entries carry both an icon and a text label
// (icon-only buttons were unclear and tooltips don't exist on touch). Also on a phone: the stage
// plot's secondary tools fold behind "More tools" (they took seven rows), on the job and on a venue
// base rig, and the base rig fits the screen (it was 808 px wide at 390).
test('phone header moves secondary actions into a labelled menu', async ({ page, request }) => {
  await login(page);
  await page.setViewportSize({ width: 390, height: 800 });
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const res = await request.post(`${API_BASE}/api/v1/jobs`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { title: `Header ${Date.now()}` },
  });
  const job = await res.json();
  await page.goto(`/jobs/${job.id}/workspace`);
  await expect(page.getByTestId('open-reports')).toHaveCount(0);
  await page.getByTestId('header-more-menu').click();
  await expect(page.getByTestId('more-open-reports')).toContainText(/PDF/i);
  await expect(page.getByTestId('more-open-labels')).toBeVisible();
  await expect(page.getByTestId('more-open-share')).toBeVisible();
  await expect(page.getByTestId('more-import')).toBeVisible();
  await page.keyboard.press('Escape');

  const noSideScroll = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  // the plot toolbar is one row that wraps: nothing is folded away, the buttons after Add and
  // Show drop their labels, and the overlays sit in the Show menu
  await expect(page.getByTestId('add-menu')).toBeVisible();
  await expect(page.getByTestId('open-3d')).toBeVisible();
  await expect(page.getByTestId('more-tools')).toHaveCount(0);
  await page.getByTestId('show-menu').click();
  await expect(page.getByTestId('layer-cables')).toBeVisible();
  await page.keyboard.press('Escape');
  expect(await noSideScroll()).toBeLessThanOrEqual(1);

  const venue = await (
    await request.post(`${API_BASE}/api/v1/venues`, {
      headers: { Authorization: `Bearer ${token}` },
      data: { name: `Phone hall ${Date.now()}` },
    })
  ).json();
  await page.goto(`/venues/${venue.id}/base-rig`);
  await expect(page.getByTestId('workspace-canvas')).toBeVisible();
  // the base rig has the same toolbar: nothing folded away, the audience tools in Add
  await expect(page.getByTestId('more-tools')).toHaveCount(0);
  await expect(page.getByTestId('open-3d')).toBeVisible();
  await page.getByTestId('add-menu').click();
  await expect(page.getByTestId('audience-edit-points')).toBeVisible();
  await page.keyboard.press('Escape');
  expect(await noSideScroll()).toBeLessThanOrEqual(1);
});
