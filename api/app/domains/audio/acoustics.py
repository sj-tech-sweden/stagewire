"""Planning-grade acoustics for the stage plot: a speaker level map and rectangular room modes.

Everything is in centimetres on the venue grid (x across the venue width, y down its depth, the
same grid ``coverage.py`` rasterises) and metres only where a formula needs them. This is an
ESTIMATE for planning: it is not a substitute for a measured or simulated result (EASE, Soundvision,
ArrayCalc), and the API/UI say so.

Level model (``level_grid``)
----------------------------
Each speaker is a point source at its centre, ``mount_height_cm`` above the floor, aimed along its
facing with ``tilt_deg`` downwards. At a listening point (a cell, at ear height):

    L = L1m - 20*log10(max(d, 1 m)) - attenuation(off-axis angles)

- ``L1m`` = sensitivity (dB SPL, 1 W / 1 m) + 10*log10(rated power): the level at 1 m with the
  speaker driven at its rated programme power. So the map shows what the system can deliver, not
  what an operator will run it at.
- Distance loss is free-field inverse square (6 dB per doubling). No air absorption, no room.
- The off-axis loss follows the rated dispersion: -6 dB at the half-angle, growing with the square
  of the angle (``6 * (angle / half_angle) ** 2`` dB), separately for the horizontal and the
  vertical plane, capped at ``MAX_ATTENUATION_DB``. It is a smooth stand-in for a real polar plot.
- A coverage angle of 360 degrees (or more) means omnidirectional in that plane: no off-axis loss
  at all. Subwoofers default to it, since at the frequencies they carry they radiate about equally
  in every direction; a horn-style rolloff would under-count them a few metres away.
- Speakers add incoherently (powers sum), the usual planning assumption; coherent interference and
  comb filtering between speakers are not modelled.
- ``coverage_distance_m`` (throw) is a hard cut in the old flat map and is deliberately NOT used
  here: how far a speaker reaches follows from its level and the target SPL instead.

Missing inputs fall back to documented defaults (``DEFAULT_*``); a speaker that used any is flagged
``assumed`` so the UI can say the figures are a guess.

Room modes (``room_modes`` / ``mode_pressure``)
-----------------------------------------------
For a rectangular room L x W x H the standing-wave frequencies are

    f = c/2 * sqrt((nx/L)^2 + (ny/W)^2 + (nz/H)^2)

with nx, ny, nz non-negative integers that are not all 0;

*axial* modes have one non-zero index, *tangential* two, *oblique* three. The relative pressure of
a mode at (x, y, z) is |cos(nx*pi*x/L) * cos(ny*pi*y/W) * cos(nz*pi*z/H)|: 1 at the antinodes (the
room corners always are one for every mode) and 0 on the nodal planes. A subwoofer excites a mode
in proportion to the pressure at its own position, which is why a sub on a nodal plane leaves that
mode dead and a sub in a corner excites them all.
"""

import math
from dataclasses import dataclass

from app.domains.audio.coverage import SPEAKER_TYPES, element_apex_and_front

SPEED_OF_SOUND_M_S = 343.0  # air at about 20 C

DEFAULT_EAR_HEIGHT_CM = 170.0  # a standing listener
DEFAULT_SENSITIVITY_DB = 95.0
DEFAULT_RATED_POWER_W = 500.0
DEFAULT_ANGLE_H_DEG = 90.0
DEFAULT_ANGLE_V_DEG = 60.0
DEFAULT_MOUNT_HEIGHT_CM = 200.0
DEFAULT_SUB_MOUNT_HEIGHT_CM = 40.0
MIN_DISTANCE_M = 1.0  # inverse-square is not valid inside the 1 m reference distance
MAX_ATTENUATION_DB = 40.0
# generous physical ceilings; anything above is clamped rather than trusted
MAX_MOUNT_HEIGHT_CM = 10000.0
MAX_SENSITIVITY_DB = 140.0
MAX_RATED_POWER_W = 1_000_000.0
EDGE_ATTENUATION_DB = 6.0  # level drop at the rated half-angle

