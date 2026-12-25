import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ADMIN, ensureAdmin, login, API_BASE } from './helpers';

// The Mic plan tab reads a show rundown from Ontime through a Stagewire Link utility. These specs
// play the part of Link: a real utility websocket answers ontime.watch / ontime.fetch with a
// rundown and ontime.write like Link does (re-reading the field first and skipping a song someone
// edited). That exercises the API, the realtime event and the UI end to end without Ontime.

// Utilities made by a test. The utility dropdown only renders the first options of a long list, so
// a database that accumulates "Venue Link ..." rows from earlier runs would push the new one out of
// view. Each test therefore revokes what it created (a revoked utility is not offered any more).
const createdUtilities: string[] = [];

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

test.afterEach(async ({ request }) => {
  const ids = createdUtilities.splice(0);
  if (!ids.length) return;
  const login = await request.post(`${API_BASE}/api/v1/auth/login`, { data: ADMIN });
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` };
  for (const id of ids) await request.delete(`${API_BASE}/api/v1/sync/utilities/${id}`, { headers });
});

const CUSTOM_FIELDS = {
  Ljud: { type: 'text', label: 'Ljud' },
  Solist: { type: 'text', label: 'Solist' },
  Pianist: { type: 'text', label: 'Pianist' },
  Mikbyten: { type: 'text', label: 'Mikbyten' },
};

// Anna and Bo share song one, Bo and Cia song two, Dan sings alone: two mics are enough.
const SHOW = [
  { id: 's1', title: 'Song One', solist: 'Anna, Bo', ljud: 'Fiol' },
  { id: 's2', title: 'Song Two', solist: 'Bo & Cia', ljud: '' },
  { id: 's3', title: 'Song Three', solist: 'Dan', ljud: '' },
];

// The send destinations of the console, with what each has (see the console's own preset blob).
const SEND_DESTS: Array<[string, string[]]> = [
  ...[0, 1, 2, 3].map((n): [string, string[]] => [`2_${n}`, ['lvl', 'on', 'tap']]),
  ...[4, 5, 6, 7].map((n): [string, string[]] => [`2_${n}`, ['lvl', 'on', 'pan', 'tap']]),
  ...[0, 1, 2, 3].map((n): [string, string[]] => [`4_${n}`, ['lvl', 'on', 'tap']]),
  ['4_4', ['lvl', 'on', 'pan', 'tap']],
  ...[0, 1, 2, 3].map((n): [string, string[]] => [`5_${n}`, ['on']]),
  ['6_0', ['lvl', 'on']],
];
function fakeSends(): Record<string, number | boolean> {
  const out: Record<string, number | boolean> = {};
  for (const [dest, params] of SEND_DESTS) {
    for (const p of params) {
      const key = `mix.sends.${dest}.${p}`;
      out[key] = p === 'on' ? false : p === 'lvl' ? -90.0 : p === 'pan' ? 0.0 : 5;
    }
  }
  // one send is already in use, like on a real show
  out['mix.sends.2_5.on'] = true;
  out['mix.sends.2_5.lvl'] = -10.0;
  out['mix.sends.2_5.tap'] = 4;
  return out;
}

class FakeLink {
  ws!: WebSocket;
  ljud: Record<string, string> = Object.fromEntries(SHOW.map((s) => [s.id, s.ljud]));
  // The plan-owned mic-changes field. A write names its field in `key`; without one it is Ljud.
  mikbyten: Record<string, string> = {};
  writes: Array<{ event_id: string; expected: string; value: string }>[] = [];
  revision = 1;
  // The show as Ontime holds it can be edited by a test (a song's soloists), and Link's poll then
  // pushes the new rundown to whatever it was asked to watch.
  soloists: Record<string, string> = {};
  watches: Array<{ job_id: string; list_id: string }> = [];
  // Person presets: every ontime.presets table pushed, the capture requests received, and what a
  // capture answers (set `captureError` to play a console that cannot be read).
  presetTables: Array<{
    enabled: boolean;
    learn?: boolean;
    scope: number;
    people: Record<string, unknown>;
    baselines: Record<string, unknown>;
    common: { blob: unknown; numbers: number[] | null } | null;
  }> = [];
  captures: Array<{ kind: string; key: string; channel_number: number; scope: number }> = [];
  captureError = '';
  describeAnswers = true;
  describes: Array<{ channel_number: number; scope: number }> = [];
  // Every per-song live-name table Stagewire pushed (Link caches these and applies them itself).
  lives: Array<{ list_id: string; enabled: boolean; names?: boolean; songs: Record<string, Array<{ channel_number: number; name: string }>> }> = [];

  // `capabilities` is what Link advertises in its hello: an older build has no "ontime" flag.
  // `silent` plays a Link that is connected but never answers an ontime request.
  constructor(
    private url: string,
    private opts: { capabilities?: object; silent?: boolean } = {
      capabilities: {
        ontime: true,
        protocol: 40, // keep equal to LATEST_LINK_PROTOCOL, or this Link reads as out of date
        // what a GLD reports for the parts of a channel a preset can cover
        preset_scopes: [
          { name: 'EQ', bit: 16 },
          { name: 'Dyn', bit: 8 },
          { name: 'Main', bit: 256 },
        ],
      },
    },
  ) {}

  // A handshake that neither opens nor fails used to stall a spec for its whole 2-minute timeout (seen
  // about one run in six under load). Give each attempt a few seconds and retry, so a stall costs a
  // moment and a real failure is reported at once.
  async connect(): Promise<void> {
    let last: unknown;
    for (let attempt = 1; attempt <= 3; attempt += 1) {
      try {
        await this.connectOnce(8000);
        return;
      } catch (error) {
        last = error;
        this.ws?.close();
      }
    }
    throw last;
  }

  private connectOnce(timeoutMs: number): Promise<void> {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('fake Link socket did not open')), timeoutMs);
      this.ws = new WebSocket(this.url);
      this.ws.onopen = () => {
        clearTimeout(timer);
        this.send('sync.hello', {
          platform: 'e2e',
          version: '0.0.0',
          console_model: '',
          capabilities: this.opts.capabilities ?? { write: ['name', 'color'] },
        });
        resolve();
      };
      this.ws.onerror = () => {
        clearTimeout(timer);
        reject(new Error('fake Link socket failed'));
      };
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
          custom: {
            Solist: this.soloists[s.id] ?? s.solist,
            ...(this.ljud[s.id] ? { Ljud: this.ljud[s.id] } : {}),
            ...(this.mikbyten[s.id] ? { Mikbyten: this.mikbyten[s.id] } : {}),
          },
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
    if (this.opts.silent) return;
    const p = message.payload;
    if (message.type === 'ontime.watch') {
      // The first pass after a watch always delivers the rundown, like Link's poll loop.
      this.watches = p.watches;
      for (const watch of p.watches) this.send('ontime.rundown', this.rundown(watch));
    } else if (message.type === 'ontime.live') {
      this.lives.push(p);
    } else if (message.type === 'ontime.presets') {
      this.presetTables.push(p);
    } else if (message.type === 'preset.describe') {
      this.describes.push(p);
      if (!this.describeAnswers) return;
      this.send('preset.described', {
        request_id: p.request_id,
        job_id: p.job_id,
        list_id: p.list_id,
        ok: true,
        sections: {
          gate: {
            thr: { title: 'Threshold', type: 'float', unit: ' dB', min: -72, max: 18, delta: 0.1 },
            hold: { title: 'Hold', type: 'float', unit: ' ms', min: 0, max: 2000, delta: 1 },
          },
          dyn: {
            thr: { title: 'Threshold', type: 'float', unit: ' dB', min: -60, max: 0, delta: 0.1 },
            ratio: { title: 'Ratio', type: 'float', unit: '', min: 1, max: 20, delta: 0.1 },
          },
          eq: {
            ...Object.fromEntries(
              [0, 1, 2, 3].flatMap((n) => [
                [`bands.${n}.gain`, { title: 'Gain', type: 'float', unit: ' dB', min: -15, max: 15, delta: 0.5 }],
                [`bands.${n}.freq`, { title: 'Freq', type: 'float', unit: ' Hz', min: 20, max: 20000 }],
                [`bands.${n}.q`, { title: 'Q', type: 'float', unit: '', min: 0.1, max: 10 }],
              ]),
            ),
          },
          headamp: {
            gain: { title: 'dGain', type: 'float', unit: ' dB', min: 5, max: 60, delta: 1 },
            pad: { type: 'boolean' },
            '+48v': { type: 'boolean' },
          },
          delay: {
            'delay.time': { title: 'Delay', type: 'float', unit: ' ms', min: 0, max: 85, delta: 0.1 },
            'delay.on': { type: 'boolean' },
          },
          main: {
            'mix.lvl': { title: 'Level', type: 'float', unit: ' dB', min: -90, max: 10, delta: 0.1 },
            'mix.pan': { title: 'Pan', type: 'float', unit: '', min: -37, max: 37, delta: 0.5 },
          },
          sends: Object.fromEntries(
            SEND_DESTS.filter(([, params]) => params.includes('lvl')).map(([d]) => [
              `mix.sends.${d}.lvl`,
              { title: 'Level', type: 'float', unit: ' dB', min: -90, max: 10, delta: 0.1 },
            ]),
          ),
        },
      });
    } else if (message.type === 'preset.capture') {
      this.captures.push(p);
      // Like Link: read the channel from the console (here: a made-up blob) and answer. The marker
      // proves the blob reaches the utility only, never the browser.
      this.send('preset.captured', {
        request_id: p.request_id,
        job_id: p.job_id,
        list_id: p.list_id,
        ...(this.captureError
          ? { ok: false, error: this.captureError }
          : {
              ok: true,
              blob: {
                data: {
                  // a string marker proves the blob never reaches the browser; the scalars are
                  // what the preset editor can change
                  eq: {
                    generic: {
                      marker: `SECRET-E2E-${p.kind}-${p.channel_number}`,
                      on: true,
                      ...Object.fromEntries(
                        [0, 1, 2, 3].flatMap((n) => [
                          [`bands.${n}.freq`, [60, 250, 1000, 4000][n]],
                          [`bands.${n}.gain`, 0.0],
                          // band 3 carries a long float, as a console reports it (rounded in the editor)
                          [`bands.${n}.q`, n === 3 ? 0.12098537624 : 1.0],
                        ]),
                      ),
                    },
                  },
                  dyn: { generic: { thr: -23.0, ratio: 1.0, on: false, 'filter.on': true } },
                  gate: { generic: { thr: -30.0, hold: 10.0 } },
                  eqMisc: { generic: { 'preamp.filter.0.on': false } },
                  // the other sections a list can include in its scope
                  headamp: { pad: false, '+48v': false, gain: 20.0 },
                  delay: { generic: { 'delay.time': 0.0, 'delay.on': false } },
                  main: { generic: { 'mix.lvl': -90.0, 'mix.pan': 0.0, 'mix.stOn': true, 'mix.rawOn': true } },
                  cfg: { generic: { 'preamp.inv': false, 'preamp.trim': 0.0, 'grp.mute.0': false, 'grp.mute.1': false, 'grp.dca.0': false } },
                  // 18 destinations like the console has. They differ: 2_0..2_3 have no pan, 2_4..2_7 are
                  // stereo, 5_x are on/off only, 6_0 has no pre/post.
                  sends: { generic: fakeSends() },
                  // the patch and the name are never offered
                  routing: { mixer: { 'cfg.in.0.sink.0.src': 43 } },
                  name: { generic: { name: '', color: 2 } },
                },
                scope: p.scope,
                channel: { offset: p.channel_number - 1, type: 0 },
              },
            }),
      });
    } else if (message.type === 'ontime.fetch') {
      this.send('ontime.rundown', this.rundown(p));
    } else if (message.type === 'ontime.write') {
      this.writes.push(p.writes);
      const results = p.writes.map(
        (w: { event_id: string; expected: string; value: string; key?: string }) => {
          const key = w.key ?? p.write_key;
          const store = key === 'Mikbyten' ? this.mikbyten : this.ljud;
          // Re-read and compare first: an edit made in Ontime meanwhile must not be overwritten.
          if ((store[w.event_id] ?? '').trim() !== w.expected.trim()) {
            return { event_id: w.event_id, key, status: 'stale' };
          }
          store[w.event_id] = w.value;
          this.revision += 1;
          return { event_id: w.event_id, key, status: 'written' };
        },
      );
      this.send('ontime.write.result', {
        request_id: p.request_id,
        job_id: p.job_id,
        list_id: p.list_id,
        ok: true,
        results,
      });
    }
  }

  // A person's settings as the show changed them (Link learned a tweak made on the desk).
  learned(key: string, gain: number) {
    for (const watch of this.watches) {
      this.send('preset.learned', {
        job_id: watch.job_id,
        list_id: watch.list_id,
        key,
        channel_number: 1,
        blob: {
          data: { eq: { generic: { 'bands.1.gain': gain, 'bands.1.freq': 250.0, 'bands.1.q': 1.0, on: true, marker: 'LEARNED' } } },
          scope: 24,
          channel: { offset: 0, type: 0 },
        },
      });
    }
  }

  // Link's account of the last cue (what it applied / restored / could not do).
  report(event_id: string, body: object) {
    for (const watch of this.watches) {
      this.send('preset.report', { job_id: watch.job_id, list_id: watch.list_id, event_id, ...body });
    }
  }

  // Link saw Ontime start (or stop, with null) a song and tells Stagewire, for the tab's label.
  nowPlaying(eventId: string | null) {
    for (const watch of this.watches) {
      this.send('ontime.now', { job_id: watch.job_id, list_id: watch.list_id, event_id: eventId });
    }
  }

  // Ontime's revision moved: Link's poll sends the new rundown for every plan it watches.
  pushUpdate() {
    this.revision += 1;
    for (const watch of this.watches) this.send('ontime.rundown', this.rundown(watch));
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
  const body = await res.json();
  if (path === '/sync/utilities') createdUtilities.push(body.id);
  return body;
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
    // a random part too: tests run in parallel, and two seeding in the same millisecond got the
    // same name, so picking "their" Link in the dropdown matched both
    name: `Venue Link ${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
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

// Regression: the injected `plan` resolves to null until the plan GET lands. MicPlanStatusHeader
// used to dereference `plan.live` unguarded, so opening the tab before the response arrived threw
// during render and Vue dropped the whole micplan-panel — an intermittent CI failure that got much
// worse with several workers because the API was slower. Hold the read so `plan` is definitely null
// when the tab mounts: the panel must still render.
test('the Mic plan tab still renders while its plan is loading', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const seeded = await seed(request, headers);

  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/mic-plan/**', async (route) => {
    await gate;
    await route.continue();
  });

  try {
    await page.goto(`/jobs/${seeded.jobId}/workspace?view=lists`);
    await expect(page.getByTestId('console-panel')).toBeVisible();
    await page.getByTestId('console-tab-micplan').click();
    // The old failure was "element(s) not found", not a slow transition: the render crashed.
    await expect(page.getByTestId('micplan-panel')).toBeVisible();
    await expect(page.getByTestId('micplan-header')).toBeVisible();
  } finally {
    release();
  }
});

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
    // The mic channels are tiles: a ticked one is pressed, an unticked one is not.
    await expect(page.getByTestId('micplan-tick-1')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('micplan-tick-3')).toHaveAttribute('aria-pressed', 'false');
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
    // Suggest opens the review itself: pressing it must visibly do something.
    await expect(page.getByTestId('micplan-dialog')).toBeVisible();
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
    // The read-only Overview shows the whole accepted plan: songs as rows, mics as columns, and
    // the cell where a mic takes a new person (Dan in song three) highlighted as a switch. The
    // other client has the same data live (it arrives through the same re-read).
    await page.getByTestId('micplan-overview-open').click();
    await expect(page.getByTestId('micplan-overview-source')).toHaveAttribute(
      'data-source',
      'accepted',
    );
    await expect(page.getByTestId('micplan-overview-row-s1')).toContainText('Anna');
    await expect(page.getByTestId('micplan-overview-row-s1')).toContainText('Bo');
    await expect(page.getByTestId('micplan-overview-row-s2')).toContainText('Cia');
    await expect(page.getByTestId('micplan-overview-row-s3')).toContainText('Dan');
    await expect(
      page.getByTestId('micplan-overview-row-s3').locator('[data-changed="true"]'),
    ).toHaveCount(1);
    // the first song counts too: its (non-own) mics are pickups from idle
    await expect(
      page.getByTestId('micplan-overview-row-s1').locator('[data-changed="true"]'),
    ).not.toHaveCount(0);
    // Switch to the full (crew) view: same plan through the crew component, and the choice sticks.
    await page.getByTestId('micplan-overview-view-full').click();
    await expect(page.getByTestId('micplan-overview-matrix')).toHaveCount(0);
    await expect(page.getByTestId('crew-micplan-song-s3')).toContainText('Dan');
    await page.getByTestId('micplan-overview').getByRole('button', { name: 'Close', exact: true }).click();
    await page.getByTestId('micplan-overview-open').click();
    await expect(page.getByTestId('crew-micplan-song-s3')).toBeVisible();
    await page.getByTestId('micplan-overview-view-matrix').click();
    await expect(page.getByTestId('micplan-overview-matrix')).toBeVisible();
    await page.getByTestId('micplan-overview').getByRole('button', { name: 'Close', exact: true }).click();
    // Nothing is left to change, and pressing Suggest says so rather than doing nothing visible.
    await page.getByTestId('micplan-suggest').click();
    await expect(page.getByText('Nothing to change.').first()).toBeVisible();
    await expect(page.getByTestId('micplan-dialog')).toHaveCount(0);

    // A Performer on the stage plot is tied to a person in the plan: the same person in both
    // places, with the mic the accepted plan gives them
    await page.goto(`/jobs/${jobId}/workspace`);
    await page.getByTestId('add-menu').click();
    await page.getByTestId('add-object').click();
    await page.getByTestId('add-object-performer').click();
    await page.getByRole('dialog', { name: 'Add Performer' }).getByRole('button', { name: 'Add' }).click();
    const person = page.getByTestId('performer-micplan-person');
    await person.click();
    await page.getByRole('option', { name: 'Anna', exact: true }).click();
    await expect
      .poll(async () => {
        const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
        return graph.devices.find((d: { attributes?: { element_type?: string } }) => d.attributes?.element_type === 'performer')
          ?.attributes?.micplan_person;
      })
      .toMatchObject({ key: 'anna', name: 'Anna' });
    await expect(page.getByTestId('performer-micplan-mic')).toContainText(/Mic in the plan: .*Mic \d/);
    // their mic is not one of the performer's channels yet: one tap links it, after its own Vocal
    const annaMic = ((await page.getByTestId('performer-micplan-mic').textContent()) || '').match(/Mic \d/)![0];
    await page.getByTestId('performer-micplan-link-mic').click();
    await expect(page.getByTestId('element-channel-row')).toHaveCount(2);
    await expect(page.getByTestId('element-channel-row').nth(1)).toContainText(annaMic);
    await expect(page.getByTestId('performer-micplan-link-mic')).toHaveCount(0);
    // the default "Performer" name was filled from the plan; the plan's songs show Anna's mic
    await expect(page.getByTestId('inspector-name')).toHaveValue('Anna');
    await page.getByTestId('performer-micplan-songs').click();
    await expect(page.getByTestId('performer-micplan-song')).toHaveCount(3);
    await expect(page.getByTestId('performer-micplan-song').first()).toContainText(annaMic);

    // Nobody else is on the plot: one button on the mic plan adds Bo, Cia and Dan as performers
    // tied to them (Anna already has hers)
    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-people-to-plot').click();
    await expect
      .poll(async () => {
        const graph = await (await request.get(`${API_BASE}/api/v1/jobs/${jobId}/graph`, { headers })).json();
        return graph.devices
          .filter((d: { attributes?: { element_type?: string } }) => d.attributes?.element_type === 'performer')
          .map((d: { name: string; attributes: { micplan_person?: { key: string } } }) => `${d.name}:${d.attributes.micplan_person?.key}`)
          .sort();
      })
      .toEqual(['Anna:anna', 'Bo:bo', 'Cia:cia', 'Dan:dan']);
    await expect(page.getByTestId('micplan-people-to-plot')).toHaveCount(0);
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
    // Suggest opens the review itself: pressing it must visibly do something.
    await expect(page.getByTestId('micplan-dialog')).toBeVisible();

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
    // Suggest opens the review itself: pressing it must visibly do something.
    await expect(page.getByTestId('micplan-dialog')).toBeVisible();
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
    // Suggest opens the review itself: pressing it must visibly do something.
    await expect(page.getByTestId('micplan-dialog')).toBeVisible();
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
    // Tiles sit side by side in a grid instead of one tall list (no long scrolling).
    await expect(page.getByTestId('micplan-tick-2')).toBeVisible();
    await expect
      .poll(async () => {
        const first = await page.getByTestId('micplan-tick-1').boundingBox();
        const second = await page.getByTestId('micplan-tick-2').boundingBox();
        return !!first && !!second && Math.abs(first.y - second.y) < 2 && second.x > first.x;
      })
      .toBe(true);
    await page.getByTestId('micplan-tick-1').click();
    await page.getByTestId('micplan-tick-2').click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await page.getByTestId('micplan-suggest').click();
    // Suggest opens the review itself: pressing it must visibly do something.
    await expect(page.getByTestId('micplan-dialog')).toBeVisible();
    // The review dialog fills the phone and its Accept button is reachable by tap.
    const accept = page.getByTestId('micplan-accept');
    await accept.scrollIntoViewIfNeeded();
    await expect(accept).toBeVisible();
    const box = await accept.boundingBox();
    expect(box!.x + box!.width).toBeLessThanOrEqual(375);
    // The Overview of the pending suggestion is stacked cards per song on a phone, not a matrix.
    await page.getByTestId('micplan-close').click();
    await page.getByTestId('micplan-overview-open').click();
    await expect(page.getByTestId('micplan-overview-source')).toHaveAttribute(
      'data-source',
      'proposal',
    );
    await expect(page.getByTestId('micplan-overview-matrix')).toHaveCount(0);
    await expect(page.getByTestId('micplan-overview-card-s1')).toContainText('Anna');
    // first-song pickups are marked on the phone cards as well
    await expect(
      page.getByTestId('micplan-overview-card-s1').locator('[data-changed="true"]'),
    ).not.toHaveCount(0);
    await expect(page.getByTestId('micplan-overview-card-s3')).toContainText('Dan');
    await page.getByTestId('micplan-overview').getByRole('button', { name: 'Close', exact: true }).click();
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
  await page.getByTestId('sync-settings-section-general-toggle').click();
  await page.getByTestId('sync-settings-ontime-url').fill('http://127.0.0.1:4001');
  await page.getByText('Ontime', { exact: true }).first().click(); // the domain toggle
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

test('a utility whose Ontime was just enabled can be chosen without reloading the page', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId } = await seed(request, headers);
  // a second utility that does not have Ontime yet
  const late = await post(request, headers, '/sync/utilities', { name: `Late Link ${Date.now()}` });
  await openMicPlan(page, jobId);

  await page.getByTestId('micplan-utility').click();
  await expect(page.getByRole('option', { name: new RegExp(late.name) })).toHaveCount(0);
  await page.keyboard.press('Escape');

  // Ontime is enabled in the utility's settings dialog (here: the same API call), not on this page.
  const res = await request.patch(`${API_BASE}/api/v1/sync/utilities/${late.id}/settings`, {
    headers,
    data: { domains: ['audio', 'ontime'], ontime_base_url: 'http://ontime.test:4001' },
  });
  expect(res.status()).toBe(200);

  // Opening the list re-reads the plan, so the new utility is offered with no page reload.
  await page.getByTestId('micplan-utility').click();
  await expect(page.getByRole('option', { name: new RegExp(late.name) })).toBeVisible();
});

test('a channel added to the list shows up in the instrument mic dropdown live', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId } = await seed(request, headers);
  await openMicPlan(page, jobId);

  await page.getByTestId('micplan-role-channel-0').click();
  await expect(page.getByRole('option', { name: /Piano vocal/ })).toHaveCount(0);
  await page.keyboard.press('Escape');

  // Another client (here: the API) adds a channel; no reload and no re-opening of the tab.
  await post(request, headers, `/jobs/${jobId}/graph/lists/${listId}/channels`, {
    source_label: 'Piano vocal',
  });
  await page.getByTestId('micplan-role-channel-0').click();
  await expect(page.getByRole('option', { name: /Piano vocal/ })).toBeVisible();
});

test('a Link build without Ontime support is called out instead of waiting forever', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, utility } = await seed(request, headers);
  // an older Link: connected, but its hello carries no "ontime" capability
  const link = new FakeLink(wsUrl(utility.token), { capabilities: undefined, silent: true });
  await link.connect();
  try {
    await openMicPlan(page, jobId);
    await chooseUtility(page, utility.name);
    await expect(page.getByTestId('micplan-utility-outdated')).toBeVisible();
  } finally {
    link.close();
  }
});

test('a fetch a connected Link never answers says so after a few seconds', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token), { capabilities: { ontime: true }, silent: true });
  await link.connect();
  try {
    await openMicPlan(page, jobId);
    await chooseUtility(page, utility.name);
    await expect(page.getByTestId('micplan-utility-outdated')).toHaveCount(0);
    await page.getByTestId('micplan-fetch').click();
    await expect(page.getByTestId('micplan-status')).toContainText('Waiting for the Link utility');
    await expect(page.getByTestId('micplan-fetch-stalled')).toBeVisible({ timeout: 20_000 });
  } finally {
    link.close();
  }
});

test('a utility that supports Ontime but is not connected right now is flagged', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, utility } = await seed(request, headers);
  // Link connects once (so its Ontime support is on record) and then goes away.
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  const utilityState = async () => {
    const state = await (
      await request.get(`${API_BASE}/api/v1/jobs/${jobId}/mic-plan/${listId}`, { headers })
    ).json();
    const mine = state.utilities.find((u: { id: string }) => u.id === utility.id);
    return mine && { supports: mine.supports_ontime, connected: mine.connected };
  };
  // Let Link's hello land before it goes away (closing mid-handshake is a different situation),
  // then wait until the API has noticed the socket closing, or the panel may read an earlier state.
  await expect.poll(utilityState).toEqual({ supports: true, connected: true });
  link.close();
  await expect.poll(utilityState).toEqual({ supports: true, connected: false });
  await openMicPlan(page, jobId);
  await chooseUtility(page, utility.name);
  await expect(page.getByTestId('micplan-utility-offline')).toBeVisible();
  await expect(page.getByTestId('micplan-utility-outdated')).toHaveCount(0);
});

test('Suggest explains why it is disabled until a rundown has been read', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId } = await seed(request, headers);
  await openMicPlan(page, jobId);
  await expect(page.getByTestId('micplan-suggest')).toBeDisabled();
  await expect(page.getByTestId('micplan-suggest-hint')).toContainText('Read the rundown');
});

test('the mic channel tiles show the source type and the source device', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId } = await seed(request, headers);
  await post(request, headers, `/jobs/${jobId}/graph/lists/${listId}/channels`, {
    source_label: 'Lead vox',
    input_type: 'wireless',
    device: 'Shure SM58',
  });
  await openMicPlan(page, jobId);
  // channel 4 is the new one: its tile names what is plugged in, so every SM58 is easy to find
  await expect(page.getByTestId('micplan-device-4')).toHaveText('Shure SM58');
  await expect(page.getByTestId('micplan-type-4')).toHaveText('Wireless');
  // a channel with no source set shows nothing there rather than a placeholder word
  await expect(page.getByTestId('micplan-device-1')).toHaveText('');
});

test('a rundown change under an accepted plan is announced from any tab', async ({
  page,
  browser,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  try {
    // Accept a plan.
    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click();
    await page.getByTestId('micplan-tick-2').click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');
    await expect(page.getByTestId('micplan-rundown-changed')).toHaveCount(0);

    // A second person is on a different tab (Inputs) of the same job.
    const other = await (await browser.newContext()).newPage();
    await login(other);
    // The news reaches them over the job socket, and an event sent before it has connected is lost
    // (missed under a loaded CI run). The socket says nothing on connect, so wait for it to be
    // created plus a moment for the handshake, as realtime.spec.ts does.
    const socket = other.waitForEvent('websocket', (ws) => ws.url().includes(`/ws/jobs/${jobId}`));
    await other.goto(`/jobs/${jobId}/workspace?view=lists`);
    await socket;
    await expect(other.getByTestId('console-panel')).toBeVisible();
    await expect(other.getByTestId('micplan-tab-badge')).toHaveCount(0);
    await other.waitForTimeout(800);

    // The show changes in Ontime: a soloist is added to song three.
    link.soloists.s3 = 'Dan, Eva';
    link.pushUpdate();

    // They are told, without being on the Mic plan tab: a toast and a badge on the tab.
    await expect(other.getByText('The Ontime rundown changed.')).toBeVisible();
    await expect(other.getByTestId('micplan-tab-badge')).toBeVisible();
    // On the tab, a banner explains why and leads straight to the new suggestion.
    await other.getByTestId('console-tab-micplan').click();
    await expect(other.getByTestId('micplan-rundown-changed')).toBeVisible();
    await other.getByTestId('micplan-rundown-changed-review').click();
    await expect(other.getByTestId('micplan-dialog')).toBeVisible();
    await expect(other.getByTestId('micplan-assignments')).toContainText('Eva');

    // The first person sees the banner live too, and accepting clears it for everyone.
    await expect(page.getByTestId('micplan-rundown-changed')).toBeVisible();
    await other.getByTestId('micplan-accept').click();
    await expect(other.getByTestId('micplan-rundown-changed')).toHaveCount(0);
    await expect(page.getByTestId('micplan-rundown-changed')).toHaveCount(0);
    await expect(other.getByTestId('micplan-tab-badge')).toHaveCount(0);
    await other.context().close();
  } finally {
    link.close();
  }
});

test('a rundown that did not really change raises no alarm', async ({ page, request }) => {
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
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');

    link.pushUpdate(); // Ontime's revision moved (our own write does that), the songs did not
    await page.waitForTimeout(1500);
    await expect(page.getByTestId('micplan-rundown-changed')).toHaveCount(0);
    await expect(page.getByTestId('micplan-tab-badge')).toHaveCount(0);
    await expect(page.getByText('The Ontime rundown changed.')).toHaveCount(0);
  } finally {
    link.close();
  }
});


test('live mic names: accepting sends Link the per-song table and the tab shows what is playing', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  try {
    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click();
    await page.getByTestId('micplan-tick-2').click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');

    // Nothing accepted yet: a suggestion alone must never rename a strip.
    expect(link.lives.at(-1)?.enabled).toBe(false);

    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');

    // The accepted plan reached Link as a table of song -> channel number -> name.
    await expect.poll(() => link.lives.at(-1)?.enabled).toBe(true);
    const table = link.lives.at(-1)!.songs;
    expect(table.s1.map((e) => e.name).sort()).toEqual(['Anna', 'Bo']);
    expect(table.s3.map((e) => e.name)).toEqual(['Dan']);

    // Link reports what Ontime is running; the tab says so for everyone viewing the plan.
    link.nowPlaying('s2');
    await expect(page.getByTestId('micplan-live')).toContainText('Now playing: Song Two');
    // ...and who is on each mic right now (Bo and Cia sing song two; Anna and Dan are idle).
    const chips = page.getByTestId('micplan-live-mics');
    await expect(chips).toContainText('Bo');
    await expect(chips).toContainText('Cia');
    await expect(chips).not.toContainText('Anna');
    // A performer tied to Bo shows the mic Bo holds now as its badge on the stage plot, live: a
    // second tab on the plot follows the next song without a reload
    const tied = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/graph/devices`, {
      headers,
      data: {
        domain: 'other',
        kind: 'plot_element',
        name: 'Bo',
        canvas_x_cm: 100,
        canvas_y_cm: 100,
        attributes: { element_type: 'performer', label: 'Bo', micplan_person: { list_id: listId, key: 'bo', name: 'Bo' } },
      },
    });
    expect(tied.status(), await tied.text()).toBe(201);
    const plot = await page.context().newPage();
    await plot.goto(`/jobs/${jobId}/workspace`);
    await expect(plot.getByTestId('workspace-canvas')).toHaveAttribute('data-channel-badges', /Bo · Mic \d/);
    link.nowPlaying('s3');
    await expect(plot.getByTestId('workspace-canvas')).not.toHaveAttribute('data-channel-badges', /Bo ·/);
    await plot.close();
    link.nowPlaying('s2');
    link.nowPlaying('not-in-the-plan');
    await expect(page.getByTestId('micplan-live')).toContainText('not in this plan');
    link.nowPlaying(null);
    await expect(page.getByTestId('micplan-live')).toContainText('Nothing is running');
    await expect(page.getByTestId('micplan-live-mics')).toHaveCount(0);

    // The kill switch saves at once and Link is told to stop naming strips. The plan stays accepted
    // and the song table is still sent: person presets follow the same table and do not depend on names.
    await page.getByTestId('micplan-live-names').click();
    await expect.poll(() => link.lives.at(-1)?.names).toBe(false);
    expect(link.lives.at(-1)?.enabled).toBe(true);
    expect(Object.keys(link.lives.at(-1)!.songs).length).toBeGreaterThan(0);
    await expect(page.getByTestId('micplan-live')).toHaveCount(0);
  } finally {
    link.close();
  }
});

test('an out-of-date Link is flagged on the utilities page and in the mic plan tab', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, utility } = await seed(request, headers);
  // An older build: it supports Ontime but reports no protocol number.
  const link = new FakeLink(wsUrl(utility.token), { capabilities: { ontime: true } });
  await link.connect();
  try {
    await page.goto('/sync-utilities');
    await expect(page.getByTestId(`sync-utility-outdated-${utility.id}`)).toBeVisible();
    await openMicPlan(page, jobId);
    await chooseUtility(page, utility.name);
    await expect(page.getByTestId('micplan-utility-old')).toBeVisible();
  } finally {
    link.close();
  }
  // A current Link carries no badge.
  const current = await post(request, headers, '/sync/utilities', { name: `Fresh Link ${Date.now()}` });
  const fresh = new FakeLink(wsUrl(current.token));
  await fresh.connect();
  try {
    await page.goto('/sync-utilities');
    await expect(page.getByTestId(`sync-utility-${current.id}`)).toBeVisible();
    await expect(page.getByTestId(`sync-utility-outdated-${current.id}`)).toHaveCount(0);
  } finally {
    fresh.close();
  }
});

test('the crew link shows the next mic switch and follows the running song live', async ({
  page,
  browser,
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
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');
    link.nowPlaying('s1');
    await expect(page.getByTestId('micplan-live')).toContainText('Now playing: Song One');

    // A crew member holds only the share link: no session, a phone-sized screen.
    const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
    const { token } = await share.json();
    const crew = await (await browser.newContext({ viewport: { width: 390, height: 800 } })).newPage();
    await crew.goto(`/jobs/${jobId}/view?token=${token}`);
    const card = crew.locator('[data-testid^="share-mic-switch-"]').first();
    await expect(card).toContainText('Now: Song One');
    // The changes are explicitly for AFTER the running song, not before it.
    await expect(card).toContainText('Mic changes after this song, for Song Two');
    // Anna's mic passes to Cia; Bo keeps his, so only one mic is listed.
    await expect(card).toContainText('Cia');
    await expect(card.locator('[data-testid^="share-mic-change-"]')).toHaveCount(1);
    // Only the running and next song are served: Dan only sings song three.
    await expect(card).not.toContainText('Dan');

    // The next song starts: the crew card follows without a reload.
    link.nowPlaying('s2');
    await expect(card).toContainText('Mic changes after this song, for Song Three');
    await expect(card).toContainText('Dan');
    await crew.context().close();
  } finally {
    link.close();
  }
});


test('the crew link has the whole mic plan under Sound: by song and by mic, live-marked, any screen size', async ({
  page,
  browser,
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
    const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
    const { token } = await share.json();

    const crew = await (await browser.newContext({ viewport: { width: 390, height: 800 } })).newPage();
    await crew.goto(`/jobs/${jobId}/view?token=${token}`);
    await crew.getByTestId('share-tab-sound').click();
    await crew.getByTestId('crew-sound-tab-micplan').click();
    // a suggestion nobody accepted is not the plan
    await expect(crew.getByTestId('crew-micplan-empty')).toBeVisible();

    // accepting publishes it; the open crew view picks it up without a reload
    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');
    const songs = crew.getByTestId('crew-micplan-songs');
    await expect(songs).toBeVisible();
    await expect(songs.locator('[data-testid^="crew-micplan-song-"]')).toHaveCount(3);
    // the cue list: only who is on which mic in that song
    const one = crew.getByTestId('crew-micplan-song-s1');
    await expect(one).toContainText('Song One');
    await expect(one).toContainText('Anna');
    await expect(one).toContainText('Bo');
    await expect(one).not.toContainText('Cia');
    await expect(crew.getByTestId('crew-micplan-song-s3')).toContainText('Dan');

    // the running song is marked, the next one too, and a jump button names the running song
    link.nowPlaying('s1');
    await expect(one).toHaveAttribute('data-state', 'now');
    await expect(crew.getByTestId('crew-micplan-song-s2')).toHaveAttribute('data-state', 'next');
    link.nowPlaying('s2');
    await expect(crew.getByTestId('crew-micplan-song-s2')).toHaveAttribute('data-state', 'now');
    await expect(one).toHaveAttribute('data-state', 'idle');

    // by mic: who has each mic, with the songs they sing on it, the running one marked
    await crew.getByTestId('crew-micplan-view-mic').click();
    const mics = crew.getByTestId('crew-micplan-mics');
    await expect(mics.locator('[data-testid^="crew-micplan-mic-"][data-testid$="-person"]').first()).toBeVisible();
    await expect(mics).toContainText('Anna');
    await expect(mics).toContainText('Cia');
    await expect(mics.locator('[data-state="now"]').first()).toContainText('Song Two');

    // a phone: nothing scrolls sideways, tap targets are big
    const sideways = () =>
      crew.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
    expect(await sideways()).toBe(false);
    const toggle = (await crew.getByTestId('crew-micplan-view-song').boundingBox())!;
    expect(toggle.height).toBeGreaterThanOrEqual(44);
    // the choice of view is remembered on this device
    await crew.reload();
    await crew.getByTestId('share-tab-sound').click();
    await crew.getByTestId('crew-sound-tab-micplan').click();
    await expect(crew.getByTestId('crew-micplan-mics')).toBeVisible();

    // a tablet: the cards use the width (several columns) and still nothing scrolls sideways
    await crew.getByTestId('crew-micplan-view-song').click();
    await crew.setViewportSize({ width: 1024, height: 768 });
    const tops = await crew
      .locator('[data-testid^="crew-micplan-song-"]')
      .evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().top)));
    expect(new Set(tops).size).toBeLessThan(tops.length); // at least two cards share a row
    expect(await sideways()).toBe(false);
    await crew.context().close();
  } finally {
    link.close();
  }
});


test('the crew mic plan has an always-visible jump-to-now button and a follow toggle', async ({
  page,
  browser,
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
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');
    link.nowPlaying('s1');
    await expect(page.getByTestId('micplan-live')).toContainText('Now playing: Song One');
    const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
    const { token } = await share.json();

    // a short phone screen, so the cards do not all fit and the running song can be out of view
    const crew = await (await browser.newContext({ viewport: { width: 390, height: 420 } })).newPage();
    await crew.goto(`/jobs/${jobId}/view?token=${token}`);
    await crew.getByTestId('share-tab-sound').click();
    await crew.getByTestId('crew-sound-tab-micplan').click();
    const jump = crew.getByTestId('crew-micplan-jump');
    const follow = crew.getByTestId('crew-micplan-follow');
    const onScreen = (id: string) =>
      crew.getByTestId(`crew-micplan-song-${id}`).evaluate((el) => {
        const r = el.getBoundingClientRect();
        const mid = (r.top + r.bottom) / 2;
        return mid > 0 && mid < window.innerHeight;
      });

    // in the right place: no jump button; Follow is a setting at the top, not part of the floating control
    await expect(crew.getByTestId('crew-micplan-song-s1')).toHaveAttribute('data-state', 'now');
    await expect(jump).toHaveCount(0);
    await expect(follow).toBeVisible();

    // the show moves on out of sight: the page does not move by itself, the jump button appears
    link.nowPlaying('s3');
    await expect(crew.getByTestId('crew-micplan-song-s3')).toHaveAttribute('data-state', 'now');
    await expect(jump).toBeVisible();
    await expect(crew.getByTestId('crew-micplan-float').getByTestId('crew-micplan-follow')).toHaveCount(0);
    // (the banner above may change height and nudge scrollY; what matters is that s3 was not scrolled to)
    expect(await onScreen('s3')).toBe(false);
    // and it stays visible while scrolling around (it is not part of the page)
    await crew.evaluate(() => window.scrollTo(0, 40));
    await expect(jump).toBeVisible();
    // tapping it brings the song into view, and the button goes away again
    await jump.click();
    await expect.poll(() => onScreen('s3')).toBe(true);
    await expect(jump).toHaveCount(0);
    // scroll away again: it comes back
    await crew.evaluate(() => window.scrollTo(0, 0));
    await expect(jump).toBeVisible();

    // follow on: the song is brought into view at once and the jump button is not needed
    await follow.click();
    await expect.poll(() => onScreen('s3')).toBe(true);
    await expect(jump).toHaveCount(0);
    // the show moves back: the page follows it, the jump button stays hidden
    link.nowPlaying('s1');
    await expect.poll(() => onScreen('s1')).toBe(true);
    await expect(jump).toHaveCount(0);
    // the choice is remembered on this device
    await crew.reload();
    await crew.getByTestId('share-tab-sound').click();
    await crew.getByTestId('crew-sound-tab-micplan').click();
    await expect(crew.getByTestId('crew-micplan-follow').locator('[aria-checked="true"], .q-toggle__inner--truthy')).toHaveCount(1);
    // follow off again: moving on does not move the page
    await crew.getByTestId('crew-micplan-follow').click();
    link.nowPlaying('s3');
    await expect(crew.getByTestId('crew-micplan-song-s3')).toHaveAttribute('data-state', 'now');
    expect(await onScreen('s3')).toBe(false);
    // the by-mic view has no cue list to follow or jump in, so neither is shown there
    await crew.getByTestId('crew-micplan-view-mic').click();
    await expect(crew.getByTestId('crew-micplan-float')).toHaveCount(0);
    await expect(crew.getByTestId('crew-micplan-follow')).toHaveCount(0);
    await crew.context().close();
  } finally {
    link.close();
  }
});


// Also covers the live meters on the crew mic plan (issue #342): the open view asks for meters on its
// job socket, a level for a mic shows on that mic's card, a mic with no reading shows none, and
// leaving the tab stops asking.
test('the crew mic plan says who sits at an instrument mic and that they only play', async ({
  page,
  browser,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId } = await seed(request, headers);
  const share = await request.post(`${API_BASE}/api/v1/jobs/${jobId}/share`, { headers });
  const { token } = await share.json();
  const songs = [
    {
      event_id: 'p1',
      title: 'Piano Song',
      cue: '',
      mics: [
        { number: 1, label: 'Mic 1', name: 'Anna', plays_only: false },
        { number: 9, label: 'Piano', name: 'Julia', plays_only: true },
      ],
    },
    {
      event_id: 'p2',
      title: 'Second Song',
      cue: '',
      mics: [{ number: 9, label: 'Piano', name: 'Julia', plays_only: false }],
    },
  ];
  const crew = await (await browser.newContext({ viewport: { width: 390, height: 800 } })).newPage();
  // The fake Link in these specs has no roles; the API shape is pinned by the API tests, so the
  // crew view is given a plan with an instrument mic directly.
  await crew.route('**/mic-plan?*', (route) =>
    route.fulfill({
      json: {
        lists: [
          {
            list_id: listId,
            list_name: 'FOH',
            mics: [
              { number: 1, label: 'Mic 1' },
              { number: 9, label: 'Piano' },
            ],
            songs,
          },
        ],
      },
    }),
  );
  // the job socket stays connected to the server; the test records what the page sends on it and
  // injects the meter levels Link would cause
  const sentOnSocket: string[] = [];
  let crewSocket: { send: (message: string) => void } | null = null;
  await crew.routeWebSocket(/\/ws\/jobs\//, (ws) => {
    crewSocket = ws;
    const server = ws.connectToServer();
    ws.onMessage((message) => {
      sentOnSocket.push(String(message));
      server.send(message);
    });
  });
  await crew.goto(`/jobs/${jobId}/view?token=${token}`);
  await crew.getByTestId('share-tab-sound').click();
  await crew.getByTestId('crew-sound-tab-micplan').click();
  // song view: Julia is at the piano in both songs; only in the first does she not sing
  const first = crew.getByTestId('crew-micplan-song-p1');
  await expect(first).toContainText('Julia');
  await expect(first.getByTestId('crew-micplan-plays-only')).toHaveCount(1);
  await expect(crew.getByTestId('crew-micplan-song-p2')).toContainText('Julia');
  await expect(crew.getByTestId('crew-micplan-song-p2').getByTestId('crew-micplan-plays-only')).toHaveCount(0);
  await expect(first.locator('[data-testid^="crew-micplan-row-"]', { hasText: 'Anna' })).not.toContainText(
    'Plays only',
  );
  // mic view: she is two lines on the piano mic, so the note is true for every song under it
  await crew.getByTestId('crew-micplan-view-mic').click();
  const piano = crew.getByTestId('crew-micplan-mic-9');
  await expect(piano).toContainText('Julia');
  await expect(piano.getByTestId('crew-micplan-plays-only')).toHaveCount(1);
  await expect(piano.locator('[data-testid="crew-micplan-mic-9-person"]')).toHaveCount(2);

  // live meters: the open mic plan asks for them, and a fresh level shows on the piano mic only
  await expect.poll(() => sentOnSocket.some((m) => m.includes('"mixer.watch"'))).toBe(true);
  await expect(piano.getByTestId('display-meter')).toHaveCount(0);
  crewSocket!.send(
    JSON.stringify({
      type: 'mixer.levels',
      payload: { list_id: listId, channels: [{ number: 9, level: -12, peak: -6 }], received_at: Date.now() },
    }),
  );
  await expect(piano.getByTestId('display-meter')).toHaveAttribute('data-level', '-12');
  await expect(crew.getByTestId('crew-micplan-mic-1').getByTestId('display-meter')).toHaveCount(0);
  // leaving the mic plan tab stops asking for meters
  await crew.getByTestId('crew-sound-tab-inputs').click();
  await expect.poll(() => sentOnSocket.some((m) => m.includes('"mixer.unwatch"'))).toBe(true);
  await crew.context().close();
});


