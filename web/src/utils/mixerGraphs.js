// Pure maths behind the preset editor's graphics: a parametric-EQ graph, knobs, and the static
// transfer curves of a compressor and a gate. No Vue, no DOM, so it can be tested on its own.
//
// The EQ curve is an approximation for the eye: every band is drawn as a peaking (bell) filter. The
// numbers the console stores stay the source of truth, and the editor shows them next to the graph.

export const FREQ_MIN = 20;
export const FREQ_MAX = 20000;
const SAMPLE_RATE = 48000;

export const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

// --- frequency / gain <-> pixels ------------------------------------------------------------

const LOG_SPAN = Math.log(FREQ_MAX / FREQ_MIN);

/** Log-frequency axis: 20 Hz at the left edge, 20 kHz at the right. */
export function freqToX(freq, width) {
  return (Math.log(clamp(freq, FREQ_MIN, FREQ_MAX) / FREQ_MIN) / LOG_SPAN) * width;
}
export function xToFreq(x, width) {
  return FREQ_MIN * Math.exp(clamp(x / width, 0, 1) * LOG_SPAN);
}
/** Gain axis: ``top`` dB at the top edge, ``bottom`` dB at the bottom edge. */
export function gainToY(gain, height, bottom, top) {
  return ((top - clamp(gain, bottom, top)) / (top - bottom)) * height;
}
export function yToGain(y, height, bottom, top) {
  return top - clamp(y / height, 0, 1) * (top - bottom);
}

// --- parametric EQ ---------------------------------------------------------------------------

/** Magnitude in dB at ``freq`` of one peaking biquad (RBJ cookbook) centred on ``f0``. */
export function peakingResponseDb(freq, f0, gainDb, q) {
  if (!gainDb) return 0;
  const A = 10 ** (gainDb / 40);
  const w0 = (2 * Math.PI * clamp(f0, 1, SAMPLE_RATE / 2 - 1)) / SAMPLE_RATE;
  const alpha = Math.sin(w0) / (2 * Math.max(q, 0.05));
  const b0 = 1 + alpha * A;
  const b1 = -2 * Math.cos(w0);
  const b2 = 1 - alpha * A;
  const a0 = 1 + alpha / A;
  const a1 = -2 * Math.cos(w0);
  const a2 = 1 - alpha / A;
  const w = (2 * Math.PI * freq) / SAMPLE_RATE;
  const cos1 = Math.cos(w);
  const cos2 = Math.cos(2 * w);
  const sin1 = Math.sin(w);
  const sin2 = Math.sin(2 * w);
  const numRe = b0 + b1 * cos1 + b2 * cos2;
  const numIm = -(b1 * sin1 + b2 * sin2);
  const denRe = a0 + a1 * cos1 + a2 * cos2;
  const denIm = -(a1 * sin1 + a2 * sin2);
  const mag = Math.sqrt((numRe ** 2 + numIm ** 2) / (denRe ** 2 + denIm ** 2));
  return 20 * Math.log10(mag);
}

/** Summed response of all enabled bands at ``freq`` (bands: ``[{freq, gain, q}]``). */
export function eqResponseDb(freq, bands) {
  return bands.reduce((sum, band) => sum + peakingResponseDb(freq, band.freq, band.gain, band.q), 0);
}

/** ``points`` log-spaced frequencies with the summed response, for drawing the curve. */
export function eqCurve(bands, points = 160) {
  const out = [];
  for (let i = 0; i < points; i += 1) {
    const freq = FREQ_MIN * Math.exp((i / (points - 1)) * LOG_SPAN);
    out.push({ freq, db: eqResponseDb(freq, bands) });
  }
  return out;
}

// --- dynamics: the static (steady-state) curves ----------------------------------------------

/**
 * Output level for a compressor at ``inDb``: unity below the threshold, ``1/ratio`` above it, with a
 * soft knee of ``knee`` dB centred on the threshold, plus makeup gain.
 */
export function compressorOutDb(inDb, { thr, ratio, knee = 0, makeup = 0 }) {
  const r = Math.max(ratio, 1);
  const k = Math.max(knee, 0);
  let out;
  if (inDb <= thr - k / 2) out = inDb;
  else if (k > 0 && inDb < thr + k / 2) {
    out = inDb + ((1 / r - 1) * (inDb - thr + k / 2) ** 2) / (2 * k);
  } else out = thr + (inDb - thr) / r;
  return out + makeup;
}

/** Output level for a gate: unity above the threshold, attenuated by ``range`` dB below it. */
export function gateOutDb(inDb, { thr, range }) {
  return inDb >= thr ? inDb : inDb - Math.max(range, 0);
}

