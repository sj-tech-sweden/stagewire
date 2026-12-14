from collections import defaultdict
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio import acoustics_service
from app.domains.audio import schemas as audio_schemas
from app.domains.audio import service as audio_service
from app.domains.audio.models import ProductionJob
from app.domains.audio.surfaces import MATERIALS
from app.domains.audio.ws import publish_job_event, publish_venue_event
from app.domains.auth.deps import get_current_user
from app.domains.connectors.service import refresh_power_connectors
from app.domains.graph.models import GraphDevice
from app.domains.graph.schemas import GraphRead
from app.domains.rigging import connectors
from app.domains.venues import schemas, service
from app.domains.venues.base_rig import get_base_rig, replace_base_rig
from app.domains.venues.models import VenuePowerGroup, VenuePowerOutlet
from app.domains.venues.power_load import summarize_venue_power


def _uuid(value) -> UUID | None:
    if not value:
        return None
    try:
        return UUID(str(value))
    except (ValueError, AttributeError):
        return None


router = APIRouter(
    tags=["venues"], dependencies=[Depends(get_current_user), Depends(refresh_power_connectors)]
)


async def _get_venue_or_404(db: AsyncSession, venue_id: UUID):
    venue = await service.get_venue(db, venue_id)
    if venue is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venue not found")
    return venue


@router.get("/surface-materials", response_model=list[schemas.SurfaceMaterialRead])
async def list_surface_materials() -> list[schemas.SurfaceMaterialRead]:
    """The absorption presets a roof or floor can be made of (audio/surfaces.MATERIALS): the key
    the web translates, the coefficient it sets, and the surface kinds it is offered for."""
    return [
        schemas.SurfaceMaterialRead(key=m.key, absorption=m.absorption, kinds=list(m.kinds))
        for m in MATERIALS
    ]


@router.get("/venues", response_model=list[schemas.VenueRead])
async def list_venues(db: AsyncSession = Depends(get_db)) -> list[schemas.VenueRead]:
    venues = await service.list_venues(db)
    return [schemas.VenueRead.model_validate(v) for v in venues]


@router.post("/venues", response_model=schemas.VenueRead, status_code=201)
async def create_venue(
    payload: schemas.VenueCreate, db: AsyncSession = Depends(get_db)
) -> schemas.VenueRead:
    venue = await service.create_venue(db, payload.model_dump())
    return schemas.VenueRead.model_validate(venue)


@router.get("/venues/{venue_id}", response_model=schemas.VenueRead)
async def get_venue(venue_id: UUID, db: AsyncSession = Depends(get_db)) -> schemas.VenueRead:
    venue = await _get_venue_or_404(db, venue_id)
    return schemas.VenueRead.model_validate(venue)


@router.patch("/venues/{venue_id}", response_model=schemas.VenueRead)
async def update_venue(
    venue_id: UUID,
    payload: schemas.VenueUpdate,
    db: AsyncSession = Depends(get_db),
) -> schemas.VenueRead:
    venue = await _get_venue_or_404(db, venue_id)
    venue = await service.update_venue(db, venue, payload.model_dump(exclude_unset=True))
    read = schemas.VenueRead.model_validate(venue)
    # the base-rig editor of anyone else open on this venue follows (size, stage, audience, cable
    # plan); jobs keep their own copy of these until a propagate, so no job event is sent for them
    await publish_venue_event(venue_id, "venue.update", read)
    # ...but a job's venue_name *is* the venue's name (#293), so a rename reaches every job at once
    for job in await service.rename_jobs(db, venue):
        await publish_job_event(
            job.id, "job.update", audio_schemas.ProductionJobRead.model_validate(job)
        )
    return read


