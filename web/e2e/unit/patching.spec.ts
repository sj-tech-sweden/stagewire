import { test, expect } from '@playwright/test';
import {
  connectionRows,
  filterSockets,
  isDerivedEdge,
  obviousOwner,
  patchOwners,
  socketUsage,
  isCancelled,
  matchingOutput,
  occupantLabel,
  occupantsText,
  ownedBy,
  patchConflict,
  retryWithMove,
  sameSocket,
  socketDevices,
  socketRows,
  socketLabel,
  graphBase,
  socketText,
} from '../../src/utils/patching';

// Rows as GET /graph/sockets returns them (issue #263).
const row = (over: Record<string, unknown>) => ({
  device_id: 'box',
  device_name: 'AR2412',
  port_id: 'in-xlr3',
  label: 'XLR in',
  connector: 'xlr3',
  direction: 'in',
  signal: 'audio',
  socket: 1,
  sockets: 3,
  occupants: [],
  shared: false,
  ...over,
});
const kick = { kind: 'channel', id: 'ch1', label: 'Ch 1 Kick', slot: 'cable', direction: 'in', via: 'point', partner: null };
const mon = { ...kick, id: 'ch9', label: 'Ch 9 Kick Mon', slot: 'route', via: 'dsp_source' };
const ROWS = [
  row({ socket: 3, occupants: [kick, mon], shared: true }),
  row({ socket: 1 }),
  row({ socket: 2, occupants: [kick] }),
  row({ port_id: 'out-xlr3', label: 'XLR out', direction: 'out', socket: 1, sockets: 1 }),
  row({ device_id: 'amp', device_name: 'Amp', port_id: 'io', label: 'Link', direction: 'both', sockets: 1 }),
];

test('the picker offers the devices with sockets on that side, by name', () => {
  expect(socketDevices(ROWS, 'in')).toEqual([
    { id: 'amp', name: 'Amp' },
    { id: 'box', name: 'AR2412' },
  ]);
  expect(socketDevices(ROWS, 'out').map((d) => d.id)).toEqual(['amp', 'box']);
});

test('a device is grouped into ports with ordered sockets and a used count', () => {
  const [port] = socketRows(ROWS, 'box', 'in');
  expect(port).toMatchObject({ port_id: 'in-xlr3', label: 'XLR in', count: 3, used: 2 });
  expect(port.sockets.map((s) => [s.socket, s.taken])).toEqual([
    [1, false],
    [2, true],
    [3, true],
  ]);
  expect(socketRows(ROWS, 'box', 'out').map((p) => p.port_id)).toEqual(['out-xlr3']);
  expect(socketRows(ROWS, 'nope', 'in')).toEqual([]);
});

test('holders and sockets read as names, not ids', () => {
  expect(occupantLabel(kick)).toBe('Ch 1 Kick');
  expect(occupantLabel({ label: '  ' })).toBe('?');
  expect(occupantsText(ROWS[0])).toBe('Ch 1 Kick, Ch 9 Kick Mon');
  const [port] = socketRows(ROWS, 'box', 'in');
  expect(socketText(port, 3)).toBe('AR2412 · XLR in 3');
  const [single] = socketRows(ROWS, 'box', 'out');
  expect(socketText(single, 1)).toBe('AR2412 · XLR out');
});

test('a socket compares by device, port and socket (no socket = 1); its own holder is not taken', () => {
  const a = { device_id: 'box', port_id: 'in-xlr3', socket: 1 };
  expect(sameSocket(a, { ...a })).toBe(true);
  expect(sameSocket(a, { ...a, socket: null })).toBe(true);
  expect(sameSocket(a, { ...a, socket: 2 })).toBe(false);
  expect(sameSocket(a, null)).toBe(false);
  expect(ownedBy(ROWS[2], 'ch1')).toBe(true);
  expect(ownedBy(ROWS[2], 'ch2')).toBe(false);
  expect(ownedBy(ROWS[2], null)).toBe(false);
});

test('sockets are searched by number or by holder', () => {
  const [port] = socketRows(ROWS, 'box', 'in');
  expect(filterSockets(port.sockets, '2').map((s) => s.socket)).toEqual([2]);
  expect(filterSockets(port.sockets, 'mon').map((s) => s.socket)).toEqual([3]);
  expect(filterSockets(port.sockets, '').length).toBe(3);
});

const taken = (sockets: unknown[]) => ({
  response: {
    status: 409,
    data: { detail: { code: 'socket_in_use', message: 'AR2412 XLR in socket 3 is already used by Ch 1 Kick', sockets } },
  },
});

