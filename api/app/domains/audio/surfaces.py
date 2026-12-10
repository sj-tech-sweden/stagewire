"""Roofs and floors as planar polygon surfaces: the 3D data model of a venue (issue #269, phase 1).

A *surface* is a flat region given by a polygon on the venue grid (venue cm, origin at the venue's
top-left corner, x across the width, y down the depth; the same grid as ``audience_polygon`` and
the acoustics) and one height per corner. The corners must lie on one plane, so a surface can
slope (a raked floor, a pitched roof) but not twist. Two kinds for now:

- ``floor``: something to stand or place gear on. Every floor is a *level* (its id is the level
  id). ``solid_below`` means the space under it is not accessible: an installed stage deck. A
  balcony has ``solid_below`` false, so the floor under it stays usable.
- ``roof``: the underside of the roof or ceiling, which limits rigging and closes the room.

Walls are not drawn surfaces: they stand on the footprint's outline (``wall_outline``, the same
outline the derived ground floor and the web's 3D view use), from the floor up to the roof over
each point. What can be stored is whether the venue has walls at all (``has_walls``: false for an
open-air site) and a material per side (``wall_sides``, one entry per outline edge in outline
order; a missing entry is ``DEFAULT_MATERIAL["wall"]``). Editing the outline keeps the entries by
position, so a side whose edge moved keeps its material; one added at the end gets the default.
The level map's reflections use them (``effective_walls``, ``acoustic_field``); the room modes
already treat the outline as a rigid wall whatever its material (absorption does not move modes).

Where the surfaces come from (``effective_surfaces``)
-----------------------------------------------------
A venue (or a job's snapshot of it) stores ``surfaces``. An empty list means "not drawn yet":
the surfaces are then *derived* from the flat fields the UI edits today, so old venues and plots
read the same as before:

- a ground floor over the footprint (the custom polygon, or the frame's rectangle; arena and
  amphitheatre footprints use their bounding rectangle);
- a flat roof over the same outline at ``ceiling_height_cm`` (none when that is 0 = unknown);
- an installed deck over the stage outline at ``stage_deck_height_cm`` (none when 0), with
  ``solid_below``; non-custom stage shapes use their bounding box.

Once surfaces are stored they are the source, and the flat fields are left as they are. The
stairs are never stored as surfaces: each ``stage_stairs`` entry always becomes a sloped floor
(``derived``), from the floor at its bottom edge up to the deck it leads to.

Rules (``check_surfaces``, enforced on write)
---------------------------------------------
- each polygon has at least 3 corners, one height per corner, a real area and no crossing edges;
- the corners fit a plane within ``PLANE_TOLERANCE_CM``;
- roofs never overlap each other;
- floors may overlap only when one is above the other by at least ``MIN_CLEARANCE_CM`` over the
  whole overlap (a deck or a balcony over the ground floor); two floors crossing each other are
  refused;
- a floor is below every roof it overlaps, by the same clearance.

Overlaps are found by triangulating both polygons (ear clipping) and clipping triangle against
triangle (Sutherland-Hodgman, exact for convex pieces). A height difference between two planes is
affine, so it only has to be checked at the corners of the overlap pieces.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

SurfaceKind = Literal["floor", "roof"]

PLANE_TOLERANCE_CM = 1.0  # the furthest a corner may sit off the surface's plane
MIN_CLEARANCE_CM = 1.0  # stacked floors / a floor under a roof must be at least this far apart
OVERLAP_EPS_CM2 = 1.0  # areas below this are touching, not overlapping
EDGE_EPS_CM = 0.5  # a point this close to an outline counts as on it
MAX_HEIGHT_CM = 100000.0
# The overlap test is pairwise and clips piece against piece, so its worst case (every surface a
# non-convex outline over every other) grows with surfaces^2 * corners^2. These limits keep that
# worst case to a few seconds on one request, far above what a venue needs (a handful of
# surfaces with tens of corners).
MAX_CORNERS = 100
MAX_SURFACES = 30
DEFAULT_STAGE = (1000.0, 600.0)  # the plot's default stage box (web utils/plotFrame.DEFAULT_STAGE)

GROUND_ID = "ground"
ROOF_ID = "roof"
DECK_ID = "deck"
STAIR_PREFIX = "stair:"

CUSTOM = "custom"


@dataclass(frozen=True)
class Material:
    key: str
    absorption: float
    kinds: tuple[str, ...]


# Absorption presets: typical mid-band (about 500 Hz - 1 kHz) coefficients from published tables,
# planning grade like the rest of the acoustics. Picking one sets the coefficient; a coefficient
# that differs from its material's turns the material into "custom" (``Surface`` normalises it).
# ``kinds`` says where the editor offers it (floor, roof, wall).
MATERIALS: tuple[Material, ...] = (
    Material("concrete", 0.02, ("floor", "roof", "wall")),
    Material("brick", 0.03, ("wall",)),
    Material("stone_tile", 0.02, ("floor",)),
    Material("wood_floor", 0.07, ("floor",)),
    Material("carpet", 0.30, ("floor",)),
    Material("audience", 0.80, ("floor",)),
    Material("plaster", 0.05, ("roof", "wall")),
    Material("plasterboard", 0.08, ("roof", "wall")),
    Material("wood_panel", 0.10, ("roof", "wall")),
    Material("metal", 0.05, ("roof", "wall")),
    Material("glass", 0.04, ("roof", "wall")),
    # heavy stage drapes hung in folds
    Material("curtain", 0.50, ("wall",)),
    Material("acoustic_panel", 0.80, ("roof", "wall")),
)
MATERIAL_BY_KEY = {m.key: m for m in MATERIALS}
# what a derived surface (or an unset wall side) is made of until someone says otherwise
DEFAULT_MATERIAL = {
    "floor": "wood_floor",
    "roof": "plasterboard",
    "wall": "plaster",
    DECK_ID: "wood_floor",
}


def _material_and_absorption(
    label: str, material: str, absorption: float | None
) -> tuple[str, float]:
    """One coefficient per surface or wall side: a preset fills it, a different number makes it
    custom, and a custom one must give its own."""
    preset = MATERIAL_BY_KEY.get(material)
    if material != CUSTOM and preset is None:
        raise ValueError(f"{label}: unknown material {material!r}")
    if preset is not None:
        if absorption is None:
            return material, preset.absorption
        if not math.isclose(absorption, preset.absorption, abs_tol=1e-9):
            return CUSTOM, absorption
        return material, absorption
    if absorption is None:
        raise ValueError(f"{label}: a custom material needs an absorption coefficient")
    return material, absorption


class Surface(BaseModel):
    """One stored roof or floor. ``polygon`` in venue cm, ``heights_cm`` one per corner."""

    id: str = Field(..., min_length=1, max_length=64)
    kind: SurfaceKind
    name: str = Field("", max_length=255)
    polygon: list[list[float]] = Field(..., min_length=3, max_length=MAX_CORNERS)
    heights_cm: list[float] = Field(..., min_length=3, max_length=MAX_CORNERS)
    # None = take the material's coefficient
    absorption: float | None = Field(None, ge=0, le=1)
    material: str = Field(CUSTOM, max_length=64)
    solid_below: bool = False

    @model_validator(mode="after")
    def _shape_and_material(self) -> Surface:
        if any(len(corner) != 2 for corner in self.polygon):
            raise ValueError(f"{self.label}: each corner is an [x, y] pair")
        if len(self.heights_cm) != len(self.polygon):
            raise ValueError(f"{self.label}: give one height per corner")
        if any(not 0 <= h <= MAX_HEIGHT_CM for h in self.heights_cm):
            raise ValueError(f"{self.label}: heights must be between 0 and {MAX_HEIGHT_CM:g} cm")
        points = _points(self.polygon)
        # crossing first: a symmetric bow-tie also has no (signed) area, but this says why
        if _self_crossing(points):
            raise ValueError(f"{self.label}: the outline crosses itself")
        if abs(_signed_area(points)) < OVERLAP_EPS_CM2:
            raise ValueError(f"{self.label}: the outline has no area")
        if plane_error(points, self.heights_cm) > PLANE_TOLERANCE_CM:
            raise ValueError(f"{self.label}: the corner heights do not lie on one plane")
        self.material, self.absorption = _material_and_absorption(
            self.label, self.material, self.absorption
        )
        return self

    @property
    def label(self) -> str:
        return self.name or f"{self.kind} {self.id}"


class WallSide(BaseModel):
    """The material of one side of the venue's outline (``wall_sides[i]`` is the edge from corner
    ``i`` to corner ``i + 1``). Same presets and rule as a surface's."""

    material: str = Field(DEFAULT_MATERIAL["wall"], max_length=64)
    absorption: float | None = Field(None, ge=0, le=1)

    @model_validator(mode="after")
    def _material(self) -> WallSide:
        self.material, self.absorption = _material_and_absorption(
            "wall", self.material, self.absorption
        )
        return self


