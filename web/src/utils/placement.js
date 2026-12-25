// Where an object sits in 3D (#269, phase 4e): the web twin of api graph/placement.py. Keep the
// defaults here and there in step.
//
// - canvas_elevation_cm: the object's bottom above the floor of its level (0 = on it); null = the
//   type's default (a main speaker at the old 2 m centre height, everything else on the floor).
// - size_z_cm: its own vertical size; null = the type's default.
// - canvas_pitch: degrees, + tips the front down. canvas_roll: degrees, + turns the right side down
//   (a cabinet on its side is 90). Both apply after the yaw canvas_rotation.

export const DEFAULT_SIZE_Z_CM = {
  speaker: 60,
  speaker_main: 60,
  speaker_sub: 60,
  speaker_delay: 50,
  speaker_side: 60,
  speaker_column: 150,
  monitor: 35,
  riser: 40,
  person: 175,
  // a performer on the plot is drawn as a 1.75 m person in 3D
  performer: 175,
  choir: 175,
  // a projection screen's picture, for the 3D box only (the throw check needs a stored height)
  screen: 200,
};
export const FALLBACK_SIZE_Z_CM = 50;
// the acoustics' default centre heights (api audio/acoustics.py), so an unset elevation puts a
// speaker where the level map computes it from
const LEGACY_MOUNT_DEFAULT_CM = 200;
const LEGACY_SUB_MOUNT_DEFAULT_CM = 40;
const SPEAKERS = new Set(['speaker', 'speaker_main', 'speaker_delay', 'speaker_side', 'speaker_column']);

export const typeOf = (node) => String(node?.attributes?.element_type || node?.kind || '');

export function sizeZOf(node) {
  const stored = Number(node?.size_z_cm);
  if (node?.size_z_cm != null && stored > 0) return stored;
  return DEFAULT_SIZE_Z_CM[typeOf(node)] ?? FALLBACK_SIZE_Z_CM;
}

export function defaultElevation(node) {
  const type = typeOf(node);
  if (type === 'speaker_sub') return Math.max(0, LEGACY_SUB_MOUNT_DEFAULT_CM - sizeZOf(node) / 2);
  return SPEAKERS.has(type) ? Math.max(0, LEGACY_MOUNT_DEFAULT_CM - sizeZOf(node) / 2) : 0;
}

export function elevationOf(node) {
  return node?.canvas_elevation_cm != null ? Number(node.canvas_elevation_cm) : defaultElevation(node);
}

// The old speaker fields, from the columns: tilt = pitch, mount height = the centre (0 = not set).
export function legacyMount(node) {
  return node?.canvas_elevation_cm == null ? 0 : Number(node.canvas_elevation_cm) + sizeZOf(node) / 2;
}

// The top of the object above its floor, for the roof warning.
export const topOf = (node) => elevationOf(node) + sizeZOf(node);
