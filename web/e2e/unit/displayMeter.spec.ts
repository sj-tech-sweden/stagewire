import { test, expect } from '@playwright/test';
import {
  LEVELS_STALE_MS,
  METER_SEGMENTS,
  PEAK_HOLD_MS,
  holdPeak,
  levelFor,
  segmentFor,
  segmentZone,
} from '../../src/utils/displayMeter';
import { lineChecks } from '../../src/utils/displayLive';

// The display meters (issue #341): segments, colour zones, peak hold and stale readings.
test('levels light segments from the floor to full scale', () => {
  expect(METER_SEGMENTS).toBe(13);
  expect(segmentFor(null)).toBe(-1);
  expect(segmentFor(-60)).toBe(-1); // silence
  expect(segmentFor(-59)).toBe(0);
  expect(segmentFor(-54)).toBe(0);
  expect(segmentFor(-53)).toBe(1);
  expect(segmentFor(0)).toBe(9);
  expect(segmentFor(18)).toBe(12);
  expect(segmentFor(24)).toBe(12); // above full scale stays on the top segment
  expect([0, 9, 10, 11, 12].map(segmentZone)).toEqual(['green', 'green', 'amber', 'amber', 'red']);
});

test('a louder peak replaces the held one, a quieter one only after the hold', () => {
  let held = holdPeak(null, -6, 1000);
  expect(held).toEqual({ db: -6, at: 1000 });
  held = holdPeak(held, -20, 1500);
  expect(held).toEqual({ db: -6, at: 1000 });
  held = holdPeak(held, -3, 1600);
  expect(held).toEqual({ db: -3, at: 1600 });
  held = holdPeak(held, -20, 1600 + PEAK_HOLD_MS + 1);
  expect(held).toEqual({ db: -20, at: 1600 + PEAK_HOLD_MS + 1 });
  // no reading keeps the marker for the rest of its hold, then drops it
  expect(holdPeak({ db: -3, at: 0 }, null, PEAK_HOLD_MS)).toEqual({ db: -3, at: 0 });
  expect(holdPeak({ db: -3, at: 0 }, null, PEAK_HOLD_MS + 1)).toBeNull();
});

test('a missing, old or empty reading is stale, never silence', () => {
  const section = {
    received_at: 10_000,
    channels: [
      { number: 1, level: -12, peak: -6 },
      { number: 2, level: null, peak: null },
      { number: 3, level: -60 },
    ],
  };
  expect(levelFor(section, 1, 10_500)).toEqual({ level: -12, peak: -6, stale: false });
  expect(levelFor(section, 2, 10_500).stale).toBe(true);
  expect(levelFor(section, 3, 10_500)).toEqual({ level: -60, peak: -60, stale: false });
  expect(levelFor(section, 4, 10_500).stale).toBe(true);
  expect(levelFor(section, 1, 10_000 + LEVELS_STALE_MS + 1).stale).toBe(true);
  expect(levelFor(null, 1, 10_500).stale).toBe(true);
  // the screen's own arrival time wins over the server's clock (a venue screen can be seconds off)
  const skewed = { ...section, received_at: 0, arrived_at: 10_000 };
  expect(levelFor(skewed, 1, 10_500).stale).toBe(false);
});

// The screens' line-check section holds every running check of the job by list, so a check on
// one list never hides another's; a section cached in the older one-list shape is still read.
test('line checks are read per list, and nothing shows when none runs', () => {
  const a = { list_id: 'A', running: true, seen: { 1: 1 } };
  const b = { list_id: 'B', running: true, seen: {} };
  expect(lineChecks({ running: true, checks: { A: a, B: b } })).toEqual({ A: a, B: b });
  expect(lineChecks({ running: false, checks: {} })).toBeNull();
  expect(lineChecks({ running: true, checks: {} })).toBeNull();
  expect(lineChecks(null)).toBeNull();
  expect(lineChecks(a)).toEqual({ A: a });
});
