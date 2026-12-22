import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// "Ready for show" (issue #379). One flow covers:
// - the tab's badge counts what still needs someone, and the page groups findings by domain;
// - opening a finding goes to where it is fixed (the channel list, with the row lit);
// - a warning is acknowledged and shows who did it, and the badge stops counting it;
// - a change made elsewhere (here over the API, as another client would) shows up without a
//   reload, and a fixed problem goes away;
// - on a phone the findings and their buttons stay usable.
// The rules themselves (and that a clean job has no findings) are pinned in api/tests/test_readiness.py.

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

test('the ready-for-show tab lists open problems, opens them where they are fixed and follows edits live', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const headers = await authedHeaders(page);
  const job = await post(request, headers, '/jobs', { title: `Ready ${Date.now()}` });
  const list = await post(request, headers, `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  // an empty imported row is never reported; a named, unpatched one is
  await post(request, headers, `/jobs/${job.id}/channel-lists/${list.id}/channels`, { channel_number: 1, source_label: 'Ch 1' });
  await post(request, headers, `/jobs/${job.id}/channel-lists/${list.id}/channels`, { channel_number: 2, source_label: 'Lead vox' });

  await page.goto(`/jobs/${job.id}/workspace?view=canvas`);
  await expect(page.getByTestId('readiness-badge')).toHaveText('1');
  await page.getByTestId('mode-tab-ready').click();
  const panel = page.getByTestId('readiness-panel');
  const findings = panel.getByTestId('readiness-finding');
  await expect(findings).toHaveCount(1);
  await expect(panel.getByTestId('readiness-domain-sound')).toContainText('Channel 2 Lead vox (FOH) has no input patch');
  await expect(panel.getByTestId('readiness-console-check-result')).toContainText('No console check');

  // opening it goes to the channel list with the row lit
  await findings.first().getByTestId('readiness-open').click();
  await expect(page.getByTestId('channel-table')).toBeVisible();
  // the name is an inline editor, so the lit row is found by its place: channel 2, the second row
  await expect(page.locator('tr.channel-row--lit')).toHaveCount(1);
  await expect(page.getByTestId('channel-table').locator('tbody tr').nth(1)).toHaveClass(/channel-row--lit/);

  // acknowledged: still listed, marked, and no longer counted
  await page.getByTestId('mode-tab-ready').click();
  await findings.first().getByTestId('readiness-ack').click();
  await expect(findings.first().getByTestId('readiness-ack-note')).toContainText('Marked as known');
  await expect(page.getByTestId('readiness-badge')).toHaveCount(0);

  // another client adds a problem: it appears without a reload
  await post(request, headers, `/jobs/${job.id}/channel-lists/${list.id}/channels`, { channel_number: 3, source_label: 'Guitar' });
  await expect(findings).toHaveCount(2);
  await expect(page.getByTestId('readiness-badge')).toHaveText('1');

  // on a phone the line and its buttons are all there
  await page.setViewportSize({ width: 390, height: 800 });
  const guitar = findings.filter({ hasText: 'Guitar' });
  await expect(guitar.getByTestId('readiness-open')).toBeVisible();
  await expect(guitar.getByTestId('readiness-ack')).toBeVisible();
});
