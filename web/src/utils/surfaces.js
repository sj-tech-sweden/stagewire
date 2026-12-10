// Roofs and floors as planar surfaces (issue #269). The model, its rules and the height queries live
// in the API (api/app/domains/audio/surfaces.py, docs/surfaces.md); this is the web half:
//
//  - the same height queries (levelsAt, placeable, ...) so the plot can ghost other levels and keep
//    gear out from under an installed deck without a round trip;
//  - the same derivation (derivedSurfaces, stairSurfaces) so the venue dialog shows what the venue is
//    made of *while its fields are being edited*, before anything is saved;
//  - the editing operations of the surfaces editor: the section profile, tilting a plane, moving a
//    corner, and the presets.
//
// Coordinates are venue cm (origin top-left), as the API stores them. Plot items are stage-relative,
// so add the stage offset before asking a height question about one.
//
// Every edit here keeps a surface planar *by construction*: heights are always recomputed from a
// plane (z = a*x + b*y + c), never typed per corner. The API still checks it (1 cm tolerance).

export const GROUND_ID = 'ground';
export const ROOF_ID = 'roof';
export const DECK_ID = 'deck';
export const STAIR_PREFIX = 'stair:';
export const MIN_CLEARANCE_CM = 1;
const EDGE_EPS_CM = 0.5;
// the plot's default stage box (plotFrame.DEFAULT_STAGE; the API's DEFAULT_STAGE)
const DEFAULT_STAGE = { w: 1000, h: 600 };
// mirrors the API's DEFAULT_MATERIAL: what a derived or preset surface is made of
export const DEFAULT_MATERIAL = { floor: 'wood_floor', roof: 'plasterboard', [DECK_ID]: 'wood_floor' };

const round1 = (v) => Math.round(v * 10) / 10;

// --- one surface --------------------------------------------------------------------------------

// The least-squares plane z = a*x + b*y + c through the corners (what the API fits). A surface
// whose corners are collinear in plan has no plane; it falls back to the mean height.
export function planeOf(polygon, heights) {
  const n = polygon.length;
  if (!n) return { a: 0, b: 0, c: 0 };
  // centre the points so the 3x3 normal equations stay well conditioned at venue scale (cm)
  const mx = polygon.reduce((s, p) => s + p[0], 0) / n;
  const my = polygon.reduce((s, p) => s + p[1], 0) / n;
  const mz = heights.reduce((s, z) => s + Number(z || 0), 0) / n;
  let sxx = 0;
  let sxy = 0;
  let syy = 0;
  let sxz = 0;
  let syz = 0;
  polygon.forEach(([x0, y0], i) => {
    const x = x0 - mx;
    const y = y0 - my;
    const z = Number(heights[i] || 0) - mz;
    sxx += x * x;
    sxy += x * y;
    syy += y * y;
    sxz += x * z;
    syz += y * z;
  });
  const det = sxx * syy - sxy * sxy;
  if (Math.abs(det) < 1e-9) return { a: 0, b: 0, c: mz };
  const a = (sxz * syy - syz * sxy) / det;
  const b = (syz * sxx - sxz * sxy) / det;
  return { a, b, c: mz - a * mx - b * my };
}

export const heightOnPlane = (plane, x, y) => plane.a * x + plane.b * y + plane.c;
export const heightOn = (surface, x, y) => heightOnPlane(planeOf(surface.polygon, surface.heights_cm), x, y);

// The corner heights a plane gives an outline (rounded to 0.1 cm, far inside the API's 1 cm).
export const heightsFromPlane = (polygon, plane) => polygon.map(([x, y]) => round1(heightOnPlane(plane, x, y)));

function onSegment([px, py], [ax, ay], [bx, by], eps = EDGE_EPS_CM) {
  const dx = bx - ax;
  const dy = by - ay;
  const len2 = dx * dx + dy * dy;
  const t = len2 ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2)) : 0;
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy)) <= eps;
}

