// Stockwire catalog products arrive as devices whose `kind` is the Stockwire category
// (e.g. "Speakers"). The acoustic model only knows plot elements of a speaker type, so such a
// device has to be converted into one. These helpers guess which type from the words a rental
// catalog actually carries; the convert dialog always lets the user override the guess.

// Only types the server models as emitters (api/app/domains/audio/coverage.py). `monitor` is a
// stage plot object but is deliberately not a coverage emitter, so it is not a convert target.
export const SPEAKER_TARGET_TYPES = [
  'speaker_main',
  'speaker_sub',
  'speaker_delay',
  'speaker_side',
  'speaker_column',
];

const textOf = (device) =>
  [device?.kind, device?.name, device?.attributes?.device_type, device?.stockwire_product_name]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();

// Subwoofer cues: the plain word, plus model codes common in rental catalogs (Yamaha DXS,
// QSC KS, JBL SRX800 subs). These are guesses from the name, not facts about the product.
const SUB_CUES = /\b(sub|subs|subwoofer|subwoofers|dxs\s*\d+|ks\s*\d{2,3}|srx\s*8\d{2}s?p?)\b/i;
const SIDE_CUES = /\b(side\s*fill|sidefill|sidfill)\b/i;
const COLUMN_CUES = /\b(column|pelare|pelar\w*)\b/i;
const DELAY_CUES = /\b(delay|delays|front\s*fill|out\s*fill|fill)\b/i;
const LIKE_CUES = /\b(speakers?|subwoofers?|loudspeakers?|högtalare|dxs\s*\d+|ks\s*\d{2,3}|srx\s*8\d{2}s?p?)\b/i;

// A device the convert button makes sense for. Only gear typed as a speaker, or catalog gear
// whose name/category says speaker: a cable or a light with "speaker" in its name is not a
// cabinet, and turning one into an emitter would corrupt the level map.
const GEAR_KINDS = new Set(['speaker', 'subwoofer', 'loudspeaker']);
export function isSpeakerLike(device) {
  if (!device || device.kind === 'plot_element') return false;
  const kind = String(device.kind || '').toLowerCase();
  if (GEAR_KINDS.has(kind)) return true;
  if (!device.stockwire_product_id) return false;
  return LIKE_CUES.test(textOf(device));
}

// Automatic classification, overridable in the dialog. Order matters: a "DXS15" in a "Speakers"
// category is a sub, while a plain "Speakers" cabinet is a main.
export function suggestSpeakerType(device) {
  const text = textOf(device);
  if (SUB_CUES.test(text)) return 'speaker_sub';
  if (SIDE_CUES.test(text)) return 'speaker_side';
  if (COLUMN_CUES.test(text)) return 'speaker_column';
  if (DELAY_CUES.test(text)) return 'speaker_delay';
  return 'speaker_main';
}
