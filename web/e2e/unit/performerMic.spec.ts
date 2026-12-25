import { test, expect } from '@playwright/test';
import { liveMic, liveMicLabels, micName, personKey, songMics, tiedLists } from '../../src/utils/performerMic';
import { CHOIR_STEP_M, choirLayout, choirLook, choirRisers, choirSize, choirSpots } from '../../src/utils/choir';

// A Performer tied to a person in the mic plan: their mic per song (inspector) and in the running
// song (plot badge and 3D name tag, "Anna · Mic 3"). The plan shapes are the read model's
// (api micplan/service.py: overview from the accepted plan, live from Link's report).

const plan = {
  overview: {
    source: 'accepted',
    mics: [
      { number: 3, label: 'Mic 3' },
      { number: 4, label: '' },
    ],
    songs: [
      { event_id: 's1', title: 'One', cue: '1', cells: [{ number: 3, name: 'Anna' }, { number: 4, name: 'Bo' }] },
      { event_id: 's2', title: 'Two', cue: '2', cells: [{ number: 4, name: 'anna  ' }] },
      { event_id: 's3', title: 'Three', cue: '3', cells: [{ number: 3, name: 'Bo, Cia' }] },
    ],
  },
  live: { event_id: 's1', title: 'One', in_plan: true, mics: [{ number: 3, label: 'Mic 3', name: 'Anna' }] },
};

test('a person is matched like the server does and mics are named by their label', () => {
  expect(personKey('  Anna   Lind ')).toBe('anna lind');
  expect(micName({ number: 3, label: 'Mic 3' })).toBe('Mic 3');
  expect(micName({ number: 4, label: '' })).toBe('Ch 4');
});

test('the mic per song follows a person who changes mic, and a shared mic counts for each', () => {
  expect(songMics(plan, 'anna').map((s) => s.mics)).toEqual([['Mic 3'], ['Ch 4'], []]);
  expect(songMics(plan, 'cia').map((s) => s.mics)).toEqual([[], [], ['Mic 3']]);
  // a suggestion is nobody's mic yet
  expect(songMics({ ...plan, overview: { ...plan.overview, source: 'proposal' } }, 'anna')).toEqual([]);
});

test('the running song gives a tied performer its mic as a label, keeping a typed name', () => {
  expect(liveMic(plan, 'anna')?.name).toBe('Mic 3');
  expect(liveMic(plan, 'bo')).toBeNull();
  expect(liveMic({ ...plan, live: { ...plan.live, event_id: null } }, 'anna')).toBeNull();
  const devices = [
    { id: 'p1', kind: 'plot_element', name: 'Anna (lead)', attributes: { element_type: 'performer', label: 'Anna (lead)', micplan_person: { list_id: 'L1', key: 'anna', name: 'Anna' } } },
    { id: 'p2', kind: 'plot_element', name: 'Bo', attributes: { element_type: 'performer', label: 'Bo', micplan_person: { list_id: 'L1', key: 'bo', name: 'Bo' } } },
    { id: 'p3', kind: 'plot_element', name: 'Free', attributes: { element_type: 'performer', label: 'Free' } },
    { id: 'p4', kind: 'plot_element', name: 'X', attributes: { element_type: 'performer', micplan_person: { list_id: 'L2', key: 'x' } } },
  ];
  expect([...liveMicLabels(devices, { L1: plan })]).toEqual([['p1', 'Anna (lead) · Mic 3']]);
  expect(tiedLists(devices)).toEqual(['L1', 'L2']);
});

// A choir is one item: its headcount and rows (with defaults and limits), where the singers stand
// inside the item's box, and looks that differ from singer to singer (utils/choir.js).
test('a choir item lays its singers out in rows inside its box', () => {
  expect(choirSize({ attributes: {} })).toEqual({ count: 12, rows: 2, steps: true });
  expect(choirSize({ attributes: { choir_count: 500, choir_rows: 0 } })).toEqual({ count: 80, rows: 2, steps: true });
  expect(choirSize({ attributes: { choir_count: 2, choir_rows: 5 } })).toEqual({ count: 2, rows: 2, steps: true });
  // one row needs no steps; the item can say the choir stands on the floor
  expect(choirSize({ attributes: { choir_rows: 1 } }).steps).toBe(false);
  expect(choirSize({ attributes: { choir_steps: false } }).steps).toBe(false);

  const spots = choirSpots(11, 3, 3.6, 1.4);
  expect(spots).toHaveLength(11);
  // shared out evenly, the front rows taking the extra one
  expect([0, 1, 2].map((r) => spots.filter((s) => s.row === r).length)).toEqual([4, 4, 3]);
  // the front row is at the front (+z), every singer is inside the box
  expect(spots.find((s) => s.row === 0)!.z).toBeGreaterThan(spots.find((s) => s.row === 2)!.z);
  for (const s of spots) {
    expect(Math.abs(s.x)).toBeLessThanOrEqual(1.8);
    expect(Math.abs(s.z)).toBeLessThanOrEqual(0.7);
  }
  // rows of the same length are offset, so the back row is not hidden behind the front one
  const even = choirSpots(8, 2, 3.6, 1.4);
  expect(even.filter((s) => s.row === 0).map((s) => s.x)).not.toEqual(even.filter((s) => s.row === 1).map((s) => s.x));
  // a single singer stands in the middle
  expect(choirSpots(1, 1, 3, 1)).toEqual([{ x: 0, y: 0, z: 0, row: 0 }]);
  // on steps each row stands a step above the one in front, on a step under its feet
  const stepped = choirSpots(11, 3, 3.6, 1.4, { steps: true });
  expect([0, 1, 2].map((r) => stepped.find((s) => s.row === r)!.y)).toEqual([0, CHOIR_STEP_M, 2 * CHOIR_STEP_M]);
  expect(spots.every((s) => s.y === 0)).toBe(true);
  const risers = choirRisers(3, 3.6, 1.4);
  expect(risers.map((r) => r.height)).toEqual([CHOIR_STEP_M, 2 * CHOIR_STEP_M]);
  for (const [i, r] of risers.entries()) {
    const singers = stepped.filter((s) => s.row === i + 1);
    expect(singers.every((s) => Math.abs(s.z - r.z) <= r.depth / 2 && Math.abs(s.x) <= r.width / 2)).toBe(true);
    expect(Math.abs(r.z) + r.depth / 2).toBeLessThanOrEqual(0.7 + 1e-9); // inside the item's box
  }
  expect(choirRisers(1, 3, 1)).toEqual([]);

  // a new choir is sized for its headcount: about 12 a row, 55 cm a singer
  expect(choirLayout(10)).toEqual({ rows: 2, width: 315, depth: 140 });
  expect(choirLayout(40)).toMatchObject({ rows: 4 });
  expect(choirLayout(3)).toMatchObject({ rows: 1 });

  // a uniform choir, but not twelve copies of one person
  const looks = Array.from({ length: 12 }, (_, i) => choirLook(i));
  expect(new Set(looks.map((l) => l.shirt)).size).toBe(1);
  expect(new Set(looks.map((l) => `${l.skin}/${l.hair_style}/${l.hair_colour}`)).size).toBeGreaterThan(6);
});
