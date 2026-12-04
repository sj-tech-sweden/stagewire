// Measuring on the workspace canvas: ruler ticks, the distance between two things, and the gaps from
// a placed item to the stage edges and its neighbours. Everything here is plain geometry in
// stage-relative cm (the same space gear is stored in), so it is easy to test without a canvas.

// Ruler tick spacings in cm. The first one that keeps ticks at least `minPx` apart is used, so the
// ruler stays readable at any zoom.
const TICK_STEPS = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000];

export function tickStep(zoom, minPx = 48) {
  return TICK_STEPS.find((s) => s * zoom >= minPx) || TICK_STEPS[TICK_STEPS.length - 1];
}

// "85 cm" below a metre, "1.25 m" above.
export function formatLength(cm) {
  const v = Math.round(cm);
  return v < 100 ? `${v} cm` : `${(v / 100).toFixed(2).replace(/\.?0+$/, '')} m`;
}

// The rectangle (cm) a placed device covers. Devices rotate about their top-left corner, so a
// rotated device is measured by the bounding box of its four corners.
export function deviceRectCm(device, scale = 1, fallback = { w: 60, h: 60 }) {
  const attrs = device.attributes || {};
  const w = (attrs.width_cm || fallback.w) * scale;
  const h = (attrs.height_cm || fallback.h) * scale;
  const x = device.canvas_x_cm || 0;
  const y = device.canvas_y_cm || 0;
  const theta = ((device.canvas_rotation || 0) * Math.PI) / 180;
  if (!theta) return { x, y, w, h };
  const cos = Math.cos(theta);
  const sin = Math.sin(theta);
  const xs = [0, w * cos, -h * sin, w * cos - h * sin];
  const ys = [0, w * sin, h * cos, w * sin + h * cos];
  const minX = Math.min(...xs);
  const minY = Math.min(...ys);
  return { x: x + minX, y: y + minY, w: Math.max(...xs) - minX, h: Math.max(...ys) - minY };
}

// The shortest segment between two rectangles ({x, y, w, h}); a rectangle with w = h = 0 is a point.
// Where they overlap on an axis the segment runs straight across the middle of the overlap, so it
// is horizontal or vertical (what you read off a floor plan) instead of a diagonal.
export function shortestLink(a, b) {
  const axis = (a0, a1, b0, b1) => {
    if (a1 < b0) return [a1, b0];
    if (b1 < a0) return [a0, b1];
    const mid = (Math.max(a0, b0) + Math.min(a1, b1)) / 2;
    return [mid, mid];
  };
  const [x1, x2] = axis(a.x, a.x + a.w, b.x, b.x + b.w);
  const [y1, y2] = axis(a.y, a.y + a.h, b.y, b.y + b.h);
  const from = [x1, y1];
  const to = [x2, y2];
  const cm = Math.hypot(x2 - x1, y2 - y1);
  const centre = Math.hypot(a.x + a.w / 2 - (b.x + b.w / 2), a.y + a.h / 2 - (b.y + b.h / 2));
  return { from, to, cm, centre };
}

// For a placed rectangle: the clear distance in each of the four directions to the nearest other
// rectangle that sits in that direction (overlapping it on the other axis), or to the stage edge
// when nothing is in the way. `stage` is {x:0, y:0, w, h}; sides with neither are left out.
export function neighbourGaps(sel, others, stage) {
  const out = [];
  const overlapX = (r) => r.x < sel.x + sel.w && r.x + r.w > sel.x;
  const overlapY = (r) => r.y < sel.y + sel.h && r.y + r.h > sel.y;
  const midX = sel.x + sel.w / 2;
  const midY = sel.y + sel.h / 2;
  const sides = [
    {
      side: 'left',
      hits: others.filter((r) => overlapY(r) && r.x + r.w <= sel.x).map((r) => r.x + r.w),
      edge: stage ? stage.x : null,
      pick: Math.max,
      line: (at) => [[at, midY], [sel.x, midY]],
      dist: (at) => sel.x - at,
      inside: stage && sel.x >= stage.x,
    },
    {
      side: 'right',
      hits: others.filter((r) => overlapY(r) && r.x >= sel.x + sel.w).map((r) => r.x),
      edge: stage ? stage.x + stage.w : null,
      pick: Math.min,
      line: (at) => [[sel.x + sel.w, midY], [at, midY]],
      dist: (at) => at - (sel.x + sel.w),
      inside: stage && sel.x + sel.w <= stage.x + stage.w,
    },
    {
      side: 'up',
      hits: others.filter((r) => overlapX(r) && r.y + r.h <= sel.y).map((r) => r.y + r.h),
      edge: stage ? stage.y : null,
      pick: Math.max,
      line: (at) => [[midX, at], [midX, sel.y]],
      dist: (at) => sel.y - at,
      inside: stage && sel.y >= stage.y,
    },
    {
      side: 'down',
      hits: others.filter((r) => overlapX(r) && r.y >= sel.y + sel.h).map((r) => r.y),
      edge: stage ? stage.y + stage.h : null,
      pick: Math.min,
      line: (at) => [[midX, sel.y + sel.h], [midX, at]],
      dist: (at) => at - (sel.y + sel.h),
      inside: stage && sel.y + sel.h <= stage.y + stage.h,
    },
  ];
  for (const s of sides) {
    // a neighbour is only "in the way" if it is closer than the stage edge (or there is no edge)
    let at = s.hits.length ? s.pick(...s.hits) : null;
    const edgeOk = s.edge !== null && s.inside;
    if (at === null && edgeOk) at = s.edge;
    else if (at !== null && edgeOk && Math.abs(s.edge - at) > 0) {
      const nearer = s.pick(at, s.edge);
      at = nearer;
    }
    if (at === null) continue;
    const [from, to] = s.line(at);
    out.push({ side: s.side, from, to, cm: s.dist(at) });
  }
  return out;
}

export const rectPolygon = (r) => [
  [r.x, r.y],
  [r.x + r.w, r.y],
  [r.x + r.w, r.y + r.h],
  [r.x, r.y + r.h],
];

function insidePolygon([px, py], poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i, i += 1) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

// The closest the rectangle `sel` gets to the outline of `polygon` ([[x, y], ...], any shape: a
// stage, or a stair's footprint): the segment from the rectangle to the nearest point on the
// outline, or null when the rectangle touches it or sits inside it (then there is nothing to
// measure: it is on the stage). The outline is sampled every 2 cm, which is far finer than anything
// is placed, and keeps this simple for drawn (non-rectangular) stages.
export function nearestOnOutline(sel, polygon) {
  const cx = sel.x + sel.w / 2;
  const cy = sel.y + sel.h / 2;
  if (insidePolygon([cx, cy], polygon)) return null;
  let best = null;
  for (let i = 0; i < polygon.length; i += 1) {
    const [x1, y1] = polygon[i];
    const [x2, y2] = polygon[(i + 1) % polygon.length];
    const len = Math.hypot(x2 - x1, y2 - y1);
    const n = Math.max(1, Math.ceil(len / 2));
    for (let k = 0; k <= n; k += 1) {
      const px = x1 + ((x2 - x1) * k) / n;
      const py = y1 + ((y2 - y1) * k) / n;
      const qx = Math.min(Math.max(px, sel.x), sel.x + sel.w);
      const qy = Math.min(Math.max(py, sel.y), sel.y + sel.h);
      const d = Math.hypot(px - qx, py - qy);
      if (!best || d < best.cm) best = { from: [qx, qy], to: [px, py], cm: d };
    }
  }
  return best && best.cm > 0 ? best : null;
}
