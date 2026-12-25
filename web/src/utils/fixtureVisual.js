// Live lighting in the 3D view: what a fixture shows, from the levels Link hears on Art-Net/sACN
// (the live DMX monitor's frames) and its mode's channel layout (FixtureMode.visual in the API).
//
// A layout is { channels: [{ offset, attribute }], beam_deg, beam_full_deg, pan_deg, tilt_deg,
// ranges, cells, shape, size_mm }. `offset` is 1-based within the mode.
// - ranges: what the DMX values of the shutter, colour wheel and gobo wheel mean, as
//   { shutter: [{from, to, kind: open|closed|strobe, hz_from, hz_to}], color_wheel: [{from, to,
//   colour, colour2}], gobo_wheel: [{from, to, gobo (0 = open), name}] } (from the QLC+ library).
// - cells: a pixel fixture's cells, each its own list of { offset, attribute } (colour and dimmer).
// - shape: par | moving_head | bar | strobe, how the 3D view draws it; size_mm [w, h, d]. A "_fine" attribute is the low byte of the one it names
// (16-bit). With no layout the fixture is drawn dark: Stagewire does not guess which channel is the
// dimmer (the same rule as identify), since a wrong guess shows light that is not there.
//
// Keep VISUAL_ATTRIBUTES in step with api/app/domains/lighting/schemas.py VisualAttribute.

export const VISUAL_ATTRIBUTES = [
  'dimmer',
  'dimmer_fine',
  'red',
  'green',
  'blue',
  'white',
  'amber',
  'lime',
  'uv',
  'cyan',
  'magenta',
  'yellow',
  'pan',
  'pan_fine',
  'tilt',
  'tilt_fine',
  'zoom',
  'shutter',
  'color_wheel',
  'gobo_wheel',
];

export const DEFAULT_BEAM_DEG = 25;
export const DEFAULT_PAN_DEG = 540;
export const DEFAULT_TILT_DEG = 270;

// Ready-made layouts for the usual fixtures, from channel 1 in this order. A starting point: the
// editor shows the channels and they can be moved or removed after. `beam` etc. are only filled
// where the layout has none of its own yet.
const seq = (...attributes) => attributes.map((attribute, i) => ({ offset: i + 1, attribute }));
export const VISUAL_PRESETS = [
  { id: 'dimmer', channels: seq('dimmer') },
  { id: 'dimmer16', channels: seq('dimmer', 'dimmer_fine') },
  { id: 'rgb', channels: seq('red', 'green', 'blue') },
  { id: 'rgbw', channels: seq('red', 'green', 'blue', 'white') },
  { id: 'rgba', channels: seq('red', 'green', 'blue', 'amber') },
  { id: 'rgbwauv', channels: seq('red', 'green', 'blue', 'white', 'amber', 'uv') },
  { id: 'drgb', channels: seq('dimmer', 'red', 'green', 'blue') },
  { id: 'drgbw', channels: seq('dimmer', 'red', 'green', 'blue', 'white') },
  { id: 'rgbd', channels: seq('red', 'green', 'blue', 'dimmer') },
  { id: 'cmy', channels: seq('dimmer', 'cyan', 'magenta', 'yellow') },
  {
    id: 'head8',
    channels: seq('pan', 'tilt', 'dimmer', 'red', 'green', 'blue'),
    pan_deg: DEFAULT_PAN_DEG,
    tilt_deg: DEFAULT_TILT_DEG,
  },
  {
    id: 'head16',
    channels: seq('pan', 'pan_fine', 'tilt', 'tilt_fine', 'dimmer', 'red', 'green', 'blue', 'white'),
    pan_deg: DEFAULT_PAN_DEG,
    tilt_deg: DEFAULT_TILT_DEG,
  },
];

export const hasLayout = (visual) =>
  (Array.isArray(visual?.channels) && visual.channels.length > 0) ||
  (Array.isArray(visual?.cells) && visual.cells.length > 1);

// How many channels a layout names, its pixel cells' included.
export const layoutChannels = (visual) =>
  (visual?.channels?.length || 0) + (visual?.cells || []).reduce((n, cell) => n + cell.length, 0);

// A preset as the layout to save, keeping the beam/pan/tilt numbers the mode already has.
export function applyPreset(preset, visual = {}) {
  return {
    ...visual,
    channels: preset.channels.map((c) => ({ ...c })),
    pan_deg: visual.pan_deg ?? preset.pan_deg ?? null,
    tilt_deg: visual.tilt_deg ?? preset.tilt_deg ?? null,
  };
}

