import { test, expect } from '@playwright/test';
import { computeWidths, isVisible, withDefaults } from '@sj-tech-sweden/ui/vue/columns.js';
import { CHANNEL_COLUMNS, storageKey } from '../../src/utils/columnLayout';

// How a layout is worked out and saved is tested in the shared package. This is about the channel list's
// own columns and where each table keeps its layout.
const columns = CHANNEL_COLUMNS.map(withDefaults);
const shown = columns.filter((c) => c.defaultVisible);
const min = (name: string) => columns.find((c) => c.name === name)!.min;

test('in the channel list the name gets the most of the space that is left', () => {
  const widths = computeWidths(shown, {}, 1600);
  expect([widths.number, widths.phantom_power, widths.stereo, widths.stand_type, widths.chain, widths.actions]).toEqual([64, 64, 72, 170, 96, 96]);
  expect(widths.name).toBeGreaterThan(widths.device);
  expect(widths.device).toBeGreaterThan(widths.notes);
});

test('a short channel name fits on a normal desktop width, and when space is tight the table gets wider instead', () => {
  expect(computeWidths(shown, {}, 1500).name).toBeGreaterThanOrEqual(150);
  const widths = computeWidths(shown, {}, 700);
  expect(widths.name).toBe(min('name'));
  expect(Object.values(widths as Record<string, number>).reduce((a, b) => a + b, 0)).toBeGreaterThan(700);
});

test('number, name and the row buttons can never be hidden', () => {
  const nothing = { known: columns.map((c) => c.name), visible: [], widths: {} };
  expect(columns.filter((c) => isVisible(c, nothing)).map((c) => c.name)).toEqual(['number', 'name', 'actions']);
});

test('instrument group and performer start hidden; colour is visible for Mixing Station sync', () => {
  expect(columns.filter((c) => !c.defaultVisible).map((c) => c.name)).toEqual(['instrument_group', 'performer_name']);
  expect(shown.map((c) => c.name)).toContain('color_code');
});

test('every table has its own storage key and the channel list keeps the one it always had', () => {
  expect(storageKey(7, 'channels')).toBe('sw_channel_cols_v1_7'); // existing saved layouts keep working
  expect(storageKey(7, 'gear')).toBe('sw_table_gear_v1_7');
  expect(storageKey(null, 'lights')).toBe('sw_table_lights_v1_anon');
  expect(storageKey(8, 'gear')).not.toBe(storageKey(7, 'gear')); // per user
});