@dataclass(frozen=True)
class Wall:
    """One side of the outline as the acoustics use it: the edge (venue cm), the unit normal that
    points into the room, and what it is made of."""

    index: int
    x1: float
    y1: float
    x2: float
    y2: float
    nx: float
    ny: float
    material: str
    absorption: float


class EffectiveSurface(Surface):
    """A surface as the plot, acoustics and editor use it. ``derived`` is true for one made from
    the flat venue fields or a stair, which is not stored (see the module docstring)."""

    derived: bool = False


# --- geometry -------------------------------------------------------------------------------------

Point = tuple[float, float]


def _points(polygon: Iterable[Iterable[float]]) -> list[Point]:
    return [(float(p[0]), float(p[1])) for p in polygon]


def _signed_area(points: list[Point]) -> float:
    total = 0.0
    for i, (x1, y1) in enumerate(points):
        x2, y2 = points[(i + 1) % len(points)]
        total += x1 * y2 - x2 * y1
    return total / 2


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _proper_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Segments ab and cd cross at one point inside both (touching or collinear does not count)."""
    d1, d2 = _cross(c, d, a), _cross(c, d, b)
    d3, d4 = _cross(a, b, c), _cross(a, b, d)
    eps = 1e-9
    return ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and (
        (d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps)
    )


def _self_crossing(points: list[Point]) -> bool:
    n = len(points)
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue  # the two edges meeting at corner 0
            if _proper_cross(a, b, points[j], points[(j + 1) % n]):
                return True
    return False


def plane_of(points: list[Point], heights: list[float]) -> tuple[float, float, float]:
    """Least-squares plane z = a*x + b*y + c through the corners."""
    n = len(points)
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    mz = sum(heights) / n
    sxx = sum((p[0] - mx) ** 2 for p in points)
    syy = sum((p[1] - my) ** 2 for p in points)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in points)
    sxz = sum((p[0] - mx) * (z - mz) for p, z in zip(points, heights, strict=True))
    syz = sum((p[1] - my) * (z - mz) for p, z in zip(points, heights, strict=True))
    det = sxx * syy - sxy * sxy
    if abs(det) < 1e-9:  # corners on one line: no slope can be read, keep it flat
        return 0.0, 0.0, mz
    a = (sxz * syy - syz * sxy) / det
    b = (syz * sxx - sxz * sxy) / det
    return a, b, mz - a * mx - b * my


def plane_error(points: list[Point], heights: list[float]) -> float:
    a, b, c = plane_of(points, heights)
    return max(abs(a * x + b * y + c - z) for (x, y), z in zip(points, heights, strict=True))


def height_on(surface: Surface, x: float, y: float) -> float:
    """The surface's height (cm) at (x, y), on its plane."""
    a, b, c = plane_of(_points(surface.polygon), surface.heights_cm)
    return a * x + b * y + c