test('only the socket_in_use 409 is a patch conflict', () => {
  const sockets = [
    { socket: { device_id: 'box', port_id: 'in-xlr3', socket: 3 }, label: 'AR2412 XLR in socket 3', occupant: kick },
    { socket: { device_id: 'box', port_id: 'in-xlr3', socket: 3 }, label: 'AR2412 XLR in socket 3', occupant: kick },
  ];
  expect(patchConflict(taken(sockets))).toMatchObject({
    holders: ['Ch 1 Kick'],
    places: ['AR2412 XLR in socket 3'],
  });
  // a budget 409, a history conflict and a plain string are not
  expect(patchConflict({ response: { status: 409, data: { detail: { budget: {} } } } })).toBeNull();
  expect(patchConflict({ response: { status: 409, data: { detail: { conflicts: [] } } } })).toBeNull();
  expect(patchConflict({ response: { status: 409, data: { detail: 'Nothing to undo' } } })).toBeNull();
  expect(patchConflict({ response: { status: 422, data: { detail: { code: 'socket_in_use' } } } })).toBeNull();
});

test('a taken socket asks once and retries with move; no keeps it; other errors pass', async () => {
  const calls: boolean[] = [];
  const write = async (move: boolean) => {
    calls.push(move);
    if (!move) throw taken([]);
    return { data: 'patched' };
  };
  const asked: unknown[] = [];
  const yes = async (c: unknown) => (asked.push(c), true);
  expect(await retryWithMove(write, yes)).toEqual({ data: 'patched' });
  expect(calls).toEqual([false, true]);
  expect(asked).toHaveLength(1);

  calls.length = 0;
  const no = await retryWithMove(write, async () => false);
  expect(isCancelled(no)).toBe(true);
  expect(calls).toEqual([false]);

  // a free socket never asks
  expect(await retryWithMove(async () => 'ok', async () => { throw new Error('asked'); })).toBe('ok');
  // a 422 (bad socket) is the caller's to report
  const bad = { response: { status: 422, data: { detail: 'no socket 25' } } };
  await expect(retryWithMove(async () => { throw bad; }, yes)).rejects.toBe(bad);
});

test('"For" offers the channels and buses that run through either device, channels first', () => {
  const devices = [
    { id: 'bus', kind: 'output', name: 'Mon 1', attributes: { points: [{ device_id: 'box' }] } },
    { id: 'ch2', kind: 'channel', name: 'Snare', attributes: { channel_number: 2, points: [{ device_id: 'box' }] } },
    { id: 'ch1', kind: 'channel', name: 'Kick', attributes: { channel_number: 1, source_device_id: 'mic' } },
    { id: 'ch3', kind: 'channel', name: 'Elsewhere', attributes: { channel_number: 3, points: [{ device_id: 'x' }] } },
  ];
  const owners = patchOwners(devices, ['box', 'mic']);
  expect(owners).toEqual([
    { kind: 'channel', id: 'ch1', label: 'Ch 1 Kick', bySource: true },
    { kind: 'channel', id: 'ch2', label: 'Ch 2 Snare', bySource: false },
    { kind: 'output', id: 'bus', label: 'Mon 1', bySource: false },
  ]);
  expect(patchOwners(devices, [null])).toEqual([]);
  // the mic's own channel wins over chains that merely pass the stagebox
  expect(obviousOwner(owners)?.id).toBe('ch1');
  expect(obviousOwner(owners.slice(1))).toBeNull();
  expect(obviousOwner([owners[2]])?.id).toBe('bus');
});

test('connections read in signal order, from -> to, with a socket on each end', () => {
  const box = { id: 'box', name: 'AR2412', ports: [] };
  const byId = new Map([
    ['mic', { id: 'mic', name: 'SM58', ports: [] }],
    ['box2', { id: 'box2', name: 'AB168', ports: [] }],
  ]);
  const label = (d: { name: string } | undefined, port: string, socket: number | null) =>
    `${port}${socket ? ` ${socket}` : ''}`;
  const edges = [
    // listed out first on purpose: the rows still put what comes in before what goes out
    { id: 'e-out', signal: 'audio', src_device_id: 'box', src_port: 'out', dst_device_id: 'box2', dst_port: 'in',
      attributes: { src_socket: 5, dst_socket: 9, legacy_ref: 'channel_patch_points:p' } },
    { id: 'e-in', signal: 'audio', src_device_id: 'mic', src_port: 'out', dst_device_id: 'box', dst_port: 'in',
      attributes: { dst_socket: 5 } },
    { id: 'other', signal: 'audio', src_device_id: 'mic', src_port: 'out', dst_device_id: 'box2', dst_port: 'in', attributes: {} },
  ];
  const rows = connectionRows(edges, box, byId, label);
  expect(rows.map((r) => [r.id, r.direction, `${r.fromName} ${r.fromPort} -> ${r.toName} ${r.toPort}`])).toEqual([
    ['e-in', 'in', 'SM58 out -> AR2412 in 5'],
    ['e-out', 'out', 'AR2412 out 5 -> AB168 in 9'],
  ]);
  // removing frees this device's own end of a chain-drawn connection
  expect(rows[1]).toMatchObject({ derived: true, mine: { device_id: 'box', port_id: 'out', socket: 5 } });
  expect(rows[0]).toMatchObject({ derived: false, mine: { device_id: 'box', port_id: 'in', socket: 5 } });
  expect(isDerivedEdge({ attributes: { chain: 'v1' } })).toBe(true);
  // a chain-drawn row is freed for its own chain only, so a split input's other strips stay
  const owned = connectionRows(
    [{ ...edges[1], attributes: { dst_socket: 5, chain: 'ch1', legacy_ref: 'channel_patch_points:q' } }],
    box,
    byId,
    label,
  );
  expect(owned[0].mine).toEqual({ device_id: 'box', port_id: 'in', socket: 5, owner_id: 'ch1' });
});

