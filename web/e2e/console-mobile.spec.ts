import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function call(
  request: APIRequestContext,
  headers: Record<string, string>,
  method: 'post' | 'put',
  path: string,
  data: object,
) {
  const res = await request[method](`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

// Sign in at the default desktop size first: login() waits for the header's account button, whose
// label is hidden on a phone. Only then shrink to a phone viewport (AGENTS.md §10).
test('the Buses tab stacks its fields and keeps every action reachable on a phone', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, headers, 'post', '/jobs', { title: `Mobile buses ${Date.now()}` });
  const list = await call(request, headers, 'post', `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  await call(request, headers, 'put', `/jobs/${job.id}/channel-lists/${list.id}/console-profile`, {
    profile: { bus_pool: { total_slots: 20, allowed_roles: ['aux', 'group', 'matrix', 'main', 'fx_send'] } },
  });
  await call(request, headers, 'post', `/jobs/${job.id}/channel-lists/${list.id}/outputs`, {
    name: 'Wedge 1',
    mode: 'mono',
    role: 'aux',
  });
  await call(request, headers, 'post', `/jobs/${job.id}/channel-lists/${list.id}/outputs`, {
    name: 'Drums group',
    mode: 'stereo',
    role: 'group',
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await expect(page.getByTestId('console-panel')).toBeVisible();
  await page.getByTestId('console-tab-buses').click();

  const rows = page.getByTestId('console-bus');
  await expect(rows).toHaveCount(2);
  // the four fixed-width side sections used to squeeze the name input to a few pixels and push
  // the action buttons off the right edge of the screen
  const nameWidth = await rows
    .first()
    .locator('input')
    .first()
    .evaluate((el: HTMLInputElement) => el.getBoundingClientRect().width);
  expect(nameWidth).toBeGreaterThan(120);

  for (const id of ['console-bus-mode', 'console-bus-role', 'console-bus-tap-point']) {
    await expect(page.getByTestId(id).first()).toBeVisible();
  }
  await expect(page.getByTestId('console-bus-edit-chain').first()).toBeVisible();
  await expect(page.getByTestId('console-bus-show-flow').first()).toBeVisible();
  await expect(page.getByTestId('console-bus-remove').first()).toBeVisible();

  // no sideways scrolling on the page: everything fits the phone width
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);

  // the row actions are actually tappable, not merely present in the DOM off-screen
  await page.getByTestId('console-bus-remove').first().click();
  await expect(rows).toHaveCount(1);
});

test('the manual profile dialog fields stack on a phone', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, headers, 'post', '/jobs', { title: `Mobile profile ${Date.now()}` });
  await call(request, headers, 'post', `/jobs/${job.id}/channel-lists`, { name: 'FOH' });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await expect(page.getByTestId('console-panel')).toBeVisible();
  await page.getByTestId('console-tab-profile').click();
  await page.getByTestId('console-manual').click();
  await expect(page.getByTestId('console-manual-form')).toBeVisible();

  // the bank and expansion-port rows used to cram 3-4 labelled inputs into one non-wrapping row
  await page.getByTestId('console-form-bank-add').click();
  const bank = page.getByTestId('console-form-bank').first();
  const bankInputWidth = await bank
    .locator('input')
    .first()
    .evaluate((el: HTMLInputElement) => el.getBoundingClientRect().width);
  expect(bankInputWidth).toBeGreaterThan(200);

  await page.getByTestId('console-form-exp-add').click();
  const exp = page.getByTestId('console-form-expansion').first();
  const expWidth = await exp
    .getByTestId('console-form-exp-protocol')
    .evaluate((el: HTMLElement) => el.getBoundingClientRect().width);
  expect(expWidth).toBeGreaterThan(200);

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test('phone-only pair hints and patch toggles stay inside the viewport', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, headers, 'post', '/jobs', { title: `Mobile links ${Date.now()}` });
  const list = await call(request, headers, 'post', `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  for (const n of [1, 2]) {
    await call(request, headers, 'post', `/jobs/${job.id}/channel-lists/${list.id}/channels`, {
      channel_number: n,
      source_label: `Src ${n}`,
    });
  }

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await expect(page.getByTestId('console-panel')).toBeVisible();

  // the pair state explanation used to live only in a hover tooltip
  await page.getByTestId('console-tab-links').click();
  await expect(page.getByTestId('console-pair-hint').first()).toBeVisible();

  // three labelled toggle options must not push the card wider than the phone. q-tab-panels
  // slides the incoming panel in, so poll until the transition settles before measuring.
  await page.getByTestId('console-tab-patch').click();
  const toggle = page.getByTestId('console-patch-mode');
  await expect(toggle).toBeVisible();
  await expect
    .poll(async () => {
      const box = await toggle.boundingBox();
      return box ? box.x + box.width : Infinity;
    })
    .toBeLessThanOrEqual(390);

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test('the talkback preset row is full width on a phone', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, headers, 'post', '/jobs', { title: `Mobile talkback ${Date.now()}` });
  await call(request, headers, 'post', `/jobs/${job.id}/channel-lists`, { name: 'FOH' });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await expect(page.getByTestId('console-panel')).toBeVisible();
  await page.getByTestId('console-tab-buses').click();
  await page.getByTestId('console-talkback-preset-add').click();
  const nameWidth = await page
    .getByTestId('console-talkback-preset-name')
    .last()
    .evaluate((el: HTMLElement) => el.getBoundingClientRect().width);
  expect(nameWidth).toBeGreaterThan(200);
});
