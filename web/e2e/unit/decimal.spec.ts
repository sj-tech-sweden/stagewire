import { test, expect } from '@playwright/test';
import { parseDecimal, positiveDecimal } from '../../src/utils/decimal';

// Mirrors api/tests/test_device_specs.py::test_parse_decimal_accepts_point_and_comma: the two
// parsers must agree, since the catalog import (here) and the backfill (server) read the same data.
test('parseDecimal reads a point or a comma as the decimal mark', () => {
  const cases: [unknown, number | null][] = [
    ['45.5', 45.5],
    ['45,5', 45.5],
    ['1.234,5', 1234.5],
    ['1,234.5', 1234.5],
    ['1.234.567', 1234567],
    ['1 234,5', 1234.5],
    ['45,5 cm', 45.5],
    ['-3,5', -3.5],
    [12, 12],
    ['', null],
    ['abc', null],
    [null, null],
    [NaN, null],
  ];
  for (const [input, expected] of cases) expect(parseDecimal(input), String(input)).toBe(expected);
});

test('positiveDecimal treats zero and junk as unknown', () => {
  expect(positiveDecimal('0,00')).toBeNull();
  expect(positiveDecimal('0.000')).toBeNull();
  expect(positiveDecimal('120,5')).toBe(120.5);
});