// Inside the outline or on its edge (an item on the deck's edge stands on the deck), like the API.
export function contains(polygon, x, y) {
  const n = polygon?.length || 0;
  if (n < 3) return false;
  let inside = false;
  for (let i = 0, j = n - 1; i < n; j = i, i += 1) {
    const a = polygon[i];
    const b = polygon[j];
    if (onSegment([x, y], a, b)) return true;
    if ((a[1] > y) !== (b[1] > y) && x < ((b[0] - a[0]) * (y - a[1])) / (b[1] - a[1]) + a[0]) {
      inside = !inside;
    }
  }
  return inside;
}

export function centroid(polygon) {
  const n = polygon.length || 1;
  return [polygon.reduce((s, p) => s + p[0], 0) / n, polygon.reduce((s, p) => s + p[1], 0) / n];
}

// --- height queries (the API's levels_at / placeable_at / ...) -----------------------------------

export const floorsAt = (surfaces, x, y) =>
  (surfaces || []).filter((s) => s.kind === 'floor' && contains(s.polygon, x, y));

// The floors one can stand on at (x, y), lowest first: [{ id, z }]. A floor under a solid_below
// floor (the ground under an installed deck, under a stair) is left out; under a balcony it is not.
export function levelsAt(surfaces, x, y) {
  const here = floorsAt(surfaces, x, y).map((s) => ({ s, z: heightOn(s, x, y) }));
  const solid = here.filter((h) => h.s.solid_below).map((h) => h.z);
  return here
    .filter((h) => !solid.some((top) => top > h.z))
    .map((h) => ({ id: h.s.id, z: h.z }))
    .sort((p, q) => p.z - q.z);
}

export const placeable = (surfaces, x, y, level) => levelsAt(surfaces, x, y).some((l) => l.id === level);

export function roofHeightAt(surfaces, x, y) {
  const zs = (surfaces || [])
    .filter((s) => s.kind === 'roof' && contains(s.polygon, x, y))
    .map((s) => heightOn(s, x, y));
  return zs.length ? Math.min(...zs) : null;
}

// The level an item stands on at (x, y) venue cm. Its stored level when that floor can be stood on
// there; otherwise (null = auto, or a level that is not here) the lowest standable floor. null when
// no floor reaches the spot (outside the venue).
export function itemLevel(surfaces, x, y, stored) {
  const levels = levelsAt(surfaces, x, y);
  if (stored && levels.some((l) => l.id === stored)) return stored;
  return levels[0]?.id ?? null;
}

// The room over an item at (x, y) on its level (`stored` as for itemLevel): roof minus floor, in cm.
// null when no roof is known there. A speaker's mount height and a truss's trim are measured from
// that floor (api acoustics_service.on_floor / rigging/headroom.py), so this is their upper limit.
export function headroomAt(surfaces, x, y, stored) {
  const roof = roofHeightAt(surfaces, x, y);
  if (roof == null) return null;
  const level = itemLevel(surfaces, x, y, stored);
  const floor = levelsAt(surfaces, x, y).find((l) => l.id === level)?.z ?? 0;
  return roof - floor;
}

// The level to save after an item was moved to (x, y): keep its explicit level while that floor can
// still be stood on there, else back to auto (null). Dragging a balcony speaker off the balcony, or
// ground gear onto the stage, must not leave it on a floor it is no longer above or shut under the
// deck. Returns undefined when nothing changes (so the PATCH can leave the field out).
export function levelAfterMove(surfaces, x, y, stored) {
  if (!stored) return undefined;
  return placeable(surfaces, x, y, stored) ? undefined : null;
}

// The level selector's choices: every floor that is a level (stairs are slopes between levels, not
// levels), lowest first by the height at its centre.
export function levelChoices(surfaces) {
  return (surfaces || [])
    .filter((s) => s.kind === 'floor' && !s.id.startsWith(STAIR_PREFIX))
    .map((s) => ({ id: s.id, name: s.name || s.id, z: heightOn(s, ...centroid(s.polygon)) }))
    .sort((p, q) => p.z - q.z);
}

// The levels at a spot with their names, for the inspector's level picker: [{ id, name, z }].
export function namedLevelsAt(surfaces, x, y) {
  const byId = new Map((surfaces || []).map((s) => [s.id, s]));
  return levelsAt(surfaces, x, y).map((l) => ({ ...l, name: byId.get(l.id)?.name || l.id }));
}

