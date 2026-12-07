// Things that go on the plot but are not devices: people, instruments and furniture. They give the
// plan context and, when linked, enrich the lists (a performer linked to a microphone or a channel
// puts their name on the channel). Sizes are cm; `labelKey` is an i18n key under stagePlot.types.
export const OBJECT_TYPES = [
  { type: 'performer', labelKey: 'stagePlot.types.performer', icon: 'person', color: '#35A853', w: 60, h: 60 },
  { type: 'instrument', labelKey: 'stagePlot.types.instrument', icon: 'music_note', color: '#26A69A', w: 90, h: 60 },
  { type: 'table', label: 'Table', labelKey: 'workspace.objectTable', icon: 'table_restaurant', color: '#8D6E63', w: 160, h: 80 },
  { type: 'chair', label: 'Chair', labelKey: 'workspace.objectChair', icon: 'chair', color: '#A1887F', w: 45, h: 45 },
  // 180 x 40 cm: a seating-row bench; resize it per row in the inspector
  { type: 'bench', label: 'Bench', labelKey: 'workspace.objectBench', icon: 'event_seat', color: '#6D4C41', w: 180, h: 40 },
  { type: 'riser', labelKey: 'stagePlot.types.riser', icon: 'layers', color: '#607D8B', w: 180, h: 90 },
  { type: 'dais', labelKey: 'stagePlot.types.dais', icon: 'crop_16_9', color: '#78909C', w: 220, h: 120 },
  { type: 'screen', labelKey: 'stagePlot.types.screen', icon: 'tv', color: '#78909C', w: 200, h: 20 },
  { type: 'custom', label: 'Custom', labelKey: 'stagePlot.custom', icon: 'add', color: '#90A4AE', w: 60, h: 60 },
];

