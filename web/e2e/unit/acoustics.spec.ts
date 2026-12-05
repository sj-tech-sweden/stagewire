import { test, expect } from '@playwright/test';
import { levelColor, pressureColor } from '../../src/utils/acoustics';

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

test('mode pressure goes from blue at a node to red at an antinode and is clamped', () => {
  const [rn, , bn] = pressureColor(0);
  const [ra, , ba] = pressureColor(1);
  expect(bn).toBeGreaterThan(rn);
  expect(ra).toBeGreaterThan(ba);
  expect(pressureColor(-2)).toEqual(pressureColor(0));
  expect(pressureColor(7)).toEqual(pressureColor(1));
});