// The highest channel a preset uses, so a preset longer than the mode can be refused.
export const presetFootprint = (preset) => Math.max(...preset.channels.map((c) => c.offset));

// Colour weights (linear 0..1) of each emitter. Amber, lime and UV are rough: enough to tell them
// apart on a stage, not a colour science claim.
const EMITTERS = {
  red: [1, 0, 0],
  green: [0, 1, 0],
  blue: [0, 0, 1],
  white: [1, 1, 1],
  amber: [1, 0.55, 0],
  lime: [0.6, 1, 0],
  uv: [0.35, 0, 1],
};

const isMoving = (byAttr) => 'pan' in byAttr || 'tilt' in byAttr;

const hexRgb = (hex) => {
  const n = parseInt(String(hex).slice(1), 16);
  return Number.isFinite(n) ? [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => c / 255) : [1, 1, 1];
};
// the range a DMX value falls in (inclusive at both ends, as QLC+ and GDTF write them)
const rangeAt = (ranges, v) => (Array.isArray(ranges) ? ranges.find((r) => v >= r.from && v <= r.to) : null) || null;

// The shutter at DMX value `v`: { open, strobeHz }. With no range for the value (or none given), it
// is open: a wrong "closed" would hide light that is there.
export function shutterAt(ranges, v) {
  const r = rangeAt(ranges, v);
  if (!r || r.kind === 'open') return { open: true, strobeHz: 0 };
  if (r.kind === 'closed') return { open: false, strobeHz: 0 };
  const a = Number(r.hz_from) || 1;
  const b = Number(r.hz_to ?? a) || a;
  const k = r.to > r.from ? (v - r.from) / (r.to - r.from) : 0;
  return { open: true, strobeHz: a + (b - a) * k };
}

// The colour mix of one set of channels (a fixture or a pixel cell): { peak, colour, dimmer, any }.
// Additive emitters are summed, CMY flags take their part out of white.
function mix(unit) {
  let colour = [0, 0, 0];
  let any = false;
  for (const [attribute, weight] of Object.entries(EMITTERS)) {
    const v = unit(attribute);
    if (v == null) continue;
    any = true;
    colour = colour.map((c, i) => c + weight[i] * v);
  }
  const cmy = ['cyan', 'magenta', 'yellow'].map(unit);
  if (cmy.some((v) => v != null)) {
    // a CMY fixture is a white lamp with flags in front of it
    const white = any ? colour : [1, 1, 1];
    colour = white.map((c, i) => c * (1 - (cmy[i] ?? 0)));
    any = true;
  }
  if (!any) colour = [1, 1, 1];
  return { peak: Math.max(...colour), colour, dimmer: unit('dimmer'), any };
}

const normalised = (colour, peak) => (peak > 0 ? colour.map((c) => c / peak) : [1, 1, 1]);

