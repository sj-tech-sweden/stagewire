import { test, expect } from '@playwright/test';
import {
  FREQ_MAX,
  FREQ_MIN,
  compressorOutDb,
  eqCurve,
  eqResponseDb,
  faderFromPosition,
  faderToPosition,
  freqToX,
  fromFraction,
  gainToY,
  gateOutDb,
  knobAngle,
  niceNumber,
  peakingResponseDb,
  prefersLog,
  snap,
  toFraction,
  transferCurve,
  xToFreq,
  yToGain,
} from '../src/utils/mixerGraphs.js';

// Pure maths behind the preset editor's graphics: no page, no server needed (CI runs these with the
// other Playwright specs, as the web app has no separate unit-test runner).

test.describe('axes', () => {
  test('the frequency axis is logarithmic from 20 Hz to 20 kHz and round-trips', () => {
    expect(freqToX(FREQ_MIN, 600)).toBeCloseTo(0, 6);
    expect(freqToX(FREQ_MAX, 600)).toBeCloseTo(600, 6);
    // 200 Hz is exactly one third of the way (a decade of the three)
    expect(freqToX(200, 600)).toBeCloseTo(200, 6);
    for (const f of [20, 63, 250, 1000, 4800, 20000]) {
      expect(xToFreq(freqToX(f, 600), 600)).toBeCloseTo(f, 6);
    }
    // outside the range is held at the edge, never off the graph
    expect(freqToX(5, 600)).toBe(0);
    expect(xToFreq(-50, 600)).toBeCloseTo(FREQ_MIN, 6);
    expect(xToFreq(9999, 600)).toBeCloseTo(FREQ_MAX, 6);
  });

  test('the gain axis puts the top value at the top and round-trips', () => {
    expect(gainToY(15, 200, -15, 15)).toBe(0);
    expect(gainToY(-15, 200, -15, 15)).toBe(200);
    expect(gainToY(0, 200, -15, 15)).toBe(100);
    expect(gainToY(99, 200, -15, 15)).toBe(0); // clipped, not off the graph
    expect(yToGain(gainToY(4.5, 200, -15, 15), 200, -15, 15)).toBeCloseTo(4.5, 9);
  });
});

test.describe('parametric EQ curve', () => {
  test('a band reaches its gain at its centre and does nothing far from it', () => {
    expect(peakingResponseDb(1000, 1000, 6, 1)).toBeCloseTo(6, 1);
    expect(peakingResponseDb(1000, 1000, -9, 2)).toBeCloseTo(-9, 1);
    expect(Math.abs(peakingResponseDb(20, 4000, 12, 1))).toBeLessThan(0.5);
    expect(Math.abs(peakingResponseDb(20000, 100, 12, 1))).toBeLessThan(0.5);
    expect(peakingResponseDb(500, 1000, 0, 1)).toBe(0); // 0 dB is flat everywhere
  });

  test('a higher Q is narrower', () => {
    const wide = peakingResponseDb(2000, 1000, 9, 0.7);
    const narrow = peakingResponseDb(2000, 1000, 9, 6);
    expect(narrow).toBeLessThan(wide);
    expect(narrow).toBeGreaterThanOrEqual(0);
  });

  test('bands add up, and a boost and an equal cut at one place cancel', () => {
    const a = { freq: 200, gain: 4, q: 1 };
    const b = { freq: 3000, gain: -3, q: 1.5 };
    for (const f of [60, 200, 900, 3000, 12000]) {
      expect(eqResponseDb(f, [a, b])).toBeCloseTo(
        peakingResponseDb(f, a.freq, a.gain, a.q) + peakingResponseDb(f, b.freq, b.gain, b.q),
        9,
      );
    }
    for (const f of [100, 1000, 10000]) {
      expect(
        eqResponseDb(f, [
          { freq: 1000, gain: 6, q: 1 },
          { freq: 1000, gain: -6, q: 1 },
        ]),
      ).toBeCloseTo(0, 6);
    }
  });

  test('the drawn curve covers the whole axis in rising frequency order', () => {
    const curve = eqCurve([{ freq: 1000, gain: 6, q: 1 }], 120);
    expect(curve).toHaveLength(120);
    expect(curve[0].freq).toBeCloseTo(FREQ_MIN, 6);
    expect(curve.at(-1)!.freq).toBeCloseTo(FREQ_MAX, 6);
    expect(curve.every((p, i) => i === 0 || p.freq > curve[i - 1].freq)).toBe(true);
    expect(Math.max(...curve.map((p) => p.db))).toBeCloseTo(6, 0);
  });
});