test('the mic changes go to their own Ontime field while Ljud keeps the full lineup', async ({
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
    // The field name has a sensible default and can be changed (empty turns it off).
    await expect(page.getByTestId('micplan-changes-field')).toHaveValue('Mikbyten');
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await page.getByTestId('micplan-suggest').click();
    // The review shows the changes line next to the Ljud text.
    await expect(page.getByTestId('micplan-song-changes-s2')).toContainText('Anna → Cia');
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');

    // Ljud: the full lineup, as before.
    expect(link.ljud.s2).toMatch(/^\[Mic: Bo:Mic \d, Cia:Mic \d\]$/);
    // Mikbyten: only what changes versus the previous song.
    expect(link.mikbyten.s1).toMatch(/^Mic \d: Anna; Mic \d: Bo$|^Mic \d: Bo; Mic \d: Anna$/);
    expect(link.mikbyten.s2).toMatch(/^Mic \d: Anna → Cia$/);
    expect(link.mikbyten.s3).toContain('Dan');
    // The mic tile also says who gives the mic to whom (person to person), once accepted.
    // The solver chooses which mics are shared, so other mics may also have a handover in this
    // song or the next (Bo to Dan is valid): only this one pair is pinned down.
    await expect(
      page
        .locator('[data-testid^="micplan-handover-"][data-testid$="-s2"]')
        .filter({ hasText: 'Anna → Cia' }),
    ).toHaveCount(1);
    await expect(page.getByTestId('micplan-skipped-old-link')).toHaveCount(0);
  } finally {
    link.close();
  }
});