@router.delete("/venues/{venue_id}", status_code=204)
async def delete_venue(venue_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    venue = await _get_venue_or_404(db, venue_id)
    job_ids = list(
        (
            await db.execute(select(ProductionJob.id).where(ProductionJob.venue_id == venue_id))
        ).scalars()
    )
    await service.delete_venue(db, venue)
    # Someone with the base rig open is told it is gone (the page says so instead of letting every
    # later write fail with a 404), and the jobs that used it see it unlinked.
    await publish_venue_event(venue_id, "venue.delete", {"id": str(venue_id)})
    for job_id in job_ids:
        job = await audio_service.get_job(db, job_id)
        if job is not None:
            await publish_job_event(
                job_id, "job.update", audio_schemas.ProductionJobRead.model_validate(job)
            )


@router.post("/venues/{venue_id}/propagate", response_model=schemas.VenuePropagateResult)
async def propagate_venue(
    venue_id: UUID,
    payload: schemas.VenuePropagate,
    db: AsyncSession = Depends(get_db),
) -> schemas.VenuePropagateResult:
    venue = await _get_venue_or_404(db, venue_id)
    jobs, conflicts = await service.propagate_venue(db, venue, payload.scope)
    for job in jobs:
        await publish_job_event(
            job.id, "job.update", audio_schemas.ProductionJobRead.model_validate(job)
        )
    return schemas.VenuePropagateResult(updated=len(jobs), conflicts=conflicts)


@router.put("/jobs/{job_id}/venue", response_model=audio_schemas.ProductionJobRead)
async def assign_job_venue(
    job_id: UUID,
    payload: schemas.JobVenueAssign,
    db: AsyncSession = Depends(get_db),
) -> audio_schemas.ProductionJobRead:
    job = await audio_service.get_job(db, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")
    if job.stockwire_job_id:
        # The venue of a linked job follows its rental job (#293, stockwire/job_sync.py).
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The venue comes from the linked Stockwire job; change it there",
        )
    venue = None
    if payload.venue_id is not None:
        venue = await _get_venue_or_404(db, payload.venue_id)
    job = await service.assign_venue(db, job, venue)
    read = audio_schemas.ProductionJobRead.model_validate(job)
    await publish_job_event(job_id, "job.update", read)
    return read


async def _check_group(db: AsyncSession, venue_id: UUID, group_id: UUID | None) -> None:
    if group_id is None:
        return
    group = await db.get(VenuePowerGroup, group_id)
    if group is None or group.venue_id != venue_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Power group not found")
    # Outlets are connected to a circuit (kind='group'), never directly to a panel.
    if group.kind != "group":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Outlets must be connected to a circuit (group), not a panel",
        )


async def _validate_supply_topology(
    db: AsyncSession, venue_id: UUID, kind: str, parent_id: UUID | None
) -> None:
    """Enforce how the supply tree may be wired.

    Roots (no parent): ``incoming`` (mains) and ``generator`` (temporary second supply).
    Boards/distros (``panel`` / ``breakout``) hang off a root or another board/distro.
    ``group`` is a fused circuit that must live inside a board or a breakout. Outlets attach to
    groups (see ``_check_group``), never to a board. Matches ``kind`` on ``VenuePowerGroup``.
    """
    if kind in ("incoming", "generator") and parent_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"A {kind} is a supply root and cannot have a parent",
        )
    if parent_id is None:
        # A top-level panel/breakout or a single circuit without a named board are allowed (a small
        # venue may feed circuits straight from the supply); the UI steers toward boards.
        return
    parent = await db.get(VenuePowerGroup, parent_id)
    if parent is None or parent.venue_id != venue_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Parent power group not found")
    if kind in ("panel", "breakout") and parent.kind not in (
        "incoming",
        "generator",
        "panel",
        "breakout",
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A board or breakout can only hang off a supply root, a board, or another breakout",
        )
    if kind == "group" and parent.kind not in ("panel", "breakout"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A circuit (group) must belong to a panel or a breakout",
        )


