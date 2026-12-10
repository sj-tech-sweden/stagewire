"""The acoustic results for a job or a venue, built from the pure maths in ``acoustics.py``,
``acoustic_field.py`` (the level map over the roofs and floors) and ``mode_solver.py``.

A job and a venue's Standard Base Rig both have a room, a stage, an audience area and speakers on
the plot, so both get the same three answers (the level map, the room modes and a mode's pressure
pattern). ``AcousticScope`` is the one shape both are reduced to: a job keeps its venue values under
``venue_*`` names and a venue under plain ones, and everything below reads only the scope.

The listening height and the target level are the scope's own stored settings, so the screen, the
PDF report and every co-editor use the same ones; a request may still override them for a one-off.

Heights (issue #269, phase 3): the scope carries the venue's effective roofs and floors. A speaker
stands ``mount_height_cm`` above the floor of its own level (its ``canvas_level``, or the lowest
floor at its spot), a listener ``ear_cm`` above the floor of the level the map is drawn for.

Room modes: a room that is a box (nothing drawn and a rectangular footprint, as before phase 3; or
drawn as one flat floor under one flat roof over the same rectangle) uses the exact formula. Any
other room is solved numerically in the background (``mode_cache``); until that is done the answer
is ``status: computing``. Without Valkey the room is approximated as a box, as before phase 3.
"""

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

import numpy as np
from fastapi import HTTPException, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio import (
    acoustic_field,
    acoustics,
    mode_cache,
    mode_solver,
    schemas,
    service,
    surfaces,
)
from app.domains.audio.surfaces import EffectiveSurface, Wall

logger = logging.getLogger("stagewire.acoustics")

# The level map and the mode pressure map are pure-Python maths per cell and per speaker, so they
# get a coarser cap than the flat sector map (62 500 cells at most) and run off the event loop.
MAX_LEVEL_CELLS_PER_AXIS = 250
# the room-modes list shows at most this many (lowest first); the rest only exist in big halls
MAX_SHOWN_MODES = 400

# the acoustic inputs a Stockwire product can provide for a job speaker (see speaker_specs.py)
SPEC_KEYS = (
    "coverage_angle_h",
    "coverage_distance_m",
    "coverage_angle_v",
    "sensitivity_db",
    "rated_power_w",
)


@dataclass(frozen=True)
class AcousticScope:
    """What the acoustic maths needs to know about a job or a venue."""

    width_cm: float
    height_cm: float  # the venue's depth on the plan (y axis)
    stage_x_cm: float
    stage_y_cm: float
    ceiling_cm: float
    rectangular: bool
    audience: list[list[float]]
    target_spl_db: float
    ear_cm: float
    # the effective roofs and floors (stored, else derived from the flat fields)
    surfaces: tuple[EffectiveSurface, ...] = ()
    # the walls on the outline with their materials; empty for an open-air venue
    walls: tuple[Wall, ...] = ()
    # surfaces are stored (drawn), not derived: the room is no longer assumed to be a box
    drawn: bool = False
    # who to tell when a background mode solve for this room is done: "job:<id>" / "venue:<id>"
    waiter: str = ""


def job_scope(job: Any) -> AcousticScope:
    src = surfaces.job_source(job)
    return AcousticScope(
        width_cm=job.venue_width_cm,
        height_cm=job.venue_height_cm,
        stage_x_cm=job.stage_x_cm,
        stage_y_cm=job.stage_y_cm,
        ceiling_cm=job.venue_ceiling_height_cm,
        rectangular=job.venue_footprint_shape == "rectangular",
        audience=job.audience_polygon or [],
        target_spl_db=job.target_spl_db,
        ear_cm=job.listening_height_cm,
        surfaces=tuple(surfaces.effective_surfaces(src)),
        walls=tuple(surfaces.effective_walls(src)),
        drawn=bool(src.stored),
        waiter=f"job:{job.id}",
    )


def venue_scope(venue: Any) -> AcousticScope:
    src = surfaces.venue_source(venue)
    return AcousticScope(
        width_cm=venue.venue_width_cm,
        height_cm=venue.venue_height_cm,
        stage_x_cm=venue.stage_x_cm,
        stage_y_cm=venue.stage_y_cm,
        ceiling_cm=venue.ceiling_height_cm,
        rectangular=venue.footprint_shape == "rectangular",
        audience=venue.audience_polygon or [],
        target_spl_db=venue.target_spl_db,
        ear_cm=venue.listening_height_cm,
        surfaces=tuple(surfaces.effective_surfaces(src)),
        walls=tuple(surfaces.effective_walls(src)),
        drawn=bool(src.stored),
        waiter=f"venue:{venue.id}",
    )