// --- derived surfaces (the API's derived_base / stair_surfaces) ----------------------------------

const rect = (x, y, w, h) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
const bounds = (poly) => ({
  w: Math.max(0, ...poly.map((p) => p[0])),
  h: Math.max(0, ...poly.map((p) => p[1])),
});

// The flat fields of a venue, or of a job's snapshot (venue_* names), under one set of names.
export function sourceOf(row, job = false) {
  const v = (k) => row?.[job ? `venue_${k}` : k];
  return {
    stored: (job ? row?.venue_surfaces : row?.surfaces) || [],
    footprintShape: v('footprint_shape') || 'rectangular',
    footprintPolygon: v('footprint_polygon') || [],
    venueW: Number(row?.venue_width_cm) || 0,
    venueH: Number(row?.venue_height_cm) || 0,
    stageShape: (job ? row?.venue_stage_shape : row?.stage_shape) || 'proscenium',
    stagePolygon: v('stage_polygon') || [],
    stageX: Number(row?.stage_x_cm) || 0,
    stageY: Number(row?.stage_y_cm) || 0,
    stageW: Number(row?.stage_width_cm) || 0,
    stageH: Number(row?.stage_height_cm) || 0,
    deck: Math.max(0, Number(v('stage_deck_height_cm')) || 0),
    ceiling: Math.max(0, Number(v('ceiling_height_cm')) || 0),
    stairs: v('stage_stairs') || [],
    // the walls on the outline (api surfaces.effective_walls): none for an open-air site, and one
    // {material, absorption} per outline edge in outline order (missing = the default material)
    hasWalls: (job ? row?.venue_has_walls : row?.has_walls) !== false,
    wallSides: (job ? row?.venue_wall_sides : row?.wall_sides) || [],
  };
}

export const DEFAULT_WALL_MATERIAL = 'plaster'; // api surfaces.DEFAULT_MATERIAL["wall"]

// The sides of the outline the walls stand on, as the API's effective_walls numbers them: `index`
// is the edge from corner index to the next, which is where its entry in wall_sides goes. Each
// carries its length, which side of the plan it is on (from the normal that points into the room:
// a wall facing down the plan stands at the top), and its stored side, if any. Edges under 1 cm
// are skipped but keep their index.
export function wallList(src) {
  const outline = outlines(src).footprint;
  let area = 0;
  outline.forEach(([x1, y1], i) => {
    const [x2, y2] = outline[(i + 1) % outline.length];
    area += x1 * y2 - x2 * y1;
  });
  const turn = area > 0 ? 1 : -1;
  const list = [];
  outline.forEach(([x1, y1], i) => {
    const [x2, y2] = outline[(i + 1) % outline.length];
    const length = Math.hypot(x2 - x1, y2 - y1);
    if (length < 1) return;
    const nx = (-turn * (y2 - y1)) / length;
    const ny = (turn * (x2 - x1)) / length;
    const side = Math.abs(ny) >= Math.abs(nx) ? (ny > 0 ? 'top' : 'bottom') : nx > 0 ? 'left' : 'right';
    list.push({ index: i, from: [x1, y1], to: [x2, y2], lengthCm: length, side, stored: src.wallSides?.[i] || null });
  });
  return list;
}

// The room has a roof: one is drawn, or (nothing drawn) the flat ceiling height is set. Room modes
// need one (api acoustics_service.room_of: "ceiling_height" missing). `job` as for sourceOf, but
// on by default: the plot pages mostly ask it of a job.
export function hasRoof(row, job = true) {
  const src = sourceOf(row, job);
  return src.stored.length ? src.stored.some((x) => x.kind === 'roof') : src.ceiling > 0;
}