test('an out-of-date Link is not sent the changes field, and the tab says why', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, utility } = await seed(request, headers);
  // protocol 2 predates per-write fields: it would put every value into Ljud.
  const link = new FakeLink(wsUrl(utility.token), { capabilities: { ontime: true, protocol: 2 } });
  await link.connect();
  try {
    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click();
    await page.getByTestId('micplan-tick-2').click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');
    expect(link.ljud.s1).toMatch(/^Fiol \[Mic: /); // Ljud still works
    expect(Object.keys(link.mikbyten)).toHaveLength(0); // and the changes field was never sent
    await expect(page.getByTestId('micplan-skipped-old-link')).toBeVisible();
  } finally {
    link.close();
  }
});

test('the live-names switch saves only itself and keeps what is still being typed', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  const stored = async () =>
    (
      await (
        await request.get(`${API_BASE}/api/v1/jobs/${jobId}/mic-plan/${listId}`, { headers })
      ).json()
    ).config;
  try {
    await openMicPlan(page, jobId);
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');

    // Start typing a new field name but do not save it, then flip the kill switch.
    await page.getByTestId('micplan-changes-field').fill('Halvskriven');
    await page.getByTestId('micplan-live-names').click();

    // The switch was saved...
    await expect.poll(async () => (await stored()).live_names).toBe(false);
    // ...but the half-typed field was neither saved nor thrown away.
    expect((await stored()).changes_field).toBe('Mikbyten');
    await expect(page.getByTestId('micplan-changes-field')).toHaveValue('Halvskriven');
  } finally {
    link.close();
  }
});

