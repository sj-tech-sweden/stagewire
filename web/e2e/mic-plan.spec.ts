import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';

// The Mic plan tab reads a show rundown from Ontime through a Stagewire Link utility. These specs
// play the part of Link: a real utility websocket answers ontime.watch / ontime.fetch with a
// rundown and ontime.write like Link does (re-reading the field first and skipping a song someone
// edited). That exercises the API, the realtime event and the UI end to end without Ontime.

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

const CUSTOM_FIELDS = {
  Ljud: { type: 'text', label: 'Ljud' },
  Solist: { type: 'text', label: 'Solist' },
  Pianist: { type: 'text', label: 'Pianist' },
};

// Anna and Bo share song one, Bo and Cia song two, Dan sings alone: two mics are enough.
const SHOW = [
  { id: 's1', title: 'Song One', solist: 'Anna, Bo', ljud: 'Fiol' },
  { id: 's2', title: 'Song Two', solist: 'Bo & Cia', ljud: '' },
  { id: 's3', title: 'Song Three', solist: 'Dan', ljud: '' },
];

class FakeLink {
  ws!: WebSocket;
  ljud: Record<string, string> = Object.fromEntries(SHOW.map((s) => [s.id, s.ljud]));
  writes: Array<{ event_id: string; expected: string; value: string }>[] = [];
  revision = 1;

  constructor(private url: string) {}

  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      this.ws = new WebSocket(this.url);
      this.ws.onopen = () => {
        this.send('sync.hello', { platform: 'e2e', version: '0.0.0', console_model: '' });
        resolve();
      };
      this.ws.onerror = () => reject(new Error('fake Link socket failed'));
      this.ws.onmessage = (event) => this.handle(JSON.parse(String(event.data)));
    });
  }

  send(type: string, payload: object) {
    this.ws.send(JSON.stringify({ type, payload }));
  }

  rundown(ref: { job_id: string; list_id: string; request_id?: string }) {
    const entries = Object.fromEntries(
      SHOW.map((s) => [
        s.id,
        {
          id: s.id,
          type: 'event',
          title: s.title,
          cue: '1',
          custom: { Solist: s.solist, ...(this.ljud[s.id] ? { Ljud: this.ljud[s.id] } : {}) },
        },
      ]),
    );
    return {
      request_id: ref.request_id || '',
      job_id: ref.job_id,
      list_id: ref.list_id,
      ok: true,
      rundown_id: 'r1',
      loaded: true,
      rundowns: [{ id: 'r1', title: 'Default' }],
      custom_fields: CUSTOM_FIELDS,
      rundown: {
        id: 'r1',
        revision: this.revision,
        order: SHOW.map((s) => s.id),
        flatOrder: SHOW.map((s) => s.id),
        entries,
      },
    };
  }

  handle(message: { type: string; payload: any }) {
    const p = message.payload;
    if (message.type === 'ontime.watch') {
      // The first pass after a watch always delivers the rundown, like Link's poll loop.
      for (const watch of p.watches) this.send('ontime.rundown', this.rundown(watch));
    } else if (message.type === 'ontime.fetch') {
      this.send('ontime.rundown', this.rundown(p));
    } else if (message.type === 'ontime.write') {
      this.writes.push(p.writes);
      const results = p.writes.map((w: { event_id: string; expected: string; value: string }) => {
        // Re-read and compare first: an edit made in Ontime meanwhile must not be overwritten.
        if ((this.ljud[w.event_id] ?? '').trim() !== w.expected.trim()) {
          return { event_id: w.event_id, status: 'stale' };
        }
        this.ljud[w.event_id] = w.value;
        this.revision += 1;
        return { event_id: w.event_id, status: 'written' };
      });
      this.send('ontime.write.result', {
        request_id: p.request_id,
        job_id: p.job_id,
        list_id: p.list_id,
        ok: true,
        results,
      });
    }
  }

  close() {
    this.ws?.close();
  }
}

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