def _on_segment(p: Point, a: Point, b: Point, eps: float = EDGE_EPS_CM) -> bool:
    ax, ay = b[0] - a[0], b[1] - a[1]
    length2 = ax * ax + ay * ay
    if length2 == 0:
        return math.dist(p, a) <= eps
    t = max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / length2))
    return math.dist(p, (a[0] + t * ax, a[1] + t * ay)) <= eps


def contains(polygon: Iterable[Iterable[float]], x: float, y: float) -> bool:
    """(x, y) is inside the polygon or on its outline (within ``EDGE_EPS_CM``)."""
    points = _points(polygon)
    n = len(points)
    inside = False
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        if _on_segment((x, y), a, b):
            return True
        if (a[1] > y) != (b[1] > y):
            cross_x = a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if x < cross_x:
                inside = not inside
    return inside


def triangulate(points: list[Point]) -> list[tuple[Point, Point, Point]]:
    """Ear clipping of a simple polygon into counter-clockwise triangles."""
    pts = [p for i, p in enumerate(points) if p != points[i - 1]]
    if _signed_area(pts) < 0:
        pts.reverse()
    idx = list(range(len(pts)))
    triangles: list[tuple[Point, Point, Point]] = []
    while len(idx) > 3:
        n = len(idx)
        # only a reflex corner can lie inside an ear, so only those are tested against each ear
        reflex = [
            idx[k]
            for k in range(n)
            if _cross(pts[idx[k - 1]], pts[idx[k]], pts[idx[(k + 1) % n]]) < 0
        ]
        for k in range(n):
            a, b, c = pts[idx[k - 1]], pts[idx[k]], pts[idx[(k + 1) % n]]
            turn = _cross(a, b, c)
            if abs(turn) < 1e-9:  # a straight-through corner adds no area: drop it
                idx.pop(k)
                break
            if turn < 0:
                continue  # a reflex corner is not an ear
            if any(_in_triangle(pts[j], a, b, c) for j in reflex if pts[j] not in (a, b, c)):
                continue
            triangles.append((a, b, c))
            idx.pop(k)
            break
        else:  # no ear left: a degenerate outline; what was clipped is the best answer
            break
    if len(idx) == 3:
        a, b, c = (pts[i] for i in idx)
        if abs(_cross(a, b, c)) >= 1e-9:
            triangles.append((a, b, c))
    return triangles


