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

// A ruler label: always in metres with the unit, so a zoomed-in ruler (ticks every 50 cm) reads
// "0.5m 1m 1.5m" and not bare centimetres that look like metres.
export function rulerLabel(cm) {
  return `${Number((cm / 100).toFixed(2))}m`;
}

// The rectangle (cm) a placed device covers. Devices rotate about their top-left corner, so a
// rotated device is measured by the bounding box of its four corners.
export function deviceRectCm(device, scale = 1, fallback = { w: 60, h: 60 }) {
  const attrs = device.attributes || {};
  const w = (attrs.width_cm || fallback.w) * scale;
  const h = (attrs.depth_cm || fallback.h) * scale;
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

export const rectPolygon = (r) => [
  [r.x, r.y],
  [r.x + r.w, r.y],
  [r.x + r.w, r.y + r.h],
  [r.x, r.y + r.h],
];

// How far a ray from (x0, y0) travelling `dir` ('left' | 'right' | 'up' | 'down') goes before it
// crosses the outline of `points`, or null if it never does. Only crossings ahead of the start count.
function rayDistance(x0, y0, dir, points) {
  const horizontal = dir === 'left' || dir === 'right';
  const sign = dir === 'right' || dir === 'down' ? 1 : -1;
  let best = null;
  for (let i = 0; i < points.length; i += 1) {
    const [x1, y1] = points[i];
    const [x2, y2] = points[(i + 1) % points.length];
    // the outline edge that crosses the ray's line (edges parallel to the ray never do)
    const [a1, b1, a2, b2] = horizontal ? [y1, x1, y2, x2] : [x1, y1, x2, y2];
    const along = horizontal ? y0 : x0;
    if (a1 === a2 || along < Math.min(a1, a2) || along > Math.max(a1, a2)) continue;
    const hit = b1 + ((along - a1) * (b2 - b1)) / (a2 - a1);
    const d = (hit - (horizontal ? x0 : y0)) * sign;
    if (d > 0.5 && (best === null || d < best)) best = d;
  }
  return best;
}

// Straight (horizontal / vertical) distances from a placed rectangle to whatever is nearest in each
// of the four directions, which is what you read off a floor plan and measure with a tape. `targets`
// are outlines, `{ kind, points: [[x, y], ...] }`: the stage (any drawn shape), stair footprints and
// other placed items (use rectPolygon). A direction is probed along the rectangle's whole side (every
// 5 cm), so a thing only partly in front of it still counts, and the nearest hit wins; from inside the
// stage this gives the distance to the stage edge. There are no diagonals by design. Sides with
// nothing in the way are left out.
export function neighbourGaps(sel, targets) {
  const out = [];
  const sides = [
    { side: 'left', horizontal: true, edge: sel.x, span: [sel.y, sel.y + sel.h] },
    { side: 'right', horizontal: true, edge: sel.x + sel.w, span: [sel.y, sel.y + sel.h] },
    { side: 'up', horizontal: false, edge: sel.y, span: [sel.x, sel.x + sel.w] },
    { side: 'down', horizontal: false, edge: sel.y + sel.h, span: [sel.x, sel.x + sel.w] },
  ];
  for (const s of sides) {
    const n = Math.max(1, Math.ceil((s.span[1] - s.span[0]) / 5));
    let best = null;
    for (let k = 0; k <= n; k += 1) {
      const at = s.span[0] + ((s.span[1] - s.span[0]) * k) / n;
      const [x0, y0] = s.horizontal ? [s.edge, at] : [at, s.edge];
      for (const t of targets) {
        const d = rayDistance(x0, y0, s.side, t.points);
        if (d !== null && (best === null || d < best.cm)) best = { cm: d, at, kind: t.kind };
      }
    }
    if (!best) continue;
    const sign = s.side === 'right' || s.side === 'down' ? 1 : -1;
    const far = s.edge + sign * best.cm;
    out.push({
      side: s.side,
      kind: best.kind,
      cm: best.cm,
      from: s.horizontal ? [s.edge, best.at] : [best.at, s.edge],
      to: s.horizontal ? [far, best.at] : [best.at, far],
    });
  }
  return out;
}
