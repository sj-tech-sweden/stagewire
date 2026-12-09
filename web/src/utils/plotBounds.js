// Geometry of what is drawn on the stage-plot canvas (WorkspaceCanvas), kept pure so it can be
// unit-tested without Konva.
//
// Coordinates follow utils/plotFrame.js:
//  - venue cm: the venue's top-left corner is (0, 0). The footprint polygon and the audience polygon
//    are stored like this.
//  - stage-relative cm: gear, plot elements, outlets, stairs, the stage polygon, cableways and routed
//    cable points are stored relative to the stage, so they sit at (stageX + x, stageY + y) in venue cm.
//  - Anything may be negative or past the venue's far wall (a tech closet beside the stage, a bench
//    behind the audience). The bounds below therefore start from the venue rectangle and grow.
//
// On screen a venue-cm point p is drawn at `offset + p * zoom` (px), where `offset` is where the
// Konva stage puts the venue's (0, 0). fitView/zoomAround/clampOffset work on that pair.

// The box (venue cm) around everything drawn on the plot. `rectOf(device)` returns a device's
// stage-relative rectangle {x, y, w, h} (rotation already folded in, see plotMeasure.deviceRectCm);
// it is passed in because the canvas sizes gear by its own device scale.
export function contentBoundsCm({
  frame,
  devices = [],
  rectOf = null,
  outlets = [],
  cableways = [],
  cables = [],
  drawPoints = [],
}) {
  if (!frame) return null;
  let minX = 0;
  let minY = 0;
  let maxX = frame.width;
  let maxY = frame.height;
  const grow = (x0, y0, x1 = x0, y1 = y0) => {
    if (![x0, y0, x1, y1].every(Number.isFinite)) return;
    minX = Math.min(minX, x0);
    minY = Math.min(minY, y0);
    maxX = Math.max(maxX, x1);
    maxY = Math.max(maxY, y1);
  };
  const ox = frame.stageX || 0;
  const oy = frame.stageY || 0;
  const stagePoint = ([x, y]) => grow(x + ox, y + oy);
  grow(ox, oy, ox + (frame.stageW || 0), oy + (frame.stageH || 0));
  // A drawn stage or footprint can reach past the stage box / venue size: frameFromJob sizes them
  // from the polygons' maximum coordinates only, so a negative corner would otherwise be cut off.
  if (frame.stageShape === 'custom_polygon') (frame.stagePolygon || []).forEach(stagePoint);
  if (frame.footprintShape === 'custom_polygon') for (const [x, y] of frame.footprintPolygon || []) grow(x, y);
  for (const st of frame.stairs || []) grow(st.x + ox, st.y + oy, st.x + st.w + ox, st.y + st.h + oy);
  for (const [x, y] of frame.audience || []) grow(x, y);
  for (const d of devices) {
    if (d.canvas_x_cm == null || d.canvas_y_cm == null || !rectOf) continue;
    const r = rectOf(d);
    grow(r.x + ox, r.y + oy, r.x + r.w + ox, r.y + r.h + oy);
  }
  for (const o of outlets) if (o.x_cm != null && o.y_cm != null) grow(o.x_cm + ox, o.y_cm + oy);
  for (const way of cableways) (way.points || []).forEach(stagePoint);
  // only cables that are actually drawn (see WorkspaceCanvas cableLines)
  for (const c of cables) if (c.placed && !c.hidden) (c.points || []).forEach(stagePoint);
  drawPoints.forEach(stagePoint);
  return { minX, minY, maxX, maxY };
}

// The extra room (cm) the canvas adds on each side of the venue so everything in `bounds` fits, with
// `marginCm` of air past the outermost thing. A side with nothing outside the venue gets no room
// (plus `freeCm`, the always-empty border editors keep to drop things outside the venue).
export function padFromBounds(bounds, frame, marginCm = 40, freeCm = 0) {
  if (!bounds || !frame) return { l: 0, t: 0, r: 0, b: 0 };
  const m = (inside, edge) => (inside === edge ? 0 : Math.ceil(Math.abs(inside - edge) + marginCm));
  return {
    l: (bounds.minX < 0 ? m(bounds.minX, 0) : 0) + freeCm,
    t: (bounds.minY < 0 ? m(bounds.minY, 0) : 0) + freeCm,
    r: (bounds.maxX > frame.width ? m(bounds.maxX, frame.width) : 0) + freeCm,
    b: (bounds.maxY > frame.height ? m(bounds.maxY, frame.height) : 0) + freeCm,
  };
}

export const VIEW_MIN_ZOOM = 0.02;
// The same ceiling as the editors' zoom buttons (plotFrame.EDITOR_MAX_ZOOM): far enough past the
// fitted view (which stops at 2) that a small plot can still be zoomed into and panned (#268).
export const VIEW_MAX_ZOOM = 10;
const clampZoom = (z, min = VIEW_MIN_ZOOM, max = VIEW_MAX_ZOOM) => Math.min(max, Math.max(min, z));

// The zoom and offset that show the whole of `bounds` centred in a host of hostW x hostH px, with
// `marginPx` free on every side. Never zooms in past 2 (like plotFrame.fitZoom): a tiny plot on a big
// screen should not turn into a few giant boxes.
export function fitView(bounds, hostW, hostH, marginPx = 16) {
  const bw = Math.max(1, bounds.maxX - bounds.minX);
  const bh = Math.max(1, bounds.maxY - bounds.minY);
  const raw = Math.min((hostW - 2 * marginPx) / bw, (hostH - 2 * marginPx) / bh);
  const zoom = clampZoom(Math.min(2, Math.round(raw * 1000) / 1000));
  return {
    zoom,
    offset: {
      x: (hostW - bw * zoom) / 2 - bounds.minX * zoom,
      y: (hostH - bh * zoom) / 2 - bounds.minY * zoom,
    },
  };
}

// Scale the view by `factor` about `anchor` (px in the host): the venue point under the anchor stays
// under it, which is what wheel and pinch zoom feel like. The factor is clamped through the zoom
// limits, so at a limit the view simply stops instead of drifting.
export function zoomAround(view, factor, anchor, min = VIEW_MIN_ZOOM, max = VIEW_MAX_ZOOM) {
  const zoom = clampZoom(view.zoom * factor, min, max);
  const k = zoom / view.zoom;
  return {
    zoom,
    offset: {
      x: anchor.x - (anchor.x - view.offset.x) * k,
      y: anchor.y - (anchor.y - view.offset.y) * k,
    },
  };
}

// A loose pan limit: the plot may be dragged partly out of view, but at least `keep` of the view
// (or the whole plot, when it is smaller than that) stays covered by it on each axis, so a stray
// fling can never leave an empty map with nothing to drag back.
export function clampOffset(offset, bounds, zoom, viewW, viewH, keep = 0.25) {
  const axis = (o, min, max, view) => {
    const lo = min * zoom + o; // left/top edge of the plot on screen
    const hi = max * zoom + o; // right/bottom edge
    const need = Math.min(view * keep, hi - lo);
    if (hi < need) return o + (need - hi);
    if (lo > view - need) return o - (lo - (view - need));
    return o;
  };
  return {
    x: axis(offset.x, bounds.minX, bounds.maxX, viewW),
    y: axis(offset.y, bounds.minY, bounds.maxY, viewH),
  };
}
