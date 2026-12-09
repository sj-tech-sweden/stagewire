// The frame around the workspace canvas: the venue, the stage inside it, the audience area and
// the venue's power outlets. It is the same frame the stage plot page draws, taken from the job
// (stage_*_cm, venue_*_cm, audience_polygon) so both views agree on scale and origin.
//
// Coordinates, as on the stage plot page:
//  - the venue's top-left corner is the origin (0, 0);
//  - the stage sits at (stage_x_cm, stage_y_cm) inside the venue;
//  - everything placed on the plot (elements, gear, outlets) is stored relative to the stage,
//    so its position on screen is (stageX + x, stageY + y);
//  - the audience polygon is stored in venue coordinates (no stage offset).

export const DEFAULT_STAGE = { w: 1000, h: 600 };

// Bounding box (width/height in cm) of a polygon given as [[x, y], ...].
export function polygonBounds(points) {
  let w = 0;
  let h = 0;
  for (const [x, y] of points || []) {
    if (x > w) w = x;
    if (y > h) h = y;
  }
  return { w, h };
}

export const STAIR_DIRS = ['front', 'back', 'left', 'right'];

// Normalises the venue's (or job snapshot's) stairs. A stair is a floor footprint {x, y, w, h}
// (stage-relative cm, top-left corner) split into `steps` treads, descending towards `dir`
// (front = +y, the audience side). It can sit anywhere, so it need not span a side of the stage.
export function stairsFromFields(list) {
  return (Array.isArray(list) ? list : [])
    .filter((st) => st && st.w > 0 && st.h > 0)
    .map((st, i) => ({
      id: String(st.id ?? `stair-${i}`),
      x: Number(st.x) || 0,
      y: Number(st.y) || 0,
      w: Number(st.w),
      h: Number(st.h),
      steps: Math.max(1, Math.floor(Number(st.steps) || 1)),
      dir: STAIR_DIRS.includes(st.dir) ? st.dir : 'front',
    }));
}

// Area (cm²) of a polygon given as [[x, y], ...] (shoelace formula).
export function polygonArea(points) {
  let sum = 0;
  for (let i = 0; i < points.length; i += 1) {
    const [x1, y1] = points[i];
    const [x2, y2] = points[(i + 1) % points.length];
    sum += x1 * y2 - x2 * y1;
  }
  return Math.abs(sum) / 2;
}

// The treads of one stair, highest first (tread 0 is the top step, at the end opposite `dir`).
export function stairTreads(stair) {
  const out = [];
  const horizontal = stair.dir === 'front' || stair.dir === 'back';
  const size = (horizontal ? stair.h : stair.w) / stair.steps;
  for (let i = 0; i < stair.steps; i += 1) {
    // index along the walking direction; back/left walk towards the min edge, so flip them
    const k = stair.dir === 'front' || stair.dir === 'right' ? i : stair.steps - 1 - i;
    out.push(
      horizontal
        ? { x: stair.x, y: stair.y + k * size, w: stair.w, h: size }
        : { x: stair.x + k * size, y: stair.y, w: size, h: stair.h },
    );
  }
  return out;
}

// What the stage and its stairs take. The stage outline is the usable on-stage area; the stairs are
// floor footprints, so floorArea (stage + stairs) is the space the whole rig occupies in the room.
export function stageAreas(frame) {
  const poly = frame.stageShape === 'custom_polygon' && frame.stagePolygon.length >= 3;
  const stageArea = poly ? polygonArea(frame.stagePolygon) : frame.stageW * frame.stageH;
  const stairArea = frame.stairs.reduce((sum, st) => sum + st.w * st.h, 0);
  return { stageArea, stairArea, floorArea: stageArea + stairArea };
}