test('a mic preference is saved with the plan, shown on the tile, and a co-editor sees it live', async ({
  page,
  browser,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, listId, channels, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  const stored = async () =>
    (
      await (
        await request.get(`${API_BASE}/api/v1/jobs/${jobId}/mic-plan/${listId}`, { headers })
      ).json()
    ).config;
  try {
    const other = await (await browser.newContext()).newPage();
    await login(other);
    await openMicPlan(other, jobId);

    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click();
    await page.getByTestId('micplan-tick-2').click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');
    await expect(page.getByTestId('micplan-pref-summary-1')).toHaveText('No preference');
    // only a ticked mic is used by the plan, so only a ticked mic has a preference to set
    await expect(page.getByTestId('micplan-pref-3')).toHaveCount(0);

    // "Dan should get mic 1 if possible"
    await page.getByTestId('micplan-pref-edit-1').click();
    await page.getByTestId('micplan-pref-person-1').click();
    await page.getByRole('option', { name: 'Dan' }).click();
    // the select takes several people: Cia should get it too (they share it, never singing together)
    await page.getByRole('option', { name: 'Cia' }).click();
    await expect.poll(async () => (await stored()).mic_preferences).toEqual({
      // the wish (who, how strongly) and the mic's own rank are separate fields
      [channels[0]]: { person_key: 'dan', person_keys: ['dan', 'cia'], strength: 5, priority: 0 },
    });
    await expect(page.getByTestId('micplan-pref-summary-1')).toContainText('Dan, Cia');
    await expect(other.getByTestId('micplan-pref-summary-1')).toContainText('Dan, Cia');

    // Saving the connection form afterwards must not wipe it
    await page.keyboard.press('Escape');
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-pref-summary-1')).toContainText('Dan');
    expect(Object.keys((await stored()).mic_preferences)).toEqual([channels[0]]);

    // and it can be cleared
    await page.getByTestId('micplan-pref-edit-1').click();
    await page.getByTestId('micplan-pref-clear-1').click();
    await expect.poll(async () => (await stored()).mic_preferences).toEqual({});
    await expect(page.getByTestId('micplan-pref-summary-1')).toHaveText('No preference');
  } finally {
    link.close();
  }
});

// --- person presets ------------------------------------------------------------------------


// The person's capture control is a split button (capture from the mic the plan put them on, or pick
// another mic from the arrow): click its main part.
async function capturePerson(page: Page, key: string) {
  await page.getByTestId(`presets-capture-person-${key}`).getByRole('button').first().click();
}

async function presetsSetup(
  page: Page,
  request: APIRequestContext,
  opts: { accept?: boolean } = {},
) {
  await login(page);
  const headers = await authedHeaders(page);
  const seeded = await seed(request, headers);
  const link = new FakeLink(wsUrl(seeded.utility.token));
  await link.connect();
  await openMicPlan(page, seeded.jobId);
  await page.getByTestId('micplan-tick-1').click();
  await page.getByTestId('micplan-tick-2').click();
  await chooseUtility(page, seeded.utility.name);
  await page.getByTestId('micplan-save').click();
  // a round trip through the fake Link and back: more than the default 10 s on a loaded CI runner
  await expect(page.getByTestId('micplan-status')).toContainText('3 songs read', { timeout: 25_000 });
  if (opts.accept) {
    await page.getByTestId('micplan-suggest').click();
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-write-status')).toContainText('Done');
  }
  return { ...seeded, link, headers };
}

test('person presets are off by default and the scope comes from the console', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request);
  try {
    const panel = page.getByTestId('micplan-presets');
    await expect(panel).toBeVisible();
    // Off by default, and never touching faders unless asked: EQ + Dyn ticked, Main not.
    await expect(page.getByTestId('presets-enabled')).toHaveAttribute('aria-checked', 'false');
    await expect(page.getByTestId('presets-scope-EQ')).toHaveAttribute('aria-checked', 'true');
    await expect(page.getByTestId('presets-scope-Dyn')).toHaveAttribute('aria-checked', 'true');
    await expect(page.getByTestId('presets-scope-Main')).toHaveAttribute('aria-checked', 'false');
    // A mic with no baseline says it will never be touched.
    await expect(page.getByTestId('presets-mic-1')).toContainText('No baseline');
  } finally {
    link.close();
  }
});