@router.get("/venues/{venue_id}/power-groups", response_model=list[schemas.VenuePowerGroupRead])
async def list_power_groups(venue_id: UUID, db: AsyncSession = Depends(get_db)):
    await _get_venue_or_404(db, venue_id)
    result = await db.execute(
        select(VenuePowerGroup)
        .where(VenuePowerGroup.venue_id == venue_id)
        .order_by(VenuePowerGroup.name)
    )
    return list(result.scalars().all())


@router.post(
    "/venues/{venue_id}/power-groups",
    response_model=schemas.VenuePowerGroupRead,
    status_code=201,
)
async def create_power_group(
    venue_id: UUID, payload: schemas.VenuePowerGroupCreate, db: AsyncSession = Depends(get_db)
):
    await _get_venue_or_404(db, venue_id)
    await _validate_supply_topology(db, venue_id, payload.kind, payload.parent_id)
    group = VenuePowerGroup(venue_id=venue_id, **payload.model_dump())
    # is_incoming mirrors kind=='incoming' so it stays a reliable "is this the supply root?" flag.
    group.is_incoming = payload.kind == "incoming"
    db.add(group)
    await db.commit()
    await db.refresh(group)
    read = schemas.VenuePowerGroupRead.model_validate(group)
    await _publish_power(db, venue_id, "power_group.upsert", read)
    return read


@router.patch(
    "/venues/{venue_id}/power-groups/{group_id}", response_model=schemas.VenuePowerGroupRead
)
async def update_power_group(
    venue_id: UUID,
    group_id: UUID,
    payload: schemas.VenuePowerGroupUpdate,
    db: AsyncSession = Depends(get_db),
):
    await _get_venue_or_404(db, venue_id)
    group = await db.get(VenuePowerGroup, group_id)
    if group is None or group.venue_id != venue_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Power group not found")
    data = payload.model_dump(exclude_unset=True)
    # Effective kind/parent after this edit, used for both the cycle and topology checks.
    new_kind = data.get("kind", group.kind)
    new_parent = data.get("parent_id", group.parent_id)
    # A group cannot be nested under itself or under one of its own descendants, otherwise the
    # recursive load sum would loop. Walk up from the proposed parent and stop at a cycle.
    if new_parent is not None:
        if new_parent == group_id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "A power group cannot be its own parent"
            )
        ancestor = await db.get(VenuePowerGroup, new_parent)
        while ancestor is not None:
            if ancestor.id == group_id:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "A power group cannot be nested under one of its own descendants",
                )
            ancestor = (
                await db.get(VenuePowerGroup, ancestor.parent_id) if ancestor.parent_id else None
            )
    await _validate_supply_topology(db, venue_id, new_kind, new_parent)
    for key, value in data.items():
        setattr(group, key, value)
    # Keep is_incoming mirroring kind so the supply root stays unambiguous.
    group.is_incoming = group.kind == "incoming"
    await db.commit()
    await db.refresh(group)
    read = schemas.VenuePowerGroupRead.model_validate(group)
    await _publish_power(db, venue_id, "power_group.upsert", read)
    return read


