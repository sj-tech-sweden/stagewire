// Built-in stageplot presets. A PRESET is a reusable definition (id, category, icon, default
// colour/label/size/rotation); a placed item only stores `preset_id` plus its own overrides
// (label, colour, rotation, size, stack order). Editing an item never changes the preset, so two
// "Drum kit" items can have different labels and colours and the catalogue stays the single source
// of truth.
//
// The legacy OBJECT_TYPES / GEAR_ELEMENTS in plotObjects.js are kept untouched: saved stageplots
// reference their `element_type` values, and resolveStagePlotItem() below still renders them.
import { STAGE_PLOT_ICONS, stagePlotIcon } from './stagePlotIcons';
import { gearIconId } from './plotObjects';

// 6 cohesive accents plus a neutral fallback. Bright enough on the dark canvas, dark enough to
// stay legible on a light/printed plan (icons are stroked, not filled, so they keep their edges).
export const PRESET_CATEGORIES = [
  { id: 'percussion', labelKey: 'stagePlot.presets.percussion', color: '#F5A623' },
  { id: 'strings', labelKey: 'stagePlot.presets.strings', color: '#B388FF' },
  { id: 'keys', labelKey: 'stagePlot.presets.keys', color: '#4DD0E1' },
  { id: 'vocals', labelKey: 'stagePlot.presets.vocals', color: '#69F0AE' },
  { id: 'orchestral', labelKey: 'stagePlot.presets.orchestral', color: '#82B1FF' },
  { id: 'technical', labelKey: 'stagePlot.presets.technical', color: '#FF8A65' },
  { id: 'generic', labelKey: 'stagePlot.presets.generic', color: '#B0BEC5' },
];

export const categoryById = (id) =>
  PRESET_CATEGORIES.find((c) => c.id === id) || PRESET_CATEGORIES[PRESET_CATEGORIES.length - 1];

// `w`/`h` are centimetres on the plot. Large footprints (risers, grand pianos) scale differently
// from small ones (mics, wedges). `directional` items draw a front chevron so rotation reads
// unambiguously; `rotation` is the default facing (degrees, canvas convention: 0 faces up/-y).
const preset = (id, category, labelKey, w, h, extra = {}) => ({
  id,
  category,
  labelKey,
  icon: stagePlotIcon(id),
  w,
  h,
  rotation: 0,
  directional: false,
  ...extra,
});

// The outlet preset is not a plot item: placing it creates a real power outlet (venue power
// management), which the map then draws with the same icon (`outlet` in stagePlotIcons.js). The id
// stays `power_drop` because saved plots and the name guesser already use it.
export const OUTLET_PRESET_ID = 'power_drop';

