import { test, expect } from '@playwright/test';
import { levelAt, levelColor, pressureAt, pressureColor, pressurePixels } from '../../src/utils/acoustics';

test('a level is red short of the target, green at and above it, transparent when unreached', () => {
  const target = 95;
  expect(levelColor(null, target)[3]).toBe(0);
  const [r1, g1] = levelColor(80, target); // 15 dB short
  expect(r1).toBeGreaterThan(g1);
  const [r2, g2] = levelColor(95, target); // exactly the target
  expect(g2).toBeGreaterThan(r2);
  // the colour only depends on how far from the target the level is
  expect(levelColor(85, 95)).toEqual(levelColor(105, 115));
  // more than 6 dB over is a deeper green than just reaching it
  expect(levelColor(110, target)).not.toEqual(levelColor(96, target));
});

test('levelAt reads the cell under a point and reports where that cell is', () => {
  const data = { cols: 2, rows: 2, cell_cm: 50, levels: [[90, 96], [100, null]] };
  expect(levelAt(data, 10, 10)).toMatchObject({ db: 90, col: 0, row: 0, x_cm: 25, y_cm: 25 });
  expect(levelAt(data, 60, 60)).toMatchObject({ db: null, col: 1, row: 1, x_cm: 75, y_cm: 75 });
  // outside the venue grid there is no level to read
  expect(levelAt(data, -1, 0)).toBeNull();
  expect(levelAt(data, 100, 10)).toBeNull();
  expect(levelAt(null, 0, 0)).toBeNull();
});

test('pressureAt reads the same venue cell as levelAt, for the standing-wave overlay', () => {
  const data = { cols: 2, rows: 2, cell_cm: 50, pressure: [[0, 0.5], [1, 0.25]] };
  expect(pressureAt(data, 10, 10)).toMatchObject({ value: 0, col: 0, row: 0, x_cm: 25, y_cm: 25 });
  expect(pressureAt(data, 60, 60)).toMatchObject({ value: 0.25, col: 1, row: 1 });
  expect(pressureAt(data, 100, 10)).toBeNull();
  expect(pressureAt(null, 0, 0)).toBeNull();
});

test('the mode pressure map is one translucent pixel per grid cell', () => {
  const px = pressurePixels({ cols: 2, rows: 2, cell_cm: 50, pressure: [[0, 1], [1, 0]] });
  expect(px.length).toBe(16); // 2 x 2 cells x RGBA
  // pixel (0,0) is a node (blue), pixel (1,0) an antinode (red); both translucent
  expect(px[2]).toBeGreaterThan(px[0]);
  expect(px[4]).toBeGreaterThan(px[6]);
  expect(px[3]).toBeGreaterThan(0);
  expect(px[3]).toBeLessThan(255);
  expect(px[3]).toBe(px[7]);
});

test('mode pressure goes from blue at a node to red at an antinode and is clamped', () => {
  const [rn, , bn] = pressureColor(0);
  const [ra, , ba] = pressureColor(1);
  expect(bn).toBeGreaterThan(rn);
  expect(ra).toBeGreaterThan(ba);
  expect(pressureColor(-2)).toEqual(pressureColor(0));
  expect(pressureColor(7)).toEqual(pressureColor(1));
});

test('a cell off the level (null) is left transparent in the mode overlay', () => {
  const px = pressurePixels({ cols: 2, rows: 1, cell_cm: 50, pressure: [[null, 1]] });
  expect(Array.from(px.slice(0, 4))).toEqual([0, 0, 0, 0]);
  expect(px[7]).toBe(110);
});
