import { test, expect } from '@playwright/test';
import {
  LINK_LIFETIMES,
  continuousMedia,
  defaultPicks,
  labelDeviceId,
  rasterOffset,
  sortBoxes,
} from '../../src/utils/labels';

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

test('a direct print uses the plain continuous DK roll and centres the label on the head', () => {
  // entries as the printer library's media table has them (@thermal-label/brother-ql-core)
  const MEDIA = {
    251: { type: 'continuous', tapeSystem: 'dk', widthMm: 62, skus: ['DK-22251'], palette: [{}, {}] },
    259: { type: 'continuous', tapeSystem: 'dk', widthMm: 62, skus: ['DK-22205'] },
    258: { type: 'continuous', tapeSystem: 'dk', widthMm: 29, skus: ['DK-22210'] },
    271: { type: 'die-cut', tapeSystem: 'dk', widthMm: 29, skus: ['DK-11201'] },
  };
  expect(continuousMedia(62, MEDIA)?.skus).toEqual(['DK-22205']); // not the red/black DK-22251
  expect(continuousMedia(29, MEDIA)?.skus).toEqual(['DK-22210']);
  expect(continuousMedia(50, MEDIA)).toBeNull();
  // a 62 mm page at 300 dpi is 732 px; the head prints 696: 18 px of each edge fall away
  expect(rasterOffset(732, 696)).toBe(-18);
  expect(rasterOffset(306, 306)).toBe(0);
});