def emitters_from_elements(
    elements: Sequence[Any],
    scope: AcousticScope,
    specs: dict[str, dict] | None = None,
) -> list[acoustics.Emitter]:
    """Speakers among plot ``elements`` as emitters. ``specs`` (element id -> Stockwire-resolved
    values, jobs only) win over the values typed on the element."""
    emitters = []
    for element in elements:
        data = schemas.StagePlotElementRead.model_validate(element).model_dump()
        data["id"] = str(element.id)
        if specs and str(element.id) in specs:
            data.update({key: specs[str(element.id)][key] for key in SPEC_KEYS})
        emitter = acoustics.emitter_for(data, scope.stage_x_cm, scope.stage_y_cm)
        if emitter is not None:
            emitters.append(on_floor(emitter, scope, data.get("canvas_level")))
    return emitters


def on_floor(emitter: acoustics.Emitter, scope: AcousticScope, level: str | None):
    """The emitter lifted onto its floor: ``mount_height_cm`` is above the floor of the speaker's
    level at its spot (the lowest one there for auto, or when its level does not reach it)."""
    floors = list(scope.surfaces)
    floor = surfaces.floor_height_at(floors, emitter.x, emitter.y, level)
    if floor is None:
        floor = surfaces.floor_height_at(floors, emitter.x, emitter.y)
    return replace(emitter, z=emitter.z + (floor or 0.0))


async def venue_emitters(db: AsyncSession, venue_id: UUID, scope: AcousticScope):
    """A venue rig's speakers. Their values are the ones typed on the element: a base rig has no
    channel list linking a speaker to the amplifier whose Stockwire product would supply them."""
    elements = await service.list_plot_elements(db, None, venue_id)
    return emitters_from_elements(elements, scope)


def cell_size(cell_cm: float, *extents: float) -> float:
    return max(cell_cm, max(extents) / MAX_LEVEL_CELLS_PER_AXIS)


def _check_level(scope: AcousticScope, level: str | None) -> None:
    if level is not None and not any(s.kind == "floor" and s.id == level for s in scope.surfaces):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"No floor {level!r}")


async def level_response(
    scope: AcousticScope,
    emitters: list[acoustics.Emitter],
    cell_cm: float,
    ear_cm: float | None = None,
    min_spl_db: float | None = None,
    level: str | None = None,
    reflections: bool = False,
) -> dict:
    """The level map on ``level`` (a floor id; None = the lowest floor everywhere), with the first
    reflections off the roofs, floors and walls (none when the venue is open air) when asked.
    ``ear_cm`` / ``min_spl_db`` default to the scope's stored settings."""
    _check_level(scope, level)
    cell = cell_size(cell_cm, scope.width_cm, scope.height_cm)
    # CPU-bound: keep it off the event loop so other requests and sockets are not stalled
    return await run_in_threadpool(
        acoustic_field.level_grid,
        scope.width_cm,
        scope.height_cm,
        emitters,
        cell,
        list(scope.surfaces),
        scope.ear_cm if ear_cm is None else ear_cm,
        scope.target_spl_db if min_spl_db is None else min_spl_db,
        scope.audience,
        level,
        reflections,
        scope.walls,
    )


def _rectangle(polygon: list) -> tuple[float, float, float, float] | None:
    """(x0, y0, x1, y1) when the polygon is an axis-aligned rectangle, else None."""
    if len(polygon) != 4:
        return None
    xs = sorted({round(p[0], 3) for p in polygon})
    ys = sorted({round(p[1], 3) for p in polygon})
    if len(xs) != 2 or len(ys) != 2:
        return None
    return xs[0], ys[0], xs[1], ys[1]


def box_of(scope: AcousticScope) -> dict | None:
    """The box the exact formula applies to, or None when the room needs the numerical solve.

    ``floor_cm`` is the height of the box's floor, so a point's height in the box is its venue
    height minus it. Nothing drawn and a rectangular footprint is the box it always was (the deck
    and stairs are ignored, as before phase 3); a drawn room is a box only when it is one flat floor
    under one flat roof over the same rectangle.
    """
    if not scope.drawn:
        if not scope.rectangular:
            return None
        return {
            "length_cm": scope.width_cm,
            "width_cm": scope.height_cm,
            "height_cm": scope.ceiling_cm,
            "floor_cm": 0.0,
        }
    floors = [s for s in scope.surfaces if s.kind == "floor" and not s.derived]
    roofs = [s for s in scope.surfaces if s.kind == "roof"]
    if len(floors) != 1 or len(roofs) != 1 or any(s.derived for s in scope.surfaces):
        return None
    floor, roof = floors[0], roofs[0]
    flat = all(max(s.heights_cm) - min(s.heights_cm) < 1 for s in (floor, roof))
    rect = _rectangle(floor.polygon)
    if not flat or rect is None or rect != _rectangle(roof.polygon):
        return None
    return {
        "length_cm": rect[2] - rect[0],
        "width_cm": rect[3] - rect[1],
        "height_cm": roof.heights_cm[0] - floor.heights_cm[0],
        "floor_cm": floor.heights_cm[0],
        "origin": (rect[0], rect[1]),
    }