// The footprint and the stage outline in venue cm, framed the way the plot frames them.
export function outlines(src) {
  let stage;
  let stageW;
  let stageH;
  if (src.stageShape === 'custom_polygon' && src.stagePolygon.length >= 3) {
    stage = src.stagePolygon.map(([x, y]) => [x + src.stageX, y + src.stageY]);
    ({ w: stageW, h: stageH } = bounds(src.stagePolygon));
  } else {
    stageW = src.stageW > 0 ? src.stageW : DEFAULT_STAGE.w;
    stageH = src.stageH > 0 ? src.stageH : DEFAULT_STAGE.h;
    stage = rect(src.stageX, src.stageY, stageW, stageH);
  }
  let footprint;
  if (src.footprintShape === 'custom_polygon' && src.footprintPolygon.length >= 3) {
    footprint = src.footprintPolygon.map(([x, y]) => [Number(x), Number(y)]);
  } else {
    const w = src.venueW > 0 ? src.venueW : src.stageX + stageW;
    const h = src.venueH > 0 ? src.venueH : src.stageY + stageH;
    footprint = rect(0, 0, Math.max(w, 1), Math.max(h, 1));
  }
  return { footprint, stage };
}

function flat(id, kind, name, polygon, z, extra = {}) {
  return {
    id,
    kind,
    name,
    polygon: polygon.map((p) => [...p]),
    heights_cm: polygon.map(() => z),
    material: DEFAULT_MATERIAL[id] || DEFAULT_MATERIAL[kind],
    absorption: null,
    solid_below: false,
    derived: true,
    ...extra,
  };
}

export function derivedSurfaces(src) {
  const { footprint, stage } = outlines(src);
  const out = [flat(GROUND_ID, 'floor', 'Ground floor', footprint, 0)];
  if (src.deck > 0) out.push(flat(DECK_ID, 'floor', 'Stage deck', stage, src.deck, { solid_below: true }));
  if (src.ceiling > 0) out.push(flat(ROOF_ID, 'roof', 'Roof', footprint, src.ceiling));
  return out;
}

// One sloped floor per stair, from the floor it lands on up to the deck it leads onto.
export function stairSurfaces(src, base) {
  const out = [];
  for (const st of src.stairs || []) {
    const w = Number(st?.w) || 0;
    const h = Number(st?.h) || 0;
    if (w <= 0 || h <= 0) continue;
    const x = (Number(st.x) || 0) + src.stageX;
    const y = (Number(st.y) || 0) + src.stageY;
    const ends = {
      front: [[x + w / 2, y], [x + w / 2, y + h], [true, true, false, false]],
      back: [[x + w / 2, y + h], [x + w / 2, y], [false, false, true, true]],
      left: [[x + w, y + h / 2], [x, y + h / 2], [false, true, true, false]],
      right: [[x, y + h / 2], [x + w, y + h / 2], [true, false, false, true]],
    };
    const [top, bottom, high] = ends[st.dir] || ends.front;
    const decks = base
      .filter((s) => s.kind === 'floor' && s.solid_below && contains(s.polygon, ...top))
      .map((s) => heightOn(s, ...top));
    const topZ = decks.length ? Math.max(...decks) : src.deck;
    const landings = base
      .filter((s) => s.kind === 'floor' && !s.solid_below && contains(s.polygon, ...bottom))
      .map((s) => heightOn(s, ...bottom));
    const bottomZ = landings.length ? Math.min(...landings) : 0;
    if (topZ - bottomZ < MIN_CLEARANCE_CM) continue;
    out.push({
      id: `${STAIR_PREFIX}${st.id || out.length + 1}`,
      kind: 'floor',
      name: 'Stairs',
      polygon: rect(x, y, w, h),
      heights_cm: high.map((up) => (up ? topZ : bottomZ)),
      material: DEFAULT_MATERIAL[DECK_ID],
      absorption: null,
      solid_below: true,
      derived: true,
    });
  }
  return out;
}

// What the venue is made of right now: stored surfaces, or derived ones while none are, plus stairs.
export function effectiveSurfaces(src) {
  const base = src.stored.length ? src.stored.map((s) => ({ ...s, derived: false })) : derivedSurfaces(src);
  return [...base, ...stairSurfaces(src, base)];
}

// "Edit roofs and floors": the derived surfaces turned into stored ones the editor can change.
// The ids stay (ground, deck, roof) so plot items already on the deck keep their level.
export const storedFromDerived = (src) =>
  derivedSurfaces(src).map(({ derived, absorption, ...s }) => ({ ...s })); // drop the read-only bits

