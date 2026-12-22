import { test, expect, APIRequestContext } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// The power tree on the stage plot (issue #382). One flow covers:
// - the "Power tree" layer is off by default and draws nothing;
// - "Show on plot" on the Rigging & power tab places a distro that was not on the plot, opens the
//   plot with the layer on and the distro selected;
// - the layer colours each placed power node by the power tree's status (an overloaded distro is
//   "over"), draws the feed between two placed nodes with its connector and phase while an end is
//   selected, and a thin line to each placed load; the load lines switch off on their own;
// - the selection is shared: picked on the Rigging & power tab, it is picked on the plot;
// - switching the layer off hides all of it.
// The rules themselves (statuses, labels, outlet links) are unit-tested in e2e/unit/plotPower.spec.ts
// and the report's power layer in api/tests/test_report_power_layer.py.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function call(request: APIRequestContext, headers: Record<string, string>, method: 'post' | 'put' | 'patch', path: string, data: object) {
  const res = await request[method](`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

test('the power tree is drawn on the stage plot with status, feeds and loads', async ({ page, request }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await login(page);
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  const headers = { Authorization: `Bearer ${token}` };
  const job = await call(request, headers, 'post', '/jobs', { title: `E2E Power plot ${Date.now()}` });
  const g = `/jobs/${job.id}/graph`;
  const mains = await call(request, headers, 'post', `${g}/power-nodes`, {
    name: 'Mains',
    kind: 'source',
    feed_connector: 'cee63_3p',
    rating_amps: 63,
    outputs: [{ connector: 'cee16', count: 2, phase: 'L1' }],
  });
  const sl = await call(request, headers, 'post', `${g}/power-nodes`, {
    name: 'Distro SL',
    parent_id: mains.id,
    feed_connector: 'cee16',
    phase: 'L1',
    rating_amps: 16,
    outputs: [{ connector: 'schuko', count: 4, phase: 'L1' }],
  });
  await call(request, headers, 'post', `${g}/power-nodes`, { name: 'Distro SR', parent_id: mains.id, feed_connector: 'cee16', phase: 'L1' });
  for (const name of ['Amp 1', 'Amp 2']) {
    await call(request, headers, 'post', `${g}/audio-devices`, { name, device_type: 'other', power_watts: 2000 });
  }
  const devices = async () => ((await (await request.get(`${API_BASE}/api/v1${g}`, { headers })).json()) as any).devices as any[];
  for (const name of ['Amp 1', 'Amp 2']) {
    const amp = (await devices()).find((d) => d.name === name);
    await call(request, headers, 'put', `${g}/loads/${amp.id}`, { power_node_id: sl.id, power_connector: 'schuko' });
  }
  // the source and one amp are on the plot already; the distros are not
  for (const [name, x, y] of [['Mains', 100, 100], ['Amp 1', 400, 300]] as const) {
    const node = (await devices()).find((d) => d.name === name);
    await call(request, headers, 'patch', `${g}/devices/${node.id}`, { canvas_x_cm: x, canvas_y_cm: y, expected_revision: node.revision });
  }

  await page.goto(`/jobs/${job.id}?view=canvas`);
  const canvas = page.getByTestId('workspace-canvas');
  await expect(canvas).toHaveAttribute('data-canvas-devices', '2');
  await expect(canvas).toHaveAttribute('data-power-nodes', '');

  // Show on plot from the Rigging & power tab
  await page.getByTestId('mode-tab-power').click();
  const row = page.getByTestId('power-node').filter({ has: page.locator('input[value="Distro SL"]') });
  await row.getByTestId('power-show-on-plot').click();
  await expect(page.getByTestId('layer-power-tree')).toHaveClass(/bg-primary/);
  const distro = (await devices()).find((d) => d.name === 'Distro SL');
  await expect(canvas).toHaveAttribute('data-selected', distro.id);
  await expect(canvas).toHaveAttribute('data-canvas-devices', '3');
  await expect(canvas).toHaveAttribute('data-power-nodes', /Distro SL:over/);
  await expect(canvas).toHaveAttribute('data-power-nodes', /Mains:ok/);
  // the feed Mains -> Distro SL, labelled while its distro is selected; Amp 1 is a placed load
  await expect(canvas).toHaveAttribute('data-power-runs', '1');
  await expect(canvas).toHaveAttribute('data-power-labels', '16A 1P · L1');
  await expect(canvas).toHaveAttribute('data-power-loads', '1');
  await page.getByTestId('layer-power-tree-loads').click();
  await expect(canvas).toHaveAttribute('data-power-loads', '0');

  // picked on the Rigging & power tab, picked on the plot (and shown picked on the tab)
  await page.getByTestId('mode-tab-power').click();
  await expect(row).toHaveAttribute('data-selected', 'true');
  const mainsRow = page.getByTestId('power-node').filter({ has: page.locator('input[value="Mains"]') });
  // editing the name is not picking
  await mainsRow.getByTestId('power-name').click();
  await expect(mainsRow).toHaveAttribute('data-selected', 'false');
  await mainsRow.getByTestId('power-node-pick').locator('.q-item__label--caption').click();
  await expect(mainsRow).toHaveAttribute('data-selected', 'true');
  await page.getByTestId('mode-tab-canvas').click();
  const mainsNode = (await devices()).find((d) => d.name === 'Mains');
  await expect(canvas).toHaveAttribute('data-selected', mainsNode.id);

  await page.getByTestId('layer-power-tree').click();
  await expect(canvas).toHaveAttribute('data-power-nodes', '');
  await expect(canvas).toHaveAttribute('data-power-runs', '0');
});