test('one common baseline is captured once for all mics, and the blob never reaches the browser', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request);
  try {
    await page.getByTestId('presets-capture-common').click();
    await expect(page.getByTestId('presets-common-status')).toContainText('Captured from Mic 1');
    // Link was asked to READ mic 1 (channel number 1) under the list's scope (EQ + Dyn = 24).
    expect(link.captures.at(-1)).toMatchObject({ kind: 'common', channel_number: 1, scope: 24 });
    // Every mic uses it without a copy per channel...
    await expect(page.getByTestId('presets-mic-1')).toContainText('Uses the common baseline');
    await expect(page.getByTestId('presets-mic-2')).toContainText('Uses the common baseline');
    // ...and Link got ONE blob that covers all mics (numbers null).
    await expect.poll(() => link.presetTables.at(-1)?.common?.numbers).toBeNull();
    expect(link.presetTables.at(-1)?.common?.blob).toBeTruthy();
    expect(link.presetTables.at(-1)?.baselines).toEqual({});
    // The browser only ever sees metadata, never the console settings themselves.
    expect(await page.content()).not.toContain('SECRET-E2E');

    // Limit it to a selection of mics.
    await page.getByTestId('presets-common-mode').getByText('Only selected mics').click();
    await page.getByTestId('presets-common-which').click();
    // dispatch the click: Playwright can wait forever for a Quasar menu to stop animating
    await page.getByRole('option', { name: 'Mic 2 (#2)' }).dispatchEvent('click');
    await page.keyboard.press('Escape');
    await page.getByTestId('presets-save-common').click();
    await expect.poll(() => link.presetTables.at(-1)?.common?.numbers).toEqual([2]);
    await expect(page.getByTestId('presets-mic-1')).toContainText('No baseline');
    await expect(page.getByTestId('presets-mic-2')).toContainText('Uses the common baseline');
  } finally {
    link.close();
  }
});

