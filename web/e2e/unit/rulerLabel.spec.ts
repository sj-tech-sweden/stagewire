import { test, expect } from '@playwright/test';
import { rulerLabel } from '../../src/utils/plotMeasure';

// The plot ruler always names its unit (review 2026-12-23: desktop showed bare centimetres).
test('ruler labels are metres with the unit at every zoom step', () => {
  expect([0, 50, 100, 150, 1000, 25, -50].map(rulerLabel)).toEqual([
    '0m',
    '0.5m',
    '1m',
    '1.5m',
    '10m',
    '0.25m',
    '-0.5m',
  ]);
});