// --- editing ------------------------------------------------------------------------------------

// Where a cut line crosses an outline. axis 'x' cuts along the venue's width at y = pos (distance
// is x); axis 'y' cuts along its depth at x = pos (distance is y). Returns the inside spans
// [[d0, d1], ...] in distance order (pairs of crossings, even-odd).
export function cutSpans(polygon, axis, pos) {
  const ds = [];
  const n = polygon.length;
  for (let i = 0; i < n; i += 1) {
    const p = polygon[i];
    const q = polygon[(i + 1) % n];
    const [pu, pv] = axis === 'x' ? [p[0], p[1]] : [p[1], p[0]];
    const [qu, qv] = axis === 'x' ? [q[0], q[1]] : [q[1], q[0]];
    // half-open so a corner exactly on the line counts once
    if ((pv > pos) !== (qv > pos)) ds.push(pu + ((pos - pv) * (qu - pu)) / (qv - pv));
  }
  ds.sort((a, b) => a - b);
  const spans = [];
  for (let i = 0; i + 1 < ds.length; i += 2) if (ds[i + 1] - ds[i] > 0.01) spans.push([ds[i], ds[i + 1]]);
  return spans;
}

// A surface's profile along a cut: one segment per inside span, with its heights at both ends.
export function sectionProfile(surface, axis, pos) {
  const plane = planeOf(surface.polygon, surface.heights_cm);
  const at = (d) => (axis === 'x' ? heightOnPlane(plane, d, pos) : heightOnPlane(plane, pos, d));
  return cutSpans(surface.polygon, axis, pos).map(([d0, d1]) => ({ d0, d1, z0: at(d0), z1: at(d1) }));
}

// The section view's drag. The profile is the line z = slope*d + offset along the cut; dragging
// one end to height z (the other end, at `fixedD`, staying put) changes the slope along the cut
// and keeps the slope across it, so a gable pitch tilts without twisting. Returns new heights.
export function tiltAlongCut(surface, axis, pos, fixedD, movedD, z) {
  if (Math.abs(movedD - fixedD) < 1e-6) return surface.heights_cm;
  const plane = planeOf(surface.polygon, surface.heights_cm);
  const at = (d) => (axis === 'x' ? heightOnPlane(plane, d, pos) : heightOnPlane(plane, pos, d));
  const slope = (z - at(fixedD)) / (movedD - fixedD);
  const next =
    axis === 'x'
      ? { a: slope, b: plane.b, c: at(fixedD) - slope * fixedD - plane.b * pos }
      : { a: plane.a, b: slope, c: at(fixedD) - slope * fixedD - plane.a * pos };
  return heightsFromPlane(surface.polygon, next);
}

// The section view's middle handle: the whole surface up or down by dz.
export const raise = (surface, dz) => surface.heights_cm.map((z) => round1(Number(z) + dz));

// A corner moved (or added) in the plan view takes the height its plane has at the new spot, so
// the outline changes and the surface stays the same plane.
export function moveCorner(surface, index, x, y) {
  const plane = planeOf(surface.polygon, surface.heights_cm);
  const polygon = surface.polygon.map((p, i) => (i === index ? [x, y] : p));
  return { ...surface, polygon, heights_cm: heightsFromPlane(polygon, plane) };
}

// A surface being drawn starts with no corners; its first corner takes `draft_z` (the height it was
// created at), and every later one the plane the corners so far give.
export function addCorner(surface, x, y) {
  const plane = surface.polygon.length
    ? planeOf(surface.polygon, surface.heights_cm)
    : { a: 0, b: 0, c: Number(surface.draft_z) || 0 };
  const polygon = [...surface.polygon, [x, y]];
  return { ...surface, polygon, heights_cm: heightsFromPlane(polygon, plane) };
}

// A corner inserted after corner `index` (an edge's "+" handle dragged out), on the same plane.
export function insertCorner(surface, index, x, y) {
  const plane = planeOf(surface.polygon, surface.heights_cm);
  const polygon = [...surface.polygon.slice(0, index + 1), [x, y], ...surface.polygon.slice(index + 1)];
  return { ...surface, polygon, heights_cm: heightsFromPlane(polygon, plane) };
}