async function seed(request: APIRequestContext, headers: Record<string, string>) {
  const job = await post(request, headers, '/jobs', { title: `Mic plan E2E ${Date.now()}` });
  const list = await post(request, headers, `/jobs/${job.id}/graph/lists`, { name: 'FOH' });
  const channels: string[] = [];
  for (const n of [1, 2, 3]) {
    const ch = await post(request, headers, `/jobs/${job.id}/graph/lists/${list.id}/channels`, {
      source_label: `Mic ${n}`,
    });
    channels.push(ch.id);
  }
  const utility = await post(request, headers, '/sync/utilities', {
    name: `Venue Link ${Date.now()}`,
  });
  const settings = await request.patch(`${API_BASE}/api/v1/sync/utilities/${utility.id}/settings`, {
    headers,
    data: { domains: ['audio', 'ontime'], ontime_base_url: 'http://ontime.test:4001' },
  });
  expect(settings.status()).toBe(200);
  return { jobId: job.id as string, listId: list.id as string, channels, utility };
}

async function channelAttributes(
  request: APIRequestContext,
  headers: Record<string, string>,
  jobId: string,
  id: string,
) {
  const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
  return graph.devices.find((d: { id: string }) => d.id === id).attributes;
}

async function openMicPlan(page: Page, jobId: string) {
  await page.goto(`/jobs/${jobId}/workspace?view=lists`);
  await expect(page.getByTestId('console-panel')).toBeVisible();
  await page.getByTestId('console-tab-micplan').click();
  await expect(page.getByTestId('micplan-panel')).toBeVisible();
}

async function chooseUtility(page: Page, name: string) {
  await page.getByTestId('micplan-utility').click();
  await page.getByRole('option', { name: new RegExp(name) }).click();
}

function wsUrl(token: string) {
  return `${API_BASE.replace(/^http/, 'ws')}/api/v1/ws/sync-utilities?token=${encodeURIComponent(token)}`;
}

test('a mic plan is suggested from the rundown and written only after accept', async ({
  page,
  browser,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, channels, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  try {
    // A second person has the same plan open and must see changes without reloading.
    const other = await (await browser.newContext()).newPage();
    await login(other);
    await openMicPlan(other, jobId);

    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click();
    await page.getByTestId('micplan-tick-2').click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();

    // Link answers the watch with the rundown; both clients show it live.
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await expect(other.getByTestId('micplan-status')).toContainText('3 songs read');
    await expect(page.getByTestId('micplan-person-anna')).toBeVisible();
    await expect(page.getByTestId('micplan-person-bo')).toBeVisible();

    // The explicit fetch path works too.
    await page.getByTestId('micplan-fetch').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');

    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-review').click();
    await expect(page.getByTestId('micplan-dialog')).toBeVisible();
    await expect(page.getByTestId('micplan-infeasible')).toHaveCount(0);
    await expect(page.getByTestId('micplan-assignments')).toContainText('Bo');
    await expect(page.getByTestId('micplan-songs')).toContainText('Fiol');

    // Nothing has been written anywhere yet: not to the channels, not to Ontime.
    for (const id of channels) {
      const attrs = await channelAttributes(request, headers, jobId, id);
      expect(attrs.mic_plan_names ?? []).toEqual([]);
      expect(attrs.performer_name ?? '').toBe('');
    }
    expect(link.writes).toHaveLength(0);

    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-dialog')).toHaveCount(0);
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');
    await expect(other.getByTestId('micplan-write-status')).toContainText('Done');

    // The channels now carry the plan's names...
    const named: string[] = [];
    for (const id of channels) {
      const attrs = await channelAttributes(request, headers, jobId, id);
      named.push(...(attrs.mic_plan_names ?? []));
      if ((attrs.mic_plan_names ?? []).length) {
        expect(attrs.performer_name).toBe(attrs.mic_plan_names.join(', '));
      }
    }
    expect(named.sort()).toEqual(['Anna', 'Bo', 'Cia', 'Dan']);
    // ...and Ontime got the tagged block appended after the existing text.
    expect(link.ljud.s1).toMatch(/^Fiol \[Mic: Anna:Mic \d, Bo:Mic \d\]$/);
    expect(link.ljud.s3).toMatch(/^\[Mic: Dan:Mic \d\]$/);
    await other.context().close();
  } finally {
    link.close();
  }
  void listId;
});

test('a song edited in Ontime after the preview is skipped, not overwritten', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  try {
    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click();
    await page.getByTestId('micplan-tick-2').click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-review').click();

    link.ljud.s1 = 'Fiol, Cello'; // someone edits the show in Ontime while the dialog is open
    await page.getByTestId('micplan-accept').click();

    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');
    await expect(page.getByTestId('micplan-write')).toContainText('Changed in Ontime, skipped');
    expect(link.ljud.s1).toBe('Fiol, Cello'); // untouched
    expect(link.ljud.s2).toMatch(/^\[Mic: /); // the others were written
    await expect(page.getByTestId('micplan-retry-write')).toBeVisible();
  } finally {
    link.close();
  }
});

test('declining leaves the channel list and Ontime untouched', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, channels, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  try {
    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click();
    await page.getByTestId('micplan-tick-2').click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-review').click();
    await page.getByTestId('micplan-decline').click();
    await expect(page.getByTestId('micplan-dialog')).toHaveCount(0);
    await expect(page.getByTestId('micplan-review')).toHaveCount(0);

    expect(link.writes).toHaveLength(0);
    for (const id of channels) {
      const attrs = await channelAttributes(request, headers, jobId, id);
      expect(attrs.mic_plan_names ?? []).toEqual([]);
    }
  } finally {
    link.close();
  }
});

