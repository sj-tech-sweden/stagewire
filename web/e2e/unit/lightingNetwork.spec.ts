import { test, expect } from '@playwright/test';
import {
  artnetLabel,
  fixtureNotes,
  patchLabel,
  sourceLabel,
} from '../../src/utils/lightingNetwork';

test('lighting network labels: patch ranges, senders and Art-Net Net:Sub:Uni', () => {
  expect(patchLabel({ universe: 1, address: 101, footprint: 16, last: 116 })).toBe('1/101-116');
  expect(patchLabel({ universe: 2, address: 5, footprint: 1 })).toBe('2/5');
  expect(sourceLabel({ protocol: 'sacn', name: 'MA3', ip: '10.0.0.9', priority: 100, fps: 43.6 })).toBe(
    'MA3 10.0.0.9 · sACN prio 100 · 44 fps',
  );
  expect(sourceLabel({ protocol: 'artnet', ip: '10.0.0.8', fps: 0, preview: true })).toBe(
    '10.0.0.8 · Art-Net · preview',
  );
  expect(artnetLabel(0)).toBe('0:0:0');
  expect(artnetLabel(0x123)).toBe('1:2:3');
  expect(artnetLabel(null)).toBe('');
});

test('fixture notes: past the slots first, quiet ones only on a heard universe', () => {
  const fixtures = [
    { id: 'a', beyond_slots: true, levels_seen: false },
    { id: 'b', beyond_slots: false, levels_seen: false },
    { id: 'c', beyond_slots: false, levels_seen: true },
  ];
  const heard = fixtureNotes({ status: 'short', fixtures });
  expect(heard.beyond.map((f) => f.id)).toEqual(['a']);
  expect(heard.quiet.map((f) => f.id)).toEqual(['b']);
  expect(fixtureNotes({ status: 'not_heard', fixtures })).toEqual({ beyond: [], quiet: [] });
});