// What one fixture shows. `levels` is the universe (512 values, channel 1 at index 0) or null when
// nothing is heard; `address` its 1-based start address.
//
// Returns { known, heard, intensity 0..1, colour [r,g,b] 0..1 (brightest component 1), pan, tilt
// (degrees from the centre), beamDeg, moving, strobeHz, gobo, cells }.
// - intensity: the dimmer (16-bit with dimmer_fine); with no dimmer channel, the colour mix alone.
//   A closed shutter is 0.
// - colour: additive emitters summed, CMY flags take their part out of white; a dimmer-only
//   fixture is white. A mode with colour channels all at 0 is dark whatever its dimmer says. A
//   colour wheel filters the lamp (the first colour of a split slot).
// - strobeHz: the shutter's flash rate (0 = steady); gobo: the wheel's slot (0 = open).
// - pan/tilt: DMX half is the centre, the ends are +-half the travel.
// - beam: from beam_deg (zoom at 0) to beam_full_deg (zoom at full); one beam with no zoom.
// - cells: for a pixel fixture, [{ intensity, colour }] per cell, each scaled by the fixture's own
//   dimmer and shutter; null otherwise.
export function fixtureState(visual, levels, address) {
  const off = {
    known: false,
    heard: false,
    intensity: 0,
    colour: [1, 1, 1],
    pan: 0,
    tilt: 0,
    beamDeg: DEFAULT_BEAM_DEG,
    moving: false,
    strobeHz: 0,
    gobo: 0,
    cells: null,
  };
  const cellLayouts = Array.isArray(visual?.cells) && visual.cells.length > 1 ? visual.cells : null;
  if (!hasLayout(visual) && !cellLayouts) return off;
  const byAttr = {};
  for (const c of visual.channels || []) byAttr[c.attribute] = Number(c.offset);
  const base = {
    ...off,
    known: true,
    moving: isMoving(byAttr),
    beamDeg: Number(visual.beam_deg) || DEFAULT_BEAM_DEG,
  };
  if (!Array.isArray(levels) || !Number.isInteger(address) || address < 1) return base;
  const raw = (offset) => {
    if (!offset) return null;
    const v = levels[address + offset - 2];
    return Number.isFinite(v) ? v : 0;
  };
  // 0..1, using the fine byte when there is one
  const unitOf = (map) => (attribute) => {
    const coarse = raw(map[attribute]);
    if (coarse == null) return null;
    const fine = raw(map[`${attribute}_fine`]);
    return fine == null ? coarse / 255 : (coarse * 256 + fine) / 65535;
  };
  const unit = unitOf(byAttr);
  const ranges = visual.ranges || {};

  const own = mix(unit);
  let { colour, peak } = own;
  const wheel = rangeAt(ranges.color_wheel, raw(byAttr.color_wheel) ?? -1);
  if (wheel?.colour) {
    const filter = hexRgb(wheel.colour);
    colour = (own.any ? colour : [peak || 1, peak || 1, peak || 1]).map((c, i) => c * filter[i]);
    peak = Math.max(...colour);
  }
  const shutterValue = raw(byAttr.shutter);
  const shutter = shutterValue == null ? { open: true, strobeHz: 0 } : shutterAt(ranges.shutter, shutterValue);
  const master = (own.dimmer == null ? 1 : own.dimmer) * (shutter.open ? 1 : 0);
  // with no dimmer the colour mix is the output (an RGB par); with one, the dimmer scales it
  const intensity = Math.min(1, peak) * master;
  const gobo = rangeAt(ranges.gobo_wheel, raw(byAttr.gobo_wheel) ?? -1)?.gobo || 0;
  const cells = cellLayouts
    ? cellLayouts.map((cell) => {
        const map = {};
        for (const c of cell) map[c.attribute] = Number(c.offset);
        const m = mix(unitOf(map));
        // a cell with no colour of its own (a dimmer per cell) is the fixture's colour
        const tint = m.any ? normalised(m.colour, m.peak) : normalised(colour, peak);
        const level = (m.any ? Math.min(1, m.peak) : 1) * (m.dimmer == null ? 1 : m.dimmer);
        return { intensity: level * master, colour: tint };
      })
    : null;
  const span = (v, deg) => (v == null ? 0 : (v - 0.5) * deg);
  const zoom = unit('zoom');
  const wide = Number(visual.beam_deg) || DEFAULT_BEAM_DEG;
  const full = Number(visual.beam_full_deg) || wide;
  return {
    ...base,
    heard: true,
    intensity,
    colour: normalised(colour, peak),
    pan: span(unit('pan'), Number(visual.pan_deg) || DEFAULT_PAN_DEG),
    tilt: span(unit('tilt'), Number(visual.tilt_deg) || DEFAULT_TILT_DEG),
    beamDeg: zoom == null ? wide : wide + (full - wide) * zoom,
    strobeHz: shutter.strobeHz,
    gobo,
    cells,
  };
}

// The shape the 3D view draws a fixture as: the layout's own, else a moving head when it pans or
// tilts, a bar when it has pixel cells, a par otherwise.
export function fixtureShapeOf(visual) {
  if (['par', 'moving_head', 'bar', 'strobe'].includes(visual?.shape)) return visual.shape;
  const attrs = (visual?.channels || []).map((c) => c.attribute);
  if (attrs.includes('pan') || attrs.includes('tilt')) return 'moving_head';
  if (Array.isArray(visual?.cells) && visual.cells.length > 1) return 'bar';
  return 'par';
}

// Whether a universe's last frame is still worth drawing at `now` (ms): Link sends only changes
// and the whole universe every 5 s, so a look that holds still sends nothing for up to 5 s.
export const STALE_MS = 8000;
export const freshLevels = (frame, now) => (frame && now - frame.at < STALE_MS ? frame.levels : null);

// Which way the beam leaves the fixture, in the fixture's own axes (three: x right, y up, front -z).
// A fixed fixture shines out of its front, so it is aimed with the plot's yaw and pitch. A moving
// head points away from its base at pan/tilt centre: down when hung, up when it stands on the floor
// (`hung`); tilt tips it towards the front, pan turns that about the base.
export function beamDirection({ moving, pan = 0, tilt = 0 }, hung) {
  if (!moving) return [0, 0, -1];
  const t = (tilt * Math.PI) / 180;
  const p = (pan * Math.PI) / 180;
  const s = hung ? -1 : 1;
  // tilt in the y/z plane towards -z, then pan about y
  const y = s * Math.cos(t);
  const z = -Math.sin(t);
  return [z * Math.sin(p), y, z * Math.cos(p)];
}

