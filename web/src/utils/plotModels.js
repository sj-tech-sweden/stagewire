// Which built-in 3D model (@sj-tech-sweden/3d-models) an item on the plan is drawn with when it has
// no Stockwire product with a model. How high such an item is when no height is set is in
// placement.js. What isn't listed stays a box: a custom item is nothing in particular, a
// multicore is a run of cable, and a projection screen is the flat picture a projector's image has to fit.
//
// A model's front looks the way the item's arrow points. `turn: 180` is for two kinds of things:
// what someone stands behind and plays or operates (its front is the player's side, and the player
// is behind the arrow), and instruments that, like a performer, face the audience when not turned.
// The grand piano has its keys to the left, as its icon on the plan has.
import { gearPresetForDevice } from './plotObjects';
import { guessPresetId, presetById } from './stagePlotPresets';
import { isPlotElement } from './workspace/core';

const model = (base, turn = 0) => Object.freeze({ base, turn });

// By the plot element's type, which for an item from the "Add object" menu is its preset's id.
const MODELS = {
  // furniture and the stage
  table: model('table'),
  chair: model('chair'),
  bench: model('bench'),
  riser: model('stage_deck'),
  dais: model('stage_deck'),
  drum_riser: model('stage_deck'),
  lectern: model('lectern'),
  // instruments and playback
  drum_kit: model('drum_kit', 180),
  electric_guitar: model('electric_guitar', 180),
  acoustic_guitar: model('acoustic_guitar', 180),
  bass_guitar: model('bass_guitar', 180),
  upright_bass: model('double_bass', 180),
  bowed_string: model('cello', 180),
  horn_brass: model('trumpet', 180),
  guitar_amp: model('guitar_amp'),
  keyboard: model('keyboard', 180),
  grand_piano: model('grand_piano', 270),
  dj_rig: model('dj_controller', 180),
  laptop_tracks: model('laptop', 180),
  // microphones: on the plan a microphone is where its stand is
  microphone: model('mic_stand'),
  mic_condenser: model('mic_stand'),
  vocal_mic_stand: model('mic_stand'),
  mic_lavalier: model('headset_mic'),
  mic_boundary: model('boundary_mic'),
  mic_clip: model('microphone'),
  wireless_handheld: model('microphone'),
  // speakers
  speaker: model('speaker'),
  speaker_main: model('speaker'),
  speaker_delay: model('speaker'),
  speaker_side: model('speaker'),
  speaker_sub: model('subwoofer'),
  speaker_column: model('column_speaker'),
  pa_speaker: model('speaker'),
  monitor: model('stage_monitor'),
  floor_wedge: model('stage_monitor'),
  // stage I/O, racks and power
  stagebox: model('stage_box'),
  stagebox_digital: model('stage_box'),
  stagebox_drop: model('stage_box'),
  split: model('stage_box'),
  di: model('di_box'),
  wireless_receiver: model('wireless_receiver'),
  iem_transmitter: model('wireless_receiver'),
  iem_station: model('wireless_receiver'),
  amp_rack: model('rack_case'),
  power_distro: model('power_distro'),
  network_switch: model('network_switch'),
  mixer: model('mixer', 180),
  // video and lighting (a fixture with a type is drawn by the viewer, moving and lit)
  camera: model('camera'),
  camera_position: model('camera'),
  projector: model('projector'),
  switcher: model('video_switcher', 180),
  movingLight: model('moving_head'),
  staticLight: model('par_light'),
  ledFixture: model('led_bar'),
  hazer: model('hazer'),
};
const PEOPLE = new Set(['performer', 'choir']); // drawn as figures
const ownModel = (key) => (Object.hasOwn(MODELS, key) ? MODELS[key] : null);

// The model for an item, as { base, turn }, or null for a box. Most specific first: the look picked
// by hand, the item's type, and then the same guess from its name that gives it its icon on the plan.
export function plotModelFor(device) {
  const attrs = device?.attributes || {};
  if (!isPlotElement(device || {})) {
    return ownModel(gearPresetForDevice(device)?.type) || ownModel(device?.kind);
  }
  if (PEOPLE.has(attrs.element_type) || attrs.element_type === 'screen') return null;
  if (presetById(attrs.preset_id)) return ownModel(attrs.preset_id);
  return ownModel(attrs.element_type) || ownModel(guessPresetId([device.name, attrs.label].filter(Boolean).join(' ')));
}