# modes closer together than this reinforce each other and make a frequency that is audibly worse
CLUSTER_HZ = 3.0
# a sub that excites a mode less than this (relative pressure, 0..1) leaves it practically dead
WEAK_COUPLING = 0.3
SUB_MAX_HZ = 120.0
# upper bound on the modes ``room_modes`` computes, so a huge room cannot stall the server
MAX_MODES_COMPUTED = 20000
OMNI_DEG = 360.0  # a coverage angle this wide is omnidirectional in its plane


@dataclass(frozen=True)
class Emitter:
    element_id: str
    label: str
    x: float
    y: float
    z: float  # cm above the floor
    front_x: float  # unit vector of the horizontal facing
    front_y: float
    tilt_rad: float  # downwards positive
    half_h_rad: float
    half_v_rad: float
    level_1m_db: float
    is_sub: bool
    assumed: bool  # at least one input was missing and a default was used
    # turned about its own front axis (#269, 4e): a cabinet on its side is +-pi/2, which swaps
    # which coverage angle applies across and which up and down (see ``off_axis``)
    roll_rad: float = 0.0


def emitter_for(element: dict, stage_x_cm: float, stage_y_cm: float) -> Emitter | None:
    """A speaker plot element as an emitter, or None for anything that is not a speaker."""
    element_type = element.get("element_type")
    if element_type not in SPEAKER_TYPES:
        return None
    apex_x, apex_y, front_x, front_y = element_apex_and_front(element, stage_x_cm, stage_y_cm)
    assumed = False

    def number(key: str) -> float:
        """The element's value for ``key``; anything that is not a finite number counts as unset.

        The inputs are free-form graph attributes, so a stray string or an absurd value must not
        take the whole map down; ``clamp`` below keeps absurd ones physical.
        """
        try:
            parsed = float(element.get(key) or 0)
        except (TypeError, ValueError):
            return 0.0
        return parsed if math.isfinite(parsed) else 0.0

    def value(key: str, default: float, high: float) -> float:
        nonlocal assumed
        parsed = number(key)
        if parsed > 0:
            return min(parsed, high)
        assumed = True
        return default

    is_sub = element_type == "speaker_sub"
    # a sub is omnidirectional by default and that is not a guess worth flagging
    if is_sub and number("coverage_angle_h") <= 0:
        angle_h = OMNI_DEG
    else:
        angle_h = value("coverage_angle_h", DEFAULT_ANGLE_H_DEG, OMNI_DEG)
    angle_v = min(number("coverage_angle_v"), OMNI_DEG)
    if angle_v <= 0:
        # an unfilled vertical angle is not "a guess" worth flagging on its own: it follows the
        # horizontal one, capped, which is what most cabinets do (a sub stays omnidirectional)
        angle_v = OMNI_DEG if is_sub else min(angle_h, DEFAULT_ANGLE_V_DEG)
    mount = value(
        "mount_height_cm",
        DEFAULT_SUB_MOUNT_HEIGHT_CM if is_sub else DEFAULT_MOUNT_HEIGHT_CM,
        MAX_MOUNT_HEIGHT_CM,
    )
    sensitivity = value("sensitivity_db", DEFAULT_SENSITIVITY_DB, MAX_SENSITIVITY_DB)
    power = value("rated_power_w", DEFAULT_RATED_POWER_W, MAX_RATED_POWER_W)
    tilt_deg = max(-90.0, min(90.0, number("tilt_deg")))
    roll_deg = max(-180.0, min(180.0, number("canvas_roll")))
    return Emitter(
        element_id=str(element.get("id") or ""),
        label=str(element.get("label") or element_type),
        x=apex_x,
        y=apex_y,
        z=mount,
        front_x=front_x,
        front_y=front_y,
        tilt_rad=math.radians(tilt_deg),
        half_h_rad=math.radians(angle_h) / 2,
        half_v_rad=math.radians(angle_v) / 2,
        level_1m_db=sensitivity + 10 * math.log10(power),
        is_sub=is_sub,
        assumed=assumed,
        roll_rad=math.radians(roll_deg),
    )


def _wrap(angle: float) -> float:
    """An angle difference folded into (-pi, pi]."""
    return (angle + math.pi) % (2 * math.pi) - math.pi


