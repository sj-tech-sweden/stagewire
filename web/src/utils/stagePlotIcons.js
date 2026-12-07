// Built-in stageplot icons. Every icon is ONE SVG path string in a unified 0 0 24 24 viewBox,
// drawn with `currentColor` as a stroke so it themes with the item colour, stays crisp at any zoom
// and prints cleanly. Keeping them as path data (not <img> or a CDN) means the same string can be
// rendered by an inline <svg>, by Konva.Path on the stageplot canvas and by a report, offline.
//
// The helpers keep the shapes readable: a circle is an arc pair, a rectangle a closed M/h/v run.
const circle = (cx, cy, r) =>
  `M${cx - r} ${cy} a${r} ${r} 0 1 0 ${2 * r} 0 a${r} ${r} 0 1 0 ${-2 * r} 0 Z`;
const rect = (x, y, w, h) => `M${x} ${y} h${w} v${h} h${-w} Z`;
const line = (x1, y1, x2, y2) => `M${x1} ${y1} L${x2} ${y2}`;
// M x y followed by more coordinate pairs means implicit linetos in both SVG and Konva.Path.
// Joining with ' L' produced "M4 L6 L20 ..." (a moveto with one coordinate), which silently
// dropped the whole polygon in Chromium and Konva.
const poly = (...points) => `M${points.join(' ')} Z`;

