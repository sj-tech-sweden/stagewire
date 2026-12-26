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
import { Euler, ShapeUtils, Vector2, Vector3 } from 'three';
import { footprintCm, venueSpotOf } from './workspace';
import { centroid, floorsAt, heightOn, itemLevel, levelsAt, roofHeightAt } from './surfaces';
import { elevationOf, sizeZOf } from './placement';
import { horizontalFovDeg } from './camera';
import { IMAGE_ASPECT, throwAngleDeg } from './projection';

const RAD = Math.PI / 180;

// Where one object on the plot sits: centre (m, three axes), size (m: across, up, front-to-back)
// and Euler angles (radians, order YXZ). null for an object that is not on the plan.
export function objectPose(device, { frame, surfaces = [], deviceScale = 1 } = {}) {
  if (device?.canvas_x_cm == null || device?.canvas_y_cm == null) return null;
  const [x, y] = venueSpotOf(device, frame, deviceScale);
  const { w, h } = footprintCm(device, deviceScale); // the real size, also of a DI box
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

// A truss or a hang point (#383, utils/plotRigging.js shapes: stage cm) in the 3D view: its points
// in metres on three's axes, hung at its trim height over the floor under each point (the level an
// item there would stand on). No trim entered: drawn on that floor, so it is still seen where it
// is. Each point also gives its floor height, for the drop line that shows how high it hangs.
export function riggingPose(shape, { frame, surfaces = [] } = {}) {
  if (!shape?.points?.length) return null;
  const trim = Number(shape.trimCm) || 0;
  const points = shape.points.map(([sx, sy]) => {
    const x = sx + (frame?.stageX || 0);
    const y = sy + (frame?.stageY || 0);
    const level = itemLevel(surfaces, x, y, null);
    const floor = levelsAt(surfaces, x, y).find((l) => l.id === level)?.z ?? 0;
    return { position: [x / 100, (floor + trim) / 100, y / 100], floorM: floor / 100 };
  });
  return { kind: shape.kind, points };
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

// --- walls (derived, view only) ------------------------------------------------------------------

// Walls are not stored yet (#269: derived, a 3D toggle): one vertical strip per stretch of the
// venue outline, from the lowest floor there up to the roof over it. Each edge is cut into pieces
// of at most WALL_STEP_CM so a wall follows a sloped or gabled roof. Where no roof covers the edge,
// the highest roof is used (or WALL_FALLBACK_CM with no roof at all), so the room still closes.
const WALL_STEP_CM = 100;
const WALL_FALLBACK_CM = 300;
const INSIDE_CM = 5; // heights are read just inside the outline, where the roof and floor are

export function venueOutline(frame) {
  if (frame?.footprintShape === 'custom_polygon' && frame.footprintPolygon?.length >= 3) {
    return frame.footprintPolygon.map(([x, y]) => [Number(x), Number(y)]);
  }
  const w = frame?.venueW || frame?.width || 0;
  const h = frame?.venueH || frame?.height || 0;
  return w > 0 && h > 0 ? [[0, 0], [w, 0], [w, h], [0, h]] : [];
}

// Quads as four corners [x, y, z] in metres on three's axes (bottom-start, bottom-end, top-end,
// top-start), wound so their front faces the inside of the venue: with front-face-only drawing,
// the walls nearest an outside viewer are not drawn and the room stays visible.
export function wallQuads(frame, surfaces = []) {
  const outline = venueOutline(frame);
  if (outline.length < 3) return [];
  const [cx, cy] = centroid(outline);
  const roofs = surfaces.filter((s) => s.kind === 'roof');
  const highest = roofs.length ? Math.max(...roofs.flatMap((s) => s.heights_cm.map(Number))) : WALL_FALLBACK_CM;
  const quads = [];
  for (let i = 0; i < outline.length; i += 1) {
    const [ax, ay] = outline[i];
    const [bx, by] = outline[(i + 1) % outline.length];
    const length = Math.hypot(bx - ax, by - ay);
    if (length < 1) continue;
    // the normal of the edge that points to the middle of the venue
    let nx = -(by - ay) / length;
    let ny = (bx - ax) / length;
    const mx = (ax + bx) / 2;
    const my = (ay + by) / 2;
    if (nx * (cx - mx) + ny * (cy - my) < 0) {
      nx = -nx;
      ny = -ny;
    }
    const heights = (x, y) => {
      const px = x + nx * INSIDE_CM;
      const py = y + ny * INSIDE_CM;
      const floors = floorsAt(surfaces, px, py).map((f) => heightOn(f, px, py));
      return [floors.length ? Math.min(...floors) : 0, roofHeightAt(surfaces, px, py) ?? highest];
    };
    const steps = Math.max(1, Math.ceil(length / WALL_STEP_CM));
    for (let k = 0; k < steps; k += 1) {
      const t0 = k / steps;
      const t1 = (k + 1) / steps;
      const p0 = [ax + (bx - ax) * t0, ay + (by - ay) * t0];
      const p1 = [ax + (bx - ax) * t1, ay + (by - ay) * t1];
      const [b0, top0] = heights(...p0);
      const [b1, top1] = heights(...p1);
      const quad = [
        [p0[0] / 100, b0 / 100, p0[1] / 100],
        [p1[0] / 100, b1 / 100, p1[1] / 100],
        [p1[0] / 100, top1 / 100, p1[1] / 100],
        [p0[0] / 100, top0 / 100, p0[1] / 100],
      ];
      // front = counter-clockwise seen from the inside; (edge x up) points to the inside when the
      // edge runs one way round, so flip the other way round
      const ex = p1[0] - p0[0];
      const ey = p1[1] - p0[1];
      // in three's axes the edge is (ex, 0, ey) and up is (0, 1, 0): edge x up = (-ey, 0, ex)
      const facesIn = -ey * nx + ex * ny > 0;
      quads.push(facesIn ? quad : [quad[1], quad[0], quad[3], quad[2]]);
    }
  }
  return quads;
}

// --- camera and projector views ------------------------------------------------------------------

// Angles of view (degrees). A camera frames 16:9 video; a projector throws its image aspect.
export function cameraFov(spec) {
  const h = horizontalFovDeg(Number(spec?.sensor_width_mm), Number(spec?.focal_mm || spec?.focal_min_mm));
  if (!h) return null;
  return { h, v: verticalOf(h, IMAGE_ASPECT) };
}

export function projectorFov(throwRatio, aspect) {
  const h = throwAngleDeg(Number(throwRatio));
  if (!h) return null;
  return { h, v: verticalOf(h, Number(aspect) > 0 ? Number(aspect) : IMAGE_ASPECT) };
}

function verticalOf(hDeg, aspect) {
  return (2 * Math.atan(Math.tan((hDeg * Math.PI) / 360) / aspect) * 180) / Math.PI;
}

// Rays out of an object's front (three's axes): the origin is the middle of its front face, the
// directions are unit vectors through the centre of the frame and round its border (`perEdge`
// samples per side, corners first), turned by the object's yaw / pitch / roll. The border rays,
// cast at the room, give the outline of where the view lands.
//
// `shift` is a projector's lens shift as a fraction of the image ({ x: 0.1 } = 10 % of the width
// to the right, { y: 0.5 } = half its height up). It slides the image off the lens axis without
// tilting it, which is why a shifted image on a wall square to the projector stays rectangular.
// `basis` (right / up / forward unit vectors) and `tan` (half-frame tangents) let a hit be mapped
// back into the image (utils/keystone.js imagePoint).
export function viewRays(pose, fov, perEdge = 8, shift = { x: 0, y: 0 }) {
  const euler = new Euler(...pose.rotation, pose.order);
  const tx = Math.tan((fov.h * Math.PI) / 360);
  const ty = Math.tan((fov.v * Math.PI) / 360);
  const sx = 2 * (Number(shift?.x) || 0);
  const sy = 2 * (Number(shift?.y) || 0);
  const dir = (u, v) => new Vector3((u + sx) * tx, (v + sy) * ty, -1).normalize().applyEuler(euler);
  const forward = new Vector3(0, 0, -1).applyEuler(euler);
  const origin = new Vector3(...pose.position).addScaledVector(forward, pose.size[2] / 2);
  // round the frame: top edge left to right, right edge down, bottom right to left, left edge up
  const border = [];
  const along = (from, to) => {
    for (let i = 0; i < perEdge; i += 1) {
      const t = i / perEdge;
      border.push(dir(from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t));
    }
  };
  along([-1, 1], [1, 1]);
  along([1, 1], [1, -1]);
  along([1, -1], [-1, -1]);
  along([-1, -1], [-1, 1]);
  return {
    origin: origin.toArray(),
    centre: dir(0, 0).toArray(),
    corners: [dir(-1, 1), dir(1, 1), dir(1, -1), dir(-1, -1)].map((v) => v.toArray()),
    border: border.map((v) => v.toArray()),
    basis: {
      right: new Vector3(1, 0, 0).applyEuler(euler).toArray(),
      up: new Vector3(0, 1, 0).applyEuler(euler).toArray(),
      forward: forward.toArray(),
    },
    tan: { x: tx, y: ty },
    shift: { x: sx / 2, y: sy / 2 },
  };
}
