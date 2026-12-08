import { test, expect } from '@playwright/test';
import {
  filterSockets,
  isCancelled,
  occupantLabel,
  occupantsText,
  ownedBy,
  patchConflict,
  retryWithMove,
  sameSocket,
  socketDevices,
  socketRows,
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
