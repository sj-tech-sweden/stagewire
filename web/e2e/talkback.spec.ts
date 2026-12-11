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
  method: 'post' | 'put' | 'patch',
  path: string,
  data: object,
) {
  const res = await request[method](`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

// A talkback preset made in the editor, end to end (three tests until they were merged: the same
// job, console and buses each time):
//   - its destinations are chosen from the same grid strip picker used elsewhere, not a plain
//     multi-select;
//   - regression: naming a preset saves on blur, and choosing its destination right after must not
//     undo the name. Each save sends the whole preset list, so the second save used to build on the
//     stale list. The preset saves are held back so the second edit is always made while the first
//     is in flight;
//   - a bus shows, read-only, which presets feed it. The presets are the source of truth (each lists
//     its destinations); the bus card derives the reverse mapping, and only on the buses it feeds.
test('a talkback preset is named and routed from the strip picker, and the bus it feeds shows it', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const job = await call(request, headers, 'post', '/jobs', { title: `Talkback race E2E ${Date.now()}` });
  const list = await call(request, headers, 'post', `/jobs/${job.id}/channel-lists`, { name: 'FOH' });
  const base = `/jobs/${job.id}/channel-lists/${list.id}`;
  await call(request, headers, 'put', `${base}/console-profile`, { preset: 'gld-80' });
  await call(request, headers, 'post', `${base}/outputs`, { name: 'Wedge', mode: 'mono' });
  await call(request, headers, 'post', `${base}/outputs`, { name: 'Side fill', mode: 'mono' });

  await page.route(`**${base}`, async (route) => {
    if (route.request().method() === 'PATCH') await new Promise((resolve) => setTimeout(resolve, 800));
    await route.continue();
  });

  await page.goto(`/jobs/${job.id}/workspace?view=lists`);
  await expect(page.getByTestId('console-panel')).toBeVisible();
  await page.getByTestId('console-tab-buses').click();
  await page.getByTestId('console-talkback-preset-add').click();
  const nameInput = page.getByTestId('console-talkback-preset-name').last();
  await nameInput.fill('Stage');
  await page.getByTestId('console-talkback-preset-destinations').getByTestId('strip-picker-open').click();
  await page.getByTestId('strip-picker-tile').filter({ hasText: 'Wedge' }).first().click();
  await page.getByTestId('strip-picker-done').click();

  await expect
    .poll(async () => {
      const lists = (await (await request.get(`${API_BASE}/api/v1/jobs/${job.id}/channel-lists`, { headers })).json()) as Array<{
        id: string;
        talkback_presets: Array<{ name: string; destinations: unknown[] }>;
      }>;
      const preset = lists.find((l) => l.id === list.id)?.talkback_presets?.[0];
      return { name: preset?.name, destinations: preset?.destinations?.length ?? 0 };
    }, { timeout: 15000 })
    .toEqual({ name: 'Stage', destinations: 1 });

  // the Wedge reports the preset that feeds it; the other bus shows no talkback indicator
  await expect(page.getByTestId('console-bus').filter({ hasText: 'Talkback: Stage' })).toHaveCount(1);
  await expect(page.getByTestId('console-bus').filter({ hasText: 'Talkback:' })).toHaveCount(1);
});
