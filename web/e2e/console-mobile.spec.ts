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
  // the row's delete button used to be a ~28px dense round icon
  const deleteHeight = await bank
    .locator('.tap-target')
    .first()
    .evaluate((el: HTMLElement) => el.getBoundingClientRect().height);
  expect(deleteHeight).toBeGreaterThanOrEqual(40);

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
  // the icon-only grid/list toggle now spells out its options on a phone (no hover)
  await expect(page.getByTestId('console-overview-view')).toContainText('Grid view');
  await expect
    .poll(async () => {
      const box = await toggle.boundingBox();
      return box ? box.x + box.width : Infinity;
    })
    .toBeLessThanOrEqual(390);

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test('channel card actions have touch-sized targets on a phone', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, headers, 'post', '/jobs', { title: `Mobile cards ${Date.now()}` });
  const list = await call(request, headers, 'post', `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  await call(request, headers, 'post', `/jobs/${job.id}/channel-lists/${list.id}/channels`, {
    channel_number: 1,
    source_label: 'Kick',
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await expect(page.getByTestId('console-panel')).toBeVisible();
  await page.getByTestId('console-tab-inputs').click();
  const card = page.getByTestId('channel-card').first();
  await expect(card).toBeVisible();
  const heights = await card.locator('.tap-target').evaluateAll((els) =>
    els.map((el: HTMLElement) => el.getBoundingClientRect().height),
  );
  expect(heights.length).toBeGreaterThanOrEqual(4);
  expect(Math.min(...heights)).toBeGreaterThanOrEqual(40);
});

test('the fader tray can be used by tap on a phone', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, headers, 'post', '/jobs', { title: `Mobile faders ${Date.now()}` });
  const list = await call(request, headers, 'post', `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  await call(request, headers, 'put', `/jobs/${job.id}/channel-lists/${list.id}/console-profile`, {
    preset: 'gld-80',
  });
  await call(request, headers, 'post', `/jobs/${job.id}/channel-lists/${list.id}/channels`, {
    channel_number: 1,
    source_label: 'Kick',
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await expect(page.getByTestId('console-panel')).toBeVisible();
  await page.getByTestId('console-tab-faders').click();
  await page.getByTestId('console-fader-edit').click();
  await expect(page.getByTestId('console-fader-tray')).toBeVisible();

  // the tray used to be drag-only; a phone now gets explicit tap instructions
  const hint = page.getByTestId('console-fader-tray-tap-hint');
  await expect(hint).toContainText(/Tap a tray strip/);

  // tap a strip, then tap a fader to place it (the touch equivalent of dragging it onto a cell)
  const chip = page.getByTestId('console-fader-tray-strip').first();
  await chip.click();
  await expect(hint).toContainText(/Selected/);
  await expect(chip).toHaveClass(/fader-tray-chip--armed/);
  await page.getByTestId('console-fader').first().click();
  await expect(page.getByTestId('console-save-status')).toHaveAttribute('data-status', 'saved');
  await expect(hint).toContainText(/Tap a tray strip/);

  // the placed strip also has a tap equivalent of dropping it back on the tray
  const unpin = page.getByTestId('console-fader-tray-unpin').first();
  await expect(unpin).toBeVisible();
  await unpin.click();
  await expect(page.locator('.q-dialog')).toBeVisible();
  // Quasar's confirm has Cancel then OK; the OK button is the last action
  await page.locator('.q-dialog .ec-dialog__actions .q-btn').last().click();
  await expect(page.getByTestId('console-save-status')).toHaveAttribute('data-status', 'saved');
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