// A venue carries the same geometry fields as a job's snapshot, so its base-rig editor can reuse
// the exact same canvas frame a job would get once the venue is assigned. A drawn footprint or
// stage (custom_polygon) is carried as an outline; the frame grows to enclose it.
export function frameFromVenue(venue) {
  const stageW = venue?.stage_width_cm > 0 ? venue.stage_width_cm : DEFAULT_STAGE.w;
  const stageH = venue?.stage_height_cm > 0 ? venue.stage_height_cm : DEFAULT_STAGE.h;
  const stageX = venue?.stage_x_cm || 0;
  const stageY = venue?.stage_y_cm || 0;
  const venueW = venue?.venue_width_cm || 0;
  const venueH = venue?.venue_height_cm || 0;
  const footprintShape = venue?.footprint_shape || 'rectangular';
  const stageShape = venue?.stage_shape || 'proscenium';
  const footprintPolygon = venue?.footprint_polygon || [];
  const stagePolygon = venue?.stage_polygon || [];
  const hasVenue =
    (venueW > 0 && venueH > 0) || (footprintShape === 'custom_polygon' && footprintPolygon.length >= 3);
  const stageBox = stageShape === 'custom_polygon' && stagePolygon.length >= 3
    ? polygonBounds(stagePolygon)
    : { w: stageW, h: stageH };
  let width;
  let height;
  if (footprintShape === 'custom_polygon' && footprintPolygon.length >= 3) {
    const fb = polygonBounds(footprintPolygon);
    width = Math.max(fb.w, stageX + stageBox.w, 1);
    height = Math.max(fb.h, stageY + stageBox.h, 1);
  } else {
    width = venueW > 0 ? venueW : stageX + stageBox.w;
    height = venueH > 0 ? venueH : stageY + stageBox.h;
  }
  return {
    stageX,
    stageY,
    // The drawn stage's bounding box. For a custom polygon this is the polygon's extent, not the
    // stage_width/height fields, which hold a default box nobody drew (that box used to be painted
    // as a second, standard-size stage under the real one).
    stageW: stageBox.w,
    stageH: stageBox.h,
    venueW,
    venueH,
    hasVenue,
    width,
    height,
    footprintShape,
    stageShape,
    footprintPolygon,
    stagePolygon,
    deckHeight: venue?.stage_deck_height_cm > 0 ? venue.stage_deck_height_cm : 0,
    stairs: stairsFromFields(venue?.stage_stairs),
    audience: venue?.audience_polygon || [],
  };
}

export function frameFromJob(job) {
  const stageW = job?.stage_width_cm > 0 ? job.stage_width_cm : DEFAULT_STAGE.w;
  const stageH = job?.stage_height_cm > 0 ? job.stage_height_cm : DEFAULT_STAGE.h;
  const stageX = job?.stage_x_cm || 0;
  const stageY = job?.stage_y_cm || 0;
  const venueW = job?.venue_width_cm || 0;
  const venueH = job?.venue_height_cm || 0;
  const footprintShape = job?.venue_footprint_shape || 'rectangular';
  const stageShape = job?.venue_stage_shape || 'proscenium';
  const footprintPolygon = job?.venue_footprint_polygon || [];
  const stagePolygon = job?.venue_stage_polygon || [];
  const hasVenue =
    (venueW > 0 && venueH > 0) || (footprintShape === 'custom_polygon' && footprintPolygon.length >= 3);
  const stageBox = stageShape === 'custom_polygon' && stagePolygon.length >= 3
    ? polygonBounds(stagePolygon)
    : { w: stageW, h: stageH };
  let width;
  let height;
  if (footprintShape === 'custom_polygon' && footprintPolygon.length >= 3) {
    const fb = polygonBounds(footprintPolygon);
    width = Math.max(fb.w, stageX + stageBox.w, 1);
    height = Math.max(fb.h, stageY + stageBox.h, 1);
  } else {
    width = venueW > 0 ? venueW : stageX + stageBox.w;
    height = venueH > 0 ? venueH : stageY + stageBox.h;
  }
  return {
    stageX,
    stageY,
    // The drawn stage's bounding box. For a custom polygon this is the polygon's extent, not the
    // stage_width/height fields, which hold a default box nobody drew (that box used to be painted
    // as a second, standard-size stage under the real one).
    stageW: stageBox.w,
    stageH: stageBox.h,
    venueW,
    venueH,
    hasVenue,
    width,
    height,
    footprintShape,
    stageShape,
    footprintPolygon,
    stagePolygon,
    deckHeight: job?.venue_stage_deck_height_cm > 0 ? job.venue_stage_deck_height_cm : 0,
    stairs: stairsFromFields(job?.venue_stage_stairs),
    audience: job?.audience_polygon || [],
  };
}