export const STAGE_PLOT_ICONS = {
  // Percussion & drums
  drum_kit: [
    circle(12, 15, 4.5),
    circle(8, 6.5, 2),
    circle(16, 6.5, 2),
    line(1.5, 9, 6, 10.5),
    line(18, 10.5, 22.5, 9),
    line(4, 11, 4, 18),
    line(20, 11, 20, 18),
  ].join(' '),
  percussion_pad: [
    rect(2.5, 6, 19, 12),
    rect(5, 8.5, 6, 4.5),
    rect(13, 8.5, 6, 4.5),
    rect(5, 14, 6, 2.5),
    rect(13, 14, 6, 2.5),
  ].join(' '),
  drum_riser: [
    rect(1.5, 3, 21, 18),
    line(1.5, 7.5, 22.5, 7.5),
    line(1.5, 16.5, 22.5, 16.5),
    line(5, 3, 5, 21),
    line(19, 3, 19, 21),
    line(2, 20, 6, 16),
    line(18, 20, 22, 16),
  ].join(' '),

  // Strings (guitars & bass)
  // The four string icons share one layout so they read as a family: neck and headstock up, body
  // down. What tells them apart is the body (double cutaway / waisted acoustic / long-horn bass /
  // big bowed bass) and the neck length, which stays recognisable even at 24 px.
  electric_guitar: [
    // double-cutaway body: two horns beside the neck, a rounded lower bout
    'M11 11 L10.2 11 C9.8 9.9 9.1 9.4 8.5 9.8 C7.5 10.4 7.4 12 6.5 13.4 C5.6 14.7 5.6 15.6 6.4 16.6 C7 17.4 7 18.2 7 19 C7 21.2 9 22.5 12 22.5 C15 22.5 17 21.2 17 19 C17 18.2 17 17.4 17.6 16.6 C18.4 15.6 18.4 14.7 17.5 13.4 C16.6 12 16.5 10.4 15.5 9.8 C14.9 9.4 14.2 9.9 13.8 11 L13 11',
    line(11, 11, 11, 5),
    line(13, 11, 13, 5),
    rect(10.4, 1.5, 3.2, 3.5),
    line(9.5, 14.5, 14.5, 14.5),
    line(9.5, 17.5, 14.5, 17.5),
  ].join(' '),
  acoustic_guitar: [
    // figure-eight body with a waist, a round sound hole and a bridge
    'M12 10 C9.5 10 8.3 11.3 8.3 13 C8.3 14.2 9 14.8 8 15.6 C6.8 16.5 6.5 17.5 6.5 19 C6.5 21.2 8.8 22.5 12 22.5 C15.2 22.5 17.5 21.2 17.5 19 C17.5 17.5 17.2 16.5 16 15.6 C15 14.8 15.7 14.2 15.7 13 C15.7 11.3 14.5 10 12 10 Z',
    circle(12, 15.2, 1.8),
    line(10, 19.5, 14, 19.5),
    line(11.2, 10, 11.2, 4.5),
    line(12.8, 10, 12.8, 4.5),
    rect(10.6, 1.5, 2.8, 3),
  ].join(' '),
  bass_guitar: [
    // a bass: smaller offset body (one long upper horn), a much longer neck and a four-tuner head
    'M11.2 14 L9.8 14 C8.6 13.9 7.6 14.4 7.6 15.7 C7.6 17 8.6 17.6 8.6 18.9 C8.6 21 10.2 22.5 12.4 22.5 C14.6 22.5 16.2 21 16.2 18.9 C16.2 17.6 17 17 17 15.7 C17 14.6 16.2 14 15 14 L13.4 14',
    line(11.2, 14, 11.2, 5),
    line(13.4, 14, 13.4, 5),
    'M10.6 5 L10.6 0.8 L14 0.8 L14 5 Z',
    line(8.9, 2, 10.6, 2),
    line(8.9, 3.8, 10.6, 3.8),
    line(9.8, 17, 15, 17),
    line(9.8, 19.5, 15, 19.5),
  ].join(' '),
  upright_bass: [
    // a double bass: a tall waisted body with f-holes, a long neck and scroll and an end pin
    'M12 7 C9.6 7 8.6 8.4 8.6 10 C8.6 11.2 9.4 11.7 8.7 12.6 C7.6 13.9 7 14.8 7 16.6 C7 19.4 9 21 12 21 C15 21 17 19.4 17 16.6 C17 14.8 16.4 13.9 15.3 12.6 C14.6 11.7 15.4 11.2 15.4 10 C15.4 8.4 14.4 7 12 7 Z',
    line(12, 7, 12, 2.3),
    'M12 2.3 C12 0.9 10.6 0.8 10.6 1.9',
    line(10.2, 14, 10.2, 18),
    line(13.8, 14, 13.8, 18),
    line(10.6, 17, 13.4, 17),
    line(12, 21, 12, 23.3),
  ].join(' '),
  guitar_amp: [
    // a combo amp: knobs along the top, a speaker behind the grille cloth
    rect(3, 3.5, 18, 17),
    line(3, 8, 21, 8),
    ...[6.5, 10, 13.5, 17].map((x) => circle(x, 5.8, 0.8)),
    circle(12, 14.3, 4),
    circle(12, 14.3, 1.2),
  ].join(' '),

  // Keys & electronic
  keyboard: [
    // a keyboard: white keys and the raised black keys in their groups of two and three
    rect(1.5, 6, 21, 12),
    ...[5, 8.5, 12, 15.5, 19].map((x) => line(x, 12, x, 18)),
    ...[4.2, 7.4, 13.4, 16.6, 19.8].map((x) => rect(x - 0.9, 6, 1.8, 6)),
  ].join(' '),
  grand_piano: [
    'M3 4 h13 c4 0 6 4 6 8 c0 4 -2 8 -6 8 H3 Z',
    'M3 4 v16',
    line(3, 9, 16, 9),
    line(3, 15, 16, 15),
    line(12, 20, 12, 23),
    line(20, 20, 20, 23),
  ].join(' '),
  dj_rig: [
    rect(1.5, 6, 21, 12),
    circle(6.5, 12, 3),
    circle(17.5, 12, 3),
    rect(10.5, 7, 3, 10),
    line(11, 9, 12.5, 9),
    line(11, 12, 12.5, 12),
    line(11, 15, 12.5, 15),
  ].join(' '),
  laptop_tracks: [
    poly(4, 6, 20, 6, 21.5, 17, 2.5, 17),
    rect(6, 7.5, 12, 8),
    line(2, 17.5, 22, 17.5),
    line(9, 19, 15, 19),
  ].join(' '),

  // Vocals & speech
  vocal_mic_stand: [
    circle(12, 5, 2.5),
    line(12, 7.5, 12, 19),
    line(8, 21, 16, 21),
    line(12, 19, 8, 21),
    line(12, 19, 16, 21),
  ].join(' '),
  wireless_handheld: [
    // the handheld mic with radio waves beside it
    circle(9.5, 6, 3.4),
    line(6.4, 6, 12.6, 6),
    'M7.8 9.3 L8.4 20.2 C8.5 21.2 10.5 21.2 10.6 20.2 L11.2 9.3',
    'M16 4 a3.6 3.6 0 0 1 0 4',
    'M18.6 2.4 a6.8 6.8 0 0 1 0 7.2',
  ].join(' '),
  lectern: [
    // a lectern: a sloped top on a column, with a gooseneck mic
    poly(4, 8, 20, 8, 17.5, 12, 6.5, 12),
    rect(8, 12, 8, 8.5),
    line(5.5, 21, 18.5, 21),
    'M16 8 C16 4.5 13 5.5 13 2.5',
    circle(13, 2, 0.9),
  ].join(' '),

  // Brass, winds & orchestral
  horn_brass: [
    'M3 9 h9 l6 -4 v14 l-6 -4 H3 Z',
    line(3, 9, 3, 15),
    line(6, 9, 6, 15),
    line(9, 9, 9, 15),
    circle(5, 17.5, 1),
    circle(9, 17.5, 1),
  ].join(' '),
  bowed_string: [
    // a violin or cello: waisted body, bridge, f-holes, neck and scroll, with the bow across it
    'M12 8.5 C10 8.5 9 9.8 9 11.3 C9 12.4 9.8 12.8 9.2 13.6 C8.4 14.6 7.8 15.4 7.8 16.8 C7.8 19 9.5 20.5 12 20.5 C14.5 20.5 16.2 19 16.2 16.8 C16.2 15.4 15.6 14.6 14.8 13.6 C14.2 12.8 15 12.4 15 11.3 C15 9.8 14 8.5 12 8.5 Z',
    line(12, 8.5, 12, 3),
    circle(12, 2.2, 0.9),
    line(10.4, 15.6, 13.6, 15.6),
    line(10.2, 13.4, 10.2, 17.4),
    line(13.8, 13.4, 13.8, 17.4),
    line(3.5, 20.5, 20.5, 6),
  ].join(' '),

  // Stage monitoring & technical
  floor_wedge: [
    poly(4, 8, 20, 8, 22, 19, 2, 19),
    circle(12, 14, 3),
    line(4, 8, 2, 19),
    line(20, 8, 22, 19),
  ].join(' '),
  // The ONE outlet icon: a wall socket (round plate, two pin holes, earth contacts). The stage plot
  // `power_drop` preset, the outlet markers on the map and the power lists all draw this same path.
  outlet: [
    circle(12, 12, 9),
    circle(9, 12, 1.2),
    circle(15, 12, 1.2),
    line(12, 4.2, 12, 7),
    line(12, 17, 12, 19.8),
  ].join(' '),
  camera_position: [
    rect(2, 8, 12, 9),
    poly(14, 10, 21, 5, 21, 20, 14, 15),
    rect(6, 5, 5, 3),
    line(17, 4, 22, 2),
    line(17, 21, 22, 23),
  ].join(' '),
  // Existing speaker_main/sub/delay plot elements are not in the curated catalogue, but they
  // still need a readable silhouette instead of the generic node.
  pa_speaker: [
    rect(6, 4, 12, 18),
    circle(12, 9, 2.2),
    circle(12, 15.5, 3.2),
    line(8, 20.5, 16, 20.5),
  ].join(' '),

  // Gear: one icon per kind of microphone, speaker, stage I/O and rack. These are what the gear
  // dropdown places (GEAR_ELEMENTS in plotObjects.js names them by `iconId`), so a mic or a speaker
  // reads as what it is on the plan instead of one generic symbol.
  mic_handheld: [
    // ball grille on a tapered handle: the vocal / dynamic mic
    circle(12, 6, 3.7),
    line(8.6, 6, 15.4, 6),
    'M10.2 9.5 L10.8 20.4 C10.9 21.4 13.1 21.4 13.2 20.4 L13.8 9.5',
    line(10.5, 12.5, 13.5, 12.5),
  ].join(' '),
  mic_condenser: [
    // slim pencil body with a capped grille end on an XLR base: overheads, acoustic sources
    'M10.2 15 V5.5 C10.2 3.2 13.8 3.2 13.8 5.5 V15 Z',
    line(10.2, 7.5, 13.8, 7.5),
    line(10.2, 9.5, 13.8, 9.5),
    rect(9.2, 15, 5.6, 3),
    line(12, 18, 12, 22),
  ].join(' '),
  mic_lavalier: [
    // tiny capsule on a wire to a bodypack with its antenna: lav / headset
    'M10.5 4.8 C10.5 2.8 13.5 2.8 13.5 4.8 V8 H10.5 Z',
    'M12 8 C12 13 8.5 12 8.5 16 C8.5 19.5 12.5 20 14.5 19',
    rect(14.5, 14, 6, 8),
    line(18.5, 14, 18.5, 10.5),
  ].join(' '),
  mic_boundary: [
    // a flat plate with a low dome capsule: boundary / PZM on a table or the floor
    'M3 18 L21 18 L19 21.5 L5 21.5 Z',
    'M8.5 18 C8.5 12.5 15.5 12.5 15.5 18',
    line(12, 14.2, 12, 18),
  ].join(' '),
  mic_clip: [
    // a gooseneck from a clip up to a small capsule: clip-on instrument mic
    circle(6.5, 19, 2.6),
    'M8 17.2 C11 13.5 15 14.5 15 10.5',
    'M13.3 10.5 V5.2 C13.3 3.2 16.7 3.2 16.7 5.2 V10.5 Z',
  ].join(' '),

  speaker_main: [
    // two-way main: horn on top, two woofers below
    rect(4, 2.5, 16, 19),
    rect(9, 5, 6, 3),
    circle(8.5, 15, 3),
    circle(15.5, 15, 3),
  ].join(' '),
  speaker_sub: [
    // a squat box that is nearly all woofer, with a port slot
    rect(2.5, 4, 19, 16),
    circle(12, 13, 5.6),
    circle(12, 13, 2),
    line(6, 6.5, 18, 6.5),
  ].join(' '),
  speaker_delay: [
    // small tapered cabinet: horn and one woofer
    poly(6, 3.5, 18, 3.5, 16, 20.5, 8, 20.5),
    circle(12, 8, 1.4),
    circle(12, 14.5, 3.2),
  ].join(' '),
  speaker_wedge: [
    // a floor wedge in profile with its cone on the sloped face
    poly(2, 20, 22, 20, 22, 15, 6, 5, 2, 8),
    circle(13.5, 13.2, 2.4),
    line(2, 20, 2, 8),
  ].join(' '),
  speaker_side: [
    // a tall cabinet on a stand: side fill
    rect(7, 2, 10, 13),
    circle(12, 5.5, 1.3),
    circle(12, 11, 2.6),
    line(12, 15, 12, 20.5),
    line(8, 21.5, 16, 21.5),
    line(12, 20.5, 8, 21.5),
    line(12, 20.5, 16, 21.5),
  ].join(' '),
  speaker_column: [
    // a slim column with a row of small drivers
    rect(8, 1.5, 8, 19),
    ...[5, 9, 13, 17].map((y) => circle(12, y, 1.3)),
    line(6.5, 22.5, 17.5, 22.5),
  ].join(' '),

  stagebox: [
    // analog stagebox: two rows of XLR sockets
    rect(2, 5, 20, 14),
    ...[6, 10, 14, 18].flatMap((x) => [circle(x, 9.5, 1.6), circle(x, 14.5, 1.6)]),
  ].join(' '),
  stagebox_digital: [
    // digital stagebox: a display and a few network / audio ports
    rect(2, 5, 20, 14),
    rect(4, 7, 8, 5),
    circle(16, 9.5, 1.4),
    circle(19.5, 9.5, 1.4),
    line(4, 15, 20, 15),
    ...[5, 8, 11, 14, 17].map((x) => line(x, 15, x, 17.5)),
  ].join(' '),
  splitter: [
    // one input fanned out to three outputs: split / snake
    rect(7, 8, 10, 8),
    line(2, 12, 7, 12),
    line(17, 10, 22, 5.5),
    line(17, 12, 22, 12),
    line(17, 14, 22, 18.5),
  ].join(' '),
  di_box: [
    // a small box with an XLR on one side and a jack on the other
    rect(3.5, 6.5, 17, 11),
    circle(8.5, 12, 2.6),
    circle(8.5, 12, 0.8),
    line(13, 9.5, 13, 14.5),
    circle(17, 12, 1.4),
  ].join(' '),
  wireless_rx: [
    // a receiver with two antennas, a display and a level LED
    rect(3, 10, 18, 11),
    line(7, 10, 5, 3),
    line(17, 10, 19, 3),
    rect(11, 13, 7, 4),
    circle(7, 15.5, 1.3),
  ].join(' '),
  iem_tx: [
    // an in-ear transmitter: a rack unit with radio waves over it
    rect(3, 13, 18, 8),
    'M8.5 9.5 a5 5 0 0 1 7 0',
    'M6 7 a8.5 8.5 0 0 1 12 0',
    circle(12, 11.2, 0.5),
    rect(5, 15.5, 5, 3),
    circle(16, 17, 1.2),
  ].join(' '),
  amp_rack: [
    // a rack with three amplifier units
    rect(3, 2.5, 18, 19),
    rect(5, 4.5, 14, 3.8),
    rect(5, 10, 14, 3.8),
    rect(5, 15.5, 14, 3.8),
    circle(7.4, 6.4, 0.7),
    circle(7.4, 11.9, 0.7),
    circle(7.4, 17.4, 0.7),
  ].join(' '),
  power_distro: [
    // a distribution box: three sockets and a bolt
    rect(3, 4, 18, 16),
    circle(7.5, 14, 2),
    circle(12, 14, 2),
    circle(16.5, 14, 2),
    'M12.8 6 L10.8 9 H13 L11.4 11.4',
  ].join(' '),
  network_switch: [
    // a network switch: a row of ports
    rect(2, 8, 20, 8),
    ...[4, 7.6, 11.2, 14.8, 18.4].map((x) => rect(x, 10.6, 2, 3.2)),
  ].join(' '),

  // Fallback
  generic_item: [rect(4, 4, 16, 16), line(8, 12, 16, 12), line(12, 8, 12, 16)].join(' '),
};

// The old id of the outlet icon, which saved plots still use.
STAGE_PLOT_ICONS.power_drop = STAGE_PLOT_ICONS.outlet;
// These two decorative presets became gear (the gear dropdown places them); saved plots that still use
// the old ids draw the gear icon, so one kind of thing never has two different symbols.
STAGE_PLOT_ICONS.stagebox_drop = STAGE_PLOT_ICONS.stagebox;
STAGE_PLOT_ICONS.iem_station = STAGE_PLOT_ICONS.iem_tx;

// Unknown or missing icons fall back to the neutral generic node rather than rendering nothing.
export function stagePlotIcon(id) {
  return STAGE_PLOT_ICONS[id] || STAGE_PLOT_ICONS.generic_item;
}
