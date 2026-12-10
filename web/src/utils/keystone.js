// Keystone for a projector's throw in the 3D view (#269 phase 4). Plain vector maths on
// [x, y, z] arrays (three's axes, metres), so it is unit-testable without WebGL.
//
// How it works: the projector's image lands on a flat surface as a quadrilateral (the four corner
// rays' hits). If the surface is not parallel to the lens (the projector is tilted up at a wall,
// or aimed sideways at it) that quadrilateral is a keystone, not a rectangle. Digital keystone
// correction squares it by using only part of the panel: the largest upright rectangle of the
// image's own shape that fits inside the keystone. So what is "needed" is the angle between the
// lens and the surface (vertical and horizontal), what is "achievable" is that rectangle, and the
// cost is the share of the panel's pixels left inside it. Lens shift moves the image without
// tilting it, so it needs no keystone; that is why the angles are measured from the lens plane
// (the projector's forward axis), not from the ray to the image centre.

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const scale = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => {
  const n = Math.hypot(...a);
  return n > 1e-9 ? scale(a, 1 / n) : null;
};
const DEG = 180 / Math.PI;

// Where a point in the room falls in the projector's image: u, v in -1..1 across the frame
// (outside = off the panel). `rays` is a viewRays answer (origin, basis, tan, shift).
export function imagePoint(rays, point) {
  const d = sub(point, rays.origin);
  const z = dot(d, rays.basis.forward);
  if (z <= 1e-9) return null;
  return [dot(d, rays.basis.right) / z / rays.tan.x - 2 * rays.shift.x, dot(d, rays.basis.up) / z / rays.tan.y - 2 * rays.shift.y];
}

// The tilt between the lens and a surface (its normal, either side): `v` for the vertical (the
// projector aimed up or down at it), `h` for the horizontal (aimed from the side), degrees. Zero
// for a surface square to the lens, whatever the lens shift.
export function keystoneAngles(normal, basis) {
  let n = unit(normal);
  if (!n) return null;
  if (dot(n, basis.forward) > 0) n = scale(n, -1); // the side facing the projector
  const facing = -dot(n, basis.forward);
  if (facing < 1e-6) return null; // edge on: no image
  return { v: Math.atan2(dot(n, basis.up), facing) * DEG, h: Math.atan2(dot(n, basis.right), facing) * DEG };
}

// Upright in-plane axes for a surface: "up" is the room's up laid onto it (a wall), or, for a
// floor or a roof, the projector's own up laid onto it; "right" is the projector's right side.
export function planeAxes(normal, basis) {
  const n = unit(normal);
  const onto = (v) => unit(sub(v, scale(n, dot(v, n))));
  let up = Math.abs(n[1]) < 0.95 ? onto([0, 1, 0]) : null;
  if (!up) up = onto(basis.up) || onto(basis.forward);
  let right = unit(cross(up, n));
  if (dot(right, basis.right) < 0) right = scale(right, -1);
  return { up, right };
}

function insideConvex(p, poly) {
  let sign = 0;
  for (let i = 0; i < poly.length; i += 1) {
    const a = poly[i];
    const b = poly[(i + 1) % poly.length];
    const c = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
    if (Math.abs(c) < 1e-12) continue;
    if (sign === 0) sign = Math.sign(c);
    else if (Math.sign(c) !== sign) return false;
  }
  return true;
}

export function polygonArea(poly) {
  let sum = 0;
  for (let i = 0; i < poly.length; i += 1) {
    const [x1, y1] = poly[i];
    const [x2, y2] = poly[(i + 1) % poly.length];
    sum += x1 * y2 - x2 * y1;
  }
  return Math.abs(sum) / 2;
}

// The largest axis-aligned rectangle of shape `aspect` (width ÷ height) inside a convex polygon
// (2D). A grid of centres, each with a binary search on the size, then a finer grid round the best:
// exact enough for a drawing and a percentage, and cheap (a few thousand point tests).
export function largestRect(poly, aspect) {
  const xs = poly.map((p) => p[0]);
  const ys = poly.map((p) => p[1]);
  const fits = (cx, cy, h) => {
    const w = h * aspect;
    return [
      [cx - w / 2, cy - h / 2],
      [cx + w / 2, cy - h / 2],
      [cx + w / 2, cy + h / 2],
      [cx - w / 2, cy + h / 2],
    ].every((p) => insideConvex(p, poly));
  };
  const sizeAt = (cx, cy) => {
    if (!insideConvex([cx, cy], poly)) return 0;
    let lo = 0;
    let hi = Math.max(...ys) - Math.min(...ys);
    for (let i = 0; i < 24; i += 1) {
      const mid = (lo + hi) / 2;
      if (fits(cx, cy, mid)) lo = mid;
      else hi = mid;
    }
    return lo;
  };
  let best = { cx: 0, cy: 0, h: 0 };
  let span = { x: (Math.max(...xs) - Math.min(...xs)) / 2, y: (Math.max(...ys) - Math.min(...ys)) / 2 };
  let centre = { x: (Math.max(...xs) + Math.min(...xs)) / 2, y: (Math.max(...ys) + Math.min(...ys)) / 2 };
  for (let pass = 0; pass < 3; pass += 1) {
    const steps = 10;
    for (let i = 0; i <= steps; i += 1) {
      for (let j = 0; j <= steps; j += 1) {
        const cx = centre.x - span.x + (2 * span.x * i) / steps;
        const cy = centre.y - span.y + (2 * span.y * j) / steps;
        const h = sizeAt(cx, cy);
        if (h > best.h) best = { cx, cy, h };
      }
    }
    centre = { x: best.cx, y: best.cy };
    span = { x: span.x / 4, y: span.y / 4 };
  }
  const w = best.h * aspect;
  return {
    centre: [best.cx, best.cy],
    width: w,
    height: best.h,
    // top left, top right, bottom right, bottom left
    corners: [
      [best.cx - w / 2, best.cy + best.h / 2],
      [best.cx + w / 2, best.cy + best.h / 2],
      [best.cx + w / 2, best.cy - best.h / 2],
      [best.cx - w / 2, best.cy - best.h / 2],
    ],
  };
}

// The keystone of an image whose four corners (`hits`, world points, in viewRays corner order)
// landed on one flat surface with `normal`. Null when it cannot be worked out (edge on, or a
// corner behind the lens). Otherwise:
//   v, h          the correction needed, degrees (signed: + = aimed up / from the left)
//   rect          the corrected image's corners in the room (top left, top right, bottom right,
//                 bottom left), upright on the surface, at the image's own aspect
//   widthM/heightM  its size
//   keptPct       the share of the panel's pixels it uses (100 = no keystone needed)
export function keystoneOf(rays, hits, normal, aspect) {
  const angles = keystoneAngles(normal, rays.basis);
  if (!angles || hits.length !== 4) return null;
  const { up, right } = planeAxes(normal, rays.basis);
  if (!up || !right) return null;
  const centre = scale(hits.reduce(add, [0, 0, 0]), 1 / 4);
  const quad = hits.map((p) => [dot(sub(p, centre), right), dot(sub(p, centre), up)]);
  const rect = largestRect(quad, aspect);
  if (!(rect.height > 0)) return null;
  const world = rect.corners.map(([x, y]) => add(centre, add(scale(right, x), scale(up, y))));
  const inImage = world.map((p) => imagePoint(rays, p));
  if (inImage.some((p) => !p)) return null;
  return {
    ...angles,
    rect: world,
    widthM: rect.width,
    heightM: rect.height,
    keptPct: Math.min(100, (polygonArea(inImage) / 4) * 100),
  };
}