def off_axis(azimuth, elevation_off, roll_rad: float):
    """The off-axis angles in the cabinet's own frame: the plan's (across, up-down) pair turned by
    the roll, so the horizontal coverage angle follows the cabinet's own width. At roll 0 they are
    unchanged; at +-90 degrees (on its side) across and up-down swap. A small-angle stand-in for a
    full rotation, like the rest of the directivity model. Works on floats and numpy arrays."""
    if roll_rad == 0:
        return azimuth, elevation_off
    c, s = math.cos(roll_rad), math.sin(roll_rad)
    return azimuth * c + elevation_off * s, -azimuth * s + elevation_off * c


def level_db(emitter: Emitter, x_cm: float, y_cm: float, z_cm: float) -> float:
    """The level (dB SPL) one emitter delivers at a point, per the model in the module docstring."""
    dx, dy, dz = x_cm - emitter.x, y_cm - emitter.y, z_cm - emitter.z
    horizontal = math.hypot(dx, dy)
    distance_m = max(math.sqrt(horizontal * horizontal + dz * dz) / 100.0, MIN_DISTANCE_M)

    if horizontal > 1e-9:
        azimuth = _wrap(math.atan2(dy, dx) - math.atan2(emitter.front_y, emitter.front_x))
    else:
        azimuth = 0.0  # straight above or below: no horizontal offset to speak of
    elevation = math.atan2(dz, horizontal)
    elevation_off = elevation - (-emitter.tilt_rad)  # the axis points down by the tilt
    azimuth, elevation_off = off_axis(azimuth, elevation_off, emitter.roll_rad)

    def edge_loss(offset: float, half: float) -> float:
        if half <= 0 or half >= math.pi - 1e-9:  # unset, or omnidirectional in this plane
            return 0.0
        return EDGE_ATTENUATION_DB * (offset / half) ** 2

    attenuation = min(
        edge_loss(azimuth, emitter.half_h_rad) + edge_loss(elevation_off, emitter.half_v_rad),
        MAX_ATTENUATION_DB,
    )
    return emitter.level_1m_db - 20 * math.log10(distance_m) - attenuation


def level_color(db: float | None, target: float) -> tuple[int, int, int, int]:
    """RGBA of a level against the target SPL: red when 12 dB or more short of it, through orange
    and yellow to green at the target and a deeper green above; transparent when no speaker
    reaches the cell. The PDF paints with this; ``web/src/utils/acoustics.js`` (``levelColor``) is
    its twin for the screen, so change both together."""
    if db is None:
        return (0, 0, 0, 0)
    short_by = target - db
    if short_by >= 12:
        return (229, 57, 53, 110)
    if short_by >= 6:
        return (251, 140, 0, 105)
    if short_by > 0:
        return (253, 216, 53, 100)
    if short_by > -6:
        return (124, 179, 66, 100)
    return (46, 125, 50, 110)


def sum_levels(levels: list[float]) -> float | None:
    """Incoherent (power) sum of levels in dB; None when there is nothing to sum."""
    if not levels:
        return None
    return 10 * math.log10(sum(10 ** (level / 10) for level in levels))


def point_in_polygon(x: float, y: float, polygon: list[list[float]]) -> bool:
    """Ray casting; the polygon is a list of [x, y] vertices (not closed)."""
    inside = False
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _percentile(sorted_values: list[float], fraction: float) -> float:
    index = (len(sorted_values) - 1) * fraction
    low, high = math.floor(index), math.ceil(index)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (index - low)


