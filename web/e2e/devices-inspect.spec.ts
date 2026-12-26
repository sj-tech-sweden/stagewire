import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function seed(page: Page, request: APIRequestContext) {
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const post = async (path: string, data: object) =>
    (await request.post(`${API_BASE}/api/v1${path}`, { headers, data })).json();
  const job = await post('/jobs', { title: `Devices inspect ${Date.now()}` });
  await post(`/jobs/${job.id}/graph/audio-devices`, { name: 'Lead mic', device_type: 'other' });
  return job.id as string;
}

// The three row actions of the devices list on a phone, on one device (three tests with identical
// setup until they were merged):
//   - inspect: the list only exposed edit/remove before, and the inspector was unreachable. It now
//     selects the device and opens the DeviceInspector (a bottom dialog on phones), driven by the
//     shared graph.selectedDeviceId;
//   - edit: opens the DeviceDialog with the name filled in;
//   - delete: asks, then removes the row.
test('phone devices list: inspect, edit and delete buttons work on a device row', async ({ page, request }) => {
  // Sign in at the default desktop size: login() waits for the header's account button, whose
  // label is not shown on a phone. Only then shrink to the phone viewport
  // (lt.sm -> q-list, lt.md -> bottom dialog).
  const jobId = await seed(page, request);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/jobs/${jobId}/workspace`);

  // Switch to the Devices mode (q-tabs, label localized as "Devices"/"Enheter").
  await page.getByTestId('mode-toggle').getByText(/^(devices|enheter)$/i).click();
  await expect(page.getByTestId('device-editor')).toBeVisible();

  // inspect: the DeviceInspector opens with the selected device's name
  await page.getByTestId('inspect-device').first().click();
  const inspectorName = page.getByTestId('inspector-name');
  await expect(inspectorName).toBeVisible();
  await expect(inspectorName).toHaveValue('Lead mic');
  // Closing the inspector clears the selection (the mobile dialog stays in the DOM but hides).
  // it comes up from below, and some of the page stays in view above it
  await expect.poll(async () => (await page.locator('.ec-side-panel .ec-dialog').boundingBox())!.y).toBeGreaterThan(150);
  await page.getByRole('button', { name: 'Close inspector' }).click();
  await expect(inspectorName).toBeHidden();

  // edit: the DeviceDialog opens with the name prefilled; cancel without saving
  await page.getByTestId('edit-device').first().click();
  const nameInput = page.getByTestId('device-name');
  await expect(nameInput).toBeVisible();
  await expect(nameInput).toHaveValue('Lead mic');
  await page.getByRole('button', { name: /cancel/i }).click();
  await expect(nameInput).toBeHidden();

  // delete: confirm, and the row is gone
  await page.getByTestId('delete-device').first().click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remove device' }).click();
  await expect(page.getByTestId('device-editor')).toBeVisible();
  await expect(page.getByTestId('device-editor').getByText('Lead mic')).toHaveCount(0);
});