test.describe('dynamics curves', () => {
  const comp = { thr: -20, ratio: 4, knee: 0, makeup: 0 };

  test('a compressor is transparent below the threshold and slopes 1/ratio above it', () => {
    expect(compressorOutDb(-40, comp)).toBe(-40);
    expect(compressorOutDb(-20, comp)).toBe(-20);
    expect(compressorOutDb(0, comp)).toBeCloseTo(-20 + 20 / 4, 9); // 20 dB over -> 5 dB over
    expect(compressorOutDb(-5, { ...comp, ratio: 1 })).toBe(-5); // ratio 1 does nothing
  });

  test('makeup gain lifts the whole curve', () => {
    expect(compressorOutDb(-40, { ...comp, makeup: 6 })).toBe(-34);
    // 20 dB over a 4:1 threshold is 5 dB over, so -20 + 5 = -15, then +6 dB of makeup
    expect(compressorOutDb(0, { ...comp, makeup: 6 })).toBeCloseTo(-9, 9);
  });

  test('a soft knee joins the two lines without a jump', () => {
    const soft = { ...comp, knee: 12 };
    // starts where the unity line ends and ends where the hard-knee line takes over
    expect(compressorOutDb(-26, soft)).toBeCloseTo(-26, 9);
    expect(compressorOutDb(-14, soft)).toBeCloseTo(compressorOutDb(-14, comp), 9);
    // in between it is gentler than a hard knee, never more than 0 dB above the hard knee's input
    const mid = compressorOutDb(-20, soft);
    expect(mid).toBeLessThan(-20);
    expect(mid).toBeGreaterThan(-26);
  });

  test('a gate passes signal above the threshold and attenuates by the range below it', () => {
    const gate = { thr: -40, range: 30 };
    expect(gateOutDb(-10, gate)).toBe(-10);
    expect(gateOutDb(-40, gate)).toBe(-40);
    expect(gateOutDb(-50, gate)).toBe(-80);
    expect(gateOutDb(-50, { thr: -40, range: 0 })).toBe(-50);
  });

  test('the transfer curve samples the whole input range', () => {
    const curve = transferCurve((x) => x, -60, 0, 50);
    expect(curve).toHaveLength(50);
    expect(curve[0].input).toBe(-60);
    expect(curve.at(-1)!.input).toBe(0);
  });
});

test.describe('knobs', () => {
  test('snap keeps the step, the range and no floating-point noise', () => {
    expect(snap(0.34, { min: 0, max: 1, step: 0.1 })).toBe(0.3);
    expect(snap(-72.04, { min: -72, max: 18, step: 0.1 })).toBe(-72);
    expect(snap(99, { min: -72, max: 18, step: 0.1 })).toBe(18);
    expect(snap(4.4, { min: 1, max: 20, step: 0.5 })).toBe(4.5);
    expect(snap(7.3, { min: 0, max: 10, step: 0 })).toBe(7.3);
  });

  test('a linear and a logarithmic range round-trip through the 0..1 position', () => {
    const linear = { min: -60, max: 0 };
    const log = { min: 0.03, max: 300, log: true };
    for (const v of [-60, -30, -1, 0]) {
      expect(fromFraction(toFraction(v, linear), linear)).toBeCloseTo(v, 9);
    }
    for (const v of [0.03, 1, 50, 300]) {
      expect(fromFraction(toFraction(v, log), log)).toBeCloseTo(v, 6);
    }
    // halfway on a log knob is the geometric middle, not the arithmetic one
    expect(fromFraction(0.5, log)).toBeCloseTo(Math.sqrt(0.03 * 300), 6);
  });

  test('wide positive ranges (attack, release, frequency) get a log scale, others do not', () => {
    expect(prefersLog({ min: 0.03, max: 300 })).toBe(true);
    expect(prefersLog({ min: 20, max: 20000 })).toBe(true);
    expect(prefersLog({ min: -72, max: 18 })).toBe(false); // dB: linear
    expect(prefersLog({ min: 1, max: 20 })).toBe(false);
  });

  test('the dial sweeps 270 degrees', () => {
    expect(knobAngle(0)).toBe(-135);
    expect(knobAngle(0.5)).toBe(0);
    expect(knobAngle(1)).toBe(135);
  });
});

test.describe('console fader taper', () => {
  const range = { min: -90, max: 10 };

  test('the cap spans the whole travel, with unity three quarters of the way up', () => {
    expect(faderToPosition(-90, range)).toBe(0);
    expect(faderToPosition(10, range)).toBe(1);
    expect(faderToPosition(0, range)).toBeCloseTo(0.75, 9);
    expect(faderFromPosition(0, range)).toBe(-90);
    expect(faderFromPosition(1, range)).toBe(10);
  });

  test('it is not linear in dB: the working range around 0 dB gets most of the travel', () => {
    // a linear fader would put -20 dB at 70% of the way up; a console puts it at 40%
    expect(faderToPosition(-20, range)).toBeCloseTo(0.4, 9);
    // the bottom 22% of the travel covers 50 dB (-40 down to -90), the top 25% only 10 dB
    expect(faderToPosition(-40, range)).toBeCloseTo(0.22, 9);
    expect(faderToPosition(10, range) - faderToPosition(0, range)).toBeCloseTo(0.25, 9);
  });

  test('position and level are exact inverses and the taper only ever rises', () => {
    let last = -1;
    for (let db = -90; db <= 10; db += 2.5) {
      const p = faderToPosition(db, range);
      expect(p).toBeGreaterThanOrEqual(last);
      last = p;
      expect(faderFromPosition(p, range)).toBeCloseTo(db, 6);
    }
  });

  test('a level outside the range is held at the end, and an unusual range stays linear', () => {
    expect(faderToPosition(50, range)).toBe(1);
    expect(faderToPosition(-500, range)).toBe(0);
    const odd = { min: -40, max: 20 };
    expect(faderToPosition(-10, odd)).toBeCloseTo(0.5, 9);
    expect(faderFromPosition(0.5, odd)).toBeCloseTo(-10, 9);
  });
});

test('niceNumber rounds for reading and leaves non-numbers alone', () => {
  expect(niceNumber(0.12098537624)).toBe(0.12);
  expect(niceNumber(0.01234)).toBe(0.012);
  expect(niceNumber(1.8333333)).toBe(1.83);
  expect(niceNumber(50.319)).toBe(50.3);
  expect(niceNumber(1234.56)).toBe(1235);
  expect(niceNumber(-23)).toBe(-23);
  expect(niceNumber(0.001)).toBe(0.001);
  expect(niceNumber('x')).toBe('x');
});
