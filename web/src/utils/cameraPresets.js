// Ready-made camera spots for the 3D view: where the audience, the mixing desk and the stage see
// the show from, plus from above and from the side. Pure (no three.js), so it is unit tested.
//
// Axes as utils/scene3d.js: x right, y up, z towards the audience (the plan's y, so the stage is
// at the top of the plan, small z). Metres. The stage is the raised floors (a floor with a height
// above 20 cm); with none, the third of the venue at the top of the plan.

const RAISED_CM = 20;
export const CAMERA_PRESETS = ['foh', 'audience', 'stage', 'top', 'left', 'right'];

function bounds(points) {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
}

// The stage's box in metres { x0, x1, z0, z1, top } and the venue's { x0, x1, z0, z1 }.
export function stageBox(frame, surfaces = []) {
  const w = (frame?.venueW || frame?.width || 0) / 100;
  const d = (frame?.venueH || frame?.height || 0) / 100;
  const venue = { x0: 0, x1: Math.max(w, 1), z0: 0, z1: Math.max(d, 1) };
  const raised = surfaces.filter(
    (s) => s.kind === 'floor' && s.polygon?.length >= 3 && Math.max(...(s.heights_cm || [0])) > RAISED_CM,
  );
  if (raised.length) {
    const b = bounds(raised.flatMap((s) => s.polygon));
    const top = Math.max(...raised.flatMap((s) => s.heights_cm)) / 100;
    return { stage: { x0: b.x0 / 100, x1: b.x1 / 100, z0: b.y0 / 100, z1: b.y1 / 100, top }, venue };
  }
  return { stage: { x0: venue.x0, x1: venue.x1, z0: venue.z0, z1: venue.z0 + (venue.z1 - venue.z0) / 3, top: 0 }, venue };
}

// { position: [x, y, z], target: [x, y, z] } for a preset. `rigTop` (metres, optional) is the
// highest fixture: the views from the front then look up to the middle of the rig, so the lights
// are in the picture and not only the stage floor.
export function cameraPreset(name, frame, surfaces = [], { rigTop = 0 } = {}) {
  const { stage, venue } = stageBox(frame, surfaces);
  const cx = (stage.x0 + stage.x1) / 2;
  const cz = (stage.z0 + stage.z1) / 2;
  const width = Math.max(4, stage.x1 - stage.x0);
  const depth = Math.max(3, stage.z1 - stage.z0);
  const lookAt = [cx, Math.max(stage.top + 1.5, (stage.top + rigTop) / 2), cz];
  const room = Math.max(venue.z1 - stage.z1, 6); // stage front to the back of the room
  switch (name) {
    case 'foh':
      // the mixing desk: about two thirds back, on a small riser
      return { position: [cx, 2.8, stage.z1 + room * 0.65], target: lookAt };
    case 'audience':
      return { position: [cx, 1.6, stage.z1 + Math.min(room * 0.3, 8)], target: [cx, Math.max(stage.top + 2, lookAt[1]), cz] };
    case 'stage':
      // the artist's view: upstage, looking out at the room
      return { position: [cx, stage.top + 1.7, stage.z0 + depth * 0.25], target: [cx, 1.5, stage.z1 + room / 2] };
    case 'top': {
      const span = Math.max(width, depth + room);
      return { position: [cx, span * 1.3, cz + room / 2 + 0.01], target: [cx, 0, cz + room / 2] };
    }
    case 'left':
    case 'right': {
      const side = name === 'left' ? stage.x0 - width * 0.9 : stage.x1 + width * 0.9;
      return { position: [side, stage.top + 3, stage.z1 + 2], target: lookAt };
    }
    default:
      return null;
  }
}

// Where the stand-in people stand: a row across the downstage part of the stage, on its floor,
// about 2.5 m apart (2 to 5 of them), so face light and shadows on people can be judged.
// [x, y (the stage floor), z] in metres.
export function standInSpots(frame, surfaces = []) {
  const { stage } = stageBox(frame, surfaces);
  const width = stage.x1 - stage.x0;
  const depth = stage.z1 - stage.z0;
  const n = Math.max(2, Math.min(5, Math.round(width / 2.5)));
  const z = stage.z1 - Math.min(1.5, depth * 0.3);
  return Array.from({ length: n }, (_, i) => [stage.x0 + (width * (i + 0.5)) / n, stage.top, z]);
}

// Moves `position` straight back from `target` until a span `width` metres wide across the view
// fits the screen's width: a tall phone screen sees far less across than a wide one at the same
// distance. `fov` is the camera's vertical field of view in degrees. Never moves it closer.
export function fitWidth(position, target, width, aspect, fov = 50) {
  const across = 2 * Math.atan(Math.tan((fov * Math.PI) / 360) * Math.max(0.1, aspect));
  const need = (width * 1.1) / 2 / Math.tan(across / 2);
  const d = position.map((v, i) => v - target[i]);
  const now = Math.hypot(...d);
  if (!(now > 0) || now >= need) return position;
  return target.map((v, i) => v + (d[i] * need) / now);
}

// A file name for a saved picture of the view: "<title> 3D 2026-12-25 14-05.png".
export function snapshotName(title, date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0');
  const stamp = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}-${pad(date.getMinutes())}`;
  const safe = String(title || 'Stagewire').replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ').trim() || 'Stagewire';
  return `${safe} 3D ${stamp}.png`;
}
