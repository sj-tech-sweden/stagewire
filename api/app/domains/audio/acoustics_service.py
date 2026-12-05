"""The acoustic results for a job or a venue, built from the pure maths in ``acoustics.py``.

A job and a venue's Standard Base Rig both have a room, a stage, an audience area and speakers on
the plot, so both get the same three answers (the level map, the room modes and a mode's pressure
pattern). ``AcousticScope`` is the one shape both are reduced to: a job keeps its venue values under
``venue_*`` names and a venue under plain ones, and everything below reads only the scope.

The listening height and the target level are the scope's own stored settings, so the screen, the
PDF report and every co-editor use the same ones; a request may still override them for a one-off.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio import acoustics, schemas, service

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


def job_scope(job: Any) -> AcousticScope:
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
    )


def venue_scope(venue: Any) -> AcousticScope:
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
            emitters.append(emitter)
    return emitters


async def venue_emitters(db: AsyncSession, venue_id: UUID, scope: AcousticScope):
    """A venue rig's speakers. Their values are the ones typed on the element: a base rig has no
    channel list linking a speaker to the amplifier whose Stockwire product would supply them."""
    elements = await service.list_plot_elements(db, None, venue_id)
    return emitters_from_elements(elements, scope)


def cell_size(cell_cm: float, *extents: float) -> float:
    return max(cell_cm, max(extents) / MAX_LEVEL_CELLS_PER_AXIS)


async def level_response(
    scope: AcousticScope,
    emitters: list[acoustics.Emitter],
    cell_cm: float,
    ear_cm: float | None = None,
    min_spl_db: float | None = None,
) -> dict:
    """The level map. ``ear_cm`` / ``min_spl_db`` default to the scope's stored settings."""
    cell = cell_size(cell_cm, scope.width_cm, scope.height_cm)
    # CPU-bound: keep it off the event loop so other requests and sockets are not stalled
    return await run_in_threadpool(
        acoustics.level_grid,
        scope.width_cm,
        scope.height_cm,
        emitters,
        cell,
        scope.ear_cm if ear_cm is None else ear_cm,
        scope.target_spl_db if min_spl_db is None else min_spl_db,
        scope.audience,
    )


def room_of(scope: AcousticScope) -> dict:
    """The rectangular room the modes are computed for, and what is missing to compute them."""
    missing = [
        name
        for name, value in (
            ("venue_size", min(scope.width_cm, scope.height_cm)),
            ("ceiling_height", scope.ceiling_cm),
        )
        if value <= 0
    ]
    return {
        "length_cm": scope.width_cm,
        "width_cm": scope.height_cm,
        "height_cm": scope.ceiling_cm,
        # a drawn footprint that is not a box makes the modes only an approximation
        "rectangular": scope.rectangular,
        "missing": missing,
    }


async def modes_response(
    scope: AcousticScope, emitters: list[acoustics.Emitter], max_hz: float
) -> dict:
    """Room modes and each sub's coupling. Empty ``modes`` and a ``missing`` list when the venue
    size or ceiling height is not filled in."""
    room = room_of(scope)
    if room["missing"]:
        return {"room": room, "modes": [], "subs": [], "covered_hz": 0, "truncated": False}
    modes, covered_hz = await run_in_threadpool(
        acoustics.room_modes, room["length_cm"], room["width_cm"], room["height_cm"], max_hz
    )
    # Subs are scored on every mode computed; the list shown is capped. ``covered_hz`` is the
    # frequency up to which the SHOWN list is complete: lower than ``max_hz`` when the room is so
    # big that the calculation or the display limit stopped early.
    subs = [
        acoustics.sub_coupling(e, modes, room["length_cm"], room["width_cm"], room["height_cm"])
        for e in emitters
        if e.is_sub
    ]
    shown = modes[:MAX_SHOWN_MODES]
    if len(modes) > MAX_SHOWN_MODES:
        covered_hz = shown[-1]["hz"]
    return {
        "room": room,
        "modes": shown,
        "subs": subs,
        "covered_hz": round(covered_hz, 1),
        "truncated": covered_hz < max_hz - 0.05,
    }


async def pressure_response(
    scope: AcousticScope, mode: str, cell_cm: float, ear_cm: float | None = None
) -> dict:
    """The pressure pattern (0..1) of one mode, ``mode`` = ``nx,ny,nz``, over the plan at ear
    height: where the mode is loud (1) and where it is silent (0)."""
    room = room_of(scope)
    if room["missing"]:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Missing: {', '.join(room['missing'])}"
        )
    nx, ny, nz = (int(n) for n in mode.split(","))
    if nx == ny == nz == 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a mode")
    cell = cell_size(cell_cm, room["length_cm"], room["width_cm"])
    return await run_in_threadpool(
        acoustics.mode_pressure_grid,
        (nx, ny, nz),
        room["length_cm"],
        room["width_cm"],
        room["height_cm"],
        cell,
        scope.ear_cm if ear_cm is None else ear_cm,
    )
