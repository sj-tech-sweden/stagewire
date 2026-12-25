import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// Custom views (issue #199): built in the editor, with a live preview, then shown on a screen in the
// order and with the fields chosen in the editor.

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

test('a custom view is built in the editor, previewed, and shown on a screen in its order', async ({ page, browser, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', { title: `Views ${Date.now()}` });
  const list = await post(request, headers, `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  await post(request, headers, `/jobs/${job.id}/channel-lists/${list.id}/channels`, { channel_number: 1, source_label: 'Vox 1', performer_name: 'Anna' });

  await page.goto(`/jobs/${job.id}/displays`);
  await page.getByTestId('new-preset').click();
  await expect(page.getByTestId('view-editor')).toBeVisible();
  // the editor uses the screen, not a 560px dialog, so labels and the preview are readable
  // offsetWidth, not the bounding box: the dialog is scaled while it animates in
  const editorWidth = await page.getByTestId('view-editor').evaluate((el) => (el as HTMLElement).offsetWidth);
  expect(editorWidth).toBeGreaterThan(1200);
  await page.getByTestId('view-name').fill('Notes only');
  await page.getByTestId('view-add-type').click();
  await page.getByRole('option', { name: /Custom fields|Egna fält/ }).click();
  await page.getByTestId('view-add').click();
  // a new view starts with the mic board, so the custom fields go above it
  await page.getByTestId('view-widget-row').nth(1).getByTestId('view-widget-up').click();
  // the preview draws the widgets, the mic board showing the planned performer
  await expect(page.getByTestId('view-preview').getByTestId('display-widget-mic_board')).toContainText('Anna');
  await page.getByTestId('view-save').click();
  await expect(page.getByTestId('view-editor')).toHaveCount(0);

  const presets = await (await request.get(`${API_BASE}/api/v1/display/presets?job_id=${job.id}`, { headers })).json();
  const view = presets.find((p: { name: string }) => p.name === 'Notes only');
  expect(view.grid.widgets.map((w: { type: string }) => w.type)).toEqual(['custom_fields', 'mic_board']);

  // a screen on this view shows the custom fields first, then the mic board
  const deviceToken = 'editor-' + Date.now() + '-token-abcdef';
  const { pairing_code } = await (await request.post(`${API_BASE}/api/v1/display/pairing`, { data: { device_token: deviceToken } })).json();
  await post(request, headers, '/display/claim', { pairing_code, job_id: job.id, name: 'Notes screen', preset_id: view.id });
  const screen = await browser.newContext();
  const page2 = await screen.newPage();
  await page2.addInitScript((t) => localStorage.setItem('sw_display_token', t), deviceToken);
  await page2.goto('/display');
  await expect(page2.getByTestId('display-grid')).toBeVisible({ timeout: 20000 });
  const order = await page2.locator('[data-testid^="display-widget-"]').evaluateAll((els) => els.map((e) => e.getAttribute('data-testid')));
  expect(order).toEqual(['display-widget-custom_fields', 'display-widget-mic_board']);
  await screen.close();
});

test('a Link that only runs the mic plan shows as connected, and its running order fills the run of show', async ({ page, browser, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', { title: `Run of show ${Date.now()}` });
  const list = await post(request, headers, `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  await post(request, headers, `/jobs/${job.id}/channel-lists/${list.id}/channels`, { channel_number: 1, source_label: 'Vox 1', performer_name: 'Anna' });
  const utility = await post(request, headers, '/sync/utilities', { name: 'Plan Link' });
  await request.patch(`${API_BASE}/api/v1/sync/utilities/${utility.id}/settings`, { headers, data: { domains: ['audio', 'ontime'], ontime_base_url: 'http://ontime:4001' } });
  await request.put(`${API_BASE}/api/v1/jobs/${job.id}/mic-plan/${list.id}/config`, { headers, data: { utility_id: utility.id, solist_field: 'Solist', write_field: 'Ljud', roles: [], ignored: [] } });

  const deviceToken = 'runof-' + Date.now() + '-token-abcdef';
  const { pairing_code } = await (await request.post(`${API_BASE}/api/v1/display/pairing`, { data: { device_token: deviceToken } })).json();
  await post(request, headers, '/display/claim', { pairing_code, job_id: job.id, name: 'Run screen', preset_id: 'foh_overview' });
  const screen = await browser.newContext();
  const screenPage = await screen.newPage();
  await screenPage.addInitScript((t) => localStorage.setItem('sw_display_token', t), deviceToken);
  await screenPage.goto('/display');
  await expect(screenPage.getByTestId('display-grid')).toBeVisible({ timeout: 20000 });

  // Link reports the running block and the running order, as protocol 18 does
  const link = new WebSocket(`${API_BASE.replace('http', 'ws')}/api/v1/ws/sync-utilities?token=${utility.token}`);
  await new Promise((resolve) => { link.onopen = resolve; });
  link.send(JSON.stringify({ type: 'ontime.playback', payload: {
    job_id: job.id, list_id: list.id, playback: 'play', event_id: 'e2', event_title: 'Second', current_ms: 60000, duration_ms: 120000,
    schedule: [{ id: 'e1', title: 'First', cue: '1', custom: {} }, { id: 'e2', title: 'Second', cue: '2', custom: {} }],
    custom_labels: {},
  } }));
  await expect(screenPage.getByTestId('display-run-row').first()).toContainText('Second', { timeout: 10000 });
  await expect(screenPage.getByTestId('display-link-health')).toContainText('Link online');
  link.close();
  await screen.close();
});

test('a mic plan card shows the current and next song with the chosen custom fields', async ({ page, browser, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', { title: `Mic plan card ${Date.now()}` });
  const list = await post(request, headers, `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  const utility = await post(request, headers, '/sync/utilities', { name: 'Card Link' });
  await request.patch(`${API_BASE}/api/v1/sync/utilities/${utility.id}/settings`, { headers, data: { domains: ['audio', 'ontime'], ontime_base_url: 'http://ontime:4001' } });
  await request.put(`${API_BASE}/api/v1/jobs/${job.id}/mic-plan/${list.id}/config`, { headers, data: { utility_id: utility.id, solist_field: 'Solist', write_field: 'Ljud', roles: [], ignored: [] } });
  const view = await post(request, headers, `/display/presets`, { job_id: job.id, name: 'Songs now and next', grid: { widgets: [{ type: 'mic_plan', span: 4, scope: 'current_next', follow: true, fields: ['Vem'] }] } });

  const deviceToken = 'card-' + Date.now() + '-token-abcdef';
  const { pairing_code } = await (await request.post(`${API_BASE}/api/v1/display/pairing`, { data: { device_token: deviceToken } })).json();
  await post(request, headers, '/display/claim', { pairing_code, job_id: job.id, name: 'Card screen', preset_id: view.id });
  const screen = await browser.newContext();
  const screenPage = await screen.newPage();
  await screenPage.addInitScript((t) => localStorage.setItem('sw_display_token', t), deviceToken);
  await screenPage.goto('/display');
  await expect(screenPage.getByTestId('display-grid')).toBeVisible({ timeout: 20000 });

  const link = new WebSocket(`${API_BASE.replace('http', 'ws')}/api/v1/ws/sync-utilities?token=${utility.token}`);
  await new Promise((resolve) => { link.onopen = resolve; });
  link.send(JSON.stringify({ type: 'ontime.playback', payload: {
    job_id: job.id, list_id: list.id, playback: 'play', event_id: 'e2', event_title: 'Second', current_ms: 60000, duration_ms: 120000,
    schedule: [
      { id: 'e1', title: 'First', cue: '1', custom: { Vem: 'Lisa' } },
      { id: 'e2', title: 'Second', cue: '2', custom: { Vem: 'Linn' } },
      { id: 'e3', title: 'Third', cue: '3', custom: { Vem: 'Cissi' } },
    ],
    custom_labels: { Vem: 'Who' },
  } }));
  const rows = screenPage.getByTestId('display-mp-row');
  await expect(rows).toHaveCount(2, { timeout: 10000 });
  await expect(rows.first()).toHaveClass(/is-current/);
  await expect(rows.first()).toContainText('Linn');
  await expect(rows.nth(1)).toContainText('Third');
  // the running song is badged Now and the one after it Next (en or sv wording)
  await expect(rows.first().getByTestId('display-mp-now')).toHaveText(/Now|Nu/);
  await expect(rows.nth(1).getByTestId('display-mp-next')).toHaveText(/Next|Nästa/);
  await expect(screenPage.getByTestId('display-mp-now')).toHaveCount(1);
  await expect(screenPage.getByTestId('display-mic-plan')).toContainText('Who');
  // a reload keeps the card: the running order is cached for longer than the timer
  await screenPage.reload();
  await expect(screenPage.getByTestId('display-mp-row')).toHaveCount(2, { timeout: 10000 });
  await expect(screenPage.getByTestId('display-mp-row').first()).toHaveClass(/is-current/);

  // follow + max_songs: the card lists the running song and the ones after it, N in total
  const patchView = async (widget: object) => {
    const res = await request.patch(`${API_BASE}/api/v1/display/presets/${view.id}`, { headers, params: { job_id: job.id }, data: { grid: { widgets: [widget] } } });
    expect(res.status(), await res.text()).toBeLessThan(300);
  };
  await patchView({ type: 'mic_plan', span: 4, scope: 'all', follow: true, max_songs: 2, fields: ['Vem'] });
  await screenPage.reload();
  await expect(screenPage.getByTestId('display-mp-row')).toHaveCount(2, { timeout: 10000 });
  await expect(screenPage.getByTestId('display-mp-row').first()).toContainText('Second');
  await expect(screenPage.getByTestId('display-mp-row').nth(1)).toContainText('Third');

  // follow with no limit on a long list and a short screen: the card is bounded and scrolls inside
  // itself, the page does not move, and the running song sits at the top edge of the card
  await patchView({ type: 'mic_plan', span: 4, scope: 'all', follow: true, max_songs: null, fields: ['Vem'] });
  await screenPage.setViewportSize({ width: 1000, height: 600 });
  await screenPage.reload();
  await expect(screenPage.getByTestId('display-grid')).toBeVisible({ timeout: 20000 });
  const longList = Array.from({ length: 40 }, (_, i) => ({ id: `s${i + 1}`, title: `Song ${i + 1}`, cue: String(i + 1), custom: { Vem: `Person ${i + 1}` } }));
  link.send(JSON.stringify({ type: 'ontime.playback', payload: {
    job_id: job.id, list_id: list.id, playback: 'play', event_id: 's30', event_title: 'Song 30', current_ms: 1000, duration_ms: 120000,
    schedule: longList, custom_labels: { Vem: 'Who' },
  } }));
  const box = screenPage.getByTestId('display-mic-plan');
  await expect(screenPage.getByTestId('display-mp-row')).toHaveCount(40, { timeout: 10000 });
  await expect(screenPage.getByTestId('display-widget-mic_plan')).toHaveClass(/is-follow/);
  const style = await box.evaluate((el) => getComputedStyle(el).overflowY);
  expect(['auto', 'scroll']).toContain(style);
  const cardHeight = await screenPage.getByTestId('display-widget-mic_plan').evaluate((el) => el.getBoundingClientRect().height);
  expect(cardHeight).toBeLessThanOrEqual(600);
  // the first scroll is immediate; the poll covers the data arriving after mount
  await expect.poll(() => box.evaluate((el) => el.scrollTop), { timeout: 10000 }).toBeGreaterThan(0);
  const topGap = () => screenPage.evaluate(() => {
    const el = document.querySelector('[data-testid="display-mic-plan"]')!;
    const row = el.querySelector('.display-mp-row.is-current')!;
    return row.getBoundingClientRect().top - el.getBoundingClientRect().top;
  });
  await expect.poll(async () => Math.abs(await topGap()), { timeout: 10000 }).toBeLessThanOrEqual(4);
  expect(await screenPage.evaluate(() => window.scrollY)).toBe(0);
  // moving to the next song scrolls only the card (smoothly), still not the page
  link.send(JSON.stringify({ type: 'ontime.playback', payload: {
    job_id: job.id, list_id: list.id, playback: 'play', event_id: 's35', event_title: 'Song 35', current_ms: 1000, duration_ms: 120000,
    schedule: longList, custom_labels: { Vem: 'Who' },
  } }));
  await expect(screenPage.getByTestId('display-mp-row').nth(34)).toHaveClass(/is-current/, { timeout: 10000 });
  await expect.poll(async () => Math.abs(await topGap()), { timeout: 10000 }).toBeLessThanOrEqual(4);
  expect(await screenPage.evaluate(() => window.scrollY)).toBe(0);
  // leave a limit saved for the editor round trip below
  await patchView({ type: 'mic_plan', span: 4, scope: 'current_next', follow: true, max_songs: 3, fields: ['Vem'] });
  link.close();
  await screen.close();

  // the follow option and the max songs limit round-trip through the editor: it opens on with the
  // limit set; the limit input is disabled with follow off, and saving follow off keeps the number
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/jobs/${job.id}/displays`);
  await page.locator('.q-item', { hasText: 'Songs now and next' }).getByTestId('preset-edit').click();
  await expect(page.getByTestId('view-editor')).toBeVisible();
  const follow = page.getByTestId('view-widget-follow');
  await expect(follow).toHaveAttribute('aria-checked', 'true');
  const maxSongs = page.getByTestId('view-widget-max-songs');
  await expect(maxSongs).toHaveValue('3');
  await expect(maxSongs).toBeEnabled();
  await follow.click();
  await expect(maxSongs).toBeDisabled();
  await page.getByTestId('view-save').click();
  await expect(page.getByTestId('view-editor')).toHaveCount(0);
  const presets = await (await request.get(`${API_BASE}/api/v1/display/presets?job_id=${job.id}`, { headers })).json();
  const saved = presets.find((p: { name: string }) => p.name === 'Songs now and next').grid.widgets[0];
  expect(saved.follow).toBe(false);
  expect(saved.max_songs).toBe(3);

  // deleting a custom view asks first (security/usability review 2026-12-16): cancel keeps it
  const row = page.locator('.q-item', { hasText: 'Songs now and next' });
  await row.getByTestId('preset-delete').click();
  await expect(page.locator('.q-dialog')).toContainText('Songs now and next');
  await page.locator('.q-dialog').getByRole('button', { name: /cancel/i }).click();
  await expect(row).toHaveCount(1);
  await row.getByTestId('preset-delete').click();
  await page.getByTestId('preset-delete-confirm').getByRole('button').last().click();
  await expect(row).toHaveCount(0);
});
