import { test, expect } from '@playwright/test';
import { placedRipple, rippleColumns, rippleTable, rowsAfter, similarOffers, takenBySocket } from '../../src/utils/ripple';

// The ripple patch preview (issue #331): the server's dry-run plan laid out as rows × hops.

const hop = (index: number, direction: string, socket: number, sockets?: number[]) => ({
  index,
  direction,
  device_id: index === 0 ? 'sb' : 'desk',
  port_id: direction === 'in' ? 'in' : 'out',
  device: index === 0 ? 'SB1' : 'Desk',
  port: direction === 'in' ? 'XLR3 in' : 'XLR3 out',
  socket,
  sockets: sockets || [socket],
});

const plan = {
  rows: [
    { id: 'a', label: '2 Snare', fits: true, gaps: [], hops: [hop(0, 'in', 2), hop(0, 'out', 2), hop(1, 'in', 2)] },
    {
      id: 'b',
      label: '3 Keys',
      fits: true,
      gaps: [{ socket: 3 }],
      hops: [hop(0, 'in', 4, [4, 5]), hop(0, 'out', 4, [4, 5]), hop(1, 'in', 4, [4, 5])],
    },
    { id: 'c', label: '4 Pad', fits: false, gaps: [], hops: [hop(0, 'in', 6), hop(0, 'out', 6), hop(1, 'in', 6)] },
  ],
  overflow: [],
  fits: 2,
  taken: [
    { socket: { device_id: 'sb', port_id: 'in', socket: 5 }, label: 'SB1 XLR3 in socket 5', occupant: { label: 'Ch 9 Vox' } },
    { socket: { device_id: 'sb', port_id: 'in', socket: 5 }, label: 'SB1 XLR3 in socket 5', occupant: { label: 'Ch 9 Vox' } },
  ],
};

test("the first row's hops are the columns", () => {
  expect(rippleColumns(plan).map((c) => c.label)).toEqual(['SB1 · XLR3 in', 'SB1 · XLR3 out', 'Desk · XLR3 in']);
  expect(rippleColumns({ rows: [] })).toEqual([]);
  expect(rippleColumns(null)).toEqual([]);
});

test('cells show the socket or the stereo pair, and who holds a taken socket', () => {
  expect([...takenBySocket(plan).entries()]).toEqual([['sb:in:5', ['Ch 9 Vox']]]);
  const table = rippleTable(plan);
  expect(table.map((r) => r.cells.map((c) => c.text))).toEqual([
    ['2', '2', '2'],
    ['4–5', '4–5', '4–5'],
    ['6', '6', '6'],
  ]);
  // Keys' R (SB1 In 5) is Vox's: only that cell is marked
  expect(table[1].cells.map((c) => c.taken)).toEqual([['Ch 9 Vox'], [], []]);
  expect(table.map((r) => [r.fits, r.gaps])).toEqual([
    [true, 0],
    [true, 1],
    [false, 0],
  ]);
});

test('the rows to pick from come after the template, in order', () => {
  const rows = [
    { id: 'x', number: 5, label: '5' },
    { id: 't', number: 2, label: '2' },
    { id: 'y', number: 1, label: '1' },
    { id: 'z', number: 3, label: '3' },
  ];
  expect(rowsAfter(rows, { id: 't', number: 2 }).map((r) => r.id)).toEqual(['z', 'x']);
  // buses are numbered from 0 by their place in the list: every later bus follows the first
  const buses = ['main', 'fill', 'mon'].map((id, number) => ({ id, number, label: id }));
  expect(rowsAfter(buses, buses[0]).map((r) => r.id)).toEqual(['fill', 'mon']);
});

test('channels just placed are patched on from the nearest patched channel before them', () => {
  const ch = (id: string, n: number, points = 0) => ({
    id,
    kind: 'channel',
    attributes: { list_id: 'L', channel_number: n, points: Array.from({ length: points }, () => ({})) },
  });
  const devices = [
    { id: 'L', kind: 'channel_list', legacy: 'list-1' },
    ch('a', 1, 2),
    ch('b', 2, 1),
    ch('c', 3),
    ch('d', 5),
    ch('e', 6),
    ch('other', 9, 1),
  ];
  const idOf = (d: { id: string; legacy?: string }) => d.legacy || `pub-${d.id}`;
  // OH L/R on 5/6 (a filled empty row counts too); Ch 2 is the nearest patched one before them
  const placed = { list_id: 'list-1', channels: [{ numbers: [5, 6], reused: [true, false] }] };
  const found = placedRipple(placed, devices, idOf)!;
  expect(found.template.id).toBe('b');
  expect(found.rowIds).toEqual(['pub-d', 'pub-e']);
  expect(found.list.id).toBe('L');
  // nothing placed, an unknown list, or nothing patched before the new channels: no offer
  expect(placedRipple({ list_id: 'list-1', channels: [] }, devices, idOf)).toBeNull();
  expect(placedRipple({ ...placed, list_id: 'nope' }, devices, idOf)).toBeNull();
  expect(placedRipple({ list_id: 'L', channels: [{ numbers: [1] }] }, devices, idOf)).toBeNull();
  expect(placedRipple(null, devices, idOf)).toBeNull();
  // a placed channel that is already patched is never offered (its patch is kept), and the offer
  // stops at the first patched channel after the template: Ch 10 would step onto Ch 9's socket
  const more = [...devices, ch('f', 7, 1), ch('g', 10)];
  const kept = placedRipple({ list_id: 'L', channels: [{ numbers: [6, 7, 10] }] }, more, idOf)!;
  expect(kept.template.id).toBe('b');
  expect(kept.rowIds).toEqual(['pub-e']);
});

test('each device a ripple runs out on is offered once to add another of (#332)', () => {
  expect(
    similarOffers([
      { device_id: 'sb', device: 'AB168', label: 'AB168 XLR3 in', missing: 1 },
      { device_id: 'sb', device: 'AB168', label: 'AB168 XLR3 out', missing: 1 },
      { device_id: 'desk', label: 'Desk XLR3 in', missing: 2 },
    ]),
  ).toEqual([
    { device_id: 'sb', device: 'AB168' },
    { device_id: 'desk', device: 'Desk XLR3 in' },
  ]);
  expect(similarOffers(undefined)).toEqual([]);
});
