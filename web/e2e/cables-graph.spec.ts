import { test, expect, APIRequestContext, Page } from '@playwright/test';
import { ensureAdmin, login, API_BASE } from './helpers';
import { buildCableRows } from '../src/utils/cables';
import { gearPresetForDevice } from '../src/utils/plotObjects';
import { boxFor, defaultBoxCm } from '../src/utils/workspace';
import { buildCableRowsFromGraph, channelEndpoint, isCableEdge } from '../src/utils/graphLegacy';

test.beforeEach(async ({ request }) => {
  await ensureAdmin(request);
});

async function authedHeaders(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('sw_access_token'));
  return { Authorization: `Bearer ${token}` };
}

async function send(
  request: APIRequestContext,
  headers: Record<string, string>,
  method: 'post' | 'put',
  path: string,
  data: object,
) {
  const res = await request[method](`${API_BASE}/api/v1${path}`, { headers, data });
  expect(res.status(), `${path}: ${await res.text()}`).toBeLessThan(300);
  return res.json();
}

test('the cable list built from the graph equals the one built from the legacy data', async ({ page, request }) => {
  await login(page);
  const h = await authedHeaders(page);
  const post = (path: string, data: object) => send(request, h, 'post', path, data);
  const jobId = (await post('/jobs', { title: `E2E Cables ${Date.now()}` })).id as string;
  const job = `/jobs/${jobId}`;

  const box = await post(`${job}/devices`, { name: 'Stagebox', device_type: 'analog_stagebox' });
  const desk = await post(`${job}/devices`, { name: 'Desk', device_type: 'mixer' });
  const amp = await post(`${job}/devices`, { name: 'Amp', device_type: 'amp' });
  const cam = await post(`${job}/devices`, { name: 'Cam', device_type: 'ptz_camera' });
  const matrix = await post(`${job}/devices`, { name: 'Matrix', device_type: 'switcher' });
  const led = await post(`${job}/devices`, { name: 'LED proc', device_type: 'other' });

  const list = await post(`${job}/channel-lists`, { name: 'FOH' });
  const channels = [];
  for (const [number, label] of [[1, 'Vox'], [2, 'Keys']] as const) {
    const ch = await post(`${job}/channel-lists/${list.id}/channels`, { channel_number: number, source_label: label });
    for (const [position, dev, type] of [[0, box, 'analog_stagebox'], [1, desk, 'mixer']] as const) {
      await post(`${job}/channels/${ch.id}/patch-points`, {
        position,
        point_type: type,
        device_id: dev.id,
        connector: position === 0 ? 'XLR' : 'Dante',
      });
    }
    channels.push(ch);
  }
  const out = await post(`${job}/channel-lists/${list.id}/outputs`, { name: 'Mon 1' });
  const console_ = await post(`${job}/channel-lists/${list.id}/outputs/${out.id}/points`, {
    position: 0,
    point_type: 'mixer',
    device_id: desk.id,
  });
  const ampPoint = await post(`${job}/channel-lists/${list.id}/outputs/${out.id}/points`, {
    position: 1,
    point_type: 'amp',
    device_id: amp.id,
    connector: 'XLR',
  });
  await post(`${job}/channel-lists/${list.id}/outputs/${out.id}/points`, {
    position: 2,
    point_type: 'stage',
    device_id: box.id,
    parent_id: console_.id,
  });

  // video lives only on the graph: lists and chains are written there, with graph node ids
  const nodes = ((await (await request.get(`${API_BASE}/api/v1${job}/graph`, { headers: h })).json()) as any).devices as any[];
  const nodeOf = (legacy: { id: string }) => nodes.find((d) => d.legacy_ref === `device:${legacy.id}`).id;
  const vlist = await post(`${job}/graph/video-lists`, { name: 'Video' });
  const vin = await post(`${job}/graph/video-lists/${vlist.id}/inputs`, { source_label: 'Cam 1' });
  await send(request, h, 'put', `${job}/graph/video-inputs/${vin.id}/chain`, {
    steps: [{ device_id: nodeOf(cam) }, { device_id: nodeOf(matrix), input_port: 'In 3' }],
  });
  const vout = await post(`${job}/graph/video-lists/${vlist.id}/outputs`, { destination_label: 'LED wall' });
  await send(request, h, 'put', `${job}/graph/video-outputs/${vout.id}/chain`, {
    steps: [{ device_id: nodeOf(matrix) }, { device_id: nodeOf(led), parent_index: 0, source_port: 'Out 1' }],
  });

  const el = (data: object) => post(`${job}/plot-elements`, { width_cm: 40, height_cm: 40, ...data });
  await el({ element_type: 'microphone', label: 'Vox mic', position_x: 100, position_y: 100, linked_channel_id: channels[0].id });
  await el({ element_type: 'performer', label: 'Keys player', position_x: 200, position_y: 100, linked_channel_id: channels[1].id });
  await el({ element_type: 'stagebox', position_x: 300, position_y: 300, linked_device_id: box.id });
  await el({ element_type: 'mixer', position_x: 600, position_y: 300, linked_device_id: desk.id });
  await el({ element_type: 'amp', position_x: 500, position_y: 500, linked_device_id: amp.id });
  await el({ element_type: 'speaker', label: 'Wedge', position_x: 700, position_y: 500, linked_output_point_id: ampPoint.id });
  await el({ element_type: 'camera', position_x: 50, position_y: 400, linked_video_input_id: vin.id, linked_device_id: cam.id });
  await el({ element_type: 'switcher', position_x: 400, position_y: 50, linked_device_id: matrix.id });
  await el({ element_type: 'led_wall', position_x: 450, position_y: 80, linked_device_id: led.id });

  const get = async (path: string) => (await request.get(`${API_BASE}/api/v1${path}`, { headers: h })).json();
  const plan = { cableways: [], routes: {}, settings: {} };
  const legacy = buildCableRows({
    lists: await get(`${job}/channel-lists`),
    devices: await get(`${job}/devices`),
    elements: await get(`${job}/plot-elements`),
    videoLists: await get(`${job}/video-lists`),
    plan,
    audience: [],
    stageOffset: [0, 0],
  });
  const graph = await get(`${job}/graph`);
  const fromGraph = buildCableRowsFromGraph({
    devices: graph.devices,
    edges: graph.edges,
    plan,
    audience: [],
    stageOffset: [0, 0],
  });

  expect(legacy.length).toBeGreaterThan(8);
  const key = (rows: { key: string }[]) => [...rows].sort((a, b) => (a.key < b.key ? -1 : 1));
  expect(key(fromGraph)).toEqual(key(legacy));
});

