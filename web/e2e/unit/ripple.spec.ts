import { test, expect } from '@playwright/test';
import { rippleColumns, rippleTable, rowsAfter, takenBySocket } from '../../src/utils/ripple';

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