/** ``points`` input levels from ``low`` to ``high`` dB with the curve's output, for drawing. */
export function transferCurve(fn, low, high, points = 80) {
  const out = [];
  for (let i = 0; i < points; i += 1) {
    const input = low + (i / (points - 1)) * (high - low);
    out.push({ input, output: fn(input) });
  }
  return out;
}

// --- knobs -------------------------------------------------------------------------------------

/** Snap to ``step`` (relative to ``min``) and keep inside the range; step 0/undefined = no snap. */
export function snap(value, { min, max, step }) {
  const v = clamp(value, min, max);
  if (!step || step <= 0) return v; // no step: keep what was given, only inside the range
  const snapped = min + Math.round((v - min) / step) * step;
  // a step like 0.1 must not leave 0.30000000000000004 behind
  const decimals = step < 1 ? Math.ceil(-Math.log10(step)) + 1 : 0;
  return clamp(Number(snapped.toFixed(decimals)), min, max);
}

/** 0..1 position of ``value`` in the range, linear or logarithmic (attack, release, frequency). */
export function toFraction(value, { min, max, log = false }) {
  if (max === min) return 0;
  if (log && min > 0) {
    return clamp(Math.log(clamp(value, min, max) / min) / Math.log(max / min), 0, 1);
  }
  return clamp((value - min) / (max - min), 0, 1);
}
export function fromFraction(fraction, { min, max, log = false }) {
  const f = clamp(fraction, 0, 1);
  if (log && min > 0) return min * (max / min) ** f;
  return min + f * (max - min);
}

/** A log scale suits a parameter whose range spans two orders of magnitude or more. */
export function prefersLog({ min, max }) {
  return typeof min === 'number' && typeof max === 'number' && min > 0 && max / min >= 100;
}

/** Knob sweep: 270 degrees, from 7:30 to 4:30 on the dial. */
export const KNOB_START_DEG = -135;
export const KNOB_SWEEP_DEG = 270;
export const knobAngle = (fraction) => KNOB_START_DEG + clamp(fraction, 0, 1) * KNOB_SWEEP_DEG;

// --- console fader taper -------------------------------------------------------------------------
//
// A console fader is not linear in dB: most of the travel is spent around 0 dB, where the engineer
// works, and the bottom third covers everything from -40 dB down to -inf. These are the usual
// breakpoints (position 0 = bottom, 1 = top) for a -90..+10 dB fader; other ranges fall back to a
// plain linear scale rather than guessing a curve for them.
export const FADER_TAPER = [
  [0, -90],
  [0.08, -60],
  [0.22, -40],
  [0.4, -20],
  [0.55, -10],
  [0.75, 0],
  [1, 10],
];

const usesTaper = ({ min, max }) => min === -90 && max === 10;

/** 0..1 position of the cap for a level in dB. */
export function faderToPosition(db, range) {
  const { min, max } = range;
  const v = clamp(db, min, max);
  if (!usesTaper(range)) return max === min ? 0 : (v - min) / (max - min);
  for (let i = 1; i < FADER_TAPER.length; i += 1) {
    const [p1, d1] = FADER_TAPER[i];
    const [p0, d0] = FADER_TAPER[i - 1];
    if (v <= d1) return p0 + ((v - d0) / (d1 - d0)) * (p1 - p0);
  }
  return 1;
}

/** Level in dB for a 0..1 cap position (the inverse of ``faderToPosition``). */
export function faderFromPosition(position, range) {
  const { min, max } = range;
  const p = clamp(position, 0, 1);
  if (!usesTaper(range)) return min + p * (max - min);
  for (let i = 1; i < FADER_TAPER.length; i += 1) {
    const [p1, d1] = FADER_TAPER[i];
    const [p0, d0] = FADER_TAPER[i - 1];
    if (p <= p1) return d0 + ((p - p0) / (p1 - p0)) * (d1 - d0);
  }
  return max;
}

/**
 * A value as a sound engineer wants to read it: 0.12098537624 -> 0.12, 1.8333 -> 1.83, 50.319 -> 50.3,
 * 1234.56 -> 1235. Display only: the console's exact number is what is stored and sent. Three
 * decimals below 0.1, two decimals up to 10, one up to 100, whole numbers from 100.
 */
export function niceNumber(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return value;
  const abs = Math.abs(value);
  const decimals = abs >= 100 ? 0 : abs >= 10 ? 1 : abs >= 1 ? 2 : abs >= 0.1 ? 2 : 3;
  return Number(value.toFixed(decimals));
}