test("a mic's own baseline is kept next to the common one and can be removed", async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request);
  try {
    await page.getByTestId('presets-capture-common').click();
    await expect(page.getByTestId('presets-common-status')).toContainText('Captured from');
    await page.getByTestId('presets-capture-mic-2').click();
    await expect(page.getByTestId('presets-mic-2')).toContainText('Own baseline');
    expect(link.captures.at(-1)).toMatchObject({ kind: 'baseline', channel_number: 2 });
    await expect.poll(() => Object.keys(link.presetTables.at(-1)?.baselines ?? {})).toEqual(['2']);
    await expect(page.getByTestId('presets-mic-1')).toContainText('Uses the common baseline');

    await page.getByTestId('presets-delete-mic-2').click();
    await expect(page.getByTestId('presets-mic-2')).toContainText('Uses the common baseline');
    await expect.poll(() => Object.keys(link.presetTables.at(-1)?.baselines ?? {})).toEqual([]);
  } finally {
    link.close();
  }
});

test('a person preset is captured from the mic they are on and can be deleted', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await expect(page.getByTestId('presets-person-anna')).toContainText('Nothing captured yet');
    await capturePerson(page, 'anna');
    await expect(page.getByTestId('presets-person-anna')).toContainText('Captured from Mic');
    expect(link.captures.at(-1)).toMatchObject({ kind: 'person', key: 'anna', scope: 24 });
    await expect
      .poll(() => Object.keys(link.presetTables.at(-1)?.people ?? {}))
      .toEqual(['anna']);
    await page.getByTestId('presets-delete-person-anna').click();
    await expect(page.getByTestId('presets-person-anna')).toContainText('Nothing captured yet');
    await expect.poll(() => Object.keys(link.presetTables.at(-1)?.people ?? {})).toEqual([]);
  } finally {
    link.close();
  }
});

test('the master switch saves at once and only applies to an accepted plan', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await page.getByTestId('presets-enabled').click();
    await expect(page.getByTestId('presets-enabled')).toHaveAttribute('aria-checked', 'true');
    await expect.poll(() => link.presetTables.at(-1)?.enabled).toBe(true);
    await page.getByTestId('presets-enabled').click();
    await expect.poll(() => link.presetTables.at(-1)?.enabled).toBe(false);
  } finally {
    link.close();
  }
});

test('changing the scope makes earlier captures out of date and withholds them from Link', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request);
  try {
    await page.getByTestId('presets-capture-common').click();
    await expect.poll(() => link.presetTables.at(-1)?.common).not.toBeNull();
    await page.getByTestId('presets-scope-Dyn').click(); // EQ only from now on
    await page.getByTestId('presets-save-scope').click();
    await expect(page.getByTestId('presets-common-stale')).toBeVisible();
    await expect.poll(() => link.presetTables.at(-1)?.scope).toBe(16);
    expect(link.presetTables.at(-1)?.common).toBeNull();
  } finally {
    link.close();
  }
});

test('a capture that fails says why, and what Link did on the last cue is shown', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request);
  try {
    link.captureError = 'Mixing Station is not connected';
    await page.getByTestId('presets-capture-common').click();
    await expect(page.getByTestId('presets-last-capture')).toContainText(
      'Mixing Station is not connected',
    );
    await expect(page.getByTestId('presets-common-status')).toContainText('Nothing captured yet');

    link.report('s2', {
      applied: [{ mic: 1, person: 'cia', status: 'adjusted' }],
      restored: [{ mic: 2, status: 'ok' }],
      problems: [{ mic: 3, what: 'restore failed' }],
    });
    const report = page.getByTestId('presets-report');
    await expect(report).toContainText("Last cue: Song Two");
    await expect(report).toContainText("Mic 1: cia's preset applied (adjusted)");
    await expect(report).toContainText('Mic 2: back to its baseline (ok)');
    await expect(report).toContainText('Mic 3: restore failed');
  } finally {
    link.close();
  }
});

test('person presets work on a phone without sideways scrolling', async ({ page, request }) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await page.setViewportSize({ width: 390, height: 800 });
    await page.getByTestId('micplan-presets').scrollIntoViewIfNeeded();
    await expect(page.getByTestId('presets-person-anna')).toBeVisible();
    await expect(page.getByTestId('presets-capture-person-anna')).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(1);
  } finally {
    link.close();
  }
});


test('the preset controls live on the mic tiles and the people cards, not in separate lists', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    // one grid of mics: each ticked mic's tile carries its own baseline controls...
    const mics = page.getByTestId('micplan-channels');
    await expect(mics.getByTestId('presets-mic-1')).toBeVisible();
    await expect(mics.getByTestId('presets-capture-mic-1')).toBeVisible();
    // ...an unticked channel has none (it never gets a preset)
    await expect(mics.getByTestId('presets-mic-3')).toHaveCount(0);
    // one grid of people: each card carries the person's preset controls
    const people = page.getByTestId('micplan-people');
    await expect(people.getByTestId('presets-person-anna')).toBeVisible();
    await expect(people.getByTestId('presets-capture-person-anna')).toBeVisible();
    // and the old separate lists are gone
    await expect(page.getByTestId('presets-mics')).toHaveCount(0);
    await expect(page.getByTestId('presets-people')).toHaveCount(0);
  } finally {
    link.close();
  }
});

async function openEditorFor(page: Page, link: FakeLink, key = 'anna') {
  await capturePerson(page, key);
  await expect(page.getByTestId(`presets-person-${key}`)).toContainText('Captured from Mic');
  await page.getByTestId(`presets-edit-person-${key}`).click();
  await expect(page.getByTestId('preset-editor')).toBeVisible();
  void link;
}

test('a captured preset opens in an editor with EQ, compressor and gate tabs, ranges already read', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    const editor = page.getByTestId('preset-editor');
    // The console's ranges were read automatically after the capture: no banner, no button to press.
    await expect(page.getByTestId('preset-editor-undescribed')).toHaveCount(0);
    expect(link.describes.length).toBeGreaterThan(0);

    // EQ tab: a graph with one handle per band; nothing from the high-pass filter or sidechain.
    await expect(page.getByTestId('preset-editor-eq')).toBeVisible();
    await expect(page.getByTestId('eq-graph')).toBeVisible();
    await expect(page.getByTestId('eq-band-1')).toBeVisible();
    await expect(editor).not.toContainText('preamp');
    await expect(editor).not.toContainText('SECRET-E2E');
    await page.getByTestId('preset-param-eq-bands.1.gain').fill('99'); // held to the console's own limit
    await page.getByTestId('preset-param-eq-bands.1.gain').blur();
    await expect(page.getByTestId('preset-param-eq-bands.1.gain')).toHaveValue('15');

    // Compressor and gate: knobs and a transfer curve each.
    await page.getByTestId('preset-tab-dyn').click();
    await expect(page.getByTestId('dyn-curve')).toBeVisible();
    await expect(page.getByTestId('preset-knob-dyn-thr')).toBeVisible();
    await expect(page.getByTestId('preset-param-dyn-filter.on')).toHaveCount(0);
    await page.getByTestId('preset-tab-gate').click();
    await expect(page.getByTestId('gate-curve')).toBeVisible();
    await expect(page.getByTestId('preset-param-gate-thr')).toHaveValue('-30');
    await page.getByTestId('preset-param-gate-thr').fill('99'); // held to the console's own limit
    await page.getByTestId('preset-param-gate-thr').blur();
    await expect(page.getByTestId('preset-param-gate-thr')).toHaveValue('18');
  } finally {
    link.close();
  }
});

test('edits made with the controls reach Link, and nothing else in the preset changes', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    // type an exact number on the gate tab, switch the compressor on
    await page.getByTestId('preset-tab-gate').click();
    await page.getByTestId('preset-param-gate-thr').fill('-35');
    await page.getByTestId('preset-tab-dyn').click();
    await page.getByTestId('preset-param-dyn-on').click();
    await page.getByTestId('preset-editor-save').click();
    type Blob = { data: Record<string, { generic: Record<string, unknown> }> };
    await expect
      .poll(() => (link.presetTables.at(-1)?.people.anna as Blob | undefined)?.data.gate.generic.thr)
      .toBe(-35);
    const sent = link.presetTables.at(-1)!.people.anna as Blob;
    expect(sent.data.dyn.generic.on).toBe(true);
    expect(sent.data.gate.generic.hold).toBe(10); // untouched
    expect(sent.data.eqMisc.generic['preamp.filter.0.on']).toBe(false); // never offered, never changed
  } finally {
    link.close();
  }
});

test('long console floats are shown rounded, but typing is not rewritten and the exact value is kept', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    const q = page.getByTestId('preset-param-eq-bands.3.q');
    await expect(q).toHaveValue('0.12');
    // while typing, the digits are left alone
    await q.focus();
    await q.fill('0.1234');
    await expect(q).toHaveValue('0.1234');
    await q.blur();
    await expect(q).toHaveValue('0.12');
  } finally {
    link.close();
  }
});

test('dragging a band on the EQ graph changes its frequency and gain', async ({ page, request }) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    const gain = page.getByTestId('preset-param-eq-bands.1.gain');
    const freq = page.getByTestId('preset-param-eq-bands.1.freq');
    await expect(gain).toHaveValue('0');
    const dot = page.getByTestId('eq-band-1');
    const box = (await dot.boundingBox())!;
    const cx = box.x + box.width / 2;
    const cy = box.y + box.height / 2;
    // drag up and to the right: more gain, higher frequency
    await page.mouse.move(cx, cy);
    await page.mouse.down();
    await page.mouse.move(cx + 40, cy - 30, { steps: 8 });
    await page.mouse.up();
    expect(Number(await gain.inputValue())).toBeGreaterThan(1);
    expect(Number(await freq.inputValue())).toBeGreaterThan(250);
    // the console's step is respected (0.5 dB), so the value is not a long float
    const dragged = Number(await gain.inputValue());
    expect(Math.abs(dragged * 2 - Math.round(dragged * 2))).toBeLessThan(1e-9);
    await page.getByTestId('preset-editor-save').click();
    await expect
      .poll(() => {
        const anna = link.presetTables.at(-1)?.people.anna as
          | { data: { eq: { generic: Record<string, number> } } }
          | undefined;
        return anna?.data.eq.generic['bands.1.gain'];
      })
      .toBeGreaterThan(1);
  } finally {
    link.close();
  }
});

test('a knob can be turned with the keyboard and a typed value is held inside the console range', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    await page.getByTestId('preset-tab-dyn').click();
    await page.getByTestId('preset-tab-gate').click();
    const thr = page.getByTestId('preset-param-gate-thr');
    await expect(thr).toHaveValue('-30');
    await page.getByTestId('preset-knob-gate-thr').getByRole('slider').focus();
    for (let i = 0; i < 4; i += 1) await page.keyboard.press('ArrowUp');
    expect(Number(await thr.inputValue())).toBeGreaterThan(-30);
    // typing 40 on a -72..18 dB threshold is held at the top of the range, not sent as 40
    await thr.fill('40');
    await thr.blur(); // the number is held inside the range when the field is left
    await expect(thr).toHaveValue('18');
    await page.getByTestId('preset-editor-save').click();
    await expect
      .poll(() => {
        const anna = link.presetTables.at(-1)?.people.anna as
          | { data: { gate: { generic: { thr: number } } } }
          | undefined;
        return anna?.data.gate.generic.thr;
      })
      .toBe(18);
  } finally {
    link.close();
  }
});

