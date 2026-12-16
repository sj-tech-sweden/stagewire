"""HTTP surface for registering utilities and pushing channel lists to them."""

import time
import uuid
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio.models import ProductionJob
from app.domains.auth.deps import get_current_user, require_editor, viewer_allowed
from app.domains.graph import audio_native
from app.domains.sync import presence, service
from app.domains.sync.schemas import (
    AssignmentStaleness,
    DriftFix,
    SyncAssignmentCreate,
    SyncAssignmentOut,
    SyncAssignmentUpdate,
    SyncUtilityCreate,
    SyncUtilityCreated,
    SyncUtilityOut,
    SyncUtilitySettingsUpdate,
    SyncUtilityUpdate,
    UtilityTokenOut,
    link_can_report_drift,
    link_can_restart,
)
from app.domains.sync.ws import publish_utility_event

router = APIRouter(prefix="/sync", tags=["sync"], dependencies=[Depends(get_current_user)])


def _utility_out(utility, connected: bool) -> SyncUtilityOut:
    return SyncUtilityOut.model_validate(utility).model_copy(
        update={
            "connected": connected,
            "has_api_password": bool(utility.ms_api_password_enc),
            "video_has_token": bool((utility.settings or {}).get("video_token_enc")),
        }
    )


@router.post(
    "/utilities",
    response_model=SyncUtilityCreated,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_editor)],
)
async def register_utility(
    payload: SyncUtilityCreate,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
) -> SyncUtilityCreated:
    utility, raw = await service.create_utility(db, name=payload.name, created_by_user_id=user.id)
    base = _utility_out(utility, False).model_dump()
    return SyncUtilityCreated(**base, token=raw)


@router.get("/utilities", response_model=list[SyncUtilityOut])
async def list_utilities(db: AsyncSession = Depends(get_db)) -> list[SyncUtilityOut]:
    utilities = await service.list_utilities(db)
    online = await presence.connected_ids(u.id for u in utilities)
    return [_utility_out(utility, str(utility.id) in online) for utility in utilities]


