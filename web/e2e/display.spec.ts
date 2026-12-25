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
  // The paired socket stays connected to the server; the test only injects Link's live sections.
  let screenSocket: { send: (message: string) => void } | null = null;
  await screen.routeWebSocket(/\/ws\/display(\?|$)/, (ws) => {
    screenSocket = ws;
    ws.connectToServer();
  });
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
  // dark behind the pale text, although this browser prefers a light theme
  await expect(screen.getByTestId('display-widget-mic_board')).toHaveCSS('background-color', 'rgb(24, 34, 40)');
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

  // live meters (issue #341): a level section from Link draws a segmented bar with its peak; before
  // any level arrives the meter is grey ("no reading"), never a silent channel
  const meter = screen.getByTestId('display-widget-line_check').getByTestId('display-meter').first();
  await expect(meter).toHaveClass(/is-stale/);
  await expect.poll(() => Boolean(screenSocket)).toBe(true);
  screenSocket!.send(
    JSON.stringify({
      type: 'display.live',
      payload: {
        section: 'mixer_levels',
        data: { channels: [{ number: 1, level: -12, peak: -6 }], received_at: Date.now() },
      },
    }),
  );
  await expect(meter).not.toHaveClass(/is-stale/);
  await expect(meter).toHaveAttribute('data-level', '-12');
  await expect(meter).toHaveAttribute('data-peak', '-6');
  // -12 lights the green segments up to -12 (8 of 13); the held -6 peak is the segment above
  await expect(meter.locator('.display-meter-seg.is-lit')).toHaveCount(8);
  await expect(meter.locator('.display-meter-seg.is-peak')).toHaveCount(1);

  // line-check checklist (issue #344): nothing shown until a check runs; started (here over the API,
  // as the channel list does) the screen counts heard channels, and a tick shows live
  const heard = screen.getByTestId('display-lc-heard').first();
  await expect(heard).toHaveAttribute('data-heard', '');
  await expect(screen.getByTestId('display-lc-summary')).toHaveCount(0);
  const checkParams = `job_id=${job.id}&list_id=${list.id}`;
  const started = await request.post(`${API_BASE}/api/v1/display/line-check?${checkParams}`, { headers });
  expect(started.status()).toBe(200);
  await expect(screen.getByTestId('display-lc-summary')).toContainText('0 of 1');
  await expect(heard).toHaveAttribute('data-heard', 'false');
  // a tick is what the server pushes after Link reports signal (pinned by pytest); injected here
  screenSocket!.send(
    JSON.stringify({
      type: 'display.live',
      payload: {
        section: 'line_check',
        data: {
          running: true,
          checks: { [list.id]: { ...(await started.json()), seen: { '1': Date.now() } } },
          received_at: Date.now(),
        },
      },
    }),
  );
  await expect(heard).toHaveAttribute('data-heard', 'true');
  await expect(screen.getByTestId('display-lc-summary')).toContainText('1 of 1');

  // clip warning (issue #347): a channel Link flags as near full scale gets a CLIP badge, and it
  // goes again when the flag clears (Link holds it a few seconds; pinned by its own tests)
  const lcWidget = screen.getByTestId('display-widget-line_check');
  await expect(lcWidget.getByTestId('display-clip')).toHaveCount(0);
  for (const clip of [true, false]) {
    screenSocket!.send(
      JSON.stringify({
        type: 'display.live',
        payload: {
          section: 'mixer',
          data: { channels: [{ number: 1, muted: false, signal: true, clip }], received_at: Date.now() },
        },
      }),
    );
    await expect(lcWidget.getByTestId('display-clip')).toHaveCount(clip ? 1 : 0);
  }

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

  // the same running check in the channel list: progress and a mark per row, ticked live over the
  // job socket, and ended from there (which also clears it on the screen)
  let jobSocket: { send: (message: string) => void } | null = null;
  await page.routeWebSocket(/\/ws\/jobs\//, (ws) => {
    jobSocket = ws;
    ws.connectToServer();
  });
  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  const progress = page.getByTestId('line-check-progress');
  await expect(progress).toContainText('0 of 1');
  const mark = page.getByTestId('line-check-mark').first();
  await expect(mark).toHaveAttribute('data-heard', 'false');
  await expect.poll(() => Boolean(jobSocket)).toBe(true);
  jobSocket!.send(
    JSON.stringify({
      type: 'line_check.update',
      payload: { ...(await started.json()), seen: { '1': Date.now() } },
    }),
  );
  await expect(mark).toHaveAttribute('data-heard', 'true');
  await expect(progress).toContainText('1 of 1');
  await page.getByTestId('line-check-end').click();
  await expect(page.getByTestId('line-check-start')).toBeVisible();
  await expect(page.getByTestId('line-check-mark')).toHaveCount(0);
  await expect(screen.getByTestId('display-lc-summary')).toHaveCount(0);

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