export const STAGE_PLOT_PRESETS = [
  // 1. Percussion & drums
  preset('drum_kit', 'percussion', 'stagePlot.presets.drumKit', 120, 100),
  preset('percussion_pad', 'percussion', 'stagePlot.presets.percussionPad', 60, 45),
  preset('drum_riser', 'percussion', 'stagePlot.presets.drumRiser', 200, 160),
  // 2. Strings (guitars & bass)
  preset('electric_guitar', 'strings', 'stagePlot.presets.electricGuitar', 45, 55),
  preset('acoustic_guitar', 'strings', 'stagePlot.presets.acousticGuitar', 45, 55),
  preset('bass_guitar', 'strings', 'stagePlot.presets.bassGuitar', 45, 60),
  preset('upright_bass', 'strings', 'stagePlot.presets.uprightBass', 50, 70),
  preset('guitar_amp', 'strings', 'stagePlot.presets.guitarAmp', 55, 35, { directional: true }),
  // 3. Keys & electronic
  preset('keyboard', 'keys', 'stagePlot.presets.keyboard', 120, 45, { directional: true }),
  preset('grand_piano', 'keys', 'stagePlot.presets.grandPiano', 160, 150),
  preset('dj_rig', 'keys', 'stagePlot.presets.djRig', 120, 55, { directional: true }),
  preset('laptop_tracks', 'keys', 'stagePlot.presets.laptopTracks', 45, 35, { directional: true }),
  // 4. Vocals & speech
  preset('vocal_mic_stand', 'vocals', 'stagePlot.presets.vocalMicStand', 30, 30),
  preset('wireless_handheld', 'vocals', 'stagePlot.presets.wirelessHandheld', 30, 30),
  preset('lectern', 'vocals', 'stagePlot.presets.lectern', 60, 45, { directional: true }),
  // 5. Brass, winds & orchestral
  preset('horn_brass', 'orchestral', 'stagePlot.presets.hornBrass', 40, 40),
  preset('bowed_string', 'orchestral', 'stagePlot.presets.bowedString', 35, 55),
  // 6. Stage monitoring & technical
  preset('floor_wedge', 'technical', 'stagePlot.presets.floorWedge', 50, 35, { directional: true }),
  preset('iem_station', 'technical', 'stagePlot.presets.iemStation', 30, 30),
  preset('stagebox_drop', 'technical', 'stagePlot.presets.stageboxDrop', 45, 30),
  preset('power_drop', 'technical', 'stagePlot.presets.powerDrop', 25, 25),
  preset('camera_position', 'technical', 'stagePlot.presets.cameraPosition', 45, 40, { directional: true }),
  preset('pa_speaker', 'technical', 'stagePlot.presets.paSpeaker', 45, 70, { directional: true }),
  // Fallback / generic
  preset('generic_item', 'generic', 'stagePlot.presets.genericItem', 45, 45),
];

const byId = new Map(STAGE_PLOT_PRESETS.map((p) => [p.id, p]));
export const presetById = (id) => byId.get(id) || null;
// Presets that are offered by the "Add object" menu: everything except what the gear dropdown now
// places (mics, speakers, stage I/O), which is gear and has a device behind it.
const GEAR_PRESET_IDS = new Set([
  'vocal_mic_stand',
  'wireless_handheld',
  'floor_wedge',
  'iem_station',
  'stagebox_drop',
  'pa_speaker',
]);
export const addablePresetsByCategory = (id) =>
  presetsByCategory(id).filter((p) => !GEAR_PRESET_IDS.has(p.id));

export const presetsByCategory = (category) => STAGE_PLOT_PRESETS.filter((p) => p.category === category);
export const presetColor = (p) => categoryById(p?.category).color;

// Auto-guess a preset for an existing device-linked plot item. This is deliberately read-only: a
// legacy item keeps its own `element_type`, and we only pick an ICON for it, so old saved plots
// (and the acoustic model, which keys on element_type) keep working unchanged.
// Ordered most-specific first. Bare substrings like `amp`, `pad`, `power` or `main` match inside
// unrelated words ("example", "iPad", "Powered", "Main L"), so every generic cue uses word
// boundaries and the precise patterns run before the broad ones.
const GUESSES = [
  [/speaker_main|speaker_sub|speaker_delay/i, 'pa_speaker'],
  [/grand piano|flygel/i, 'grand_piano'],
  [/percussion_pad|percussion pad|sample pad|trigger pad|\bspd\b|\bspds?x\b|conga|bongo/i, 'percussion_pad'],
  [/drum riser|drum_riser|drum deck|\brisers?\b|platform/i, 'drum_riser'],
  [/\bdrum kit\b|\bdrums?\b|percussion/i, 'drum_kit'],
  [/electric guitar|elgitarr|e-guitar/i, 'electric_guitar'],
  [/acoustic guitar|akustisk gitarr|\bnylon\b/i, 'acoustic_guitar'],
  [/bass guitar|elbas|basgitarr/i, 'bass_guitar'],
  [/upright bass|double bass|kontrabas|stand-?up/i, 'upright_bass'],
  [/\bamp\b|cabinet|\bcombo\b|förstärkare/i, 'guitar_amp'],
  [/keyboard|\bsynth\b|organ|\bpiano\b|\bkeys\b|klaviatur/i, 'keyboard'],
  [/\bdj\b|playback|controller|jog wheel/i, 'dj_rig'],
  [/laptop|\btracks\b|click track|backing|dator/i, 'laptop_tracks'],
  [/wireless|handheld|handhållen|trådlös/i, 'wireless_handheld'],
  [/\bmic\b|microphone|mikrofon|vocal|sång/i, 'vocal_mic_stand'],
  [/lectern|podium|talarpult|\bpult\b/i, 'lectern'],
  [/horn|brass|trumpet|sax|trombon|blås/i, 'horn_brass'],
  [/violin|cello|viola|bowed|stråk/i, 'bowed_string'],
  [/wedge|\bmonitor\b|medhörning/i, 'floor_wedge'],
  [/\biem\b|in-ear|in ear|bodypack|örsnäcka/i, 'iem_station'],
  [/\bpower\b|ström|eluttag|outlet/i, 'power_drop'],
  [/stagebox|\bdrop\b|patch bay|\bxlr\b/i, 'stagebox_drop'],
  [/camera|kamera|video position/i, 'camera_position'],
  [/line.?array|\bpa\b|högtalare|dxs\s*\d+|subwoofer/i, 'pa_speaker'],
  [/\bmain\b|\bsub\b|delay speaker|\bspeaker\b/i, 'pa_speaker'],
];

