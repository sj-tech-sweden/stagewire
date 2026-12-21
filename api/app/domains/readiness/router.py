"""``/jobs/{job_id}/readiness``: the "Ready for show" page (issue #379).

Reading is open to every signed-in user, viewers included. The only write is acknowledging a
warning ("known, fine for this show"), which is editor-only like every write (``get_current_user``
refuses viewers), refused for blockers and for findings the job does not have right now, and
broadcast as ``readiness.ack`` so every open page updates (AGENTS.md section 11).
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio.models import ProductionJob
from app.domains.audio.ws import publish_job_event
from app.domains.auth.deps import get_current_user
from app.domains.auth.models import User
from app.domains.readiness import service
from app.domains.readiness.models import ReadinessAck
from app.domains.readiness.schemas import AckWrite, ReadinessRead

router = APIRouter(
    prefix="/jobs/{job_id}/readiness",
    tags=["readiness"],
    dependencies=[Depends(get_current_user)],
)


async def _job(db: AsyncSession, job_id: UUID) -> ProductionJob:
    job = await db.get(ProductionJob, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job


def _display_name(user: User) -> str:
    full = (user.full_name or f"{user.first_name} {user.last_name}").strip()
    return full or user.email


@router.get("", response_model=ReadinessRead)
async def get_readiness(job_id: UUID, db: AsyncSession = Depends(get_db)) -> ReadinessRead:
    await _job(db, job_id)
    return await service.readiness(db, job_id)


@router.post("/acks", response_model=ReadinessRead)
async def acknowledge(
    job_id: UUID,
    body: AckWrite,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ReadinessRead:
    await _job(db, job_id)
    current = await service.readiness(db, job_id)
    finding = next((f for f in current.findings if f.key == body.key), None)
    if finding is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The job has no such finding now")
    if finding.severity != "warning":
        raise HTTPException(status.HTTP_409_CONFLICT, "A blocker cannot be acknowledged")
    exists = await db.scalar(
        select(ReadinessAck).where(ReadinessAck.job_id == job_id, ReadinessAck.key == body.key)
    )
    if exists is None:
        db.add(ReadinessAck(job_id=job_id, key=body.key, acknowledged_by=_display_name(user)))
        await db.commit()
    await publish_job_event(job_id, "readiness.ack", {"key": body.key, "acknowledged": True})
    return await service.readiness(db, job_id)


@router.delete("/acks", response_model=ReadinessRead)
async def unacknowledge(
    job_id: UUID,
    key: str = Query(min_length=1, max_length=255),
    db: AsyncSession = Depends(get_db),
) -> ReadinessRead:
    await _job(db, job_id)
    await db.execute(
        delete(ReadinessAck).where(ReadinessAck.job_id == job_id, ReadinessAck.key == key)
    )
    await db.commit()
    await publish_job_event(job_id, "readiness.ack", {"key": key, "acknowledged": False})
    return await service.readiness(db, job_id)
