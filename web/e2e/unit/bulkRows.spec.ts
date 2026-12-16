import { test, expect } from '@playwright/test';
import { bulkFields, parseAlternate, togglePick } from '../../src/utils/bulkRows';

// The rename / set-column dialog's helpers (issue #334). The naming itself is the server's
// (api/tests/test_bulk_rows.py).

test('the settable columns follow the row kind', () => {
  expect(bulkFields('channel').map((f) => f.field)).toEqual([
    'instrument_group',
    'phantom_power',
    'stand',
    'device',
    'input_type',
    'color_code',
    'tap_point',
  ]);
  expect(bulkFields('bus').map((f) => f.field)).toEqual(['color_code', 'tap_point', 'connector']);
  expect(bulkFields('channel').find((f) => f.field === 'phantom_power')?.kind).toBe('bool');
  // the same pickers as one row of the table: a type list, the colour swatches, the stand and
  // mic / device pickers
  const kinds = Object.fromEntries(bulkFields('channel').map((f) => [f.field, f.kind]));
  expect(kinds).toMatchObject({ input_type: 'choice', color_code: 'colour', stand: 'stand', device: 'source' });
  expect(bulkFields('bus').find((f) => f.field === 'color_code')?.kind).toBe('colour');
});

test('an alternation is split on commas or slashes, blanks dropped', () => {
  expect(parseAlternate('L, R')).toEqual(['L', 'R']);
  expect(parseAlternate('L/R')).toEqual(['L', 'R']);
  expect(parseAlternate(' in , ,out ')).toEqual(['in', 'out']);
  expect(parseAlternate('')).toEqual([]);
  expect(parseAlternate(undefined)).toEqual([]);
});

test('picking a row toggles it in a new set', () => {
  const start = new Set(['a']);
  const added = togglePick(start, 'b');
  expect([...added]).toEqual(['a', 'b']);
  expect(added).not.toBe(start);
  expect([...togglePick(added, 'a')]).toEqual(['b']);
  expect([...start]).toEqual(['a']);
});
