"""The level map over a venue's roofs and floors (issue #269, phase 3), vectorised with numpy.

``acoustics.py`` holds the model of one speaker at one point (``level_db``) and stays the reference:
this module evaluates the same formula for a whole grid at once and adds what the surfaces bring.

Where a listener stands (``listening_heights``)
-----------------------------------------------
Every cell of the plan grid gets a listening point ``ear_cm`` above a floor:

- ``level=None`` (auto): the lowest floor one can stand on there (the ground, or the deck on the
  stage: a floor under a ``solid_below`` floor is not reachable), the same rule the plot uses
  for an item's level (``surfaces.levels_at``);
- ``level=<floor id>``: that floor, only where it reaches and can be stood on. Every other cell is
  "not on this level" and is left out of the map and its statistics.

A cell off every floor (outside a drawn footprint) has no listening point either.

Reflections (``reflections=True``)
----------------------------------
First-order image sources: each speaker is mirrored in the plane of every roof and floor. The
mirrored speaker's level is lowered by the surface's absorption (power ``1 - alpha``: an absorption
of 1 reflects nothing) and its aim is mirrored too, so the cabinet's directivity applies to the
direction it actually sends the sound into the surface. A reflected path counts only where it is
real: the listener and the speaker are on the same side of the surface, and the line from the image
to the listener crosses the plane inside the surface's outline. Reflections add incoherently, like
the speakers themselves.

Walls (``walls``, from ``surfaces.effective_walls``) reflect the same way, each side of the outline
mirroring the speaker in its vertical plane with that side's absorption. A wall stands on the
outline from the lowest floor up to the roof over it (the way the 3D view draws it), so its path
counts only where the reflection point lies on that edge and between those heights: a gable wall
reflects higher in the middle than at the eaves. With no roof over a spot the wall is as tall as
the highest roof (``WALL_FALLBACK_CM`` with no roof at all, as the 3D view does).

Not modelled: higher orders (wall to wall, floor to wall), and anything blocking a path (a balcony
between a speaker and a listener under it, a corner of an L-shaped room between a speaker and a
wall it cannot see).
"""

from __future__ import annotations

import math
import warnings
from dataclasses import replace

import numpy as np

from app.domains.audio import acoustics
from app.domains.audio.acoustics import Emitter
from app.domains.audio.surfaces import Surface, Wall, plane_of

# how tall a wall is where no roof is known anywhere (web utils/scene3d.js WALL_FALLBACK_CM)
WALL_FALLBACK_CM = 300.0
# a wall's floor and roof are read this far inside it, off the outline the surfaces share
WALL_INSIDE_CM = 5.0