// Fixtures of a plot (graph devices) that can be drawn live: patched (universe + address) with a
// mode. `modes` is mode id -> mode (with .visual).
export function liveFixtures(devices, modes) {
  const out = [];
  for (const d of devices) {
    const a = d.attributes || {};
    if (!a.fixture_id || !Number.isInteger(a.universe) || !Number.isInteger(a.dmx_address)) continue;
    const mode = a.fixture_mode_id ? modes[a.fixture_mode_id] : null;
    out.push({ device: d, universe: a.universe, address: a.dmx_address, visual: mode?.visual || null });
  }
  return out;
}

// --- aiming at a point (tap where it should point, in the 3D view) -----------------------------

const DEG = 180 / Math.PI;
const wrap180 = (a) => ((((a + 180) % 360) + 360) % 360) - 180;

// The plan yaw (canvas_rotation, clockwise, 0 = up the plan) and pitch (+ = front down) that point
// a fixed fixture's front (-z, utils/scene3d.js objectPose) along `dir` (world, three axes).
export function aimFixed(dir) {
  const [x, y, z] = dir;
  const length = Math.hypot(x, y, z) || 1;
  const pitch = -Math.asin(Math.max(-1, Math.min(1, y / length))) * DEG;
  const yaw = Math.hypot(x, z) < 1e-9 ? 0 : Math.atan2(x, -z) * DEG;
  return { yaw: (yaw + 360) % 360, pitch };
}

// aimFixed for a fixture whose beam leaves its front face, `depth` (m) in front of its centre:
// aimed from the centre first, then once more from where the lens is at that turn (a second pass
// moves it by well under a degree). `rollDeg` is the plan roll (it turns the lens about the front
// axis, so it does not move it). `centre` and `point` are world [x, y, z]; needs three's Euler.
export function aimFixedFrom(THREE, centre, depth, point, rollDeg = 0) {
  const toPoint = (from) => point.map((v, i) => v - from[i]);
  let { yaw, pitch } = aimFixed(toPoint(centre));
  const lens = new THREE.Vector3(0, 0, -depth / 2)
    .applyEuler(new THREE.Euler((-pitch * Math.PI) / 180, (-yaw * Math.PI) / 180, (-rollDeg * Math.PI) / 180, 'YXZ'))
    .toArray()
    .map((v, i) => v + centre[i]);
  ({ yaw, pitch } = aimFixed(toPoint(lens)));
  return { yaw, pitch };
}

// The pan and tilt (degrees from the centre, as beamDirection takes them) that point a moving head
// along `local` (its own axes), and the DMX values for a console (16-bit, coarse and fine, over the
// mode's pan_deg/tilt_deg travel). Of the two ways a head can reach a direction (tilt t at pan p,
// or -t at p+180) the one inside its travel with the smaller pan is taken; `reachable` is false
// when neither fits.
export function aimHead(local, hung, panDeg = DEFAULT_PAN_DEG, tiltDeg = DEFAULT_TILT_DEG) {
  const [x, y, z] = local;
  const length = Math.hypot(x, y, z) || 1;
  const up = (hung ? -y : y) / length;
  const t = Math.acos(Math.max(-1, Math.min(1, up))) * DEG;
  const p = Math.hypot(x, z) < 1e-9 ? 0 : Math.atan2(-x, -z) * DEG;
  const fits = (pan, tilt) => Math.abs(pan) <= panDeg / 2 + 1e-6 && Math.abs(tilt) <= tiltDeg / 2 + 1e-6;
  const options = [
    [p, t],
    [p - 360, t],
    [p + 360, t],
    [wrap180(p + 180), -t],
    [wrap180(p + 180) - 360, -t],
    [wrap180(p + 180) + 360, -t],
  ].filter(([pan]) => Math.abs(pan) <= 540);
  const inside = options.filter(([pan, tilt]) => fits(pan, tilt)).sort((a, b) => Math.abs(a[0]) - Math.abs(b[0]));
  const [pan, tilt] = inside[0] || [p, t];
  const dmx = (v, travel) => {
    const value = Math.round(Math.max(0, Math.min(1, v / travel + 0.5)) * 65535);
    return { coarse: value >> 8, fine: value & 255 };
  };
  return { pan, tilt, reachable: inside.length > 0, panDmx: dmx(pan, panDeg), tiltDmx: dmx(tilt, tiltDeg) };
}
