import { test, expect } from '@playwright/test';
import { liveMic, liveMicLabels, micName, personKey, songMics, tiedLists } from '../../src/utils/performerMic';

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
