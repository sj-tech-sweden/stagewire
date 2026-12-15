import { test, expect } from '@playwright/test';
import { badgeText, elementChannelInfo, listLines, numberRanges, showsList } from '../../src/utils/channelBadge';

// The channel badge and the list under a plot item (issue #325). The same cases as the API's
// tests/test_channel_badge.py, so the canvas and the printed plot say the same thing.

test('numbers run into ranges and scatter into a list', () => {
  expect(numberRanges([1, 2, 3, 4, 5])).toBe('1–5');
  expect(numberRanges([9, 1, 4])).toBe('1, 4, 9');
  expect(numberRanges([5, 6, 1, 3, null, 3])).toBe('1, 3, 5–6');
  expect(numberRanges([1, 3, 5, 7, 9, 11])).toBe('1, 3, 5, …');
  expect(numberRanges([])).toBe('');
});

test('the badge names the main channel and the list keeps the item order', () => {
  const kit = ['Kick', 'Snare', 'Hi-Hat', 'OH L', 'OH R'].map((name, i) => ({ number: i + 1, name }));
  expect(badgeText(kit)).toBe('1–5 Kick');
  expect(badgeText([{ number: 4, name: 'Vox' }, { number: 1, name: 'Vox 2' }, { number: 9, name: 'Vox 3' }])).toBe('1, 4, 9 Vox');
  expect(badgeText([])).toBe('');
  expect(listLines([{ number: 4, name: 'Vox' }, { number: 1, name: 'Spare' }])).toEqual(['4 Vox', '1 Spare']);
});

test('the list is on by default from two channels unless set', () => {
  expect(showsList(undefined, 1)).toBe(false);
  expect(showsList(undefined, 2)).toBe(true);
  expect(showsList(false, 5)).toBe(false);
  expect(showsList(true, 1)).toBe(true);
});

test('each element gets its channels in its own order, with badge and list', () => {
  const ch = (id: string, n: number) => ({ id, kind: 'channel', name: id, attributes: { list_id: 'L', channel_number: n } });
  const devices = [
    { id: 'kit', kind: 'plot_element', attributes: { linked_channel_ids: ['c3', 'c1'] } },
    { id: 'vox', kind: 'plot_element', attributes: { linked_channel_ids: ['c9'], channel_list: true } },
    { id: 'riser', kind: 'plot_element', attributes: {} },
    ch('c1', 1),
    ch('c3', 3),
    ch('c9', 9),
  ];
  const info = elementChannelInfo(devices, []);
  expect(info.get('kit')).toEqual({
    channels: [{ id: 'c3', number: 3, name: 'c3' }, { id: 'c1', number: 1, name: 'c1' }],
    badge: '1, 3 c3',
    lines: ['3 c3', '1 c1'],
  });
  expect(info.get('vox')?.lines).toEqual(['9 c9']);
  expect(info.has('riser')).toBe(false);
});