def room_of(scope: AcousticScope, numeric: bool = True) -> dict:
    """The room the modes are computed for, how (``solver``), and what is missing to compute them.

    ``solver`` is ``box`` (exact formula) or ``numeric``; ``rectangular`` stays for the dialog's
    old "only an approximation" note, which now only shows when a numeric room had to fall back to
    the box (``numeric`` False: no cache to run the solve with)."""
    roofs = [s for s in scope.surfaces if s.kind == "roof"]
    missing = [
        name
        for name, absent in (
            ("venue_size", min(scope.width_cm, scope.height_cm) <= 0),
            ("ceiling_height", not roofs),
        )
        if absent
    ]
    box = box_of(scope)
    if box is not None or not numeric:
        approximate = box is None
        if box is None:
            # before phase 3 every room was this box: the plan's frame under the flat ceiling
            # (or the highest roof when the roofs are drawn)
            top = max((h for s in roofs for h in s.heights_cm), default=0.0)
            box = {
                "length_cm": scope.width_cm,
                "width_cm": scope.height_cm,
                "height_cm": scope.ceiling_cm if scope.ceiling_cm > 0 else top,
                "floor_cm": 0.0,
            }
        if box["height_cm"] <= 0 and "ceiling_height" not in missing:
            missing.append("ceiling_height")
        return {
            **{k: box[k] for k in ("length_cm", "width_cm", "height_cm")},
            "floor_cm": box["floor_cm"],
            "origin": box.get("origin", (0.0, 0.0)),
            "solver": "box",
            "rectangular": not approximate,
            "missing": missing,
        }
    xs = [p[0] for s in scope.surfaces for p in s.polygon]
    ys = [p[1] for s in scope.surfaces for p in s.polygon]
    zs = [h for s in scope.surfaces for h in s.heights_cm]
    return {
        "length_cm": max(xs) - min(xs),
        "width_cm": max(ys) - min(ys),
        "height_cm": max(zs) - min(zs),
        "floor_cm": 0.0,
        "origin": (0.0, 0.0),
        "solver": "numeric",
        "rectangular": True,
        "missing": missing,
    }


def _public_room(room: dict) -> dict:
    return {k: v for k, v in room.items() if k != "origin"}


def _box_point(room: dict, x: float, y: float, z: float) -> tuple[float, float, float]:
    """A venue point in the box's own coordinates (its corner at the origin, its floor at 0)."""
    ox, oy = room["origin"]
    return x - ox, y - oy, z - room["floor_cm"]


def _clustered(hz: list[float]) -> list[bool]:
    return [
        any(abs(hz[j] - f) < acoustics.CLUSTER_HZ for j in (i - 1, i + 1) if 0 <= j < len(hz))
        for i, f in enumerate(hz)
    ]


async def modes_response(
    scope: AcousticScope, emitters: list[acoustics.Emitter], max_hz: float
) -> dict:
    """Room modes and each sub's coupling. Empty ``modes`` and a ``missing`` list when the venue
    size or a roof is missing; ``status: computing`` while a numerical solve runs."""
    room = room_of(scope, await mode_cache.available())
    empty = {"modes": [], "subs": [], "covered_hz": 0, "truncated": False}
    if room["missing"]:
        return {"room": _public_room(room), "status": "ready", **empty}
    if room["solver"] == "numeric":
        try:
            return await _numeric_modes(scope, room, emitters, max_hz)
        except Exception:  # noqa: BLE001 - the cache went away mid-request: the box, as without one
            logger.warning("room-mode cache failed; using the box formula", exc_info=True)
            room = room_of(scope, numeric=False)
    modes, covered_hz = await run_in_threadpool(
        acoustics.room_modes, room["length_cm"], room["width_cm"], room["height_cm"], max_hz
    )
    for mode in modes:
        mode["id"] = ",".join(str(n) for n in mode["index"])
    # Subs are scored on every mode computed; the list shown is capped. ``covered_hz`` is the
    # frequency up to which the SHOWN list is complete: lower than ``max_hz`` when the room is so
    # big that the calculation or the display limit stopped early.
    subs = [
        acoustics.sub_coupling(
            replace(e, **dict(zip(("x", "y", "z"), _box_point(room, e.x, e.y, e.z), strict=True))),
            modes,
            room["length_cm"],
            room["width_cm"],
            room["height_cm"],
        )
        for e in emitters
        if e.is_sub
    ]
    shown = modes[:MAX_SHOWN_MODES]
    if len(modes) > MAX_SHOWN_MODES:
        covered_hz = shown[-1]["hz"]
    return {
        "room": _public_room(room),
        "status": "ready",
        "modes": shown,
        "subs": subs,
        "covered_hz": round(covered_hz, 1),
        "truncated": covered_hz < max_hz - 0.05,
    }


