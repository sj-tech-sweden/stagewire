import { test, expect } from '@playwright/test';
import { micPlanWindow } from '../../src/utils/displayMicPlan';

// Which songs the display mic plan card lists: running song + the ones after it, limits composed.
const songs = ['a', 'b', 'c', 'd', 'e'].map((id) => ({ id }));
const ids = (list: { id: string }[]) => list.map((s) => s.id).join('');

test('max_songs windows from the running song with follow on; earlier songs are dropped', () => {
  expect(ids(micPlanWindow(songs, 2, { follow: true, maxSongs: 2 }))).toBe('cd');
  expect(ids(micPlanWindow(songs, 3, { follow: true, maxSongs: 10 }))).toBe('de'); // list ends first
  // nothing running: counted from the first song
  expect(ids(micPlanWindow(songs, -1, { follow: true, maxSongs: 3 }))).toBe('abc');
});

test('follow on without a limit lists everything; follow off ignores max_songs', () => {
  expect(ids(micPlanWindow(songs, 2, { follow: true }))).toBe('abcde');
  expect(ids(micPlanWindow(songs, 2, { follow: true, maxSongs: null }))).toBe('abcde');
  expect(ids(micPlanWindow(songs, 2, { follow: false, maxSongs: 1 }))).toBe('abcde');
});

test('scope current_next and max_songs compose: the smaller wins; scope alone ignores follow', () => {
  expect(ids(micPlanWindow(songs, 1, { scope: 'current_next', follow: true, maxSongs: 4 }))).toBe('bc');
  expect(ids(micPlanWindow(songs, 1, { scope: 'current_next', follow: true, maxSongs: 1 }))).toBe('b');
  expect(ids(micPlanWindow(songs, 1, { scope: 'current_next', follow: false, maxSongs: 1 }))).toBe('bc');
  expect(ids(micPlanWindow(songs, -1, { scope: 'current_next' }))).toBe('ab');
});
