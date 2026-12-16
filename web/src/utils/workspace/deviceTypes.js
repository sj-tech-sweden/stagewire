// Workspace helpers: device types, their signals and connector choices.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
export const DEVICE_TYPES = [
  'digital_stagebox',
  'analog_stagebox',
  'mixer',
  'split',
  'network',
  'direct',
  'switcher',
  'router',
  'multiviewer',
  'camera',
  'lens',
  'ptz_camera',
  'computer',
  'patchbay',
  'converter',
  'encoder',
  'recorder',
  'screen',
  'projector',
  'fixture',
  'wireless_receiver',
  'other',
];

export const IO_DEVICE_TYPES = ['mixer', 'switcher', 'router', 'multiviewer'];
export const CAMERA_TYPES = ['camera', 'ptz_camera'];

// Audio gear that is actively powered (needs a mains inlet) versus passive source gear
// (microphones, mic stands, DIs, instruments). Passive gear defaults to no power inlet.
export const POWERED_AUDIO_TYPES = new Set([
  'mixer',
  'switcher',
  'router',
  'multiviewer',
  'digital_stagebox',
  'analog_stagebox',
  'split',
  'patchbay',
  'converter',
  'encoder',
  'network',
  'computer',
  'recorder',
  'wireless_receiver',
]);

export function signalForType(type) {
  if (type === 'fixture') return 'dmx';
  if (['camera', 'ptz_camera', 'lens', 'screen', 'projector', 'switcher', 'multiviewer'].includes(type)) {
    return 'video';
  }
  return 'audio';
}

export const slug = (connector) => String(connector || '').toLowerCase() || 'x';

// A connector group is what the editor shows for a device's connectors: a direction ('in', 'out'
// or 'both'), a connector type and how many of them. The graph has no bidirectional port, so a
// 'both' group is stored as two ports (one in, one out) with the same connector and count, and
// shown as one group again when a matching in/out pair is found.
export const CONNECTOR_CHOICES = [
  { value: 'xlr3', label: 'XLR 3-pin' },
  { value: 'xlr5', label: 'XLR 5-pin' },
  { value: 'trs', label: 'TRS / jack' },
  { value: 'speakon', label: 'Speakon' },
  { value: 'dante', label: 'Dante' },
  { value: 'dsnake', label: 'dSnake' },
  { value: 'aes50', label: 'AES50' },
  { value: 'madi', label: 'MADI' },
  { value: 'avb', label: 'AVB' },
  { value: 'ethernet', label: 'Ethernet (RJ45)' },
  { value: 'ethercon', label: 'etherCON' },
  { value: 'fiber', label: 'Fibre' },
  { value: 'sdi', label: 'SDI' },
  { value: 'hdmi', label: 'HDMI' },
  { value: 'displayport', label: 'DisplayPort' },
  // Video transports the quick-add templates use (issue #195). `displayport`/`fiber` are
  // physical/alt-mode links; NDI, USB-C and SRT are the ones a template port actually names.
  { value: 'ndi', label: 'NDI' },
  { value: 'usb-c', label: 'USB-C' },
  { value: 'srt', label: 'SRT' },
  { value: 'bnc', label: 'BNC' },
  { value: 'usb', label: 'USB' },
  { value: 'dmx', label: 'DMX (XLR 5)' },
  { value: 'powercon', label: 'powerCON' },
  { value: 'schuko', label: 'Schuko' },
  { value: 'cee16', label: 'CEE 16 A' },
];

// One-tap additions for the connector editor. Adding one that already exists adds to its count.
// The digital transports (Dante/dSnake/AES50/AVB/MADI) and the switched fabric (Ethernet) carry
// audio *over* the network, so their link signal is `data` (not `audio`): that is what lets Phase E
// route Dante/network flows as `data` edges and still be treated as a feed signal by the stagebox
// walk. Adding `signal` here means a device built from a preset gets the right port signal without a
// manual step.