// Live lighting in the 3D view: what a fixture shows, from the levels Link hears on Art-Net/sACN
// (the live DMX monitor's frames) and its mode's channel layout (FixtureMode.visual in the API).
//
// A layout is { channels: [{ offset, attribute }], beam_deg, beam_full_deg, pan_deg, tilt_deg }.
// `offset` is 1-based within the mode. A "_fine" attribute is the low byte of the one it names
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

export const hasLayout = (visual) => Array.isArray(visual?.channels) && visual.channels.length > 0;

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

// What one fixture shows. `levels` is the universe (512 values, channel 1 at index 0) or null when
// nothing is heard; `address` its 1-based start address.
//
// Returns { known, heard, intensity 0..1, colour [r,g,b] 0..1 (brightest component 1), pan, tilt
// (degrees from the centre), beamDeg, moving }.
// - intensity: the dimmer (16-bit with dimmer_fine); with no dimmer channel, the colour mix alone.
// - colour: additive emitters summed, CMY flags take their part out of white; a dimmer-only
//   fixture is white. A mode with colour channels all at 0 is dark whatever its dimmer says.
// - pan/tilt: DMX half is the centre, the ends are +-half the travel.
// - beam: from beam_deg (zoom at 0) to beam_full_deg (zoom at full); one beam with no zoom.
export function fixtureState(visual, levels, address) {
  const off = { known: false, heard: false, intensity: 0, colour: [1, 1, 1], pan: 0, tilt: 0, beamDeg: DEFAULT_BEAM_DEG, moving: false };
  if (!hasLayout(visual)) return off;
  const byAttr = {};
  for (const c of visual.channels) byAttr[c.attribute] = Number(c.offset);
  const base = {
    ...off,
    known: true,
    moving: isMoving(byAttr),
    beamDeg: Number(visual.beam_deg) || DEFAULT_BEAM_DEG,
  };
  if (!Array.isArray(levels) || !Number.isInteger(address) || address < 1) return base;
  const at = (attribute) => {
    const offset = byAttr[attribute];
    if (!offset) return null;
    const v = levels[address + offset - 2];
    return Number.isFinite(v) ? v : 0;
  };
  // 0..1, using the fine byte when there is one
  const unit = (attribute) => {
    const coarse = at(attribute);
    if (coarse == null) return null;
    const fine = at(`${attribute}_fine`);
    return fine == null ? coarse / 255 : (coarse * 256 + fine) / 65535;
  };

  let colour = [0, 0, 0];
  let anyColour = false;
  for (const [attribute, weight] of Object.entries(EMITTERS)) {
    const v = unit(attribute);
    if (v == null) continue;
    anyColour = true;
    colour = colour.map((c, i) => c + weight[i] * v);
  }
  const cmy = ['cyan', 'magenta', 'yellow'].map(unit);
  if (cmy.some((v) => v != null)) {
    // a CMY fixture is a white lamp with flags in front of it
    const white = anyColour ? colour : [1, 1, 1];
    colour = white.map((c, i) => c * (1 - (cmy[i] ?? 0)));
    anyColour = true;
  }
  if (!anyColour) colour = [1, 1, 1];
  const peak = Math.max(...colour);
  const dimmer = unit('dimmer');
  // with no dimmer the colour mix is the output (an RGB par); with one, the dimmer scales it
  const intensity = Math.min(1, peak) * (dimmer == null ? 1 : dimmer);
  const span = (v, deg) => (v == null ? 0 : (v - 0.5) * deg);
  const zoom = unit('zoom');
  const wide = Number(visual.beam_deg) || DEFAULT_BEAM_DEG;
  const full = Number(visual.beam_full_deg) || wide;
  return {
    ...base,
    heard: true,
    intensity,
    colour: peak > 0 ? colour.map((c) => c / peak) : [1, 1, 1],
    pan: span(unit('pan'), Number(visual.pan_deg) || DEFAULT_PAN_DEG),
    tilt: span(unit('tilt'), Number(visual.tilt_deg) || DEFAULT_TILT_DEG),
    beamDeg: zoom == null ? wide : wide + (full - wide) * zoom,
  };
}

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