async def _numeric_modes(
    scope: AcousticScope, room: dict, emitters: list[acoustics.Emitter], max_hz: float
) -> dict:
    status_, solved = await mode_cache.lookup(
        mode_solver.room_input(list(scope.surfaces)), scope.waiter
    )
    if solved is None:
        return {
            "room": _public_room(room),
            "status": status_,
            "modes": [],
            "subs": [],
            "covered_hz": 0,
            "truncated": False,
        }
    hz = [float(f) for f in solved.hz]
    # the solve finds the lowest MAX_MODES: the list is complete up to the last one it found
    covered_hz = max_hz
    if len(hz) >= mode_solver.MAX_MODES and hz[-1] < max_hz:
        covered_hz = hz[-1]
    shown = [(i, f) for i, f in enumerate(hz) if f <= covered_hz]
    clustered = _clustered([f for _, f in shown])
    modes = [
        {"id": f"n{i + 1}", "hz": round(f, 1), "index": None, "kind": None, "clustered": c}
        for (i, f), c in zip(shown, clustered, strict=True)
    ]
    low = [i for i, f in shown if f <= acoustics.SUB_MAX_HZ]
    subs = []
    for e in emitters:
        if not e.is_sub:
            continue
        couplings = [float(solved.pressure(i, e.x, e.y, e.z)) for i in low]
        couplings = [0.0 if p != p else p for p in couplings]  # NaN: the sub is not in the air
        subs.append(
            {
                "id": e.element_id,
                "label": e.label,
                "score": round(sum(couplings) / len(couplings), 2) if couplings else None,
                "weak": [
                    round(hz[i], 1)
                    for i, p in zip(low, couplings, strict=True)
                    if p < acoustics.WEAK_COUPLING
                ],
            }
        )
    return {
        "room": _public_room(room),
        "status": "ready",
        "modes": modes,
        "subs": subs,
        "covered_hz": round(covered_hz, 1),
        "truncated": covered_hz < max_hz - 0.05,
    }


def _grid(scope: AcousticScope, cell_cm: float, level: str | None, ear_cm: float):
    """Cell centres over the venue and each one's listening height on ``level`` (NaN: off it)."""
    cell = cell_size(cell_cm, scope.width_cm, scope.height_cm)
    cols = math.ceil(scope.width_cm / cell)
    rows = math.ceil(scope.height_cm / cell)
    x, y = np.meshgrid((np.arange(cols) + 0.5) * cell, (np.arange(rows) + 0.5) * cell)
    z = acoustic_field.floor_field(list(scope.surfaces), x, y, level) + ear_cm
    return cell, cols, rows, x, y, z


async def pressure_response(
    scope: AcousticScope,
    mode: str,
    cell_cm: float,
    ear_cm: float | None = None,
    level: str | None = None,
) -> dict:
    """The pressure pattern (0..1) of one mode over the plan, at the listening height above
    ``level``'s floor: where the mode is loud (1) and where it is silent (0); ``None`` off the
    level. ``mode`` is ``nx,ny,nz`` for a box, ``n<k>`` for a numerically solved room."""
    _check_level(scope, level)
    room = room_of(scope, await mode_cache.available())
    if room["missing"]:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Missing: {', '.join(room['missing'])}"
        )
    ear = scope.ear_cm if ear_cm is None else ear_cm
    cell, cols, rows, x, y, z = _grid(scope, cell_cm, level, ear)
    if mode.startswith("n"):
        if room["solver"] != "numeric":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a mode of this room")
        solved = await mode_cache.cached(mode_solver.room_input(list(scope.surfaces)))
        k = int(mode[1:])
        if solved is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "The room modes are still being computed")
        if not 1 <= k <= len(solved.hz):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a mode")
        values = solved.pressure(k - 1, x, y, z)
    else:
        if room["solver"] != "box":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a mode of this room")
        nx, ny, nz = (int(n) for n in mode.split(","))
        if nx == ny == nz == 0:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a mode")
        bx, by, bz = _box_point(room, x, y, z)
        values = np.abs(
            np.cos(nx * np.pi * bx / room["length_cm"])
            * np.cos(ny * np.pi * by / room["width_cm"])
            * np.cos(nz * np.pi * bz / room["height_cm"])
        )
        values = np.where(np.isnan(z), np.nan, values)
    pressure = [[None if v != v else round(v, 2) for v in line] for line in values.tolist()]
    return {
        "cell_cm": cell,
        "cols": cols,
        "rows": rows,
        "ear_cm": ear,
        "level": level,
        "pressure": pressure,
    }
