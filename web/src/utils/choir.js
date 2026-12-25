import { HAIR_COLOURS, HAIR_STYLES, SKIN_TONES } from './performerFigure';

// A choir on the stage plot is one item (Samuel, 2026-12-25), not one Performer per singer: how
// many sing and in how many rows are attributes (`choir_count`, `choir_rows`), and its channels
// are the area mics over it (the "choir" channel template). The 3D view draws the singers from
// these pure helpers, so the layout and the looks are the same on every client and every rebuild.

export const CHOIR_MAX = 80;
export const CHOIR_MAX_ROWS = 6;
const DEFAULT_COUNT = 12;
const DEFAULT_ROWS = 2;

const whole = (v, lo, hi, fallback) => {
  const n = Math.round(Number(v));
  return Number.isFinite(n) && n >= lo ? Math.min(hi, n) : fallback;
};

// The headcount and rows an item asks for, with defaults and limits; never more rows than singers
export function choirSize(device) {
  const a = device?.attributes || {};
  const count = whole(a.choir_count, 1, CHOIR_MAX, DEFAULT_COUNT);
  const rows = Math.min(count, whole(a.choir_rows, 1, CHOIR_MAX_ROWS, DEFAULT_ROWS));
  return { count, rows };
}

// A new choir item's rows and footprint (cm) for a headcount: about 12 singers a row, 55 cm a
// singer and a row, so the plot shows roughly the room the choir needs
export function choirLayout(count) {
  const n = Math.max(1, Math.min(CHOIR_MAX, Math.round(Number(count)) || 1));
  const rows = Math.min(CHOIR_MAX_ROWS, n, Math.max(n > 4 ? 2 : 1, Math.ceil(n / 12)));
  return { rows, width: Math.max(120, Math.ceil(n / rows) * 55 + 40), depth: rows * 55 + 30 };
}

// Where each singer stands inside the item's box, in metres from its centre: x across (stage
// left to right as drawn), z from back (-) to front (+), the rows spread over the depth. Singers
// are shared out over the rows as evenly as they go, front rows taking the extra one; a row one
// shorter already sits between the heads in front, and rows of the same length are offset by half
// a place so the back row is not hidden.
export function choirSpots(count, rows, width, depth) {
  const per = [];
  for (let r = 0; r < rows; r += 1) per.push(Math.floor(count / rows) + (r < count % rows ? 1 : 0));
  const rowGap = rows > 1 ? Math.max(0.35, depth - 0.4) / (rows - 1) : 0;
  const front = rows > 1 ? (rowGap * (rows - 1)) / 2 : 0;
  const most = Math.max(...per);
  const step = most > 1 ? Math.max(0.3, (width - 0.4) / (most - 0.5)) : 0;
  const spots = [];
  per.forEach((n, r) => {
    // rows of the same length move a quarter place apart, so they end up half a place offset
    const shift = rows > 1 && per.every((m) => m === n) ? (r % 2 ? step / 4 : -step / 4) : 0;
    const span = (n - 1) * step;
    for (let i = 0; i < n; i += 1) spots.push({ x: -span / 2 + i * step + shift, z: front - r * rowGap, row: r });
  });
  return spots;
}

// A uniform choir (dark tops) with people who still look like different people: skin, hair and
// build vary by the singer's place, the same way every time.
const SKINS = Object.keys(SKIN_TONES);
const HAIRS = Object.keys(HAIR_COLOURS);
export function choirLook(i) {
  return {
    shirt: '#22262c',
    trousers: '#2b2f36',
    skin: SKINS[(i * 3 + 1) % SKINS.length],
    hair_style: HAIR_STYLES[(i * 7 + 2) % HAIR_STYLES.length],
    hair_colour: HAIRS[(i * 5 + 3) % HAIRS.length],
    build: ['slim', 'average', 'average', 'broad'][(i * 11) % 4],
    beard: i % 6 === 3,
    glasses: i % 5 === 2,
  };
}
