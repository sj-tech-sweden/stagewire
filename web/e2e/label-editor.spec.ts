import { test, expect } from '@playwright/test';
import { changePrinter, hasBlack, plugInPrinter, takeLabels } from './labelPrinter';
import { ensureAdmin, login, API_BASE } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test('the labels page works without a job: examples to design with, a job to print for', async ({ page, request }) => {
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const title = `Labels without ${Date.now()}`;
  const res = await request.post(`${API_BASE}/api/v1/jobs`, { headers, data: { title } });
  const job = await res.json();

  await page.getByRole('button', { name: 'Menu' }).click();
  await page.getByTestId('nav-labels').click();
  await expect(page.getByTestId('job-labels-page')).toBeVisible();
  // the editor previews with examples, and nothing can be printed without a job
  await expect(page.locator('.ec-label-editor__image')).toContainText('Stage box 1');
  await expect(page.getByTestId('label-open-print')).toBeDisabled();
  // a job brings its own items and printing
  await page.getByTestId('label-job').click();
  await page.getByTestId('label-job').fill(title);
  await page.getByRole('option', { name: title }).click();
  await expect(page).toHaveURL(new RegExp(`/jobs/${job.id}/labels`));
  await expect(page.getByTestId('label-nothing')).toBeVisible();
});