// Gear that is drawn on the plot as an element and linked to a device (`deviceType`; `createDevice`
// makes one when no unplaced device of that type exists). Speakers carry the coverage they throw
// (angle in degrees, distance in metres) and face the audience by default.
export const GEAR_ELEMENTS = [
  // `iconId` names the stroked SVG icon (stagePlotIcons.js) the gear is drawn with, in the dropdown
  // and on the plan; `icon` stays the Material fallback. `createDevice` makes a device to link when
  // none is free; `reuse: false` keeps it from taking an unrelated free device of the same generic
  // type (several kinds share `other`, so "a free device of that type" would be anything).
  // Microphones
  { type: 'microphone', labelKey: 'stagePlot.types.microphone', icon: 'mic', iconId: 'mic_handheld', color: '#AB47BC', w: 26, h: 26, group: 'audio' },
  { type: 'mic_condenser', labelKey: 'stagePlot.types.micCondenser', icon: 'mic', iconId: 'mic_condenser', color: '#9C27B0', w: 26, h: 26, deviceType: 'other', createDevice: true, reuse: false, group: 'audio' },
  { type: 'mic_lavalier', labelKey: 'stagePlot.types.micLavalier', icon: 'mic', iconId: 'mic_lavalier', color: '#BA68C8', w: 24, h: 24, deviceType: 'other', createDevice: true, reuse: false, group: 'audio' },
  { type: 'mic_boundary', labelKey: 'stagePlot.types.micBoundary', icon: 'mic', iconId: 'mic_boundary', color: '#8E24AA', w: 30, h: 24, deviceType: 'other', createDevice: true, reuse: false, group: 'audio' },
  { type: 'mic_clip', labelKey: 'stagePlot.types.micClip', icon: 'mic', iconId: 'mic_clip', color: '#CE93D8', w: 24, h: 24, deviceType: 'other', createDevice: true, reuse: false, group: 'audio' },
  // Speakers (they carry coverage and feed the sound coverage layer)
  { type: 'speaker_main', labelKey: 'stagePlot.types.speakerMain', icon: 'volume_up', iconId: 'speaker_main', color: '#FF7043', w: 42, h: 72, coverageAngle: 90, coverageDistance: 30, rotation: 180, group: 'audio', speaker: true },
  { type: 'speaker_sub', labelKey: 'stagePlot.types.speakerSub', icon: 'graphic_eq', iconId: 'speaker_sub', color: '#F4511E', w: 60, h: 60, coverageAngle: 360, coverageDistance: 15, rotation: 180, group: 'audio', speaker: true },
  { type: 'speaker_delay', labelKey: 'stagePlot.types.speakerDelay', icon: 'speaker', iconId: 'speaker_delay', color: '#FFA726', w: 42, h: 60, coverageAngle: 60, coverageDistance: 40, rotation: 180, group: 'audio', speaker: true },
  { type: 'speaker_side', labelKey: 'stagePlot.types.speakerSide', icon: 'speaker', iconId: 'speaker_side', color: '#FF8A65', w: 40, h: 50, coverageAngle: 90, coverageDistance: 15, rotation: 180, group: 'audio', speaker: true },
  { type: 'speaker_column', labelKey: 'stagePlot.types.speakerColumn', icon: 'speaker', iconId: 'speaker_column', color: '#FFB74D', w: 22, h: 30, coverageAngle: 100, coverageDistance: 20, rotation: 180, group: 'audio', speaker: true },
  { type: 'monitor', label: 'Monitor', labelKey: 'workspace.objectMonitor', icon: 'headphones', iconId: 'speaker_wedge', color: '#26C6DA', w: 46, h: 36, coverageAngle: 60, coverageDistance: 8, group: 'audio', speaker: true },
  // Stage I/O
  { type: 'stagebox', labelKey: 'stagePlot.types.stagebox', icon: 'dns', iconId: 'stagebox', color: '#5C6BC0', w: 48, h: 30, deviceType: 'analog_stagebox', createDevice: true, group: 'audio' },
  { type: 'stagebox_digital', labelKey: 'stagePlot.types.stageboxDigital', icon: 'dns', iconId: 'stagebox_digital', color: '#3F51B5', w: 48, h: 30, deviceType: 'digital_stagebox', createDevice: true, group: 'audio' },
  { type: 'split', labelKey: 'stagePlot.types.split', icon: 'call_split', iconId: 'splitter', color: '#7986CB', w: 40, h: 30, deviceType: 'split', createDevice: true, group: 'audio' },
  { type: 'di', label: 'DI', labelKey: 'workspace.objectDi', icon: 'crop_square', iconId: 'di_box', color: '#5C6BC0', w: 24, h: 18, group: 'audio' },
  { type: 'multicore', label: 'Multicore', labelKey: 'workspace.objectMulticore', icon: 'cable', color: '#8D6E63', w: 32, h: 120, group: 'audio' },
  { type: 'wireless_receiver', labelKey: 'stagePlot.types.wirelessReceiver', icon: 'settings_input_antenna', iconId: 'wireless_rx', color: '#7E57C2', w: 48, h: 48, group: 'audio' },
  { type: 'iem_transmitter', labelKey: 'stagePlot.types.iemTransmitter', icon: 'settings_input_antenna', iconId: 'iem_tx', color: '#9575CD', w: 48, h: 30, deviceType: 'other', createDevice: true, reuse: false, group: 'audio' },
  // Racks and power
  { type: 'amp_rack', labelKey: 'stagePlot.types.ampRack', icon: 'view_agenda', iconId: 'amp_rack', color: '#78909C', w: 60, h: 60, deviceType: 'other', createDevice: true, reuse: false, group: 'audio' },
  { type: 'power_distro', labelKey: 'stagePlot.types.powerDistro', icon: 'electrical_services', iconId: 'power_distro', color: '#FFA000', w: 40, h: 30, deviceType: 'other', createDevice: true, reuse: false, group: 'audio' },
  { type: 'network_switch', labelKey: 'stagePlot.types.networkSwitch', icon: 'hub', iconId: 'network_switch', color: '#26A69A', w: 48, h: 25, deviceType: 'network', createDevice: true, group: 'audio' },
  { type: 'mixer', labelKey: 'stagePlot.types.mixer', icon: 'tune', color: '#7E57C2', w: 90, h: 45, deviceType: 'mixer', group: 'audio' },
  { type: 'camera', labelKey: 'stagePlot.types.camera', icon: 'videocam', color: '#42A5F5', w: 40, h: 30, deviceType: 'camera', createDevice: true, group: 'video' },
  { type: 'projector', labelKey: 'stagePlot.types.projector', icon: 'slideshow', color: '#AB47BC', w: 40, h: 25, deviceType: 'projector', createDevice: true, group: 'video' },
  { type: 'switcher', labelKey: 'stagePlot.types.switcher', icon: 'memory', color: '#26A69A', w: 80, h: 45, deviceType: 'switcher', group: 'video' },
  { type: 'movingLight', labelKey: 'stagePlot.types.movingLight', icon: 'light_mode', color: '#FFCA28', w: 40, h: 30, deviceType: 'fixture', createDevice: true, group: 'lighting' },
  { type: 'staticLight', labelKey: 'stagePlot.types.staticLight', icon: 'highlight', color: '#FFA726', w: 36, h: 24, deviceType: 'fixture', createDevice: true, group: 'lighting' },
  { type: 'ledFixture', labelKey: 'stagePlot.types.ledFixture', icon: 'view_week', color: '#FFEE58', w: 90, h: 22, deviceType: 'fixture', createDevice: true, group: 'lighting' },
  { type: 'hazer', labelKey: 'stagePlot.types.hazer', icon: 'cloud', color: '#BDBDBD', w: 30, h: 30, deviceType: 'fixture', createDevice: true, group: 'lighting' },
];

// The icon id of a gear type (undefined for the types that have none): the plan draws this instead
// of guessing one from the device name.
export const gearIconId = (type) => GEAR_ELEMENTS.find((g) => g.type === type)?.iconId;

export const SPEAKER_TYPES = new Set(GEAR_ELEMENTS.filter((g) => g.speaker).map((g) => g.type));
export const isSpeakerType = (type) => SPEAKER_TYPES.has(type);

export const objectType = (type) =>
  OBJECT_TYPES.find((o) => o.type === type) || GEAR_ELEMENTS.find((o) => o.type === type) || null;

// Colour a plot element is drawn with on the canvas (null for types without one).
export const objectColor = (element) => objectType(element?.attributes?.element_type)?.color || null;
