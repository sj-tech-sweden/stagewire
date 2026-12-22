// Rigging on the stage plot (#383): trusses and hang points where they hang, what hangs on them and
// how close each is to its capacity.
//
// A rigging point (graph node, kind `rigging_point`) may carry a shape on the plot in its
// attributes, in stage-relative cm like everything placed:
//   plot_shape: { kind: 'line', points: [[x1, y1], [x2, y2]] }   a truss or a pipe
//   plot_shape: { kind: 'point', points: [[x, y]] }              a motor or a single hang point
// A point without a shape works exactly as before (the Rigging & power tab only).
//
// The load against capacity is the rigging summary's (GET /jobs/{id}/graph/rigging/summary,
// api rigging/calc.py summarize_weights), the same numbers as the tab's capacity bar. Capacity stays
// the one number the crew enter: no structural maths (point loads along a span) on purpose.
// The report draws the same from api reports/rigging_layer.py.

// near from 80 % of the capacity, like the power tree's "warn"
export const NEAR_AT = 0.8;

export const RIGGING_STATUS_COLOR = {
  under: '#43A047',
  near: '#FB8C00',
  over: '#E53935',
  // no capacity entered: the load is shown, nothing to compare it with
  unrated: '#90A4AE',
};

// A stored shape, or null when it is missing or broken (a point without a plot shape).
export function shapeOf(device) {
  const shape = device?.attributes?.plot_shape;
  if (!shape || !Array.isArray(shape.points)) return null;
  const points = shape.points
    .filter((p) => Array.isArray(p) && p.length === 2 && p.every((v) => Number.isFinite(Number(v))))
    .map(([x, y]) => [Number(x), Number(y)]);
  if (shape.kind === 'line' && points.length === 2) return { kind: 'line', points };
  if (shape.kind === 'point' && points.length === 1) return { kind: 'point', points };
  return null;
}

export function riggingStatus(loadKg, capacityKg) {
  if (!capacityKg) return 'unrated';
  if (loadKg > capacityKg) return 'over';
  return loadKg >= capacityKg * NEAR_AT ? 'near' : 'under';
}

// "120 / 250 kg", or "120 kg" with no capacity
export function loadText(loadKg, capacityKg) {
  const load = Math.round((loadKg || 0) * 10) / 10;
  return capacityKg ? `${load} / ${capacityKg} kg` : `${load} kg`;
}

// The point of segment a-b nearest to p (all [x, y]): where a hung load meets its truss.
export function nearestOnSegment(p, a, b) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy;
  if (!len2) return [a[0], a[1]];
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2));
  return [a[0] + t * dx, a[1] + t * dy];
}

/**
 * What the rigging layer draws, and what the inspector lists.
 *
 * Returns
 * - shapes: [{ id, kind, points, name, trimCm, loadKg, capacityKg, status, text }] for every
 *   rigging point with a shape
 * - ties: [{ id, pointId, loadId }] a load hung on a point that has a shape (the canvas draws it
 *   from the load to the truss when the load is on the plot)
 * - hung: Map point id -> [{ id, label, placed }] every load on every point, placed or not; an
 *   unplaced one is listed, never placed for the user
 */
export function riggingOverlay({ devices = [], summary = null } = {}) {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const pointsById = new Map((summary?.points || []).map((p) => [p.id, p]));
  const shapes = [];
  const hung = new Map();
  for (const d of devices) {
    if (d.kind !== 'rigging_point') continue;
    hung.set(d.id, []);
    const shape = shapeOf(d);
    if (!shape) continue;
    const evaluated = pointsById.get(d.id);
    const capacityKg = Number(d.attributes?.weight_capacity_kg) || null;
    const loadKg = evaluated?.load_kg ?? 0;
    shapes.push({
      id: d.id,
      kind: shape.kind,
      points: shape.points,
      name: d.name || '',
      trimCm: d.attributes?.trim_height_cm ?? null,
      loadKg,
      capacityKg,
      status: riggingStatus(loadKg, capacityKg),
      text: loadText(loadKg, capacityKg),
    });
  }
  const shaped = new Set(shapes.map((s) => s.id));
  const ties = [];
  for (const load of summary?.loads || []) {
    const pointId = load.rigging_point_id;
    if (!pointId || !hung.has(pointId)) continue;
    const node = byId.get(load.id);
    const placed = node?.canvas_x_cm != null && node?.canvas_y_cm != null;
    hung.get(pointId).push({ id: load.id, label: load.label, placed });
    if (shaped.has(pointId)) ties.push({ id: `${pointId}:${load.id}`, pointId, loadId: load.id });
  }
  return { shapes, ties, hung };
}
