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

test('flags a mic that changes person, not the first row or a mic that goes idle', () => {
  const m = buildMatrix(overview);
  const flat = m.rows.map((r) => r.cells.map((c) => [c.name, c.changed, c.from]));
  expect(flat[0]).toEqual([
    ['Anna', false, ''],
    ['', false, ''],
  ]); // the first row is never a change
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
  expect(m.switches).toBe(3);
  expect(m.rows[1].cells[1].playsOnly).toBe(true);
  expect(m.rows[2].occupied.map((c) => c.name)).toEqual(['Bo']);
});

test('an empty or missing overview gives an empty matrix', () => {
  expect(buildMatrix(undefined)).toEqual({ mics: [], rows: [], switches: 0 });
});

test('the crew-shaped view carries the same cells with their mic labels', () => {
  const crew = toCrewShape(overview, 'Main');
  expect(crew.list_name).toBe('Main');
  expect(crew.songs[1].mics).toEqual([
    { number: 1, label: 'Mic 1', name: 'Bo', plays_only: false },
    { number: 2, label: 'Mic 2', name: 'Cia', plays_only: true },
  ]);
  expect(crew.mics).toHaveLength(2);
});