@router.delete("/venues/{venue_id}/power-groups/{group_id}", status_code=204)
async def delete_power_group(
    venue_id: UUID, group_id: UUID, db: AsyncSession = Depends(get_db)
) -> None:
    await _get_venue_or_404(db, venue_id)
    group = await db.get(VenuePowerGroup, group_id)
    if group is None or group.venue_id != venue_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Power group not found")
    outlets = list(
        await db.scalars(select(VenuePowerOutlet).where(VenuePowerOutlet.group_id == group_id))
    )
    for outlet in outlets:
        outlet.group_id = None
    # child panels are detached (they become top-level) rather than deleted with the parent
    children = list(
        await db.scalars(select(VenuePowerGroup).where(VenuePowerGroup.parent_id == group_id))
    )
    for sub in children:
        sub.parent_id = None
    # power nodes made from the group (on the graph) forget it
    nodes = list(
        await db.scalars(
            select(GraphDevice).where(
                GraphDevice.attributes["venue_group_id"].as_string() == str(group_id)
            )
        )
    )
    for node in nodes:
        node.attributes = {k: v for k, v in node.attributes.items() if k != "venue_group_id"}
    await db.delete(group)
    await db.commit()
    # Everything the delete touched is sent too, so an open view does not keep showing an outlet
    # or a board under a group that is gone, or a power node still tied to it.
    for outlet in outlets:
        await _publish_power(
            db, venue_id, "outlet.upsert", schemas.VenuePowerOutletRead.model_validate(outlet)
        )
    for sub in children:
        await _publish_power(
            db, venue_id, "power_group.upsert", schemas.VenuePowerGroupRead.model_validate(sub)
        )
    if nodes:
        from app.domains.graph.router import _device_payload  # lazy: keeps imports acyclic

        for node in nodes:
            if node.job_id is not None:
                await publish_job_event(node.job_id, "graph.device.upsert", _device_payload(node))
            elif node.venue_id is not None:
                await publish_venue_event(
                    node.venue_id, "graph.device.upsert", _device_payload(node)
                )
    await _publish_power(db, venue_id, "power_group.delete", {"id": str(group_id)})


async def _publish_power(db: AsyncSession, venue_id: UUID, event_type: str, payload) -> None:
    """Tell everyone looking at this venue's power: the base-rig editor (venue room) and every
    job workspace in the venue (job rooms), since a job's map, Power panel and rigging editor read
    the venue's outlets and power groups too. ``outlet.upsert`` / ``power_group.upsert`` carry the
    row; ``outlet.delete`` / ``power_group.delete`` just ``{"id"}``."""
    await publish_venue_event(venue_id, event_type, payload)
    job_ids = (
        await db.execute(select(ProductionJob.id).where(ProductionJob.venue_id == venue_id))
    ).scalars()
    for job_id in job_ids:
        await publish_job_event(job_id, event_type, payload)


@router.get("/venues/{venue_id}/power-outlets", response_model=list[schemas.VenuePowerOutletRead])
async def list_power_outlets(venue_id: UUID, db: AsyncSession = Depends(get_db)):
    await _get_venue_or_404(db, venue_id)
    result = await db.execute(
        select(VenuePowerOutlet)
        .where(VenuePowerOutlet.venue_id == venue_id)
        .order_by(VenuePowerOutlet.name)
    )
    return list(result.scalars().all())


@router.post(
    "/venues/{venue_id}/power-outlets",
    response_model=schemas.VenuePowerOutletRead,
    status_code=201,
)
async def create_power_outlet(
    venue_id: UUID, payload: schemas.VenuePowerOutletCreate, db: AsyncSession = Depends(get_db)
):
    await _get_venue_or_404(db, venue_id)
    if not connectors.known(payload.connector):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown connector")
    await _check_group(db, venue_id, payload.group_id)
    outlet = VenuePowerOutlet(venue_id=venue_id, **payload.model_dump())
    db.add(outlet)
    await db.commit()
    await db.refresh(outlet)
    await _publish_power(
        db, venue_id, "outlet.upsert", schemas.VenuePowerOutletRead.model_validate(outlet)
    )
    return outlet


@router.patch(
    "/venues/{venue_id}/power-outlets/{outlet_id}",
    response_model=schemas.VenuePowerOutletRead,
)
async def update_power_outlet(
    venue_id: UUID,
    outlet_id: UUID,
    payload: schemas.VenuePowerOutletUpdate,
    db: AsyncSession = Depends(get_db),
):
    await _get_venue_or_404(db, venue_id)
    outlet = await db.get(VenuePowerOutlet, outlet_id)
    if outlet is None or outlet.venue_id != venue_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Outlet not found")
    data = payload.model_dump(exclude_unset=True)
    if "connector" in data and not connectors.known(data["connector"]):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown connector")
    if "group_id" in data:
        await _check_group(db, venue_id, data["group_id"])
    for key, value in data.items():
        setattr(outlet, key, value)
    await db.commit()
    await db.refresh(outlet)
    await _publish_power(
        db, venue_id, "outlet.upsert", schemas.VenuePowerOutletRead.model_validate(outlet)
    )
    return outlet


