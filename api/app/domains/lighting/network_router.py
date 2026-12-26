"""Which Link serves a job's lighting, and the network check that runs through it.

Its own router (not ``lighting/router.py``): that one mirrors every job write into the graph, and
nothing here touches the graph. See ``network.py`` for the check itself.

Linking follows the sound side (one list per Link, #375): a Link serves one job's lighting at a
time, so linking it to this job removes its link to any other job. Every change is published to the
job rooms it touches (``lighting.link.upsert`` / ``lighting.link.delete``, AGENTS.md section 11).
"""

import json
import time
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio import service as audio_service
from app.domains.audio.ws import publish_job_event
from app.domains.auth.deps import get_current_user, require_editor, viewer_allowed
from app.domains.lighting import network
from app.domains.lighting.models import LightingSyncAssignment

router = APIRouter(tags=["lighting"], dependencies=[Depends(get_current_user)])


class LightingLinkBody(BaseModel):
    utility_id: uuid.UUID
    job_id: uuid.UUID


class LightingLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    utility_id: uuid.UUID
    job_id: uuid.UUID
    created_at: datetime


def _out(row: LightingSyncAssignment) -> dict:
    return LightingLinkOut.model_validate(row).model_dump(mode="json")


@router.get("/lighting/links", response_model=list[LightingLinkOut])
async def list_lighting_links(
    job_id: uuid.UUID | None = Query(None),
    utility_id: uuid.UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[LightingSyncAssignment]:
    query = select(LightingSyncAssignment).order_by(LightingSyncAssignment.created_at)
    if job_id is not None:
        query = query.where(LightingSyncAssignment.job_id == job_id)
    if utility_id is not None:
        query = query.where(LightingSyncAssignment.utility_id == utility_id)
    return list((await db.scalars(query)).all())


@router.post("/lighting/links", response_model=LightingLinkOut)
async def link_lighting(
    body: LightingLinkBody, db: AsyncSession = Depends(get_db)
) -> LightingSyncAssignment:
    """Link the job's lighting to a Link, replacing whatever that Link served before."""
    from app.domains.sync import service as sync_service

    if await audio_service.get_job(db, body.job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")
    if await sync_service.get_utility(db, body.utility_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    row = await db.scalar(
        select(LightingSyncAssignment).where(LightingSyncAssignment.utility_id == body.utility_id)
    )
    if row is not None and row.job_id == body.job_id:
        return row
    replaced = None
    if row is not None:
        replaced = (str(row.id), row.job_id)
        await db.delete(row)
        await db.flush()
    row = LightingSyncAssignment(utility_id=body.utility_id, job_id=body.job_id)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    if replaced is not None:
        await publish_job_event(replaced[1], "lighting.link.delete", {"id": replaced[0]})
    await publish_job_event(body.job_id, "lighting.link.upsert", _out(row))
    return row


@router.delete("/lighting/links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_lighting(link_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> None:
    row = await db.get(LightingSyncAssignment, link_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lighting link not found")
    job_id = row.job_id
    await db.delete(row)
    await db.commit()
    await publish_job_event(job_id, "lighting.link.delete", {"id": str(link_id)})


async def _linked_utility(
    db: AsyncSession, job_id: uuid.UUID, utility_id: uuid.UUID, min_protocol: int, what: str
):
    """The utility, when it is linked to this job's lighting, connected and new enough; else
    404 / 409. A check never runs on a venue laptop that serves another job."""
    from app.domains.sync import presence
    from app.domains.sync import service as sync_service

    if await audio_service.get_job(db, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")
    utility = await sync_service.get_utility(db, utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    linked = await db.scalar(
        select(LightingSyncAssignment).where(
            LightingSyncAssignment.utility_id == utility.id,
            LightingSyncAssignment.job_id == job_id,
        )
    )
    if linked is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Link this job's lighting to the utility first"
        )
    if not await presence.is_connected(utility.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "The utility is not connected")
    protocol = (utility.capabilities or {}).get("protocol")
    if not isinstance(protocol, int) or protocol < min_protocol:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"This Link is too old for the {what}; update it"
        )
    return utility


@router.post("/jobs/{job_id}/lighting/network-check", dependencies=[Depends(require_editor)])
async def request_network_check(
    job_id: uuid.UUID, body: network.NetworkCheckBody, db: AsyncSession = Depends(get_db)
) -> dict:
    """Send the job's linked Link a ``lighting.scan``; the report arrives as
    ``lighting.network.result`` in the job room.

    Editors only: the request makes that laptop send an ArtPoll on the lighting network, harmless
    but still an action on site.
    """
    from app.domains.sync.schemas import LIGHTING_SCAN_MIN_PROTOCOL
    from app.domains.sync.ws import publish_utility_event

    utility = await _linked_utility(
        db, job_id, body.utility_id, LIGHTING_SCAN_MIN_PROTOCOL, "lighting check"
    )
    planned = await network.plan(db, job_id)
    request_id = uuid.uuid4().hex
    await publish_utility_event(
        utility.id,
        {
            "type": "lighting.scan",
            "utility_only": True,
            "payload": {
                "request_id": request_id,
                "job_id": str(job_id),
                "universes": sorted(planned["universes"]),
                "seconds": body.seconds,
                "context": network.sign_context(request_id, job_id, utility.id, body.artnet_base),
            },
        },
    )
    return {
        "request_id": request_id,
        "utility_id": str(utility.id),
        "seconds": body.seconds,
        "artnet_base": body.artnet_base,
    }


@router.post("/jobs/{job_id}/lighting/rdm-check", dependencies=[Depends(require_editor)])
async def request_rdm_check(
    job_id: uuid.UUID, body: network.RdmCheckBody, db: AsyncSession = Depends(get_db)
) -> dict:
    """Send the job's linked Link a ``lighting.rdm`` for the planned universes' port-addresses.

    Progress arrives as ``lighting.rdm.progress`` and the report as ``lighting.rdm.result`` in the
    job room. Link only GETs (it never sets an address or mode); the nodes answer from the RDM
    discovery they run on their own.
    """
    from app.domains.sync.schemas import LIGHTING_RDM_MIN_PROTOCOL
    from app.domains.sync.ws import publish_utility_event

    utility = await _linked_utility(
        db, job_id, body.utility_id, LIGHTING_RDM_MIN_PROTOCOL, "RDM check"
    )
    planned = await network.plan(db, job_id)
    addresses = network.planned_port_addresses(planned, body.artnet_base)
    if not addresses:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The job has no universes to read"
        )
    request_id = uuid.uuid4().hex
    await publish_utility_event(
        utility.id,
        {
            "type": "lighting.rdm",
            "utility_only": True,
            "payload": {
                "request_id": request_id,
                "job_id": str(job_id),
                "port_addresses": addresses,
                "context": network.sign_context(request_id, job_id, utility.id, body.artnet_base),
            },
        },
    )
    return {
        "request_id": request_id,
        "utility_id": str(utility.id),
        "artnet_base": body.artnet_base,
    }


@router.post("/jobs/{job_id}/lighting/rdm-set", dependencies=[Depends(require_editor)])
async def request_rdm_set(
    job_id: uuid.UUID, body: network.RdmSetBody, db: AsyncSession = Depends(get_db)
) -> dict:
    """Ask the job's linked Link to set ONE RDM device's start address to a fixture's patch address.

    The editor picked the device and the fixture and confirmed in the Lights tab. The address is
    the fixture's own (never a number from the request), on the device's own universe. Link finds
    the node itself, sets DMX_START_ADDRESS and reads it back; the outcome arrives as
    ``lighting.rdm.set.result`` in the job room, so everyone on the job sees what was changed.
    """
    from app.domains.sync.schemas import LIGHTING_RDM_SET_MIN_PROTOCOL
    from app.domains.sync.ws import publish_utility_event

    utility = await _linked_utility(
        db, job_id, body.utility_id, LIGHTING_RDM_SET_MIN_PROTOCOL, "RDM address change"
    )
    try:
        values = network.set_target(await network.plan(db, job_id), body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    request_id = uuid.uuid4().hex
    await publish_utility_event(
        utility.id,
        {
            "type": "lighting.rdm.set",
            "utility_only": True,
            "payload": {
                "request_id": request_id,
                "job_id": str(job_id),
                "uid": values["uid"],
                "port_address": values["port_address"],
                "address": values["address"],
                "context": network.sign_set_context(request_id, job_id, utility.id, values),
            },
        },
    )
    await publish_job_event(
        job_id,
        "lighting.rdm.set.pending",
        {"request_id": request_id, "utility_id": str(utility.id), **values},
    )
    return {"request_id": request_id, "utility_id": str(utility.id), **values}


def _user_name(user) -> str:
    return (getattr(user, "full_name", "") or getattr(user, "email", "") or "").strip()


@router.post("/jobs/{job_id}/lighting/identify")
async def start_identify(
    job_id: uuid.UUID,
    body: network.IdentifyBody,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_editor),
) -> dict:
    """Flash one fixture through the job's linked Link (protocol 37), replacing what it flashed.

    Editors only: identify takes over the universe's output. Link reports every change as
    ``lighting.identify.status``; that is what the job room and ``GET .../identify`` show.
    """
    from app.domains.sync.schemas import LIGHTING_IDENTIFY_MIN_PROTOCOL
    from app.domains.sync.ws import publish_utility_event

    utility = await _linked_utility(
        db, job_id, body.utility_id, LIGHTING_IDENTIFY_MIN_PROTOCOL, "identify"
    )
    try:
        target = await network.identify_target(db, job_id, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    request_id = uuid.uuid4().hex
    values = {"fixture_id": target["fixture_id"], "label": target["label"], "by": _user_name(user)}
    await publish_utility_event(
        utility.id,
        {
            "type": "lighting.identify",
            "utility_only": True,
            "payload": {
                "action": "start",
                "request_id": request_id,
                "job_id": str(job_id),
                "universe": target["universe"],
                "address": target["address"],
                "artnet_port_address": target["artnet_port_address"],
                "levels": target["levels"],
                "minutes": body.minutes,
                "context": network.sign_identify_context(request_id, job_id, utility.id, values),
            },
        },
    )
    return {"request_id": request_id, "utility_id": str(utility.id), **target}


@router.post("/jobs/{job_id}/lighting/identify/stop")
async def stop_identify(
    job_id: uuid.UUID,
    body: network.IdentifyStopBody,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_editor),
) -> dict:
    """Stop identify on the job's linked Link; it answers with an inactive status."""
    from app.domains.sync.schemas import LIGHTING_IDENTIFY_MIN_PROTOCOL
    from app.domains.sync.ws import publish_utility_event

    utility = await _linked_utility(
        db, job_id, body.utility_id, LIGHTING_IDENTIFY_MIN_PROTOCOL, "identify"
    )
    request_id = uuid.uuid4().hex
    values = {"fixture_id": "", "label": "", "by": _user_name(user)}
    await publish_utility_event(
        utility.id,
        {
            "type": "lighting.identify",
            "utility_only": True,
            "payload": {
                "action": "stop",
                "request_id": request_id,
                "job_id": str(job_id),
                "context": network.sign_identify_context(request_id, job_id, utility.id, values),
            },
        },
    )
    return {"request_id": request_id, "utility_id": str(utility.id)}


@router.get("/jobs/{job_id}/lighting/identify")
async def identify_status(job_id: uuid.UUID) -> dict:
    """The last status a Link reported for this job's identify ({"active": false} when none)."""
    import json

    from app.domains.display.live import _realtime

    raw = await _realtime().cache_get(network.identify_cache_key(job_id))
    return json.loads(raw) if raw else {"active": False}


async def _export(db: AsyncSession, job_id: uuid.UUID, fmt: str, first_id: int):
    from app.domains.lighting import console_export

    if fmt not in console_export.FORMATS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown export format")
    job = await audio_service.get_job(db, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")
    rows = await console_export.export_rows(db, job_id)
    return console_export.build(fmt, rows, job.title or "", first_id)


@router.get("/jobs/{job_id}/lighting/export/{fmt}/summary")
async def lighting_export_summary(
    job_id: uuid.UUID,
    fmt: str,
    first_id: int = Query(1, ge=1, le=99999),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """What the console file will hold: how many fixtures matched (QLC+'s library, for QLC+)
    and one note per fixture the user should look at. Shown before the download."""
    result = await _export(db, job_id, fmt, first_id)
    return {
        "format": fmt,
        "filename": result.filename,
        "total": result.total,
        "matched": result.matched,
        "notes": result.notes,
    }


@router.get("/jobs/{job_id}/lighting/export/{fmt}")
async def lighting_export(
    job_id: uuid.UUID,
    fmt: str,
    first_id: int = Query(1, ge=1, le=99999),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """The patch as a console file: ``mvr`` (grandMA3) or ``qlcplus`` (a QLC+ 5 .qxw).
    Read-only, so viewers may download it too."""
    result = await _export(db, job_id, fmt, first_id)
    return Response(
        content=result.content,
        media_type=result.media_type,
        headers={"Content-Disposition": f'attachment; filename="{result.filename}"'},
    )


@router.post("/jobs/{job_id}/lighting/monitor")
@viewer_allowed
async def watch_monitor(
    job_id: uuid.UUID, body: network.MonitorBody, db: AsyncSession = Depends(get_db)
) -> dict:
    """Start or renew the live DMX monitor on the job's linked Link (protocol 39).

    Viewers may watch too: Link only listens, nothing is sent to the rig and no job data changes.

    Link listens only. It keeps a universe for ``seconds`` after the last call, so the view renews
    while it is open and Link stops on its own when nobody watches. Frames go to the job room as
    ``lighting.monitor.frame``, so everyone on the job who has the view open sees them. The DMX
    monitor table and the 3D view's live light both use it; a Link from protocol 40 keeps up to
    16 universes, an older one 4.
    """
    from app.domains.sync.schemas import (
        LIGHTING_MONITOR_MIN_PROTOCOL,
        LIGHTING_MONITOR_WIDE_PROTOCOL,
    )
    from app.domains.sync.ws import publish_utility_event

    utility = await _linked_utility(
        db, job_id, body.utility_id, LIGHTING_MONITOR_MIN_PROTOCOL, "live DMX monitor"
    )
    protocol = (utility.capabilities or {}).get("protocol") or 0
    if (
        protocol < LIGHTING_MONITOR_WIDE_PROTOCOL
        and len(set(body.universes)) > network.MONITOR_OLD_MAX_UNIVERSES
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This Link watches at most 4 universes at once; update it to watch up to 16",
        )
    universes = [
        {
            "universe": u,
            "artnet_port_address": u - body.artnet_base if u - body.artnet_base >= 0 else None,
        }
        for u in sorted(set(body.universes))
        if 1 <= u <= 63999
    ]
    if body.watcher:
        await _note_watcher(
            utility.id, body.watcher, [u["universe"] for u in universes], body.seconds
        )
    await publish_utility_event(
        utility.id,
        {
            "type": "lighting.monitor",
            "utility_only": True,
            "payload": {
                "action": "watch",
                "job_id": str(job_id),
                "universes": universes,
                "seconds": body.seconds,
                **({"rate": body.rate} if body.rate else {}),
                "context": network.sign_monitor_context(job_id, utility.id),
            },
        },
    )
    return {"utility_id": str(utility.id), "universes": universes, "seconds": body.seconds}


@router.post("/jobs/{job_id}/lighting/monitor/stop")
@viewer_allowed
async def stop_monitor(
    job_id: uuid.UUID, body: network.MonitorStopBody, db: AsyncSession = Depends(get_db)
) -> dict:
    """Stop watching some universes (or all, with none named) before they time out."""
    from app.domains.sync.schemas import LIGHTING_MONITOR_MIN_PROTOCOL
    from app.domains.sync.ws import publish_utility_event

    utility = await _linked_utility(
        db, job_id, body.utility_id, LIGHTING_MONITOR_MIN_PROTOCOL, "live DMX monitor"
    )
    universes = list(body.universes)
    if body.watcher:
        universes = await _drop_watcher(utility.id, body.watcher, universes)
        if not universes:
            # every universe this view watched is still watched by another view: Link keeps them
            return {"ok": True, "universes": []}
    await publish_utility_event(
        utility.id,
        {
            "type": "lighting.monitor",
            "utility_only": True,
            "payload": {"action": "stop", "universes": [{"universe": u} for u in universes]},
        },
    )
    return {"ok": True, "universes": universes}


async def _watchers(utility_id) -> dict[str, dict[str, float]]:
    from app.domains.audio.ws import realtime_bus

    raw = await realtime_bus.cache_get(network.monitor_watchers_key(utility_id))
    try:
        value = json.loads(raw) if raw else {}
    except ValueError:
        value = {}
    now = time.time()
    # forget watchers whose watch has run out (Link has forgotten them too)
    return {
        u: live
        for u, by in (value.items() if isinstance(value, dict) else [])
        if isinstance(by, dict) and (live := {w: t for w, t in by.items() if t > now})
    }


async def _save_watchers(utility_id, value: dict) -> None:
    from app.domains.audio.ws import realtime_bus

    key = network.monitor_watchers_key(utility_id)
    if value:
        await realtime_bus.cache_set(key, json.dumps(value), 120)
    else:
        await realtime_bus.cache_delete(key)


async def _note_watcher(utility_id, watcher: str, universes: list[int], seconds: int) -> None:
    value = await _watchers(utility_id)
    until = time.time() + seconds
    for u in universes:
        value.setdefault(str(u), {})[watcher] = until
    await _save_watchers(utility_id, value)


async def _drop_watcher(utility_id, watcher: str, universes: list[int]) -> list[int]:
    """Forget this watcher on ``universes`` (all of its own when none are named) and return the
    ones that nobody else watches, which are the ones Link may stop."""
    value = await _watchers(utility_id)
    named = [str(u) for u in universes] or [u for u, by in value.items() if watcher in by]
    free = []
    for u in named:
        by = value.get(u, {})
        by.pop(watcher, None)
        if by:
            value[u] = by
        else:
            value.pop(u, None)
            free.append(int(u))
    await _save_watchers(utility_id, value)
    return sorted(free)
