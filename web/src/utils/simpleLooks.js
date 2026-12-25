// Simple looks for the 3D view: a colour, a level and a position per kind of fixture, so a rig can
// be shown lit without a lighting desk or a Link. Nothing is sent to real fixtures (sending looks
// to the rig was #396, closed as not planned); a look only changes what this view draws.
//
// A look is { id, name, groups: { par|moving_head|bar|strobe: GroupLook } } and a GroupLook is
// { colour '#rrggbb', level 0..1, position (moving heads) straight|front|cross|fan, effect
// none|rainbow|chase|sweep, strobe bool, gobo 0..6 }. A kind the look does not name is dark.
// lookState gives the same shape as fixtureVisual.js fixtureState, so the view draws both alike.

import { DEFAULT_BEAM_DEG, kelvinRgb } from './fixtureVisual';

export const LOOK_GROUPS = ['par', 'moving_head', 'bar', 'strobe'];
export const LOOK_POSITIONS = ['straight', 'front', 'cross', 'fan'];
export const LOOK_EFFECTS = ['none', 'rainbow', 'chase', 'sweep'];
export const LOOK_PALETTE = [
  '#ffffff',
  '#ffd9a0',
  '#ff9a30',
  '#ff2a10',
  '#ff1070',
  '#c020ff',
  '#4030ff',
  '#2090ff',
  '#20e0ff',
  '#20ff60',
  '#c0ff20',
  '#ffee20',
];
// White at the usual colour temperatures, from tungsten to cool daylight, as look colours.
const toHex = (rgb) => `#${rgb.map((c) => Math.round(c * 255).toString(16).padStart(2, '0')).join('')}`;
export const LOOK_WHITES = [2700, 3200, 4300, 5600, 6500].map((kelvin) => ({ kelvin, colour: toHex(kelvinRgb(kelvin)) }));
const STROBE_HZ = 8;

const group = (colour, extra = {}) => ({
  colour,
  level: 1,
  position: 'front',
  effect: 'none',
  strobe: false,
  gobo: 0,
  ...extra,
});
const all = (make) => Object.fromEntries(LOOK_GROUPS.map((g) => [g, make(g)]));

export const BUILTIN_LOOKS = [
  { id: 'warm', groups: all((g) => (g === 'strobe' ? null : group('#ffc27a', { level: 0.9 }))) },
  { id: 'cool', groups: all((g) => (g === 'strobe' ? null : group('#5a8cff', { level: 0.85 }))) },
  {
    id: 'blueAmber',
    groups: {
      par: group('#2a50ff'),
      moving_head: group('#ffa030', { position: 'cross', gobo: 2 }),
      bar: group('#ffa030'),
      strobe: null,
    },
  },
  { id: 'rainbow', groups: all((g) => (g === 'strobe' ? null : group('#ffffff', { effect: 'rainbow', position: 'fan' }))) },
  {
    id: 'party',
    groups: {
      par: group('#ff1070', { effect: 'chase' }),
      moving_head: group('#20e0ff', { effect: 'sweep', gobo: 1 }),
      bar: group('#ffffff', { effect: 'rainbow' }),
      strobe: group('#ffffff', { strobe: true }),
    },
  },
  { id: 'strobeHit', groups: all(() => group('#ffffff', { strobe: true, position: 'straight' })) },
];

export const copyLook = (look) => JSON.parse(JSON.stringify(look));
export const newGroupLook = () => group('#ffffff');

const hexRgb = (hex) => {
  const n = parseInt(String(hex || '#ffffff').slice(1), 16);
  return Number.isFinite(n) ? [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => c / 255) : [1, 1, 1];
};
// a fully saturated hue (0..1 around the wheel), brightest component 1
const hue = (h) => {
  const k = (n) => (n + h * 6) % 6;
  return [5, 3, 1].map((n) => 1 - Math.max(0, Math.min(k(n), 4 - k(n), 1)));
};
const normalised = (c) => {
  const peak = Math.max(...c);
  return peak > 0 ? c.map((v) => v / peak) : [1, 1, 1];
};

// Pan and tilt (degrees from the centre, fixtureVisual.js beamDirection) of head `i` of `n`.
function aim(position, i, n, timeS, sweep) {
  const side = n > 1 ? (i / (n - 1)) * 2 - 1 : 0; // -1 .. 1 across the rig
  let pan = 0;
  let tilt = 0;
  if (position === 'front') tilt = 35;
  if (position === 'cross') {
    tilt = 35;
    pan = (i % 2 ? -1 : 1) * 30;
  }
  if (position === 'fan') {
    tilt = 30;
    pan = side * 45;
  }
  if (sweep) pan += Math.sin(timeS * 1.2 + i * 0.6) * 35;
  return { pan, tilt };
}

// What fixture `i` of the `n` of its kind shows under `look` at `timeS` (seconds), like
// fixtureState. `cells` is its pixel cell count (0 for one beam).
export function lookState(look, kind, i, n, { cells = 0, timeS = 0, beamDeg } = {}) {
  const g = look?.groups?.[kind];
  const base = {
    known: true,
    heard: true,
    intensity: 0,
    colour: [1, 1, 1],
    pan: 0,
    tilt: 0,
    beamDeg: Number(beamDeg) || DEFAULT_BEAM_DEG,
    moving: kind === 'moving_head',
    strobeHz: 0,
    gobo: 0,
    cells: null,
  };
  if (!g || !(g.level > 0)) return { ...base, cells: cells > 1 ? Array.from({ length: cells }, () => ({ intensity: 0, colour: [1, 1, 1] })) : null };
  const colourAt = (place) => (g.effect === 'rainbow' ? hue((place + timeS * 0.08) % 1) : normalised(hexRgb(g.colour)));
  const levelAt = (place) =>
    g.effect === 'chase' ? g.level * (0.5 + 0.5 * Math.cos((place - timeS * 0.5) * Math.PI * 2)) ** 3 : g.level;
  const place = n > 1 ? i / n : 0;
  const { pan, tilt } = kind === 'moving_head' ? aim(g.position, i, n, timeS, g.effect === 'sweep') : { pan: 0, tilt: 0 };
  return {
    ...base,
    intensity: levelAt(place),
    colour: colourAt(place),
    pan,
    tilt,
    strobeHz: g.strobe ? STROBE_HZ : 0,
    gobo: kind === 'moving_head' ? Number(g.gobo) || 0 : 0,
    cells:
      cells > 1
        ? Array.from({ length: cells }, (_, c) => {
            const p = (i + c / cells) / Math.max(1, n);
            return { intensity: levelAt(p), colour: colourAt(p) };
          })
        : null,
  };
}

// Looks are saved on the job (stores/lightingLooks.js). They used to be kept per browser under this
// key; those are moved to the job once by an editor (legacyLooks / clearLegacyLooks).
const storeKey = (jobId) => `sw.looks.${jobId || 'none'}`;
export function legacyLooks(jobId) {
  try {
    const list = JSON.parse(localStorage.getItem(storeKey(jobId)) || '[]');
    return Array.isArray(list) ? list.filter((l) => l && l.id && l.groups) : [];
  } catch {
    return [];
  }
}
export function clearLegacyLooks(jobId) {
  localStorage.removeItem(storeKey(jobId));
}
