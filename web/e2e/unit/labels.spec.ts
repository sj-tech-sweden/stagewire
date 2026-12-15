import { test, expect } from '@playwright/test';
import { LINK_LIFETIMES, defaultPicks, labelDeviceId, sortBoxes } from '../../src/utils/labels';

// The stagebox labels dialog's box list (issue #335). The labels are drawn on the server
// (api/tests/test_labels.py).

const boxes = [
  { id: 'mic', name: 'Mic Kick', used: 1, sockets: 1 },
  { id: 'spare', name: 'AB168', used: 0, sockets: 24 },
  { id: 'box', name: 'AR2412', used: 5, sockets: 48 },
];

test('boxes in use come first, then by name', () => {
  expect(sortBoxes(boxes).map((b) => b.id)).toEqual(['box', 'mic', 'spare']);
  expect(sortBoxes(undefined)).toEqual([]);
});

test('only multi-socket boxes in use are picked by default', () => {
  expect([...defaultPicks(boxes)]).toEqual(['box']);
});

test('the QR link lifetimes are the share link minutes, server default first', () => {
  expect(LINK_LIFETIMES[0]).toBeNull();
  expect(LINK_LIFETIMES).toContain(0);
});

test('a scanned box label names its box only for the crew view of its own job', () => {
  const link = 'https://stagewire.example/jobs/j1/view?token=abc&device=box1';
  expect(labelDeviceId(link, 'j1')).toBe('box1');
  expect(labelDeviceId(link, 'j2')).toBeNull();
  expect(labelDeviceId('https://stagewire.example/jobs/j1/view?token=abc', 'j1')).toBeNull();
  expect(labelDeviceId('ASSET-123', 'j1')).toBeNull();
  expect(labelDeviceId('', 'j1')).toBeNull();
});