test('a socket held by an imported node counts as its own by the graph node id too', () => {
  // the occupant's id is the public (legacy) id; the chain editors pass the graph node id
  const imported = row({ occupants: [{ ...kick, id: 'legacy-7', node_id: 'node-7' }] });
  expect(ownedBy(imported, 'node-7')).toBe(true);
  expect(ownedBy(imported, 'legacy-7')).toBe(true);
  expect(ownedBy(imported, 'node-8')).toBe(false);
});

test('picking an input proposes the output with the same number on the same device', () => {
  const rows = [
    row({ socket: 7, sockets: 8 }),
    row({ port_id: 'out-dante', label: 'Dante out', connector: 'dante', direction: 'out', socket: 7, sockets: 8 }),
    row({ port_id: 'out-xlr3', label: 'XLR out', direction: 'out', socket: 7, sockets: 8 }),
    row({ port_id: 'out-small', label: 'Aux out', connector: 'trs', direction: 'out', socket: 1, sockets: 2 }),
  ];
  // the output with the input's connector wins over another output that also has socket 7
  expect(matchingOutput(rows, { device_id: 'box', port_id: 'in-xlr3', socket: 7 })).toEqual({
    device_id: 'box',
    port_id: 'out-xlr3',
    socket: 7,
  });
  // no output reaches socket 9: nothing is proposed
  expect(matchingOutput([row({ socket: 9, sockets: 12 }), rows[3]], { device_id: 'box', port_id: 'in-xlr3', socket: 9 })).toBeNull();
  // a port that works both ways is its own match
  const io = [row({ port_id: 'io', direction: 'both', socket: 2, sockets: 4 })];
  expect(matchingOutput(io, { device_id: 'box', port_id: 'io', socket: 2 })).toEqual({ device_id: 'box', port_id: 'io', socket: 2 });
  expect(matchingOutput(rows, null)).toBeNull();
});

test('a step label follows its chosen socket but typed text is kept', () => {
  expect(socketLabel('', 'In', 3)).toBe('In 3');
  expect(socketLabel('In 1', 'In', 3)).toBe('In 3');
  expect(socketLabel('Out 2', 'Out', 5)).toBe('Out 5');
  expect(socketLabel('In 3', 'In', 3)).toBe('In 3');
  expect(socketLabel('Kick split', 'In', 3)).toBe('Kick split');
  expect(socketLabel('In 3 (riser)', 'In', 4)).toBe('In 3 (riser)');
  expect(socketLabel('Out 9, Out 11', 'Out', 9)).toBe('Out 9, Out 11');
  expect(socketLabel('In 2', 'In', null)).toBe('In 2');
  // a stereo pair is named as a run, and a generated run follows the pair or a single side
  expect(socketLabel('', 'Out', 9, 2)).toBe('Out 9-10');
  expect(socketLabel('Out 9-10', 'Out', 11, 2)).toBe('Out 11-12');
  expect(socketLabel('Out 9–10', 'Out', 9, 2)).toBe('Out 9–10');
  expect(socketLabel('Out 9-10', 'Out', 20)).toBe('Out 20');
  expect(socketLabel('Main L/R', 'Out', 11, 2)).toBe('Main L/R');
});

test('port usage counts occupied sockets per port, once per port', () => {
  expect(socketUsage({ id: 'box' }, ROWS)).toEqual([
    { id: 'in-xlr3', direction: 'in', connector: 'xlr3', capacity: 3, used: 2 },
    { id: 'out-xlr3', direction: 'out', connector: 'xlr3', capacity: 1, used: 0 },
  ]);
  expect(socketUsage({ id: 'amp' }, ROWS)).toEqual([
    { id: 'io', direction: 'both', connector: 'xlr3', capacity: 1, used: 0 },
  ]);
});

test('a venue rig patches through its own graph routes, a job through its own', () => {
  expect(graphBase('j1')).toBe('/jobs/j1/graph');
  expect(graphBase('v1', 'venue')).toBe('/venues/v1/graph');
});