export function guessPresetId(text) {
  const hit = String(text || '');
  const found = GUESSES.find(([re]) => re.test(hit));
  return found ? found[1] : 'generic_item';
}

// Resolve a placed item (a graph plot_element node) into everything a renderer needs. Unknown or
// missing preset ids fall back to the guessed icon / the neutral generic node, never to a blank.
export function resolveStagePlotItem(node, legacyColor = null, deviceHint = '') {
  const attrs = node?.attributes || {};
  const explicit = presetById(attrs.preset_id);
  // Try the linked device's kind/name on its own first: it is the most specific clue (a Stockwire
  // "Speakers" DXS15 reads as a PA speaker even when the element_type is generic). Only when that
  // says nothing do we look at the combined element_type/name/label, so one broad word in a label
  // cannot override a specific word in the device hint.
  const hinted = deviceHint ? guessPresetId(deviceHint) : 'generic_item';
  const guessText = [attrs.element_type, node?.name, attrs.label].filter(Boolean).join(' ');
  const guessed = hinted !== 'generic_item' ? hinted : guessPresetId(guessText);
  const p = explicit || presetById(guessed) || presetById('generic_item');
  const w = Number(attrs.width_cm) || p.w;
  const h = Number(attrs.height_cm) || p.h;
  // An explicit preset keeps its category colour (unless overridden). A legacy item keeps its own
  // colour: objectColor() when known, or the domain fill it had before presets existed. Only a
  // truly colourless item falls back to a category accent.
  const color = attrs.color || (explicit ? presetColor(p) : legacyColor || presetColor(p));
  // A gear type (a condenser mic, a sub, a stagebox ...) has an icon of its own; it wins over a
  // guess from the name, which could only ever land on one of the few generic shapes.
  const gearIcon = explicit ? null : STAGE_PLOT_ICONS[gearIconId(attrs.element_type)];
  return {
    presetId: p.id,
    preset: p,
    category: categoryById(p.category),
    icon: gearIcon || p.icon,
    color,
    label: attrs.label || node?.name || '',
    w,
    h,
    scale: Number(attrs.scale) || (w / p.w),
    rotation: node?.canvas_rotation == null ? p.rotation : Number(node.canvas_rotation),
    // Only an explicit preset inherits a front chevron. A legacy speaker/mic that merely GUESSES
    // a directional preset must not grow one: the printed plan has no stored `directional` for it,
    // so canvas and PDF would disagree.
    directional: attrs.directional ?? (explicit ? p.directional : false),
    // A saved plot without stack_order (every existing one) renders in its original order.
    stackOrder: Number(attrs.stack_order) || 0,
    explicit: !!explicit,
  };
}