def _in_triangle(p: Point, a: Point, b: Point, c: Point) -> bool:
    return _cross(a, b, p) >= 0 and _cross(b, c, p) >= 0 and _cross(c, a, p) >= 0


def _clip(subject: list[Point], clip: list[Point]) -> list[Point]:
    """Sutherland-Hodgman: the convex ``subject`` cut to the convex, counter-clockwise ``clip``."""
    output = list(subject)
    for i, a in enumerate(clip):
        b = clip[(i + 1) % len(clip)]
        if not output:
            break
        current, output = output, []
        for j, p in enumerate(current):
            q = current[(j + 1) % len(current)]
            p_in, q_in = _cross(a, b, p) >= 0, _cross(a, b, q) >= 0
            if p_in:
                output.append(p)
            if p_in != q_in:
                dx, dy = q[0] - p[0], q[1] - p[1]
                ex, ey = b[0] - a[0], b[1] - a[1]
                denom = dx * ey - dy * ex
                if denom != 0:
                    t = ((a[0] - p[0]) * ey - (a[1] - p[1]) * ex) / denom
                    output.append((p[0] + t * dx, p[1] + t * dy))
    return output


Box = tuple[float, float, float, float]


def _box(points: list[Point]) -> Box:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _boxes_meet(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _convex(points: list[Point]) -> bool:
    """Counter-clockwise ``points`` turn left (or go straight) at every corner."""
    n = len(points)
    return all(_cross(points[i - 1], points[i], points[(i + 1) % n]) >= -1e-9 for i in range(n))


@dataclass(frozen=True)
class Prepared:
    """A surface ready for the overlap test, built once per surface: its plane, its bounding box
    and its convex pieces with their boxes (the outline itself when it is convex, its triangles
    when not). Clipping convex against convex is what keeps the test exact and fast."""

    surface: Surface
    plane: tuple[float, float, float]
    box: Box
    pieces: tuple[tuple[list[Point], Box], ...]

    def height(self, x: float, y: float) -> float:
        a, b, c = self.plane
        return a * x + b * y + c

    @property
    def label(self) -> str:
        return self.surface.label


def prepare(surface: Surface) -> Prepared:
    points = _points(surface.polygon)
    ccw = points if _signed_area(points) > 0 else points[::-1]
    convex = [ccw] if _convex(ccw) else [list(t) for t in triangulate(ccw)]
    return Prepared(
        surface=surface,
        plane=plane_of(points, surface.heights_cm),
        box=_box(points),
        pieces=tuple((piece, _box(piece)) for piece in convex),
    )


def overlap_pieces(first: Surface | Prepared, second: Surface | Prepared) -> list[list[Point]]:
    """The convex pieces (each with more than ``OVERLAP_EPS_CM2`` of area) where two surfaces'
    outlines overlap; empty when they only touch or are apart."""
    a = first if isinstance(first, Prepared) else prepare(first)
    b = second if isinstance(second, Prepared) else prepare(second)
    if not _boxes_meet(a.box, b.box):
        return []
    found = []
    for piece_a, box_a in a.pieces:
        for piece_b, box_b in b.pieces:
            if not _boxes_meet(box_a, box_b):
                continue
            piece = _clip(piece_a, piece_b)
            if len(piece) >= 3 and abs(_signed_area(piece)) > OVERLAP_EPS_CM2:
                found.append(piece)
    return found


def _gaps(lower: Prepared, upper: Prepared, pieces: list[list[Point]]) -> list[float]:
    """``upper``'s height minus ``lower``'s at every corner of the overlap: affine, so its range
    over the overlap is the range over these corners."""
    return [upper.height(x, y) - lower.height(x, y) for piece in pieces for x, y in piece]


# --- rules ----------------------------------------------------------------------------------------


def check_surfaces(surfaces: list[Surface] | None) -> list[Surface] | None:
    """The cross-surface rules (module docstring). Raises ``ValueError`` (a 422) naming the pair."""
    if not surfaces:
        return surfaces
    if len(surfaces) > MAX_SURFACES:
        raise ValueError(f"At most {MAX_SURFACES} surfaces")
    ids = [s.id for s in surfaces]
    if len(set(ids)) != len(ids):
        raise ValueError("Each surface needs its own id")
    if any(s.id.startswith(STAIR_PREFIX) for s in surfaces):
        raise ValueError("Stairs are drawn from the stage stairs, not stored as surfaces")
    ready = [prepare(s) for s in surfaces]
    roofs = [p for p in ready if p.surface.kind == "roof"]
    floors = [p for p in ready if p.surface.kind == "floor"]
    if not floors:
        # Stored surfaces replace the derived ground entirely, so a list with roofs only would
        # leave nothing to stand on: no levels, a blank level map, no room to solve.
        raise ValueError("Keep at least one floor")
    for i, a in enumerate(roofs):
        for b in roofs[i + 1 :]:
            if overlap_pieces(a, b):
                raise ValueError(f"The roofs {a.label!r} and {b.label!r} overlap")
    for i, a in enumerate(floors):
        for b in floors[i + 1 :]:
            pieces = overlap_pieces(a, b)
            if not pieces:
                continue
            gaps = _gaps(a, b, pieces)
            if not (min(gaps) >= MIN_CLEARANCE_CM or max(gaps) <= -MIN_CLEARANCE_CM):
                raise ValueError(
                    f"The floors {a.label!r} and {b.label!r} overlap without one being above "
                    "the other"
                )
    for floor in floors:
        for roof in roofs:
            pieces = overlap_pieces(floor, roof)
            if pieces and min(_gaps(floor, roof, pieces)) < MIN_CLEARANCE_CM:
                raise ValueError(f"The floor {floor.label!r} reaches the roof {roof.label!r}")
    return surfaces


# --- derived surfaces -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    """The flat fields a venue (or a job's snapshot of one) keeps, under one set of names."""

    stored: list
    footprint_shape: str
    footprint_polygon: list
    venue_width_cm: float
    venue_height_cm: float
    stage_shape: str
    stage_polygon: list
    stage_x_cm: float
    stage_y_cm: float
    stage_width_cm: float
    stage_height_cm: float
    deck_height_cm: float
    ceiling_height_cm: float
    stairs: list
    has_walls: bool = True
    wall_sides: list = field(default_factory=list)


def venue_source(venue: Any) -> Source:
    return Source(
        stored=list(venue.surfaces or []),
        footprint_shape=venue.footprint_shape or "rectangular",
        footprint_polygon=list(venue.footprint_polygon or []),
        venue_width_cm=venue.venue_width_cm or 0.0,
        venue_height_cm=venue.venue_height_cm or 0.0,
        stage_shape=venue.stage_shape or "proscenium",
        stage_polygon=list(venue.stage_polygon or []),
        stage_x_cm=venue.stage_x_cm or 0.0,
        stage_y_cm=venue.stage_y_cm or 0.0,
        stage_width_cm=venue.stage_width_cm or 0.0,
        stage_height_cm=venue.stage_height_cm or 0.0,
        deck_height_cm=venue.stage_deck_height_cm or 0.0,
        ceiling_height_cm=venue.ceiling_height_cm or 0.0,
        stairs=list(venue.stage_stairs or []),
        # read with defaults: a row (or a test stand-in) from before walls had them has walls
        has_walls=getattr(venue, "has_walls", True) is not False,
        wall_sides=list(getattr(venue, "wall_sides", None) or []),
    )


def job_source(job: Any) -> Source:
    """A job keeps its venue snapshot under ``venue_*`` names (stage and size fields excepted)."""
    return Source(
        stored=list(job.venue_surfaces or []),
        footprint_shape=job.venue_footprint_shape or "rectangular",
        footprint_polygon=list(job.venue_footprint_polygon or []),
        venue_width_cm=job.venue_width_cm or 0.0,
        venue_height_cm=job.venue_height_cm or 0.0,
        stage_shape=job.venue_stage_shape or "proscenium",
        stage_polygon=list(job.venue_stage_polygon or []),
        stage_x_cm=job.stage_x_cm or 0.0,
        stage_y_cm=job.stage_y_cm or 0.0,
        stage_width_cm=job.stage_width_cm or 0.0,
        stage_height_cm=job.stage_height_cm or 0.0,
        deck_height_cm=job.venue_stage_deck_height_cm or 0.0,
        ceiling_height_cm=job.venue_ceiling_height_cm or 0.0,
        stairs=list(job.venue_stage_stairs or []),
        has_walls=getattr(job, "venue_has_walls", True) is not False,
        wall_sides=list(getattr(job, "venue_wall_sides", None) or []),
    )


def _rect(x: float, y: float, w: float, h: float) -> list[list[float]]:
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def _bounds(polygon: list) -> tuple[float, float]:
    return max((p[0] for p in polygon), default=0.0), max((p[1] for p in polygon), default=0.0)


def _outlines(src: Source) -> tuple[list[list[float]], list[list[float]]]:
    """The footprint (venue cm) and the stage (moved into venue cm), the way the plot frames them
    (web ``utils/plotFrame.frameFromVenue``)."""
    custom_stage = src.stage_shape == "custom_polygon" and len(src.stage_polygon) >= 3
    if custom_stage:
        stage = [[p[0] + src.stage_x_cm, p[1] + src.stage_y_cm] for p in src.stage_polygon]
        stage_w, stage_h = _bounds(src.stage_polygon)
    else:
        stage_w = src.stage_width_cm if src.stage_width_cm > 0 else DEFAULT_STAGE[0]
        stage_h = src.stage_height_cm if src.stage_height_cm > 0 else DEFAULT_STAGE[1]
        stage = _rect(src.stage_x_cm, src.stage_y_cm, stage_w, stage_h)
    if src.footprint_shape == "custom_polygon" and len(src.footprint_polygon) >= 3:
        footprint = [[float(p[0]), float(p[1])] for p in src.footprint_polygon]
    else:
        width = src.venue_width_cm if src.venue_width_cm > 0 else src.stage_x_cm + stage_w
        height = src.venue_height_cm if src.venue_height_cm > 0 else src.stage_y_cm + stage_h
        footprint = _rect(0.0, 0.0, max(width, 1.0), max(height, 1.0))
    return footprint, stage


def _flat(
    id_: str, kind: str, name: str, polygon: list, height: float, **extra
) -> EffectiveSurface:
    material = DEFAULT_MATERIAL.get(id_, DEFAULT_MATERIAL[kind])
    return EffectiveSurface(
        id=id_,
        kind=kind,
        name=name,
        polygon=polygon,
        heights_cm=[height] * len(polygon),
        material=material,
        derived=True,
        **extra,
    )


def wall_outline(src: Source) -> list[list[float]]:
    """The outline the walls stand on: the footprint, as the derived ground floor uses it."""
    return _outlines(src)[0]


def effective_walls(src: Source) -> list[Wall]:
    """The venue's walls with their materials; none when it has no walls (open air). Edges shorter
    than 1 cm (a doubled corner) are skipped but keep their place in ``wall_sides``."""
    if not src.has_walls:
        return []
    outline = _points(wall_outline(src))
    # the inside is to the left of an edge when the outline runs counter-clockwise (positive area)
    turn = 1.0 if _signed_area(outline) > 0 else -1.0
    walls: list[Wall] = []
    for i, (x1, y1) in enumerate(outline):
        x2, y2 = outline[(i + 1) % len(outline)]
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 1.0:
            continue
        raw = src.wall_sides[i] if i < len(src.wall_sides) else None
        side = raw if isinstance(raw, WallSide) else WallSide(**(raw or {}))
        walls.append(
            Wall(
                index=i,
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
                nx=-turn * (y2 - y1) / length,
                ny=turn * (x2 - x1) / length,
                material=side.material,
                absorption=float(side.absorption or 0.0),
            )
        )
    return walls


def check_wall_sides(sides: list[WallSide] | None) -> list[WallSide] | None:
    """At most one side per outline corner."""
    if sides is not None and len(sides) > MAX_CORNERS:
        raise ValueError(f"at most {MAX_CORNERS} wall sides")
    return sides


def derived_base(src: Source) -> list[EffectiveSurface]:
    """Ground floor, roof and deck from the flat fields (used while nothing is stored)."""
    footprint, stage = _outlines(src)
    surfaces = [_flat(GROUND_ID, "floor", "Ground floor", footprint, 0.0)]
    if src.deck_height_cm > 0:
        surfaces.append(
            _flat(DECK_ID, "floor", "Stage deck", stage, src.deck_height_cm, solid_below=True)
        )
    if src.ceiling_height_cm > 0:
        surfaces.append(_flat(ROOF_ID, "roof", "Roof", footprint, src.ceiling_height_cm))
    return surfaces


def _stair_field(stair: Any, key: str, default: Any = None) -> Any:
    return stair.get(key, default) if isinstance(stair, dict) else getattr(stair, key, default)


def stair_surfaces(src: Source, base: list[Surface]) -> list[EffectiveSurface]:
    """One sloped floor per stage stair (stage-relative footprint moved into venue cm).

    ``dir`` is the way you walk down (front = towards +y). The top edge takes the height of the
    solid floor it leads onto (the deck), else ``stage_deck_height_cm``; the bottom edge the floor
    it lands on, else 0. A stair with no height to climb is left out.
    """
    out = []
    for stair in src.stairs:
        x = float(_stair_field(stair, "x", 0)) + src.stage_x_cm
        y = float(_stair_field(stair, "y", 0)) + src.stage_y_cm
        w, h = float(_stair_field(stair, "w", 0)), float(_stair_field(stair, "h", 0))
        if w <= 0 or h <= 0:
            continue
        direction = _stair_field(stair, "dir", "front") or "front"
        # the midpoints of the top and bottom edges, and which corners are high
        top, bottom, high = {
            "front": ((x + w / 2, y), (x + w / 2, y + h), (True, True, False, False)),
            "back": ((x + w / 2, y + h), (x + w / 2, y), (False, False, True, True)),
            "left": ((x + w, y + h / 2), (x, y + h / 2), (False, True, True, False)),
            "right": ((x, y + h / 2), (x + w, y + h / 2), (True, False, False, True)),
        }.get(direction, ((x + w / 2, y), (x + w / 2, y + h), (True, True, False, False)))
        decks = [
            height_on(s, *top)
            for s in base
            if s.kind == "floor" and s.solid_below and contains(s.polygon, *top)
        ]
        top_cm = max(decks) if decks else src.deck_height_cm
        landings = [
            height_on(s, *bottom)
            for s in base
            if s.kind == "floor" and not s.solid_below and contains(s.polygon, *bottom)
        ]
        bottom_cm = min(landings) if landings else 0.0
        if top_cm - bottom_cm < MIN_CLEARANCE_CM:
            continue
        stair_id = str(_stair_field(stair, "id", "")) or f"{len(out) + 1}"
        out.append(
            EffectiveSurface(
                id=f"{STAIR_PREFIX}{stair_id}",
                kind="floor",
                name="Stairs",
                polygon=_rect(x, y, w, h),
                heights_cm=[top_cm if up else bottom_cm for up in high],
                material=DEFAULT_MATERIAL[DECK_ID],
                solid_below=True,
                derived=True,
            )
        )
    return out


def effective_surfaces(src: Source) -> list[EffectiveSurface]:
    """What the venue is made of: the stored surfaces (or the derived ones while none are
    stored), plus a sloped floor per stair."""
    if src.stored:
        base = [
            EffectiveSurface(**(s if isinstance(s, dict) else s.model_dump())) for s in src.stored
        ]
    else:
        base = derived_base(src)
    return [*base, *stair_surfaces(src, base)]


# --- height queries -------------------------------------------------------------------------------


def floors_at(surfaces: list[Surface], x: float, y: float) -> list[Surface]:
    return [s for s in surfaces if s.kind == "floor" and contains(s.polygon, x, y)]


def levels_at(surfaces: list[Surface], x: float, y: float) -> list[tuple[str, float]]:
    """The floors one can stand on at (x, y), lowest first, as (level id, height cm). A floor
    under a ``solid_below`` floor (the ground under an installed deck) is left out."""
    here = [(s, height_on(s, x, y)) for s in floors_at(surfaces, x, y)]
    solid = [z for s, z in here if s.solid_below]
    reachable = [(s.id, z) for s, z in here if not any(top > z for top in solid)]
    return sorted(reachable, key=lambda item: item[1])


def floor_height_at(
    surfaces: list[Surface], x: float, y: float, level: str | None = None
) -> float | None:
    """The height of ``level``'s floor at (x, y), or of the lowest floor one can stand on there
    when ``level`` is None. None when that floor does not reach (x, y)."""
    if level is None:
        levels = levels_at(surfaces, x, y)
        return levels[0][1] if levels else None
    for s in floors_at(surfaces, x, y):
        if s.id == level:
            return height_on(s, x, y)
    return None


def roof_height_at(surfaces: list[Surface], x: float, y: float) -> float | None:
    """The lowest roof over (x, y), or None when no roof is known there."""
    heights = [
        height_on(s, x, y) for s in surfaces if s.kind == "roof" and contains(s.polygon, x, y)
    ]
    return min(heights) if heights else None


def placeable_at(surfaces: list[Surface], x: float, y: float, level: str) -> bool:
    """Something can stand on ``level`` at (x, y): that floor reaches there and is not shut in
    under a solid floor (gear can go under a balcony, not under an installed deck)."""
    return any(level_id == level for level_id, _ in levels_at(surfaces, x, y))
