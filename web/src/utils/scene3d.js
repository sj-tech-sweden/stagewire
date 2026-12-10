// The 3D view's geometry (#269, phase 4a/4e), kept free of WebGL so it can be unit tested.
//
// Axes: three.js is y-up, so a venue point (x, y) at height z (cm) becomes (x, z, y) in metres:
// three x = venue x, three y = height, three z = venue depth. Seen from above, the plan's x runs
// right and its y down the screen, as on the plan canvas.
//
// Orientation: the plan's yaw (canvas_rotation) is clockwise on the plan, 0 = facing up the plan
// (-y), which is three's default forward (-z). Then pitch (+ = front down) about the object's own
// left-right axis and roll (+ = right side down) about its own front axis: Euler order "YXZ" with
// every angle negated (three's rotations are counter-clockwise looking down each axis).
import { ShapeUtils, Vector2 } from 'three';
import { boxFor, venueSpotOf } from './workspace';
import { heightOn, itemLevel, levelsAt } from './surfaces';
import { elevationOf, sizeZOf } from './placement';

const RAD = Math.PI / 180;

// Where one object on the plot sits: centre (m, three axes), size (m: across, up, front-to-back)
// and Euler angles (radians, order YXZ). null for an object that is not on the plan.
export function objectPose(device, { frame, surfaces = [], deviceScale = 1 } = {}) {
  if (device?.canvas_x_cm == null || device?.canvas_y_cm == null) return null;
  const [x, y] = venueSpotOf(device, frame, deviceScale);
  const { w, h } = boxFor(device, 1, deviceScale);
  const level = itemLevel(surfaces, x, y, device.canvas_level);
  const floor = levelsAt(surfaces, x, y).find((l) => l.id === level)?.z ?? 0;
  const sizeZ = sizeZOf(device);
  const bottom = floor + elevationOf(device);
  return {
    position: [x / 100, (bottom + sizeZ / 2) / 100, y / 100],
    size: [w / 100, sizeZ / 100, h / 100],
    rotation: [
      -(Number(device.canvas_pitch) || 0) * RAD,
      -(Number(device.canvas_rotation) || 0) * RAD,
      -(Number(device.canvas_roll) || 0) * RAD,
    ],
    order: 'YXZ',
    floorCm: floor,
    bottomCm: bottom,
  };
}

// A planar surface as triangles: a flat array of vertex positions (m, three axes, x/y/z per
// vertex) and the triangle indices into it. Every corner keeps its own height, so a sloped roof
// or a raked floor comes out sloped.
export function surfaceTriangles(surface) {
  const contour = surface.polygon.map(([x, y]) => new Vector2(x, y));
  const faces = ShapeUtils.triangulateShape(contour, []);
  const positions = [];
  for (const [x, y] of surface.polygon) positions.push(x / 100, heightOn(surface, x, y) / 100, y / 100);
  return { positions, indices: faces.flat() };
}

// The middle of everything, for where the camera looks: the venue's frame at half the highest roof.
export function sceneCentre(frame, surfaces = []) {
  const top = Math.max(0, ...surfaces.filter((s) => s.kind === 'roof').flatMap((s) => s.heights_cm));
  return [(frame?.width || 0) / 200, top / 200, (frame?.height || 0) / 200];
}