export function removeCorner(surface, index) {
  if (surface.polygon.length <= 3) return surface;
  return {
    ...surface,
    polygon: surface.polygon.filter((_, i) => i !== index),
    heights_cm: surface.heights_cm.filter((_, i) => i !== index),
  };
}

// Replace a surface's outline with typed-in corners (the corner dialog), keeping its plane so the
// heights follow; a surface still being drawn (no plane yet) takes its draft height.
export function setPolygon(surface, polygon) {
  const plane =
    surface.polygon.length >= 3
      ? planeOf(surface.polygon, surface.heights_cm)
      : { a: 0, b: 0, c: Number(surface.draft_z ?? surface.heights_cm[0]) || 0 };
  return { ...surface, polygon: polygon.map(([x, y]) => [x, y]), heights_cm: heightsFromPlane(polygon, plane) };
}

// Where a corner being drawn or dragged lands (venue cm). Clicking exactly on a venue corner, or
// lining a wall up by hand, is hard at plan scale, so within `tol` cm (a few screen px):
//  1. a corner of any outline (`polygons`: footprint, stage, other surfaces) wins outright;
//  2. else a point on any of their edges;
//  3. and the x / y lines up with a neighbouring corner (`align`: the previous corner and the
//     first one while drawing, the two neighbours while dragging), so walls come out straight.
// What is not snapped is rounded to `grid` cm. Returns [x, y].
export function snapPoint([x, y], { polygons = [], align = [], tol = 10, grid = 10 } = {}) {
  let best = null;
  let bestD = tol;
  for (const poly of polygons) {
    for (const [px, py] of poly) {
      const d = Math.hypot(px - x, py - y);
      if (d <= bestD) {
        best = [px, py];
        bestD = d;
      }
    }
  }
  if (best) return best;
  // a coordinate an edge or a neighbour pinned is kept exactly; the rest is rounded to the grid
  let ox = x;
  let oy = y;
  let fixedX = false;
  let fixedY = false;
  bestD = tol;
  for (const poly of polygons) {
    for (let i = 0; i < poly.length; i += 1) {
      const [ax, ay] = poly[i];
      const [bx, by] = poly[(i + 1) % poly.length];
      const dx = bx - ax;
      const dy = by - ay;
      const len2 = dx * dx + dy * dy;
      if (!len2) continue;
      const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / len2));
      const d = Math.hypot(ax + t * dx - x, ay + t * dy - y);
      if (d > bestD) continue;
      bestD = d;
      if (Math.abs(dy) < 1e-9) {
        // a wall along x: on its line, free along it
        [ox, oy, fixedX, fixedY] = [x, ay, false, true];
      } else if (Math.abs(dx) < 1e-9) {
        [ox, oy, fixedX, fixedY] = [ax, y, true, false];
      } else {
        [ox, oy, fixedX, fixedY] = [round1(ax + t * dx), round1(ay + t * dy), true, true];
      }
    }
  }
  for (const [ax, ay] of align) {
    if (!fixedX && Math.abs(ax - ox) <= tol) {
      ox = ax;
      fixedX = true;
    }
    if (!fixedY && Math.abs(ay - oy) <= tol) {
      oy = ay;
      fixedY = true;
    }
  }
  const snap = (v) => Math.round(v / grid) * grid;
  return [fixedX ? ox : snap(ox), fixedY ? oy : snap(oy)];
}

// --- CAD-style drawing: a wall of a set length, rotated about the last corner --------------------
//
// Angles are in degrees on the plan as seen on screen: 0 = right (+x), 90 = down (+y, towards the
// audience in the usual layout), measured clockwise. They snap to `step` degree increments when
// within `tolDeg` of one, so a wall drawn "about square" comes out square.

export function angleOf([x0, y0], [x1, y1]) {
  const deg = (Math.atan2(y1 - y0, x1 - x0) * 180) / Math.PI;
  return (deg + 360) % 360;
}

export function snapAngle(deg, step = 15, tolDeg = 4) {
  const nearest = Math.round(deg / step) * step;
  return Math.abs(nearest - deg) <= tolDeg ? nearest % 360 : deg;
}