def level_grid(
    venue_width_cm: float,
    venue_height_cm: float,
    emitters: list[Emitter],
    cell_cm: float,
    ear_cm: float = DEFAULT_EAR_HEIGHT_CM,
    min_spl_db: float = 95.0,
    audience_polygon: list[list[float]] | None = None,
) -> dict:
    """Level of all speakers at ear height on a grid over the venue, plus audience statistics.

    ``levels`` is ``rows`` lists of ``cols`` whole dB values (``None`` where no speaker exists at
    all). The statistics cover the audience polygon when one is drawn, else the whole venue; the
    ``covered_pct`` share is the part of that area at or above ``min_spl_db``. ``spread_db`` is the
    5th-to-95th percentile range, so a few corner cells do not dominate it.
    """
    cols = math.ceil(venue_width_cm / cell_cm) if venue_width_cm > 0 else 0
    rows = math.ceil(venue_height_cm / cell_cm) if venue_height_cm > 0 else 0
    polygon = audience_polygon if audience_polygon and len(audience_polygon) >= 3 else None
    levels: list[list[int | None]] = []
    area: list[float] = []
    area_cells = 0
    for r in range(rows):
        y = (r + 0.5) * cell_cm
        line: list[int | None] = []
        for c in range(cols):
            x = (c + 0.5) * cell_cm
            total = sum_levels([level_db(e, x, y, ear_cm) for e in emitters])
            line.append(None if total is None else round(total))
            if polygon is None or point_in_polygon(x, y, polygon):
                area_cells += 1
                if total is not None:
                    area.append(total)
        levels.append(line)
    area.sort()
    covered = sum(1 for value in area if value >= min_spl_db)
    return {
        "cell_cm": cell_cm,
        "cols": cols,
        "rows": rows,
        "ear_cm": ear_cm,
        "min_spl_db": min_spl_db,
        "levels": levels,
        "speaker_count": len(emitters),
        "assumed_count": sum(1 for e in emitters if e.assumed),
        "audience_only": polygon is not None,
        "covered_pct": round(covered / area_cells * 100, 1) if area_cells else 0,
        "min_db": round(area[0], 1) if area else None,
        "max_db": round(area[-1], 1) if area else None,
        "avg_db": round(sum(area) / len(area), 1) if area else None,
        "spread_db": round(_percentile(area, 0.95) - _percentile(area, 0.05), 1) if area else None,
    }


# ---- room modes -------------------------------------------------------------------------------


def mode_kind(index: tuple[int, int, int]) -> str:
    nonzero = sum(1 for n in index if n)
    return {1: "axial", 2: "tangential", 3: "oblique"}[nonzero]


def mode_count_estimate(length_cm: float, width_cm: float, height_cm: float, hz: float) -> float:
    """How many modes a room has up to ``hz``: the octant of an ellipsoid in index space,
    pi/6 * (2 f / c)^3 * V (V in m^3). Used to keep the calculation bounded for huge rooms."""
    volume_m3 = length_cm * width_cm * height_cm / 1e6
    return math.pi / 6 * (2 * hz / SPEED_OF_SOUND_M_S) ** 3 * volume_m3


def room_modes(
    length_cm: float,
    width_cm: float,
    height_cm: float,
    max_hz: float = 300.0,
) -> tuple[list[dict], float]:
    """Standing-wave modes of a rectangular room, lowest first, as ``(modes, covered_hz)``.

    ``length_cm`` / ``width_cm`` / ``height_cm`` are the three room dimensions. Each mode carries
    its frequency, index triple, kind (axial / tangential / oblique) and ``clustered`` (another mode
    within ``CLUSTER_HZ``, so the two reinforce each other).

    The number of modes grows with the cube of the frequency and the volume (a 30 x 20 x 8 m hall
    has ~13 000 below 300 Hz), so the search is bounded to about ``MAX_MODES_COMPUTED`` modes (the
    estimate runs a little low: it ignores the modes on the faces of index space). When the room
    is big enough that ``max_hz`` would exceed that, the search stops at the frequency where it
    would, and ``covered_hz`` says where that was (it equals ``max_hz`` when nothing was cut). The
    list is COMPLETE up to ``covered_hz``: nothing below it is missing.
    """
    if min(length_cm, width_cm, height_cm) <= 0 or max_hz <= 0:
        return [], max(max_hz, 0.0)
    covered_hz = max_hz
    if mode_count_estimate(length_cm, width_cm, height_cm, max_hz) > MAX_MODES_COMPUTED:
        volume_m3 = length_cm * width_cm * height_cm / 1e6
        covered_hz = (SPEED_OF_SOUND_M_S / 2) * (
            MAX_MODES_COMPUTED * 6 / (math.pi * volume_m3)
        ) ** (1 / 3)
    dims_m = (length_cm / 100.0, width_cm / 100.0, height_cm / 100.0)
    reach = 2 * covered_hz / SPEED_OF_SOUND_M_S  # n_i / dim_i can be at most this
    found: list[tuple[float, tuple[int, int, int]]] = []
    for nx in range(int(reach * dims_m[0]) + 1):
        rest_x = reach**2 - (nx / dims_m[0]) ** 2
        for ny in range(int(math.sqrt(max(rest_x, 0.0)) * dims_m[1]) + 1):
            rest_y = rest_x - (ny / dims_m[1]) ** 2
            # the largest nz still under covered_hz, from the ellipsoid bound
            for nz in range(int(math.sqrt(max(rest_y, 0.0)) * dims_m[2]) + 1):
                if nx == ny == nz == 0:
                    continue
                f = (SPEED_OF_SOUND_M_S / 2) * math.sqrt(
                    (nx / dims_m[0]) ** 2 + (ny / dims_m[1]) ** 2 + (nz / dims_m[2]) ** 2
                )
                if f <= covered_hz:
                    found.append((f, (nx, ny, nz)))
    found.sort(key=lambda item: (item[0], item[1]))
    modes = []
    for i, (f, index) in enumerate(found):
        neighbours = [found[j][0] for j in (i - 1, i + 1) if 0 <= j < len(found)]
        modes.append(
            {
                "hz": round(f, 1),
                "index": list(index),
                "kind": mode_kind(index),
                "clustered": any(abs(other - f) < CLUSTER_HZ for other in neighbours),
            }
        )
    return modes, covered_hz