@router.patch(
    "/utilities/{utility_id}", response_model=SyncUtilityOut, dependencies=[Depends(require_editor)]
)
async def update_utility(
    utility_id: UUID, payload: SyncUtilityUpdate, db: AsyncSession = Depends(get_db)
) -> SyncUtilityOut:
    utility = await service.get_utility(db, utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    updated = await service.update_utility(db, utility, payload)
    return _utility_out(updated, await presence.is_connected(updated.id))


@router.delete(
    "/utilities/{utility_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_editor)],
)
async def revoke_utility(utility_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    utility = await service.get_utility(db, utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    await service.revoke_utility(db, utility)
    # Tell any live socket to stop; its token will be rejected on reconnect.
    await publish_utility_event(
        utility_id, {"type": "sync.revoked", "payload": {"utility_id": str(utility_id)}}
    )


@router.patch(
    "/utilities/{utility_id}/settings",
    response_model=SyncUtilityOut,
    dependencies=[Depends(require_editor)],
)
async def update_utility_settings(
    utility_id: UUID,
    payload: SyncUtilitySettingsUpdate,
    db: AsyncSession = Depends(get_db),
) -> SyncUtilityOut:
    utility = await service.get_utility(db, utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    updated = await service.update_settings(
        db,
        utility,
        ms_base_url=payload.ms_base_url,
        ms_api_user=payload.ms_api_user,
        ms_api_password=payload.ms_api_password,
        extra=payload.extra,
        domains=payload.domains,
        video_base_url=payload.video_base_url,
        video_token=payload.video_token,
        ontime_base_url=payload.ontime_base_url,
    )
    await publish_utility_event(
        utility_id,
        {
            "type": "sync.settings",
            "utility_only": True,
            "payload": service.settings_payload(updated),
        },
    )
    return _utility_out(updated, await presence.is_connected(updated.id))


@router.post("/utilities/{utility_id}/clear-stale", dependencies=[Depends(require_editor)])
async def clear_stale_labels(utility_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Ask a connected utility to clear console names it does not currently own.

    Explicit, one-shot action: Mixing Station itself has no undo for labels.
    """
    utility = await service.get_utility(db, utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    await publish_utility_event(
        utility_id,
        {"type": "sync.clear_stale", "payload": {"utility_id": str(utility_id)}},
    )
    return {"queued": True}


async def _drift_link(db: AsyncSession, utility_id: UUID):
    """The utility, if it is connected and new enough for the drift messages; else 404 / 409."""
    utility = await service.get_utility(db, utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    if not await presence.is_connected(utility.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "The utility is not connected")
    if not link_can_report_drift(utility.capabilities):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This Link is too old to check the console; update it"
        )
    return utility


@router.post("/utilities/{utility_id}/drift")
@viewer_allowed
async def request_drift(utility_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Ask a connected Link where its console differs from its assigned list (issue #345).

    Read only, and one-shot: Link reads names, 48V and patch once and answers with
    ``sync.drift.result``, which reaches the Sync utilities page on its observer socket tagged
    with the returned ``request_id``. Nothing is fixed: that stays the explicit "Send".
    """
    await _drift_link(db, utility_id)
    request_id = uuid.uuid4().hex
    await publish_utility_event(
        utility_id,
        {"type": "sync.drift.request", "utility_only": True, "payload": {"request_id": request_id}},
    )
    return {"request_id": request_id}


@router.post("/utilities/{utility_id}/drift/fix", dependencies=[Depends(require_editor)])
async def fix_drift(
    utility_id: UUID, payload: DriftFix, db: AsyncSession = Depends(get_db)
) -> dict:
    """Write one drift row to the console as Stagewire has it (issue #345).

    The other direction ("use the console") is a normal channel edit from the page, so it goes
    through the channel's own endpoint, revision check and realtime events. Link answers with
    ``sync.drift.fixed`` (tagged with the returned ``request_id``) on the observer socket.
    """
    utility = await _drift_link(db, utility_id)
    request_id = uuid.uuid4().hex
    await publish_utility_event(
        utility.id,
        {
            "type": "sync.drift.fix",
            "utility_only": True,
            "payload": {"request_id": request_id, **payload.model_dump()},
        },
    )
    return {"request_id": request_id}


@router.post("/utilities/{utility_id}/restart", dependencies=[Depends(require_editor)])
async def restart_utility(utility_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Ask a connected Link to restart itself (it starts a fresh copy and exits).

    Needed after changing connection details that Link only reads at start-up. Refused with 409
    when there is nobody to restart: an offline utility would silently drop the message, and a
    Link older than protocol 7 would receive it and ignore it, so the user would wait for nothing.
    """
    utility = await service.get_utility(db, utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    if not await presence.is_connected(utility.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "The utility is not connected")
    if not link_can_restart(utility.capabilities):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This Link is too old to restart remotely; restart it by hand and update it",
        )
    await publish_utility_event(
        utility_id, {"type": "sync.restart", "payload": {"utility_id": str(utility_id)}}
    )
    return {"queued": True}


@router.post(
    "/utilities/{utility_id}/token",
    response_model=UtilityTokenOut,
    dependencies=[Depends(require_editor)],
)
async def regenerate_token(utility_id: UUID, db: AsyncSession = Depends(get_db)) -> UtilityTokenOut:
    utility = await service.get_utility(db, utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    return UtilityTokenOut(token=await service.regenerate_token(db, utility))


@router.post(
    "/assignments", response_model=SyncAssignmentOut, dependencies=[Depends(require_editor)]
)
async def push_assignment(
    payload: SyncAssignmentCreate, db: AsyncSession = Depends(get_db)
) -> SyncAssignmentOut:
    utility = await service.get_utility(db, payload.utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    if await db.get(ProductionJob, payload.job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")
    # Same lookup the console export uses: list_id is the public id of a graph-native
    # channel-list node (an imported list keeps its legacy id as the public id).
    if await audio_native.find_node(db, audio_native.LIST, payload.list_id, payload.job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")

    snapshot = await service.build_snapshot(
        db, job_id=payload.job_id, list_id=payload.list_id, revision=time.time_ns()
    )
    if snapshot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")

    # One sound list per Link: it holds a single list, so an earlier list on this utility is
    # unassigned first. Otherwise a reconnect replays both and the later one wins.
    for other in await service.list_assignments(db, utility_id=payload.utility_id):
        if other.job_id == payload.job_id and other.list_id == payload.list_id:
            continue
        other_id, other_job = str(other.id), str(other.job_id)
        await service.delete_assignment(db, other)
        await publish_utility_event(
            payload.utility_id,
            {
                "type": "sync.unassign",
                "payload": {"assignment_id": other_id, "job_id": other_job},
            },
        )

    # What this send covers, so later edits can be compared against it (see service.scope_digests).
    scopes = service.scope_digests(snapshot, utility.settings)
    assignment = await service.find_assignment(
        db, payload.utility_id, payload.job_id, payload.list_id
    )
    if assignment is None:
        assignment = await service.create_assignment(
            db,
            utility_id=payload.utility_id,
            job_id=payload.job_id,
            list_id=payload.list_id,
            scopes=scopes,
        )
    else:
        await service.mark_pushed(db, assignment, scopes)

    await publish_utility_event(
        payload.utility_id,
        {
            "type": "sync.assignment",
            "payload": {
                "assignment_id": str(assignment.id),
                "job_id": str(payload.job_id),
                "list_id": str(payload.list_id),
                "snapshot": snapshot.model_dump(mode="json"),
            },
        },
    )
    return SyncAssignmentOut.model_validate(assignment)


@router.get("/assignments", response_model=list[SyncAssignmentOut])
async def list_assignments(
    utility_id: UUID | None = Query(None),
    job_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[SyncAssignmentOut]:
    rows = await service.list_assignments(db, utility_id=utility_id, job_id=job_id)
    return [SyncAssignmentOut.model_validate(row) for row in rows]


@router.patch(
    "/assignments/{assignment_id}",
    response_model=SyncAssignmentOut,
    dependencies=[Depends(require_editor)],
)
async def update_assignment(
    assignment_id: UUID, payload: SyncAssignmentUpdate, db: AsyncSession = Depends(get_db)
) -> SyncAssignmentOut:
    """Change a pushed list's options without sending the list again (issue #343).

    Other open tabs of the job hear ``sync.assignment.update``. Switching mixer data off also tells
    the Link to stop at once rather than when its last demand runs out.
    """
    from app.domains.audio.ws import publish_job_event

    assignment = await service.get_assignment(db, assignment_id)
    if assignment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignment not found")
    assignment.mixer_without_plan = payload.mixer_without_plan
    await db.commit()
    await db.refresh(assignment)
    out = SyncAssignmentOut.model_validate(assignment)
    await publish_job_event(assignment.job_id, "sync.assignment.update", out)
    from app.domains.display import linecheck
    from app.domains.display import live as display_live

    if assignment.mixer_without_plan:
        # Screens with a mixer widget that are on now need not wait for their next heartbeat.
        await display_live.demand_job_mixer(db, assignment.job_id)
    elif not (await linecheck.state(assignment.job_id, assignment.list_id))["running"]:
        # Link keeps one demand per list, so this would also end a running line check's 2-hour
        # demand: while a check runs, leave it be (the check's end stops the Link).
        await publish_utility_event(
            assignment.utility_id,
            {
                "type": "mixer.demand",
                "utility_only": True,
                "payload": {
                    "job_id": str(assignment.job_id),
                    "list_id": str(assignment.list_id),
                    "want": False,
                },
            },
        )
    return out


@router.get("/assignments/stale", response_model=list[AssignmentStaleness])
async def stale_assignments(
    job_id: UUID = Query(...), db: AsyncSession = Depends(get_db)
) -> list[AssignmentStaleness]:
    """Which pushed lists of a job have changed since the last send, per kind of change.

    Derived on demand (nothing is stored per edit), so it is right whoever made the change and
    whether or not anyone had the page open. Only utilities that serve audio are reported, and
    only for the scopes they are set up to write: a patch change is not "unsent" for a utility
    with soft patch off, because pressing Send would not move it to the console anyway.
    """
    result: list[AssignmentStaleness] = []
    for assignment in await service.list_assignments(db, job_id=job_id):
        utility = await service.get_utility(db, assignment.utility_id)
        if utility is None or not service.mixing_station_active(utility):
            continue
        snapshot = await service.build_snapshot(
            db, job_id=assignment.job_id, list_id=assignment.list_id, revision=0
        )
        if snapshot is None:
            continue
        current = service.scope_digests(snapshot, utility.settings)
        result.append(
            AssignmentStaleness(
                assignment_id=assignment.id,
                utility_id=assignment.utility_id,
                list_id=assignment.list_id,
                changed=service.changed_scopes(assignment.pushed_scopes, current),
            )
        )
    return result


@router.delete(
    "/assignments/{assignment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_editor)],
)
async def unassign(assignment_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    assignment = await service.get_assignment(db, assignment_id)
    if assignment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignment not found")
    utility_id = assignment.utility_id
    job_id = assignment.job_id
    await service.delete_assignment(db, assignment)
    await publish_utility_event(
        utility_id,
        {
            "type": "sync.unassign",
            "payload": {
                "assignment_id": str(assignment_id),
                "job_id": str(job_id),
            },
        },
    )