// The point `length` cm from `from` at `deg` (rounded to 0.1 cm so a 200 cm wall stays 200 cm).
export function pointAt([x, y], length, deg) {
  const r = (deg * Math.PI) / 180;
  return [round1(x + length * Math.cos(r)), round1(y + length * Math.sin(r))];
}

// Where the next corner goes when the length is locked: `length` from `from`, towards `toward`
// (the pointer), its direction snapped. Null when the pointer is on `from` (no direction yet).
export function lockedCorner(from, toward, length, step = 15, tolDeg = 4) {
  if (Math.hypot(toward[0] - from[0], toward[1] - from[1]) < 1e-6) return null;
  return pointAt(from, length, snapAngle(angleOf(from, toward), step, tolDeg));
}

// Sutherland-Hodgman against one half-plane: the part of `polygon` where the coordinate `axis`
// ('x' or 'y') is on the `keep` side ('below' = <= at, 'above' = >= at).
export function clipHalf(polygon, axis, at, keep) {
  const k = axis === 'x' ? 0 : 1;
  const inside = (p) => (keep === 'below' ? p[k] <= at : p[k] >= at);
  const out = [];
  for (let i = 0; i < polygon.length; i += 1) {
    const p = polygon[i];
    const q = polygon[(i + 1) % polygon.length];
    if (inside(p)) out.push([...p]);
    if (inside(p) !== inside(q)) {
      const t = (at - p[k]) / (q[k] - p[k]);
      out.push([round1(p[0] + t * (q[0] - p[0])), round1(p[1] + t * (q[1] - p[1]))]);
    }
  }
  return out;
}

// --- presets ------------------------------------------------------------------------------------
//
// Each preset is a starting point the user then shapes (drag corners, tilt in the section view).
// `list` is the current stored list (presets that reshape the ground floor return a new list);
// `src` gives the outlines. They return the whole new list, so a preset is one undoable change.

const uid = (prefix, list) => {
  let i = 1;
  while (list.some((s) => s.id === `${prefix}${i === 1 ? '' : `-${i}`}`)) i += 1;
  return `${prefix}${i === 1 ? '' : `-${i}`}`;
};

function boxOf(polygon) {
  const xs = polygon.map((p) => p[0]);
  const ys = polygon.map((p) => p[1]);
  return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
}

// Roofs replace the roofs there are: roofs may not overlap, and a preset roof covers the venue.
export function presetSingleSlope(list, src, low = 600, high = 900) {
  const { footprint } = outlines(src);
  const b = boxOf(footprint);
  const polygon = rect(b.x0, b.y0, b.x1 - b.x0, b.y1 - b.y0);
  // low over the stage end (y0), rising to the back
  const plane = { a: 0, b: (high - low) / Math.max(1, b.y1 - b.y0), c: 0 };
  plane.c = low - plane.b * b.y0;
  const roof = {
    id: ROOF_ID,
    kind: 'roof',
    name: 'Roof',
    polygon,
    heights_cm: heightsFromPlane(polygon, plane),
    material: DEFAULT_MATERIAL.roof,
    solid_below: false,
  };
  return [...list.filter((s) => s.kind !== 'roof'), roof];
}

export function presetGable(list, src, eaves = 600, ridge = 1000) {
  const { footprint } = outlines(src);
  const b = boxOf(footprint);
  const mid = round1((b.x0 + b.x1) / 2);
  const left = rect(b.x0, b.y0, mid - b.x0, b.y1 - b.y0);
  const right = rect(mid, b.y0, b.x1 - mid, b.y1 - b.y0);
  const pitch = (from, to) => {
    const a = (ridge - eaves) / (to - from);
    return { a, b: 0, c: eaves - a * from };
  };
  const roof = (id, name, polygon, plane) => ({
    id,
    kind: 'roof',
    name,
    polygon,
    heights_cm: heightsFromPlane(polygon, plane),
    material: DEFAULT_MATERIAL.roof,
    solid_below: false,
  });
  return [
    ...list.filter((s) => s.kind !== 'roof'),
    roof('roof-left', 'Roof, left pitch', left, pitch(b.x0, mid)),
    roof('roof-right', 'Roof, right pitch', right, pitch(b.x1, mid)),
  ];
}

