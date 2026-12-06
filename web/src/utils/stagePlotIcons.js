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
  electric_guitar: [
    'M6 13 c-2 1 -3 4 -2 6 c1 2 4 2 6 1 c2 -1 3 -3 5 -3 c2 0 3 2 5 1 c2 -1 2 -4 0 -5 c-2 -1 -3 0 -5 -1 L9 4 L7 3 L6 5 L8 12 Z',
    line(12, 8, 15, 5),
    circle(18.5, 10.5, 1),
  ].join(' '),
  acoustic_guitar: [
    'M12 7 c-3 0 -5 2 -5 5 c0 2 -1 3 -3 4 c-2 1 -2 5 1 6 c3 1 5 -1 7 -1 c2 0 4 2 7 1 c3 -1 3 -5 1 -6 c-2 -1 -3 -2 -3 -4 c0 -3 -2 -5 -5 -5 Z',
    circle(12, 14, 2.2),
    line(12, 7, 12, 2),
    line(10, 2, 14, 2),
  ].join(' '),
  bass_guitar: [
    'M5 14 c-2 1 -2 4 0 5 c2 1 4 0 5 -1 c1 -1 2 -2 4 -2 c2 0 3 2 5 1 c2 -1 2 -4 0 -5 c-2 -1 -3 0 -5 -1 L9 3 L7 2 L6 4 L8 13 Z',
    line(12, 7, 16, 3),
    line(15, 2, 18, 5),
  ].join(' '),
  upright_bass: [
    'M12 3 c-3 0 -5 3 -5 7 c0 3 -1 5 -3 6 c-1 1 -1 5 2 5 c2 0 3 -2 6 -2 c3 0 4 2 6 2 c3 0 3 -4 2 -5 c-2 -1 -3 -3 -3 -6 c0 -4 -2 -7 -5 -7 Z',
    line(12, 21, 12, 23),
    line(10.5, 2, 13.5, 2),
  ].join(' '),
  guitar_amp: [
    rect(3, 5, 18, 15),
    rect(5, 7, 14, 8),
    line(3, 17, 21, 17),
    circle(8, 18.5, 0.8),
    circle(16, 18.5, 0.8),
  ].join(' '),

  // Keys & electronic
  keyboard: [
    rect(1.5, 5, 21, 13),
    line(1.5, 8, 22.5, 8),
    ...[4, 7, 11, 14, 18].map((x) => line(x, 5, x, 8)),
    line(2, 10, 22, 10),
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
    'M7 3 l3 3 l-2 2 l-3 -3 Z',
    line(8, 8, 17, 17),
    'M16 14 l4 4 c1 1 1 3 0 4 c-1 1 -3 1 -4 0 l-4 -4 Z',
    line(11, 11, 14, 14),
  ].join(' '),
  lectern: [
    poly(4, 8, 20, 8, 17, 12, 7, 12),
    line(12, 12, 12, 21),
    line(8, 21, 16, 21),
    line(12, 8, 12, 4),
    'M12 4 c2 -2 4 -2 5 -1',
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
    'M12 2 c-2 0 -3 2 -3 4 c0 2 -2 3 -2 6 c0 3 2 6 5 6 c3 0 5 -3 5 -6 c0 -3 -2 -4 -2 -6 c0 -2 -1 -4 -3 -4 Z',
    line(12, 2, 12, 18),
    line(9, 9, 15, 9),
    line(8, 21, 16, 4),
  ].join(' '),

  // Stage monitoring & technical
  floor_wedge: [
    poly(4, 8, 20, 8, 22, 19, 2, 19),
    circle(12, 14, 3),
    line(4, 8, 2, 19),
    line(20, 8, 22, 19),
  ].join(' '),
  iem_station: [
    rect(7, 8, 10, 11),
    line(10, 4, 10, 8),
    line(14, 4, 14, 8),
    'M6 14 a6 6 0 0 0 12 0',
    rect(4, 14, 2, 4),
    rect(18, 14, 2, 4),
    line(9, 11, 15, 11),
  ].join(' '),
  stagebox_drop: [
    rect(2, 6, 20, 12),
    ...[5, 9, 13, 17].flatMap((x) => [circle(x, 10, 1.2), circle(x, 14, 1.2)]),
    line(2, 12, 22, 12),
  ].join(' '),
  power_drop: [
    rect(4, 3, 16, 18),
    'M13 5 l-5 8 h4 l-1 6 l5 -8 h-4 Z',
    line(9, 21, 15, 21),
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

  // Fallback
  generic_item: [rect(4, 4, 16, 16), line(8, 12, 16, 12), line(12, 8, 12, 16)].join(' '),
};

// Unknown or missing icons fall back to the neutral generic node rather than rendering nothing.
export function stagePlotIcon(id) {
  return STAGE_PLOT_ICONS[id] || STAGE_PLOT_ICONS.generic_item;
}