test('when Link cannot answer the ranges the editor says so and offers a retry', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    link.describeAnswers = false; // a console that does not answer
    await openEditorFor(page, link);
    await expect(page.getByTestId('preset-editor-undescribed')).toBeVisible();
    // the editor still works (values are held to sensible defaults) and the retry appears
    await expect(page.getByTestId('preset-editor-describe')).toBeVisible({ timeout: 15000 });
    link.describeAnswers = true;
    await page.getByTestId('preset-editor-describe').click();
    await expect(page.getByTestId('preset-editor-undescribed')).toHaveCount(0, { timeout: 8000 });
  } finally {
    link.close();
  }
});

test('the common baseline can be edited and the editor fits a phone', async ({ page, request }) => {
  const { link } = await presetsSetup(page, request);
  try {
    await page.getByTestId('presets-capture-common').click();
    await expect(page.getByTestId('presets-common-status')).toContainText('Captured from');
    await page.setViewportSize({ width: 390, height: 800 });
    await page.getByTestId('presets-edit-common').click();
    await expect(page.getByTestId('preset-editor')).toBeVisible();
    const box = await page.getByTestId('preset-editor').locator('.ec-dialog').boundingBox();
    expect(box!.width).toBeLessThanOrEqual(391); // maximised: no sideways scrolling
    await page.getByTestId('preset-tab-dyn').click();
    await page.getByTestId('preset-param-dyn-ratio').fill('3');
    await page.getByTestId('preset-editor-save').click();
    await expect
      .poll(() => {
        const common = link.presetTables.at(-1)?.common?.blob as
          | { data: { dyn: { generic: { ratio: number } } } }
          | undefined;
        return common?.data.dyn.generic.ratio;
      })
      .toBe(3);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  } finally {
    link.close();
  }
});


test('learning from the show updates a person, can be undone, and never touches a baseline', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    // Off by default; switch it on (this also needs presets on for the show to use it).
    await expect(page.getByTestId('presets-learn')).toHaveAttribute('aria-checked', 'false');
    await page.getByTestId('presets-enabled').click();
    await page.getByTestId('presets-learn').click();
    await expect.poll(() => link.presetTables.at(-1)?.enabled).toBe(true);
    await expect.poll(() => link.presetTables.at(-1)?.learn).toBe(true);

    // A baseline, and Anna's preset captured before the show.
    await page.getByTestId('presets-capture-common').click();
    await expect(page.getByTestId('presets-common-status')).toContainText('Captured from');
    await capturePerson(page, 'anna');
    await expect(page.getByTestId('presets-person-anna')).toContainText('Captured from Mic');
    await expect(page.getByTestId('presets-revert-person-anna')).toHaveCount(0); // nothing to undo yet
    const commonBefore = JSON.stringify(link.presetTables.at(-1)?.common);

    // During the show Link learns a tweak: the card says so and offers an undo.
    link.learned('anna', 7.5);
    await expect(page.getByTestId('presets-learned-anna')).toBeVisible();
    await expect(page.getByTestId('presets-person-anna')).toContainText('Mic 1 (show)');
    await expect(page.getByTestId('presets-revert-person-anna')).toBeVisible();
    type Blob = { data: { eq: { generic: Record<string, number> } } };
    await expect
      .poll(() => (link.presetTables.at(-1)?.people.anna as Blob).data.eq.generic['bands.1.gain'])
      .toBe(7.5);
    // the baseline is exactly what was captured, untouched by the show
    expect(JSON.stringify(link.presetTables.at(-1)?.common)).toBe(commonBefore);
    expect(await page.content()).not.toContain('LEARNED'); // never in the browser

    // Undo: back to what was captured before the show.
    await page.getByTestId('presets-revert-person-anna').click();
    await expect(page.getByTestId('presets-learned-anna')).toHaveCount(0);
    await expect
      .poll(() => (link.presetTables.at(-1)?.people.anna as Blob).data.eq.generic['bands.1.gain'])
      .toBe(0);
  } finally {
    link.close();
  }
});

// --- the editor's other sections and the EQ exact-values grid --------------------------------------

test('the EQ exact values are laid out one column per band so Freq, Gain and Q line up', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    const grid = page.getByTestId('preset-exact-bands');
    await expect(grid).toBeVisible();
    // four bands -> four columns, each headed "Band n", with the three rows labelled once
    for (const n of [1, 2, 3, 4]) await expect(grid).toContainText(`Band ${n}`);
    for (const label of ['Frequency', 'Gain', 'Q']) await expect(grid).toContainText(label);
    // the grid really is four columns of inputs: one input per band in each row
    for (const param of ['freq', 'gain', 'q']) {
      for (const n of [0, 1, 2, 3]) {
        await expect(page.getByTestId(`preset-param-eq-bands.${n}.${param}`)).toBeVisible();
      }
    }
    // editing band 3's gain in the grid moves its handle on the graph
    const dot = page.getByTestId('eq-band-2');
    const before = (await dot.boundingBox())!.y;
    await page.getByTestId('preset-param-eq-bands.2.gain').fill('6');
    await page.getByTestId('preset-param-eq-bands.2.gain').blur();
    await expect.poll(async () => (await dot.boundingBox())!.y).toBeLessThan(before - 5);
  } finally {
    link.close();
  }
});

test('headamp, main, sends, delay and config can be edited; routing and the name never appear', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    for (const id of ['headamp', 'main', 'sends', 'delay', 'cfg']) {
      await expect(page.getByTestId(`preset-tab-${id}`)).toBeVisible();
    }
    // the patch and the name are not editable sections
    await expect(page.getByTestId('preset-tab-routing')).toHaveCount(0);
    await expect(page.getByTestId('preset-tab-name')).toHaveCount(0);

    // Preamp: warned about phantom power; gain and pad are editable, +48V is shown but left alone
    await page.getByTestId('preset-tab-headamp').click();
    await expect(page.getByTestId('preset-editor-headamp')).toContainText('phantom power');
    await page.getByTestId('preset-param-headamp-gain').fill('30');
    await page.getByTestId('preset-param-headamp-pad').click();
    await expect(page.getByTestId('preset-param-headamp-+48v')).toBeVisible();

    // Delay
    await page.getByTestId('preset-tab-delay').click();
    await page.getByTestId('preset-param-delay-delay.time').fill('2.5');

    // Sends: each destination shows only the controls it has
    await page.getByTestId('preset-tab-sends').click();
    await expect(page.getByTestId('preset-send-2_0')).toBeVisible();
    await expect(page.getByTestId('preset-knob-sends-mix.sends.2_0.pan')).toHaveCount(0); // no pan
    await expect(page.getByTestId('preset-knob-sends-mix.sends.2_5.pan')).toBeVisible(); // stereo
    await expect(page.getByTestId('preset-send-5_0').locator('input[inputmode=decimal]')).toHaveCount(0); // on/off only
    await page.getByTestId('preset-param-sends-mix.sends.2_0.lvl').fill('-20');
    await page.getByTestId('preset-param-sends-mix.sends.2_0.on').click();

    // Config: mute groups are numbered buttons
    await page.getByTestId('preset-tab-cfg').click();
    const mute = page.getByTestId('preset-param-cfg-grp.mute.1');
    await expect(mute).toHaveAttribute('aria-pressed', 'false');
    await mute.click();
    await expect(mute).toHaveAttribute('aria-pressed', 'true');

    await page.getByTestId('preset-editor-save').click();
    type Blob = { data: Record<string, any> };
    await expect
      .poll(() => (link.presetTables.at(-1)?.people.anna as Blob | undefined)?.data.headamp.gain)
      .toBe(30);
    const sent = link.presetTables.at(-1)!.people.anna as Blob;
    expect(sent.data.headamp.pad).toBe(true);
    expect(sent.data.headamp['+48v']).toBe(false); // phantom power was not touched
    expect(sent.data.delay.generic['delay.time']).toBe(2.5);
    expect(sent.data.sends.generic['mix.sends.2_0.lvl']).toBe(-20);
    expect(sent.data.sends.generic['mix.sends.2_0.on']).toBe(true);
    expect(sent.data.cfg.generic['grp.mute.1']).toBe(true);
    // the patch and the name are exactly as captured
    expect(sent.data.routing).toEqual({ mixer: { 'cfg.in.0.sink.0.src': 43 } });
    expect(sent.data.name.generic.name).toBe('');
  } finally {
    link.close();
  }
});


test('the rounding note shows only on the tabs with timing, Q and frequency values', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    const hint = page.getByTestId('preset-rounding-hint');
    // each tab names only the settings it really has (the compressor has no hold, the gate no Q)
    const expected: Record<string, { has: string[]; hasNot: string[] }> = {
      eq: { has: ['frequency', 'Q'], hasNot: ['attack', 'hold', 'release'] },
      dyn: { has: ['attack', 'release'], hasNot: ['hold', 'Q', 'frequency'] },
      gate: { has: ['attack', 'hold', 'release'], hasNot: ['Q', 'frequency'] },
    };
    for (const [tab, words] of Object.entries(expected)) {
      await page.getByTestId(`preset-tab-${tab}`).click();
      await expect(hint).toBeVisible();
      for (const word of words.has) await expect(hint).toContainText(word);
      for (const word of words.hasNot) await expect(hint).not.toContainText(word);
    }
    for (const tab of ['headamp', 'main', 'sends', 'delay', 'cfg']) {
      await page.getByTestId(`preset-tab-${tab}`).click();
      await expect(hint).toHaveCount(0);
    }
  } finally {
    link.close();
  }
});

test('the main level is a big console fader that works by keyboard and by dragging', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    await page.getByTestId('preset-tab-main').click();
    const fader = page.getByTestId('preset-fader-main-mix.lvl');
    const level = page.getByTestId('preset-param-main-mix.lvl');
    await expect(level).toHaveValue('-90');
    // the cap is thumb-sized: a touch target well above the usual 44 px minimum
    const cap = (await fader.locator('.fader-cap').boundingBox())!;
    expect(cap.width).toBeGreaterThanOrEqual(44);
    expect(cap.height).toBeGreaterThanOrEqual(44);
    const track = (await fader.getByRole('slider').boundingBox())!;
    expect(track.height).toBeGreaterThanOrEqual(200);

    // keyboard: arrows move it a dB at a time
    await fader.getByRole('slider').focus();
    for (let i = 0; i < 3; i += 1) await page.keyboard.press('ArrowUp');
    expect(Number(await level.inputValue())).toBeCloseTo(-87, 0);

    // dragging the cap most of the way up lands near unity (0 dB is three quarters up the travel)
    const startY = cap.y + cap.height / 2;
    const x = cap.x + cap.width / 2;
    const target = track.y + track.height * 0.25; // 75% of the way up
    await page.mouse.move(x, startY);
    await page.mouse.down();
    await page.mouse.move(x, target, { steps: 10 });
    await page.mouse.up();
    const dragged = Number(await level.inputValue());
    expect(dragged).toBeGreaterThan(-6);
    expect(dragged).toBeLessThan(6);
    // the level the fader shows matches the number
    await expect(fader).toContainText(dragged.toFixed(1));

    await page.getByTestId('preset-editor-save').click();
    type Blob = { data: { main: { generic: Record<string, number> } } };
    await expect
      .poll(() => (link.presetTables.at(-1)?.people.anna as Blob).data.main.generic['mix.lvl'])
      .toBeGreaterThan(-6);
  } finally {
    link.close();
  }
});