def mode_pressure_at(
    index: tuple[int, int, int],
    x_cm: float,
    y_cm: float,
    z_cm: float,
    length_cm: float,
    width_cm: float,
    height_cm: float,
) -> float:
    """Relative pressure (0..1) of one mode at a point of the room; 1 = antinode, 0 = node."""
    nx, ny, nz = index
    return abs(
        math.cos(nx * math.pi * x_cm / length_cm)
        * math.cos(ny * math.pi * y_cm / width_cm)
        * math.cos(nz * math.pi * z_cm / height_cm)
    )


def mode_pressure_grid(
    index: tuple[int, int, int],
    length_cm: float,
    width_cm: float,
    height_cm: float,
    cell_cm: float,
    ear_cm: float = DEFAULT_EAR_HEIGHT_CM,
) -> dict:
    """One mode's pressure pattern on the plan grid at ear height (``rows`` x ``cols``, 0..1)."""
    cols = math.ceil(length_cm / cell_cm)
    rows = math.ceil(width_cm / cell_cm)
    grid = [
        [
            round(
                mode_pressure_at(
                    index,
                    (c + 0.5) * cell_cm,
                    (r + 0.5) * cell_cm,
                    ear_cm,
                    length_cm,
                    width_cm,
                    height_cm,
                ),
                2,
            )
            for c in range(cols)
        ]
        for r in range(rows)
    ]
    return {"cell_cm": cell_cm, "cols": cols, "rows": rows, "ear_cm": ear_cm, "pressure": grid}


def sub_coupling(
    emitter: Emitter,
    modes: list[dict],
    length_cm: float,
    width_cm: float,
    height_cm: float,
) -> dict:
    """How well a sub excites the low modes (up to ``SUB_MAX_HZ``) from where it stands.

    ``score`` is the mean relative pressure over those modes (1 = every mode is at an antinode,
    as in a corner); ``weak`` lists the modes it leaves practically dead (< ``WEAK_COUPLING``), the
    frequencies that will be missing or hollow however hard the sub is driven.
    """
    low = [m for m in modes if m["hz"] <= SUB_MAX_HZ]
    couplings = [
        (
            m,
            mode_pressure_at(
                tuple(m["index"]),
                emitter.x,
                emitter.y,
                emitter.z,
                length_cm,
                width_cm,
                height_cm,
            ),
        )
        for m in low
    ]
    return {
        "id": emitter.element_id,
        "label": emitter.label,
        "score": round(sum(p for _, p in couplings) / len(couplings), 2) if couplings else None,
        "weak": [m["hz"] for m, p in couplings if p < WEAK_COUPLING],
    }