// A raked audience: the back part of the ground floor, from `fromY` to the back wall, rises to
// `rise`. Floors may not cross, so the ground floor is cut at `fromY` and the rake takes the rest
// (the two meet at height 0 along the cut, which is a shared edge, not an overlap).
export function presetRake(list, src, rise = 150, fromY = null) {
  const ground = list.find((s) => s.id === GROUND_ID) || flat(GROUND_ID, 'floor', 'Ground floor', outlines(src).footprint, 0);
  const b = boxOf(ground.polygon);
  const { stage } = outlines(src);
  const start = round1(fromY ?? Math.min(b.y1 - 100, Math.max(boxOf(stage).y1 + 200, b.y0 + (b.y1 - b.y0) / 3)));
  const front = clipHalf(ground.polygon, 'y', start, 'below');
  const back = clipHalf(ground.polygon, 'y', start, 'above');
  if (front.length < 3 || back.length < 3) return list;
  const plane = { a: 0, b: rise / Math.max(1, b.y1 - start), c: 0 };
  plane.c = -plane.b * start;
  const ground2 = { ...ground, polygon: front, heights_cm: heightsFromPlane(front, planeOf(ground.polygon, ground.heights_cm)) };
  delete ground2.derived;
  const rake = {
    id: uid('rake', list),
    kind: 'floor',
    name: 'Raked seating',
    polygon: back,
    heights_cm: heightsFromPlane(back, plane),
    material: 'audience',
    solid_below: true,
  };
  return [...list.filter((s) => s.id !== GROUND_ID), ground2, rake];
}

// A balcony along the back wall, over the floor below (which stays usable under it).
export function presetBalcony(list, src, height = 350, depth = null) {
  const { footprint } = outlines(src);
  const b = boxOf(footprint);
  const d = round1(depth ?? Math.max(100, (b.y1 - b.y0) / 4));
  const polygon = clipHalf(footprint, 'y', b.y1 - d, 'above');
  return [
    ...list,
    {
      id: uid('balcony', list),
      kind: 'floor',
      name: 'Balcony',
      polygon,
      heights_cm: polygon.map(() => height),
      material: 'carpet',
      solid_below: false,
    },
  ];
}

// An installed deck over the stage: nothing can stand under it.
export function presetDeck(list, src, height = null) {
  const { stage } = outlines(src);
  const z = height ?? (src.deck > 0 ? src.deck : 100);
  return [
    ...list.filter((s) => s.id !== DECK_ID),
    { id: DECK_ID, kind: 'floor', name: 'Stage deck', polygon: stage, heights_cm: stage.map(() => z), material: DEFAULT_MATERIAL[DECK_ID], solid_below: true },
  ];
}

// A new outline to draw corner by corner (plan view, click to add). It is saved once it has 3.
export function newDrawn(list, kind, z) {
  const id = uid(kind === 'roof' ? 'roof' : 'floor', list);
  return {
    id,
    kind,
    name: kind === 'roof' ? 'Roof' : 'Floor',
    polygon: [],
    heights_cm: [],
    draft_z: z,
    material: DEFAULT_MATERIAL[kind],
    solid_below: false,
  };
}

export const PRESETS = [
  { key: 'single_slope', icon: 'roofing', apply: presetSingleSlope },
  { key: 'gable', icon: 'home', apply: presetGable },
  { key: 'rake', icon: 'stairs', apply: presetRake },
  { key: 'balcony', icon: 'balcony', apply: presetBalcony },
  { key: 'deck', icon: 'layers', apply: presetDeck },
];

// The body to save: what the API stores (no `derived`, absorption left to the material unless the
// surface is custom).
export function forSave(list) {
  return list.map(({ derived, draft_z, ...s }) => ({
    ...s,
    polygon: s.polygon.map(([x, y]) => [round1(x), round1(y)]),
    heights_cm: s.heights_cm.map((z) => round1(Number(z))),
    absorption: s.material === 'custom' ? s.absorption : null,
  }));
}