test('the sends are a bank of channel strips with a fader each, and the faders are big on a phone', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await openEditorFor(page, link);
    await page.getByTestId('preset-tab-sends').click();
    const bank = page.getByTestId('preset-sends-bank');
    await expect(bank).toBeVisible();
    // each destination is a strip; only the stereo one has a pan knob, the on/off-only one no fader
    await expect(page.getByTestId('preset-send-2_0').getByTestId('preset-fader-sends-mix.sends.2_0.lvl')).toBeVisible();
    await expect(page.getByTestId('preset-send-2_5').getByTestId('preset-knob-sends-mix.sends.2_5.pan')).toBeVisible();
    await expect(page.getByTestId('preset-send-5_0').locator('.fader-cap')).toHaveCount(0);

    // a send's fader moves by keyboard and the on button lights up
    const fader = page.getByTestId('preset-fader-sends-mix.sends.2_0.lvl');
    await fader.getByRole('slider').focus();
    for (let i = 0; i < 5; i += 1) await page.keyboard.press('ArrowUp');
    expect(Number(await page.getByTestId('preset-param-sends-mix.sends.2_0.lvl').inputValue())).toBeCloseTo(-85, 0);
    const on = page.getByTestId('preset-param-sends-mix.sends.2_0.on');
    await expect(on).toHaveAttribute('aria-pressed', 'false');
    await on.click();
    await expect(on).toHaveAttribute('aria-pressed', 'true');

    // on a phone the bank scrolls sideways inside the dialog and the page itself does not
    await page.setViewportSize({ width: 390, height: 800 });
    const cap = (await page.getByTestId('preset-fader-sends-mix.sends.2_0.lvl').locator('.fader-cap').boundingBox())!;
    expect(cap.width).toBeGreaterThanOrEqual(44);
    expect(cap.height).toBeGreaterThanOrEqual(44);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  } finally {
    link.close();
  }
});


test('an unsaved scope selection is not thrown away by a live update elsewhere on the job', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request);
  try {
    // Untick Dyn but do not save yet: the Save button is now available.
    await page.getByTestId('presets-scope-Dyn').click();
    await expect(page.getByTestId('presets-scope-Dyn')).toHaveAttribute('aria-checked', 'false');
    await expect(page.getByTestId('presets-save-scope')).toBeEnabled();
    // Something unrelated happens on the job (Link reports a cue, a capture is answered): the plan
    // is re-read for everyone, and the half-made selection must survive it.
    link.report('s1', { applied: [], restored: [], problems: [] });
    await expect(page.getByTestId('presets-report')).toBeVisible();
    await page.getByTestId('presets-capture-common').click();
    await expect(page.getByTestId('presets-common-status')).toContainText('Captured from');
    await expect(page.getByTestId('presets-scope-Dyn')).toHaveAttribute('aria-checked', 'false');
    await expect(page.getByTestId('presets-save-scope')).toBeEnabled();
    // and it still saves
    await page.getByTestId('presets-save-scope').click();
    await expect.poll(() => link.presetTables.at(-1)?.scope).toBe(16);
  } finally {
    link.close();
  }
});


test('the sends use the screen width: one row on a wide screen, wrapping and never sideways on narrow ones', async ({
  page,
  request,
}) => {
  const { link } = await presetsSetup(page, request, { accept: true });
  try {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await openEditorFor(page, link);
    await page.getByTestId('preset-tab-sends').click();
    const bank = page.getByTestId('preset-sends-bank');
    await expect(bank.locator('[data-testid^="preset-send-"]')).toHaveCount(18);
    const box = async (dest: string) => (await page.getByTestId(`preset-send-${dest}`).boundingBox())!;

    // the dialog grows with the screen on this tab, and all 18 strips share one row
    await expect
      .poll(async () => (await page.getByTestId('preset-editor').locator('.ec-dialog').boundingBox())!.width)
      .toBeGreaterThan(1500); // it animates to the new width
    await expect
      .poll(async () => Math.abs((await box('2_0')).y - (await box('6_0')).y))
      .toBeLessThan(2);
    const noSideways = () =>
      bank.evaluate((el) => el.scrollWidth <= el.clientWidth + 1);
    expect(await noSideways()).toBe(true);

    // a laptop-sized window: the strips wrap onto a second row, and still nothing scrolls sideways
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect.poll(async () => (await box('6_0')).y - (await box('2_0')).y).toBeGreaterThan(50);
    expect(await noSideways()).toBe(true);

    // a phone: a few per row, the page itself does not scroll sideways
    await page.setViewportSize({ width: 390, height: 800 });
    expect(await noSideways()).toBe(true);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);

    // the other tabs keep a moderate width (an EQ graph does not need 1800 px)
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.getByTestId('preset-tab-eq').click();
    await expect.poll(async () => (await page.getByTestId('preset-editor').locator('.ec-dialog').boundingBox())!.width).toBeLessThan(900);
  } finally {
    link.close();
  }
});

test('the mic need follows the per-list rules, spares and mic types', async ({ page, request }) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  try {
    await openMicPlan(page, jobId);
    await page.getByTestId('micplan-tick-1').click(); // one ticked mic in the shared pool
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');

    // Default rule: one song between two people on a mic. Anna, Bo and Cia are pairwise too close
    // (Anna-Bo and Bo-Cia sing together, Anna and Cia are back to back), Dan can share with Anna.
    await expect(page.getByTestId('micneed-needed')).toHaveText('3');
    await expect(page.getByTestId('micneed-pool')).toContainText('2'); // 3 needed, 1 ticked

    // No handover gap: Anna, Cia and Dan can share one mic, only Bo needs another.
    const gap = page.getByTestId('micneed-gap');
    await gap.fill('0');
    await gap.blur();
    await expect(page.getByTestId('micneed-needed')).toHaveText('2');

    // A spare mic is added on top and shown separately.
    const spare = page.getByTestId('micneed-spare-mics');
    await spare.fill('1');
    await spare.blur();
    await expect(page.getByTestId('micneed-spares')).toHaveText('+1');
    await expect(page.getByTestId('micneed-total')).toHaveText('3');

    // A headset is not a handheld: Dan no longer shares, so the headsets are counted apart.
    await page.getByTestId('micneed-type-select-dan').click();
    await page.getByRole('option', { name: 'Headset' }).click();
    await expect(page.getByTestId('micneed-type-headset')).toBeVisible();
    await expect(page.getByTestId('micneed-needed')).toHaveText('3');

    // The rules are stored with the list, so a reload shows them again.
    await page.reload();
    await page.getByTestId('console-tab-micplan').click();
    await expect(page.getByTestId('micneed-gap')).toHaveValue('0');
    await expect(page.getByTestId('micneed-spare-mics')).toHaveValue('1');
  } finally {
    link.close();
  }
});

// Several people can be given one mic, the accepted plan can be saved under a name and returned to
// later, and none of it changes the channel list until it is accepted.
// Covers: "Give this mic to" with several people, review before applying, save, return to a saved
// plan (a proposal flagged as a restore), and the lock that is on by default and can be switched off.
test('several people can be given one mic, and a saved plan is only returned to through an accept', async ({
  page,
  request,
}) => {
  await login(page);
  const headers = await authedHeaders(page);
  const { jobId, channels, utility } = await seed(request, headers);
  const link = new FakeLink(wsUrl(utility.token));
  await link.connect();
  const names = async () =>
    (await channelAttributes(request, headers, jobId, channels[2])).mic_plan_names ?? [];
  try {
    await openMicPlan(page, jobId);
    for (const n of [1, 2, 3]) await page.getByTestId(`micplan-tick-${n}`).click();
    await chooseUtility(page, utility.name);
    await page.getByTestId('micplan-save').click();
    await expect(page.getByTestId('micplan-status')).toContainText('3 songs read');

    // Anna and Cia (never in a song together) should both get Mic 3
    await page.getByTestId('micplan-pref-edit-3').click();
    await page.getByTestId('micplan-pref-person-3').click();
    await page.getByRole('option', { name: 'Anna' }).click();
    await page.getByRole('option', { name: 'Cia' }).click();
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('micplan-pref-summary-3')).toContainText('Anna, Cia');
    await page.getByTestId('micplan-suggest').click();
    await expect(page.getByTestId('micplan-dialog')).toBeVisible();
    expect(await names()).toEqual([]); // nothing applied before the accept
    await page.getByTestId('micplan-accept').click();
    await expect(page.getByTestId('micplan-dialog')).toHaveCount(0);
    await expect.poll(names).toEqual(['Anna', 'Cia']);

    // Save it, change the plan (Dan joins them), then come back to the saved one
    await page.getByTestId('micplan-version-name').fill('Plan A');
    await page.getByTestId('micplan-version-save').click();
    await expect(page.locator('[data-testid^="micplan-version-restore-"]')).toHaveCount(1);
    // Anna moves to Mic 2 (she and Dan never sing together): drop her from Mic 3's wish and wish
    // her onto Mic 2. The lock does not stop a change the user asks for, but it still needs an accept.
    await page.getByTestId('micplan-pref-edit-3').click();
    await page.getByTestId('micplan-pref-person-3').click();
    await page.getByRole('option', { name: 'Anna' }).click();
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    // wait for each save to show before the next edit builds on it
    await expect(page.getByTestId('micplan-pref-summary-3')).not.toContainText('Anna');
    await expect(page.getByTestId('micplan-pref-summary-3')).toContainText('Cia');
    await page.getByTestId('micplan-pref-edit-2').click();
    await page.getByTestId('micplan-pref-person-2').click();
    await page.getByRole('option', { name: 'Anna' }).click();
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('micplan-pref-summary-2')).toContainText('Anna');
    await expect(page.getByTestId('micplan-review')).toBeVisible();
    expect(await names()).toEqual(['Anna', 'Cia']); // nothing applied before the accept
    await page.getByTestId('micplan-review').click();
    await page.getByTestId('micplan-accept').click();
    await expect.poll(names).toEqual(['Cia']);

    // Returning to Plan A is a proposal too; its pins beat the wishes until it is accepted
    await page.locator('[data-testid^="micplan-version-restore-"]').click();
    await expect(page.getByTestId('micplan-review-origin')).toContainText('saved plan');
    expect(await names()).toEqual(['Cia']); // still the current plan until accepted
    await page.getByTestId('micplan-accept').click();
    await expect.poll(names).toEqual(['Anna', 'Cia']);

    // The lock is on by default; switching it off sticks, also after a reload
    await expect(page.getByTestId('micplan-lock')).toHaveAttribute('aria-checked', 'true');
    await page.getByTestId('micplan-lock').click();
    await expect(page.getByTestId('micplan-lock')).toHaveAttribute('aria-checked', 'false');
    await page.reload();
    await page.getByTestId('console-tab-micplan').click();
    await expect(page.getByTestId('micplan-lock')).toHaveAttribute('aria-checked', 'false');
  } finally {
    link.close();
  }
});