// A dSnake link between two placed devices is a routed, listed cable (issue: dSnake links drew as
// straight green lines whatever Show cables said, ignoring cableways and the audience area).
test('a dSnake link becomes a routed cable that avoids the audience area', () => {
  const node = (id: string, x: number) => ({
    id,
    name: id,
    kind: 'stagebox',
    attributes: {},
    canvas_x_cm: x,
    canvas_y_cm: 0,
    ports: [{ id: 'dsnake-1', connector: 'dsnake' }],
  });
  const devices = [node('box', 0), node('desk', 1000)];
  const edges = [{ id: 'e1', signal: 'audio', src_device_id: 'box', dst_device_id: 'desk', src_port: 'dsnake-1', dst_port: 'dsnake-1', attributes: {} }];
  // an audience area straight between the two devices: the cable must go round it
  const audience = [[400, -200], [600, -200], [600, 200], [400, 200]];
  const rows = buildCableRowsFromGraph({ devices, edges, plan: null, audience, stageOffset: [0, 0] });
  expect(rows).toHaveLength(1);
  expect(rows[0].kind).toBe('dsnake');
  expect(rows[0].placed).toBe(true);
  expect(rows[0].mode).toBe('auto');
  expect(rows[0].points.length).toBeGreaterThan(2); // detoured, not the straight two-point line
  expect(rows[0].crossesAudience).toBe(false);
});

// A mic drawn to a soft-patched strip lands on the stagebox the strip is patched to, not the mixer;
// the stagebox's own hop into the strip still goes to the mixer.
test('a source feeding a soft-patched channel is drawn to the stagebox, not the mixer', () => {
  const channel = { attributes: { dsp_source: { device_id: 'box' } } };
  const known = new Set(['box', 'desk', 'mic']);
  expect(channelEndpoint(channel, 'mic', 'desk', known)).toBe('box');
  expect(channelEndpoint(channel, 'box', 'desk', known)).toBe('desk');
  expect(channelEndpoint({ attributes: {} }, 'mic', 'desk', known)).toBe('desk');
  expect(channelEndpoint(channel, 'mic', 'desk', new Set(['desk']))).toBe('desk'); // box was removed
});