@router.delete("/venues/{venue_id}/power-outlets/{outlet_id}", status_code=204)
async def delete_power_outlet(
    venue_id: UUID, outlet_id: UUID, db: AsyncSession = Depends(get_db)
) -> None:
    await _get_venue_or_404(db, venue_id)
    outlet = await db.get(VenuePowerOutlet, outlet_id)
    if outlet is None or outlet.venue_id != venue_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Outlet not found")
    await db.delete(outlet)
    await db.commit()
    await _publish_power(db, venue_id, "outlet.delete", {"id": str(outlet_id)})


@router.get("/venues/{venue_id}/power-load", response_model=schemas.VenuePowerLoadRead)
async def venue_power_load(
    venue_id: UUID, db: AsyncSession = Depends(get_db)
) -> schemas.VenuePowerLoadRead:
    """Device-driven load for the venue's supply, used by the over-limit check.

    The load is the watts of the venue's Standard Base Rig devices, each attributed to the outlet
    or group it plugs into (``attributes.venue_outlet_id`` / ``attributes.venue_group_id`` on the
    device). This is the actual draw, not the sum of each socket's capacity, so a panel with
    several sockets is not marked overloaded just for existing.
    """
    await _get_venue_or_404(db, venue_id)
    devices = (
        await db.scalars(
            select(GraphDevice).where(
                GraphDevice.venue_id == venue_id, GraphDevice.job_id.is_(None)
            )
        )
    ).all()
    outlet_watts: dict[UUID, float] = defaultdict(float)
    group_direct_watts: dict[UUID, float] = defaultdict(float)
    for device in devices:
        attrs = device.attributes or {}
        raw = attrs.get("power_w")
        if raw is None:
            continue
        try:
            watts = float(raw)
        except (TypeError, ValueError):
            continue
        outlet_id = _uuid(attrs.get("venue_outlet_id"))
        group_id = _uuid(attrs.get("venue_group_id"))
        if outlet_id is not None:
            outlet_watts[outlet_id] += watts
        elif group_id is not None:
            group_direct_watts[group_id] += watts

    groups = (
        await db.scalars(select(VenuePowerGroup).where(VenuePowerGroup.venue_id == venue_id))
    ).all()
    outlets = (
        await db.scalars(select(VenuePowerOutlet).where(VenuePowerOutlet.venue_id == venue_id))
    ).all()
    summary = summarize_venue_power(groups, outlets, dict(outlet_watts), dict(group_direct_watts))
    return schemas.VenuePowerLoadRead(
        outlets=[schemas.VenuePowerElementLoad(**vars(e)) for e in summary.outlets],
        groups=[schemas.VenuePowerElementLoad(**vars(e)) for e in summary.groups],
        supplies=[schemas.VenuePowerElementLoad(**vars(e)) for e in summary.supplies],
        total_watts=summary.total_watts,
        total_amps=summary.total_amps,
    )


# --- Standard Base Rig -------------------------------------------------------------------------


@router.get("/venues/{venue_id}/graph", response_model=GraphRead)
async def get_venue_base_rig(venue_id: UUID, db: AsyncSession = Depends(get_db)) -> GraphRead:
    """The venue's Standard Base Rig: the graph of devices/edges it seeds jobs with."""
    await _get_venue_or_404(db, venue_id)
    return await get_base_rig(db, venue_id)


@router.put("/venues/{venue_id}/graph", response_model=GraphRead)
async def put_venue_base_rig(
    venue_id: UUID, payload: schemas.VenueBaseRigWrite, db: AsyncSession = Depends(get_db)
) -> GraphRead:
    """Replace the venue's entire Standard Base Rig.

    The editor holds the full graph locally and PUTs it back in one shot, keeping device/edge ids
    stable so no remapping is required. This is the venue counterpart to a job's incremental graph
    edits and intentionally skips the job-only mirroring machinery.
    """
    await _get_venue_or_404(db, venue_id)
    return await replace_base_rig(db, venue_id, payload)


