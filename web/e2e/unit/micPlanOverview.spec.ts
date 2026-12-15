import { test, expect } from '@playwright/test';
import { buildMatrix, toCrewShape } from '../../src/utils/micPlanOverview';

// The overview matrix: songs as rows, mics as columns, `changed` where a mic carries a different
// person than in the previous song (the hand-over the crew has to do).
const overview = {
  mics: [
    { number: 1, label: 'Mic 1' },
    { number: 2, label: 'Mic 2' },
  ],
  songs: [
    { event_id: 's1', title: 'One', cue: '1', cells: [{ number: 1, name: 'Anna' }] },
    {
      event_id: 's2',
      title: 'Two',
      cue: '2',
      cells: [
        { number: 1, name: 'Bo' }, // swap: Anna -> Bo
        { number: 2, name: 'Cia', plays_only: true }, // mic was idle: takes it
      ],
    },
    { event_id: 's3', title: 'Three', cue: '3', cells: [{ number: 1, name: 'Bo' }] }, // same; Mic 2 goes idle
    { event_id: 's4', title: 'Four', cue: '4', cells: [{ number: 2, name: 'Cia' }] }, // back from idle
  ],
};

test('flags a mic that changes person or is picked up, first row included, not one that goes idle', () => {
  const m = buildMatrix(overview);
  const flat = m.rows.map((r) => r.cells.map((c) => [c.name, c.changed, c.from]));
  expect(flat[0]).toEqual([
    ['Anna', true, ''],
    ['', false, ''],
  ]); // the first row is a pickup from idle
  expect(flat[1]).toEqual([
    ['Bo', true, 'Anna'],
    ['Cia', true, ''],
  ]);
  expect(flat[2]).toEqual([
    ['Bo', false, ''],
    ['', false, ''],
  ]);
  expect(flat[3]).toEqual([
    ['', false, ''],
    ['Cia', true, ''],
  ]);
  expect(m.switches).toBe(4);
  expect(m.rows[1].cells[1].playsOnly).toBe(true);
  expect(m.rows[2].occupied.map((c) => c.name)).toEqual(['Bo']);
});

test('an own/role mic never switches, an idle pickup does, shared mics compare as sets', () => {
  const m = buildMatrix({
    mics: [
      { number: 1, label: 'Piano' },
      { number: 2, label: 'Mic 2' },
    ],
    songs: [
      {
        event_id: 's1',
        title: 'One',
        cue: '1',
        cells: [
          { number: 1, name: 'Pia', own: true },
          { number: 2, name: 'Eva' },
        ],
      },
      { event_id: 's2', title: 'Two', cue: '2', cells: [{ number: 1, name: 'Cia', own: true }] }, // another player on the piano; Eva's mic goes idle
      { event_id: 's3', title: 'Three', cue: '3', cells: [{ number: 2, name: 'Anna / Bo' }] }, // idle before: pickup
      { event_id: 's4', title: 'Four', cue: '4', cells: [{ number: 2, name: 'Anna' }] }, // Bo leaves
      { event_id: 's5', title: 'Five', cue: '5', cells: [{ number: 2, name: 'Anna / Cia' }] }, // Cia joins
      { event_id: 's6', title: 'Six', cue: '6', cells: [{ number: 2, name: 'Cia / Dan' }] }, // Anna -> Dan
    ],
  });
  const at = (row: number, cell: number) => m.rows[row].cells[cell];
  expect(at(0, 0)).toMatchObject({ changed: false, own: true }); // own mic in row 1: not flagged
  expect(at(0, 1)).toMatchObject({ changed: true, from: '' }); // first row pickup
  expect(at(1, 0).changed).toBe(false); // other player on an own mic
  expect(at(2, 1)).toMatchObject({ changed: true, from: '' });
  expect(at(3, 1).changed).toBe(false);
  expect(at(4, 1)).toMatchObject({ changed: true, from: '' });
  expect(at(5, 1)).toMatchObject({ changed: true, from: 'Anna' });
  expect(m.switches).toBe(4);
});

test('an empty or missing overview gives an empty matrix', () => {
  expect(buildMatrix(undefined)).toEqual({ mics: [], rows: [], switches: 0 });
});

test('the crew-shaped view carries the same cells with their mic labels', () => {
  const crew = toCrewShape(overview, 'Main', 'list-1');
  expect(crew.list_name).toBe('Main');
  expect(crew.list_id).toBe('list-1'); // matches the list's live meters (issue #342)
  expect(crew.songs[1].mics).toEqual([
    { number: 1, label: 'Mic 1', name: 'Bo', plays_only: false },
    { number: 2, label: 'Mic 2', name: 'Cia', plays_only: true },
  ]);
  expect(crew.mics).toHaveLength(2);
});