test('a label for a cable shows both ends, is saved for the next time and printed', async ({ page, request }) => {
  await plugInPrinter(page, { width: 62, length: 29 });
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const post = async (path: string, data: object) => {
    const res = await request.post(`${API_BASE}/api/v1${path}`, { headers, data });
    expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
    return res.json();
  };
  const now = Date.now();
  const job = `/jobs/${(await post('/jobs', { title: `Labels ${now}` })).id}`;
  const box = (name: string) =>
    post(`${job}/graph/devices`, {
      domain: 'audio',
      kind: 'stagebox',
      name,
      ports: ['in', 'out'].map((direction) => ({
        id: direction,
        label: direction === 'in' ? 'Inputs' : 'Outputs',
        direction,
        connector: 'xlr3',
        channels: 8,
      })),
    });
  const [stage, drums] = [await box('Stage box'), await box('Drum box')];
  await post(`${job}/graph/edges`, {
    signal: 'audio',
    src_device_id: drums.id,
    src_port: 'out',
    dst_device_id: stage.id,
    dst_port: 'in',
    cable_label: 'Multi 1',
  });

  // from the stagebox labels to the ones you make yourself
  await page.goto(job);
  await page.getByTestId('open-labels').click();
  const editor = page.locator('.ec-label-editor');
  const label = editor.locator('.ec-label-editor__image');
  await expect(label).toContainText('Drum box');
  await page.getByTestId('label-kind').click();
  await page.getByRole('option', { name: 'Cables' }).click();
  await expect(label).toContainText('Drum box · Outputs');
  await expect(label).toContainText('Stage box · Inputs');
  await expect(label).toContainText(`Labels ${now}`);

  // the name of the cable is a field of its own, the fields of the job are behind its name
  await editor.getByRole('button', { name: 'Job', exact: true }).click();
  await editor.getByRole('button', { name: /^Name of the cable/ }).click();
  await expect(label).toContainText('Multi 1');

  // a picture from the computer, white letters and a frame are saved with it
  await editor.locator('input[type="file"]').setInputFiles({
    name: 'hill.svg',
    mimeType: 'image/svg+xml',
    buffer: Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="40"><path d="M0 40L40 0l40 40z"/></svg>'),
  });
  await expect(label.locator('image')).toHaveCount(1);
  await editor.getByRole('button', { name: 'Text', exact: true }).click();
  await editor.getByRole('button', { name: 'White on black' }).click();
  await editor.getByRole('button', { name: 'Box', exact: true }).click();

  // saved for everyone: it comes live to a page that is already open
  const other = await page.context().newPage();
  await other.goto(`${job}/labels`);
  await other.getByTestId('label-kind').click();
  await other.getByRole('option', { name: 'Cables' }).click();
  await page.getByTestId('label-design-save-new').click();
  await page.getByRole('dialog').getByLabel('Name').fill(`Ours ${now}`);
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
  await expect(page.getByTestId('label-design-remove')).toBeVisible();
  await other.getByRole('button', { name: 'Ready-made' }).click();
  await other.getByRole('dialog').getByRole('button', { name: new RegExp(`Ours ${now}`) }).click();
  await expect(other.locator('.ec-label-editor__image')).toContainText('Multi 1');
  await expect(other.locator('.ec-label-editor__image image')).toHaveAttribute('href', /^data:image/);
  await other.close();

  // printed on the Brother printer
  await page.getByTestId('label-open-print').click();
  await page.getByTestId('label-connect').click();
  await page.getByTestId('label-search').fill('multi');
  await expect(page.getByTestId('label-item')).toHaveCount(1);
  await page.getByTestId('label-all').click();
  // one for each end
  await page.getByLabel('Copies of each label').fill('2');
  await page.getByRole('button', { name: 'Print 2 labels' }).click();
  await expect(page.getByText('2 labels printed')).toBeVisible();
  const printed = await takeLabels(page);
  expect(printed).toHaveLength(2);
  expect(printed[1]).toEqual(printed[0]);
  expect(hasBlack(printed[0])).toBe(true);

  // the dialog says which roll the printer has, picks the design and fits it to another roll
  await page.getByTestId('label-open-print').click();
  await expect(page.getByTestId('label-roll-text')).toContainText('QL-560 · 62 × 29 mm labels');
  await page.getByTestId('label-design').click();
  const ready = page.getByRole('option').filter({ hasNotText: /Ours \d+/ }).first();
  const readyName = (await ready.locator('.q-item__label').first().innerText()).trim();
  await ready.click();
  await expect(page.getByTestId('label-design')).toHaveValue(readyName);
  await changePrinter(page, { roll: { width: 12, length: 0 } });
  await page.getByTestId('label-roll-reread').click();
  await expect(page.getByTestId('label-roll-text')).toContainText('12 mm continuous');
  await expect(page.getByTestId('label-roll-mismatch')).toBeVisible();
  await page.getByTestId('label-fit').click();
  await expect(page.getByTestId('label-roll-mismatch')).toBeHidden();
  // the page behind has the fitted design, so what is printed is what the editor shows; it is not saved
  await changePrinter(page, { roll: { width: 62, length: 29 } });
  await page.getByTestId('label-roll-reread').click();
  await expect(page.getByTestId('label-roll-text')).toContainText('62 × 29 mm labels');
  await page.getByRole('button', { name: 'Cancel' }).click();
  await page.getByTestId('label-design-save-new').click();
  await page.getByRole('dialog').getByLabel('Name').fill(`Fitted ${now}`);
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
  await page.getByTestId('label-design-remove').click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
  await expect(page.getByTestId('label-design-remove')).toHaveCount(0);

  // a label for a device has a link of its own in the QR code
  await page.getByTestId('label-kind').click();
  await page.getByRole('option', { name: 'Devices' }).click();
  await page.getByTestId('label-open-print').click();
  await page.getByTestId('label-all').click();
  const links = page.waitForResponse((res) => res.url().includes('/labels/links'));
  await page.getByTestId('label-print').click();
  expect(Object.keys(await (await links).json()).sort()).toEqual([stage.id, drums.id].sort());
  await expect(page.getByTestId('label-print-dialog')).toBeHidden();
  await expect.poll(async () => (await takeLabels(page)).length).toBe(2);

  // the channels have labels of their own, and the whole job has a strip for the console
  const list = await post(`${job}/channel-lists`, { name: 'FOH' });
  await post(`${job}/channel-lists/${list.id}/channels`, { channel_number: 1, source_label: `Kick ${now}` });
  await page.reload();
  await page.getByTestId('label-kind').click();
  await page.getByRole('option', { name: 'Channels and outputs' }).click();
  await expect(label).toContainText(`Kick ${now}`);
  await page.getByTestId('label-kind').click();
  await page.getByRole('option', { name: 'The whole job' }).click();
  await editor.getByRole('button', { name: 'Ready-made' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Console strip: channels' }).click();
  await expect(label).toContainText(`Kick ${now}`);
  await page.getByTestId('label-design-save-new').click();
  await page.getByRole('dialog').getByLabel('Name').fill(`Strip ${now}`);
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
  await expect(page.getByTestId('label-design-remove')).toBeVisible();
  await page.getByTestId('label-design-remove').click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
  await expect(page.getByTestId('label-design-remove')).toHaveCount(0);

  // removed again
  await page.getByTestId('label-kind').click();
  await page.getByRole('option', { name: 'Cables' }).click();
  await page.getByTestId('label-saved').click();
  await page.getByRole('option', { name: `Ours ${now}` }).click();
  await page.getByTestId('label-design-remove').click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
  await expect(page.getByTestId('label-design-remove')).toHaveCount(0);

  // a change that is not saved is not lost without a question
  await editor.getByRole('button', { name: 'Line', exact: true }).click();
  await page.getByRole('link', { name: 'Back to the job' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
  await expect(editor).toBeVisible();
  await page.getByRole('link', { name: 'Back to the job' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Leave without saving' }).click();
  await expect(editor).toBeHidden();
});
