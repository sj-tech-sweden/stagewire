"""HTTP control surface for the video side of Stagewire Link.

All endpoints require a logged-in user. Utility-targeted messages are marked
``utility_only`` so the sync socket's UI observers never receive stream keys.
"""

import time
import uuid
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio.models import ProductionJob
from app.domains.audio.ws import publish_job_event
from app.domains.auth.deps import get_current_user, require_editor
from app.domains.sync import service as sync_service
from app.domains.sync.ws import publish_utility_event
from app.domains.video import sync_service as video_service
from app.domains.video.sync_schemas import (
    DiscoveryRequest,
    VideoAssignmentCreate,
    VideoAssignmentOut,
    VideoProposalOut,
    VideoTelemetryOut,
)

router = APIRouter(
    prefix="/sync/video", tags=["video", "sync"], dependencies=[Depends(get_current_user)]
)


def _assignment_out(assignment) -> VideoAssignmentOut:
    return VideoAssignmentOut.model_validate(assignment).model_copy(
        update={"device_count": len((assignment.last_snapshot or {}).get("devices", []))}
    )


@router.post(
    "/assignments", response_model=VideoAssignmentOut, dependencies=[Depends(require_editor)]
)
async def push_video_assignment(
    payload: VideoAssignmentCreate, db: AsyncSession = Depends(get_db)
) -> VideoAssignmentOut:
    if await sync_service.get_utility(db, payload.utility_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    if await db.get(ProductionJob, payload.job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")

    assignment = await video_service.find_assignment(db, payload.utility_id, payload.job_id)
    if assignment is None:
        assignment = video_service.VideoSyncAssignment(
            utility_id=payload.utility_id, job_id=payload.job_id
        )
        db.add(assignment)
        await db.flush()
    snapshot = await video_service.build_snapshot(
        db, job_id=payload.job_id, assignment_id=assignment.id, revision=time.time_ns()
    )
    await video_service.mark_pushed(db, assignment, snapshot)
    await publish_utility_event(
        payload.utility_id,
        {
            "type": "video.assignment",
            "utility_only": True,
            "payload": {
                "assignment_id": str(assignment.id),
                "job_id": str(payload.job_id),
                "snapshot": snapshot.model_dump(mode="json"),
            },
        },
    )
    # A push creates the "this Link serves this job" relationship, so hand it the job's planned
    # FreeShow endpoints at once (issue #195). Otherwise readiness would not start until the next
    # connect or sync.refresh. The bindings are pure planning metadata — no secrets — but are kept
    # utility_only like the video snapshot they accompany.
    from sqlalchemy import select

    from app.domains.graph.models import GraphDevice
    from app.domains.sync.ws import _freeshow_bindings

    devices = list(
        (
            await db.scalars(
                select(GraphDevice).where(
                    GraphDevice.job_id == payload.job_id, GraphDevice.domain == "video"
                )
            )
        ).all()
    )
    bindings = _freeshow_bindings(devices)
    if bindings:
        await publish_utility_event(
            payload.utility_id,
            {
                "type": "freeshow.assignment",
                "utility_only": True,
                "payload": {"job_id": str(payload.job_id), "bindings": bindings},
            },
        )
    return _assignment_out(assignment)


@router.get("/assignments", response_model=list[VideoAssignmentOut])
async def list_video_assignments(
    utility_id: UUID | None = Query(None),
    job_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[VideoAssignmentOut]:
    return [
        _assignment_out(row)
        for row in await video_service.list_assignments(db, utility_id=utility_id, job_id=job_id)
    ]


@router.delete(
    "/assignments/{assignment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_editor)],
)
async def unassign_video(assignment_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    assignment = await video_service.get_assignment(db, assignment_id)
    if assignment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Video sync assignment not found")
    utility_id = assignment.utility_id
    job_id = assignment.job_id
    await video_service.delete_assignment(db, assignment)
    await publish_utility_event(
        utility_id,
        {
            "type": "video.unassign",
            "payload": {"assignment_id": str(assignment_id), "job_id": str(job_id)},
        },
    )


@router.get("/telemetry", response_model=list[VideoTelemetryOut])
async def list_video_telemetry(
    job_id: UUID | None = Query(None),
    utility_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[VideoTelemetryOut]:
    rows = await video_service.list_telemetry(db, job_id=job_id, utility_id=utility_id)
    return [
        VideoTelemetryOut(
            identifier=row.identifier,
            device_id=row.device_id,
            payload=row.payload,
            observed_at=row.observed_at,
            received_at=row.received_at,
        )
        for row in rows
    ]


@router.get("/proposals", response_model=list[VideoProposalOut])
async def list_video_proposals(
    job_id: UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> list[VideoProposalOut]:
    return [
        VideoProposalOut.model_validate(row)
        for row in await video_service.list_proposals(db, job_id=job_id, status=status_filter)
    ]


async def _resolve(assignment_id: UUID, approve: bool, db: AsyncSession) -> VideoProposalOut:
    proposal = await db.get(video_service.VideoSyncProposal, assignment_id)
    if proposal is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Video sync proposal not found")
    try:
        updated = await video_service.resolve_proposal(
            db, proposal, proposal.utility_id, approve=approve
        )
    except (LookupError, ValueError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    event = {
        "type": "video.sync.proposal",
        "payload": video_service.proposal_fingerprint(updated),
    }
    await publish_job_event(proposal.job_id, event["type"], event["payload"])
    # The sync-utilities page observes this socket, so it can show the prompt
    # live without polling; the fingerprint has no secret material.
    await publish_utility_event(proposal.utility_id, event)
    return VideoProposalOut.model_validate(updated)


@router.post(
    "/proposals/{proposal_id}/approve",
    response_model=VideoProposalOut,
    dependencies=[Depends(require_editor)],
)
async def approve_video_proposal(
    proposal_id: UUID, db: AsyncSession = Depends(get_db)
) -> VideoProposalOut:
    return await _resolve(proposal_id, True, db)


@router.post(
    "/proposals/{proposal_id}/reject",
    response_model=VideoProposalOut,
    dependencies=[Depends(require_editor)],
)
async def reject_video_proposal(
    proposal_id: UUID, db: AsyncSession = Depends(get_db)
) -> VideoProposalOut:
    return await _resolve(proposal_id, False, db)


@router.post("/discover", dependencies=[Depends(require_editor)])
async def request_video_discovery(
    payload: DiscoveryRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    """Ask a connected Link utility to discover devices directly on its LAN."""
    if await sync_service.get_utility(db, payload.utility_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sync utility not found")
    request_id = str(uuid.uuid4())
    await publish_utility_event(
        payload.utility_id,
        {
            "type": "video.discover",
            "utility_only": True,
            "payload": {"request_id": request_id, "kind": payload.kind},
        },
    )
    return {"request_id": request_id, "kind": payload.kind}


@router.get("/discovery")
async def list_video_discovery(
    utility_id: UUID = Query(...),
    kind: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await video_service.list_discovery_results(db, utility_id, kind)