// Gear created elsewhere is drawn like the "Add gear" preset it matches: its size comes from the
// preset unless the device already has one (Stockwire specs or set by hand).
test('a device made elsewhere takes the gear preset size unless it has its own', () => {
  const stagebox = { kind: 'audio', device_type: 'analog_stagebox', name: 'AR2412', attributes: {} };
  expect(gearPresetForDevice(stagebox)?.type).toBe('stagebox');
  expect(defaultBoxCm(stagebox)).toEqual({ w: 48, h: 30 });
  expect(gearPresetForDevice({ name: 'Neumann condenser', device_type: 'other', attributes: {} })?.type).toBe('mic_condenser');
  // nothing to go on: the plain box
  expect(gearPresetForDevice({ name: 'Thing', device_type: 'other', attributes: {} })).toBeNull();
  expect(defaultBoxCm({ name: 'Thing', attributes: {} })).toEqual({ w: 60, h: 30 });
  // a stored size wins over the preset
  const sized = { ...stagebox, attributes: { width_cm: 100, height_cm: 50 } };
  const box = boxFor(sized, 1, 1);
  expect([box.w, box.h]).toEqual([100, 50]);
  expect(boxFor(stagebox, 1, 1)).toEqual({ w: 48, h: 30 });
  // a look picked by hand (the inspector's gear_type) beats the automatic match
  const asMic = { ...stagebox, attributes: { gear_type: 'microphone' } };
  expect(gearPresetForDevice(asMic)?.type).toBe('microphone');
  expect(defaultBoxCm(asMic)).toEqual({ w: 26, h: 26 });
});

// A mic that is gear on the plan (no plot element) still gets its own routed cable to the stagebox
// its channel starts at; with a plot element linked to the channel the element's cable is the only one.
test('a mic device feeding a channel is a routed cable to its first hop', () => {
  const node = (id: string, kind: string, x: number | null, extra = {}) => ({
    id,
    name: id,
    kind,
    attributes: {},
    canvas_x_cm: x,
    canvas_y_cm: x == null ? null : 0,
    ports: [],
    ...extra,
  });
  const devices = [
    node('mic', 'microphone', 0),
    node('box', 'stagebox', 500),
    node('ch', 'channel', null, { attributes: { channel_number: 1 } }),
  ];
  const edges = [
    { id: 'src', signal: 'audio', src_device_id: 'mic', dst_device_id: 'box', src_port: 'o', dst_port: 'i', attributes: { channel_source: true, channel_id: 'ch' } },
    { id: 'hop', signal: 'audio', src_device_id: 'box', dst_device_id: 'ch', src_port: 'o', dst_port: 'in', attributes: { chain: 'ch', point_id: 'p1', position: 0 } },
  ];
  const rows = buildCableRowsFromGraph({ devices, edges, plan: null, audience: [], stageOffset: [0, 0] });
  const mic = rows.filter((r: any) => r.fromDeviceId === 'mic');
  expect(mic).toHaveLength(1);
  expect(mic[0].toDeviceId).toBe('box');
  expect(mic[0].placed).toBe(true);
  expect(mic[0].points.length).toBeGreaterThanOrEqual(2);
  // the cable starts at the centre of the box the canvas draws (the microphone preset is 26 x 26)
  expect(mic[0].points[0]).toEqual([13, 13]);
});

// Every device-to-device run is a routed cable (DMX and power follow the cableway and audience
// rules too); only edges to a virtual node (a channel, a universe) have no cable.
test('DMX and power runs between gear become routed cables in their signal colour', () => {
  const gear = (id: string, x: number) => ({ id, name: id, kind: 'fixture', attributes: {}, canvas_x_cm: x, canvas_y_cm: 0, ports: [] });
  const devices = [gear('a', 0), gear('b', 1000), { id: 'uni', name: 'U1', kind: 'dmx_universe', attributes: {}, ports: [] }];
  const run = (id: string, signal: string, dst = 'b') => ({ id, signal, src_device_id: 'a', dst_device_id: dst, src_port: 'x', dst_port: 'y', attributes: {} });
  const edges = [run('d', 'dmx'), run('p', 'power'), run('u', 'dmx', 'uni')];
  const nodes = new Map<string, any>(devices.map((d) => [d.id, d]));
  const audience = [[400, -200], [600, -200], [600, 200], [400, 200]];
  const rows = buildCableRowsFromGraph({ devices, edges, plan: null, audience, stageOffset: [0, 0] });
  expect(rows.map((r: any) => [r.kind, r.signal]).sort()).toEqual([['run', 'dmx'], ['run', 'power']]);
  for (const row of rows) {
    expect(row.points.length).toBeGreaterThan(2); // detours round the audience like any cable
    expect(row.crossesAudience).toBe(false);
  }
  expect(isCableEdge(edges[0], nodes)).toBe(true);
  expect(isCableEdge(edges[2], nodes)).toBe(false); // to a universe node: no place on the plan
  expect(isCableEdge({ ...run('c', 'audio'), attributes: { chain: 'ch' } }, nodes)).toBe(true);
  expect(isCableEdge({ ...run('l', 'link'), attributes: { role: 'device' } }, nodes)).toBe(false);
  // names are not read on video gear
  expect(gearPresetForDevice({ name: 'Confidence monitor', domain: 'video', attributes: {} })).toBeNull();
  expect(gearPresetForDevice({ name: 'Stage monitor', domain: 'audio', attributes: {} })?.type).toBe('monitor');
});