// Zoom (pixels per cm) that makes the whole frame fit a host of the given size, with a margin.
export function fitZoom(frame, hostWidth, hostHeight, margin = 16) {
  const w = Math.max(1, frame.width);
  const h = Math.max(1, frame.height);
  const zoom = Math.min((hostWidth - margin) / w, (hostHeight - margin) / h);
  return Math.min(2, Math.max(0.05, Math.round(zoom * 1000) / 1000));
}

// Air kept around the venue's walls on every side (px), so a wall is never flush against the edge of
// the canvas where the rulers and the inspector cover it (#274). WorkspaceCanvas adds this to the map
// and fitWidthZoom reserves it, so a fitted map is exactly as wide as its column.
export const FIT_MARGIN_PX = 32;
// The always-empty board (cm) the free-space editors (venue base rig) keep beyond the outermost thing
// on every side so gear can be dropped outside the walls. Their fit has to include it.
export const FREE_SPACE_CM = 200;

// Zoom that makes the frame as wide as the host. A tall venue then scrolls vertically instead of
// shrinking the gear until it cannot be read.
export const fitWidthZoom = (frame, hostWidth, margin = 2 * FIT_MARGIN_PX) =>
  Math.min(2, Math.max(0.05, Math.round(((hostWidth - margin) / Math.max(1, frame.width)) * 1000) / 1000));

// How far the editors' zoom buttons go (px per cm). The fits above stop at 2 so a tiny plot does not
// open as a few giant boxes, but zooming in by hand must go well past the fit: at 2 a typical stage
// was barely larger than its fitted view, which left the hand tool nothing to pan (#268). At 10, one
// centimetre is 10 px. The crew view's pinch / wheel limit is the same (plotBounds.VIEW_MAX_ZOOM).
export const EDITOR_MIN_ZOOM = 0.05;
export const EDITOR_MAX_ZOOM = 10;
const ZOOM_STEP = 1.2;
export const zoomInStep = (zoom) => Math.min(EDITOR_MAX_ZOOM, zoom * ZOOM_STEP);
export const zoomOutStep = (zoom) => Math.max(EDITOR_MIN_ZOOM, zoom / ZOOM_STEP);

// Where a screen position (relative to the canvas) lands in stage-relative cm, snapped to a grid.
export function stagePosition(px, py, zoom, frame, pan = { x: 0, y: 0 }, grid = 10) {
  const snap = (v) => Math.round(v / grid) * grid;
  return { x: snap((px - pan.x) / zoom - frame.stageX), y: snap((py - pan.y) / zoom - frame.stageY) };
}

// The spot in the middle of the stage where gear is placed when it is added to the plot.
export const stageCentre = (frame, boxCm = 96) => ({
  x: Math.round(frame.stageW / 2 - boxCm / 2),
  y: Math.round(frame.stageH / 2 - boxCm / 2),
});

// Apply a realtime `outlet.upsert` / `outlet.delete` event (api venues/router.py) to a list of venue
// outlets. Pure, and idempotent, because the client that made the change also receives its own
// event. `placedOnly` keeps only outlets that have a map position (what the canvas draws); the
// power panel's list keeps unplaced ones too.
export function applyOutletEvent(list, event, placedOnly = false) {
  const payload = event?.payload || {};
  const others = list.filter((o) => o.id !== payload.id);
  if (event?.type === 'outlet.delete') return others;
  if (placedOnly && (payload.x_cm == null || payload.y_cm == null)) return others;
  const at = list.findIndex((o) => o.id === payload.id);
  if (at < 0) return [...list, payload];
  return list.map((o, i) => (i === at ? payload : o));
}