def inside(polygon: list[list[float]], x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Ray-casting point-in-polygon over arrays (the same rule as ``acoustics.point_in_polygon``).

    Points on the outline are not treated specially: the grid samples cell centres, so a cell is in
    or out by where its centre falls, and a shared edge between two floors goes to one of them.
    """
    result = np.zeros(np.broadcast(x, y).shape, dtype=bool)
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        if y1 == y2:
            continue
        crosses = (y1 > y) != (y2 > y)
        cross_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
        result ^= crosses & (x < cross_x)
    return result


def _plane(surface: Surface) -> tuple[float, float, float]:
    return plane_of([(p[0], p[1]) for p in surface.polygon], surface.heights_cm)


def _quiet(reduce, stack: np.ndarray) -> np.ndarray:
    """``np.nanmax`` / ``np.nanmin`` over the first axis; NaN where every value is NaN (a point off
    every floor), without the warning numpy gives for that."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return reduce(stack, axis=0)


def floor_field(
    surfaces: list[Surface], x: np.ndarray, y: np.ndarray, level: str | None = None
) -> np.ndarray:
    """The height (cm) of the floor a listener stands on at each point; NaN where there is none.

    ``level=None`` picks the lowest reachable floor, else ``level``'s floor where it is reachable
    (see the module docstring). Mirrors ``surfaces.levels_at`` / ``floor_height_at`` for arrays.
    """
    floors = [s for s in surfaces if s.kind == "floor"]
    shape = np.broadcast(x, y).shape
    if not floors:
        return np.full(shape, np.nan)
    heights = []
    for s in floors:
        a, b, c = _plane(s)
        heights.append(np.where(inside(s.polygon, x, y), a * x + b * y + c, np.nan))
    stack = np.stack(heights)
    solid = np.stack(
        [
            h if s.solid_below else np.full(shape, np.nan)
            for s, h in zip(floors, heights, strict=True)
        ]
    )
    # the highest solid floor here: anything below it is shut in (the ground under a deck)
    solid_top = np.where(np.all(np.isnan(solid), axis=0), -np.inf, _quiet(np.nanmax, solid))
    reachable = np.where(stack >= solid_top - 1e-6, stack, np.nan)
    if level is None:
        return _quiet(np.nanmin, reachable)
    for s, row in zip(floors, reachable, strict=True):
        if s.id == level:
            return row
    return np.full(shape, np.nan)


def _surface_heights(
    surfaces: list[Surface], kind: str, x: np.ndarray, y: np.ndarray
) -> np.ndarray | None:
    """Each ``kind`` surface's height at each point (NaN where it is not over it), stacked; None
    when there is none of that kind."""
    rows = []
    for s in surfaces:
        if s.kind != kind:
            continue
        a, b, c = _plane(s)
        rows.append(np.where(inside(s.polygon, x, y), a * x + b * y + c, np.nan))
    return np.stack(rows) if rows else None


def wall_span(
    surfaces: list[Surface], x: np.ndarray, y: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Bottom and top (cm) of a wall at points just inside it: the lowest floor there (0 with none)
    and the lowest roof there (the highest roof anywhere where none is over it, else
    ``WALL_FALLBACK_CM``). The same rule as the web's ``wallQuads``."""
    shape = np.broadcast(x, y).shape
    floors = _surface_heights(surfaces, "floor", x, y)
    roofs = _surface_heights(surfaces, "roof", x, y)
    bottom = (
        np.zeros(shape) if floors is None else np.nan_to_num(_quiet(np.nanmin, floors), nan=0.0)
    )
    highest = (
        max(h for s in surfaces if s.kind == "roof" for h in s.heights_cm)
        if roofs is not None
        else WALL_FALLBACK_CM
    )
    top = (
        np.full(shape, highest)
        if roofs is None
        else np.nan_to_num(_quiet(np.nanmin, roofs), nan=highest)
    )
    return bottom, top


def _levels(emitter: Emitter, x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
    """``acoustics.level_db`` for arrays of points (the same formula, term for term)."""
    dx, dy, dz = x - emitter.x, y - emitter.y, z - emitter.z
    horizontal = np.hypot(dx, dy)
    distance_m = np.maximum(
        np.sqrt(horizontal * horizontal + dz * dz) / 100.0, acoustics.MIN_DISTANCE_M
    )
    facing = math.atan2(emitter.front_y, emitter.front_x)
    azimuth = np.where(
        horizontal > 1e-9, (np.arctan2(dy, dx) - facing + math.pi) % (2 * math.pi) - math.pi, 0.0
    )
    elevation_off = np.arctan2(dz, horizontal) + emitter.tilt_rad
    azimuth, elevation_off = acoustics.off_axis(azimuth, elevation_off, emitter.roll_rad)

    def edge_loss(offset: np.ndarray, half: float) -> np.ndarray | float:
        if half <= 0 or half >= math.pi - 1e-9:
            return 0.0
        return acoustics.EDGE_ATTENUATION_DB * (offset / half) ** 2

    attenuation = np.minimum(
        edge_loss(azimuth, emitter.half_h_rad) + edge_loss(elevation_off, emitter.half_v_rad),
        acoustics.MAX_ATTENUATION_DB,
    )
    return emitter.level_1m_db - 20 * np.log10(distance_m) - attenuation


def image_of(emitter: Emitter, surface: Surface) -> Emitter | None:
    """The speaker mirrored in ``surface``'s plane, its level lowered by the absorption; None when
    the surface reflects nothing (absorption 1) or the speaker sits on the plane."""
    alpha = surface.absorption if surface.absorption is not None else 0.0
    if alpha >= 1:
        return None
    a, b, c = _plane(surface)
    # plane a*x + b*y - z + c = 0, normal n = (a, b, -1)
    norm2 = a * a + b * b + 1
    offset = (a * emitter.x + b * emitter.y - emitter.z + c) / norm2
    if abs(offset) * math.sqrt(norm2) < 1e-6:
        return None

    def mirror(vx: float, vy: float, vz: float, d: float) -> tuple[float, float, float]:
        return vx - 2 * d * a, vy - 2 * d * b, vz + 2 * d

    ix, iy, iz = mirror(emitter.x, emitter.y, emitter.z, offset)
    # the aim: horizontal facing tilted down by tilt_rad; mirror it as a direction (no offset)
    cos_t = math.cos(emitter.tilt_rad)
    aim = (emitter.front_x * cos_t, emitter.front_y * cos_t, -math.sin(emitter.tilt_rad))
    along = (a * aim[0] + b * aim[1] - aim[2]) / norm2
    mx, my, mz = mirror(*aim, along)
    flat = math.hypot(mx, my)
    front_x, front_y = (mx / flat, my / flat) if flat > 1e-9 else (emitter.front_x, emitter.front_y)
    return replace(
        emitter,
        x=ix,
        y=iy,
        z=iz,
        front_x=front_x,
        front_y=front_y,
        tilt_rad=-math.asin(max(-1.0, min(1.0, mz))),
        roll_rad=-emitter.roll_rad,  # a mirror image turns the other way
        level_1m_db=emitter.level_1m_db + 10 * math.log10(1 - alpha),
    )


def reflected_levels(
    emitter: Emitter, surface: Surface, x: np.ndarray, y: np.ndarray, z: np.ndarray
) -> np.ndarray:
    """The level the reflection off ``surface`` adds at each point; -inf where there is none."""
    image = image_of(emitter, surface)
    if image is None:
        return np.full(np.broadcast(x, y, z).shape, -np.inf)
    a, b, c = _plane(surface)
    side_speaker = a * emitter.x + b * emitter.y + c - emitter.z
    side_listener = a * x + b * y + c - z
    side_image = a * image.x + b * image.y + c - image.z
    with np.errstate(all="ignore"):
        # where the image-to-listener line meets the plane (the reflection point)
        t = side_image / (side_image - side_listener)
        hit_x = image.x + t * (x - image.x)
        hit_y = image.y + t * (y - image.y)
    valid = (np.sign(side_listener) == np.sign(side_speaker)) & (side_listener != 0)
    valid &= inside(surface.polygon, hit_x, hit_y)
    return np.where(valid, _levels(image, x, y, z), -np.inf)


def wall_image(emitter: Emitter, wall: Wall) -> Emitter | None:
    """The speaker mirrored in the wall's vertical plane, its level lowered by the absorption; None
    when the wall reflects nothing, or the speaker is on the wall or outside it."""
    if wall.absorption >= 1:
        return None
    inward = wall.nx * (emitter.x - wall.x1) + wall.ny * (emitter.y - wall.y1)
    if inward <= 1e-6:
        return None
    # a vertical plane keeps heights and tilt; the facing is mirrored and the roll turns over
    along = emitter.front_x * wall.nx + emitter.front_y * wall.ny
    return replace(
        emitter,
        x=emitter.x - 2 * inward * wall.nx,
        y=emitter.y - 2 * inward * wall.ny,
        front_x=emitter.front_x - 2 * along * wall.nx,
        front_y=emitter.front_y - 2 * along * wall.ny,
        roll_rad=-emitter.roll_rad,
        level_1m_db=emitter.level_1m_db + 10 * math.log10(1 - wall.absorption),
    )


def wall_reflected_levels(
    emitter: Emitter,
    wall: Wall,
    surfaces: list[Surface],
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
) -> np.ndarray:
    """The level the reflection off ``wall`` adds at each point; -inf where there is none: the
    listener is outside the wall, or the reflection point is off the edge or above / below the
    wall there."""
    shape = np.broadcast(x, y, z).shape
    image = wall_image(emitter, wall)
    if image is None:
        return np.full(shape, -np.inf)
    side_listener = wall.nx * (x - wall.x1) + wall.ny * (y - wall.y1)
    side_image = wall.nx * (image.x - wall.x1) + wall.ny * (image.y - wall.y1)
    with np.errstate(all="ignore"):
        t = side_image / (side_image - side_listener)
        hit_x = image.x + t * (x - image.x)
        hit_y = image.y + t * (y - image.y)
        hit_z = image.z + t * (z - image.z)
    ex, ey = wall.x2 - wall.x1, wall.y2 - wall.y1
    along = ((hit_x - wall.x1) * ex + (hit_y - wall.y1) * ey) / (ex * ex + ey * ey)
    bottom, top = wall_span(
        surfaces, hit_x + wall.nx * WALL_INSIDE_CM, hit_y + wall.ny * WALL_INSIDE_CM
    )
    valid = (side_listener > 0) & (along >= 0) & (along <= 1)
    valid &= (hit_z >= bottom) & (hit_z <= top)
    return np.where(valid, _levels(image, x, y, z), -np.inf)


def _power_sum(levels: list[np.ndarray], shape: tuple[int, ...]) -> np.ndarray:
    total = np.zeros(shape)
    for level in levels:
        total += np.where(np.isfinite(level), 10 ** (level / 10), 0.0)
    with np.errstate(divide="ignore"):
        return np.where(total > 0, 10 * np.log10(total), np.nan)


def level_grid(
    venue_width_cm: float,
    venue_height_cm: float,
    emitters: list[Emitter],
    cell_cm: float,
    surfaces: list[Surface],
    ear_cm: float = acoustics.DEFAULT_EAR_HEIGHT_CM,
    min_spl_db: float = 95.0,
    audience_polygon: list[list[float]] | None = None,
    level: str | None = None,
    reflections: bool = False,
    walls: list[Wall] | tuple[Wall, ...] = (),
) -> dict:
    """``acoustics.level_grid`` over the venue's floors: the same response, plus ``level``,
    ``reflections`` and ``walls`` (how many walls reflected: 0 without reflections or walls).
    Cells with no listening point on the level are ``None`` and are not part of the statistics;
    the rest is as ``acoustics.level_grid`` documents."""
    cols = math.ceil(venue_width_cm / cell_cm) if venue_width_cm > 0 else 0
    rows = math.ceil(venue_height_cm / cell_cm) if venue_height_cm > 0 else 0
    xs = (np.arange(cols) + 0.5) * cell_cm
    ys = (np.arange(rows) + 0.5) * cell_cm
    x, y = np.meshgrid(xs, ys)
    floor = floor_field(surfaces, x, y, level)
    on_level = ~np.isnan(floor)
    z = np.where(on_level, floor, 0.0) + ear_cm
    parts: list[np.ndarray] = []
    for emitter in emitters:
        parts.append(_levels(emitter, x, y, z))
        if reflections:
            parts.extend(reflected_levels(emitter, s, x, y, z) for s in surfaces)
            parts.extend(wall_reflected_levels(emitter, w, surfaces, x, y, z) for w in walls)
    total = _power_sum(parts, x.shape) if emitters else np.full(x.shape, np.nan)
    total = np.where(on_level, total, np.nan)

    polygon = audience_polygon if audience_polygon and len(audience_polygon) >= 3 else None
    in_area = on_level & (inside(polygon, x, y) if polygon is not None else True)
    area = np.sort(total[in_area & ~np.isnan(total)])
    area_cells = int(np.count_nonzero(in_area))
    levels = [[None if math.isnan(v) else round(v) for v in line] for line in total.tolist()]

    def pct(fraction: float) -> float:
        return float(np.percentile(area, fraction * 100)) if area.size else 0.0

    return {
        "cell_cm": cell_cm,
        "cols": cols,
        "rows": rows,
        "ear_cm": ear_cm,
        "min_spl_db": min_spl_db,
        "levels": levels,
        "level": level,
        "reflections": reflections,
        "walls": len(walls) if reflections else 0,
        "speaker_count": len(emitters),
        "assumed_count": sum(1 for e in emitters if e.assumed),
        "audience_only": polygon is not None,
        "covered_pct": (
            round(int(np.count_nonzero(area >= min_spl_db)) / area_cells * 100, 1)
            if area_cells
            else 0
        ),
        "min_db": round(float(area[0]), 1) if area.size else None,
        "max_db": round(float(area[-1]), 1) if area.size else None,
        "avg_db": round(float(area.mean()), 1) if area.size else None,
        "spread_db": round(pct(0.95) - pct(0.05), 1) if area.size else None,
    }
