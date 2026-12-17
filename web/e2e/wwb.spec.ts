import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';
import { resolve } from 'path';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function post(
  request: APIRequestContext,
  headers: Record<string, string>,
  path: string,
  data: object,
) {
  const res = await request.post(`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

async function seedListWithWirelessChannel(
  request: APIRequestContext,
  headers: Record<string, string>,
  sourceLabel: string,
) {
  const jobId = (await post(request, headers, '/jobs', { title: `WWB E2E ${Date.now()}` })).id as string;
  const list = await post(request, headers, `/jobs/${jobId}/channel-lists`, { name: 'FOH' });
  const channel = await post(
    request,
    headers,
    `/jobs/${jobId}/channel-lists/${list.id}/channels`,
    {
      channel_number: 1,
      source_label: sourceLabel,
      input_type: 'wireless',
      wireless_pack: 'Shure SLXD4D',
    },
  );
  return { jobId, listId: list.id as string, channelId: channel.id as string };
}

async function getChannel(
  request: APIRequestContext,
  headers: Record<string, string>,
  jobId: string,
  listId: string,
  channelId: string,
) {
  const res = await request.get(`${API_BASE}/api/v1/jobs/${jobId}/channel-lists/${listId}/channels`, {
    headers,
  });
  expect(res.status()).toBeLessThan(300);
  const rows = (await res.json()) as Array<Record<string, unknown>>;
  return rows.find((c) => c.id === channelId);
}

// One wireless channel ("Vox"), two Wireless Workbench files imported in turn (these were two tests
// with the same seed and dialog flow):
//   1. a .shw whose channel is also named "Vox" is matched by name; confirming imports its frequency;
//   2. a .shw whose channel is "Mic A" is not matched by name; the user picks "Vox" by hand (it must
//      be selectable, not disabled as a duplicate) and the new frequency replaces the first.
test('a wireless workbench file is matched by name or mapped by hand, and imports the frequency', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, channelId } = await seedListWithWirelessChannel(request, headers, 'Vox');

  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await page.getByTestId('channel-list-editor').waitFor();
  const openImport = async (fixture: string) => {
    await page.getByTestId('import-menu').click();
    await page.getByTestId('import-wwb').click();
    // The job-level Import dropdown imports for a chosen channel list.
    await expect(page.getByTestId('wwb-list-select')).toBeVisible();
    await page.getByTestId('wwb-list-select').click();
    await page.getByRole('option', { name: 'FOH' }).click();
    // through the dialog's own button, so the hidden file input it clicks is checked too (#378)
    const chooser = page.waitForEvent('filechooser');
    await page.getByTestId('wwb-choose-file').click();
    await (await chooser).setFiles(resolve(__dirname, `fixtures/${fixture}`));
    await page.getByTestId('wwb-map-row').first().waitFor();
  };
  const confirm = async () => {
    await page.getByTestId('wwb-map-confirm').click();
    // Wait for the import to finish and the mapping dialog to close before reading back.
    await expect(page.getByTestId('wwb-map-confirm')).toBeHidden();
  };

  // 1. matched by name: the select already has the channel
  await openImport('wwb_vox.shw');
  await expect(page.getByTestId('wwb-map-select-0')).not.toHaveValue('');
  await confirm();
  await expect
    .poll(async () => (await getChannel(request, headers, jobId, listId, channelId))?.wireless_frequency_mhz)
    .toBe(559.825);

  // 2. mapped by hand ("Mic A" does not match "Vox"; the matcher may still suggest one by order)
  await openImport('wwb_mica.shw');
  await page.getByTestId('wwb-map-select-0').click();
  await page.getByRole('option', { name: /Vox/ }).click();
  await confirm();
  await expect
    .poll(async () => (await getChannel(request, headers, jobId, listId, channelId))?.wireless_frequency_mhz)
    .toBe(606.25);
});