@router.get("/venues/{venue_id}/patch-sheets", response_model=list[audio_schemas.PatchSheetRead])
async def venue_patch_sheets(
    venue_id: UUID, db: AsyncSession = Depends(get_db)
) -> list[audio_schemas.PatchSheetRead]:
    """The venue base rig's patch points, derived from its graph (mirrors the job's patch-sheets).

    The venue has no legacy audio tables, so its patch points come from the same graph the report
    builder reads; the report itself recomputes the rows, so only the id (the patched device) and
    name are needed to populate the picker.
    """
    await _get_venue_or_404(db, venue_id)
    from app.domains.reports import graph_context
    from app.domains.reports.context import JobOrVenue

    devices, edges, _ = await graph_context.load_graph(db, JobOrVenue.venue(venue_id))
    sheets = graph_context.patch_sheets(devices, edges)
    out: list[audio_schemas.PatchSheetRead] = []
    for sheet in sheets:
        try:
            device_id = UUID(str(sheet["id"]))
        except (ValueError, TypeError):
            continue
        out.append(
            audio_schemas.PatchSheetRead(
                name=sheet["name"],
                device_id=device_id,
                point_type=sheet.get("type", "mixer"),
                channels=[],
            )
        )
    return out


# ---- speaker level map and room modes of the base rig -----------------------------------------
# Same answers as a job's (audio/router.py), computed from the venue's own room, stage, audience
# area and base-rig speakers; the maths is shared through audio/acoustics_service.py.


@router.get("/venues/{venue_id}/coverage-level")
async def get_venue_coverage_level(
    venue_id: UUID,
    cell_cm: float = Query(50, ge=5, le=1000),
    ear_cm: float | None = Query(None, ge=0, le=1000),
    min_spl_db: float | None = Query(None, ge=0, le=160),
    level: str | None = Query(None, max_length=64),
    reflections: bool = Query(False),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Speaker level over the venue; ``ear_cm`` / ``min_spl_db`` default to the venue's stored
    listening height and target level. ``level`` / ``reflections`` as for a job's map."""
    scope = acoustics_service.venue_scope(await _get_venue_or_404(db, venue_id))
    emitters = await acoustics_service.venue_emitters(db, venue_id, scope)
    return await acoustics_service.level_response(
        scope, emitters, cell_cm, ear_cm, min_spl_db, level, reflections
    )


@router.get("/venues/{venue_id}/room-modes")
async def get_venue_room_modes(
    venue_id: UUID,
    max_hz: float = Query(200, ge=20, le=500),
    db: AsyncSession = Depends(get_db),
) -> dict:
    scope = acoustics_service.venue_scope(await _get_venue_or_404(db, venue_id))
    missing = acoustics_service.room_of(scope)["missing"]
    emitters = [] if missing else await acoustics_service.venue_emitters(db, venue_id, scope)
    return await acoustics_service.modes_response(scope, emitters, max_hz)


@router.get("/venues/{venue_id}/room-modes/pressure")
async def get_venue_room_mode_pressure(
    venue_id: UUID,
    mode: str = Query(..., pattern=r"^(\d{1,2},\d{1,2},\d{1,2}|n\d{1,3})$"),
    cell_cm: float = Query(50, ge=5, le=1000),
    ear_cm: float | None = Query(None, ge=0, le=1000),
    level: str | None = Query(None, max_length=64),
    db: AsyncSession = Depends(get_db),
) -> dict:
    scope = acoustics_service.venue_scope(await _get_venue_or_404(db, venue_id))
    return await acoustics_service.pressure_response(scope, mode, cell_cm, ear_cm, level)