test('too few ticked mics shows how many are needed and cannot be accepted', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  try {
    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click(); // only one mic for a show that needs two
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-review').click();
    await expect(page.getByTestId('micplan-infeasible')).toContainText('2');
    await expect(page.getByTestId('micplan-accept')).toBeDisabled();
  } finally {
    link.close();
  }
});

test('the mic plan is usable on a phone without sideways scrolling', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  try {
    await page.setViewportSize({ width: 375, height: 800 });
    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click();
    await page.getByTestId('micplan-tick-2').click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-review').click();
    // The review dialog fills the phone and its Accept button is reachable by tap.
    const accept = page.getByTestId('micplan-accept');
    await accept.scrollIntoViewIfNeeded();
    await expect(accept).toBeVisible();
    const box = await accept.boundingBox();
    expect(box!.x + box!.width).toBeLessThanOrEqual(375);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(1);
  } finally {
    link.close();
  }
});

test('the Link utility settings dialog stores the Ontime URL', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const utility = await post(request, headers, '/sync/utilities', {
    name: `Ontime settings ${Date.now()}`,
  });
  await page.goto('/sync-utilities');
  await page.getByTestId(`sync-utility-menu-${utility.id}`).click();
  await page.getByTestId(`sync-settings-${utility.id}`).click();
  await page.getByTestId('sync-settings-tab-ontime').click();
  await page.getByTestId('sync-settings-ontime-url').fill('http://127.0.0.1:4001');
  await page.getByText('Ontime', { exact: true }).first().click(); // the domain checkbox
  await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes(`/sync/utilities/${utility.id}/settings`) && r.request().method() === 'PATCH',
    ),
    page.getByTestId('sync-settings-save').click(),
  ]);
  const stored = (await (await request.get(`${API_BASE}/api/v1/sync/utilities`, { headers })).json()).find(
    (u: { id: string }) => u.id === utility.id,
  );
  expect(stored.settings.ontime_base_url).toBe('http://127.0.0.1:4001');
  expect(stored.settings.domains).toContain('ontime');
});
