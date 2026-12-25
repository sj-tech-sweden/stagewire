"""Simple looks for the job's 3D view, shared with everyone on the job.

A look lights the rig in the 3D view without a desk or a Link: a colour, level, position and effect
per kind of fixture (web/src/utils/simpleLooks.js draws it). Nothing is sent to real fixtures
(sending looks to the rig, #396, was closed as not planned). Editors save and delete; everyone on
the job sees them (``lighting.look.upsert`` / ``lighting.look.delete`` in the job room,
AGENTS.md section 11). The client picks the id (a UUID), so a save is one idempotent PUT.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio import service as audio_service
from app.domains.audio.ws import publish_job_event
from app.domains.auth.deps import get_current_user, require_editor
from app.domains.lighting.models import LightingLook

router = APIRouter(tags=["lighting"], dependencies=[Depends(get_current_user)])

MAX_LOOKS = 100


class GroupLook(BaseModel):
    """What one kind of fixture shows in a look (simpleLooks.js GroupLook)."""

    model_config = ConfigDict(extra="ignore")

    colour: str = Field("#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    level: float = Field(1, ge=0, le=1)
    position: Literal["straight", "front", "cross", "fan", "point"] = "front"
    point: list[float] | None = Field(None, min_length=3, max_length=3)
    effect: Literal["none", "rainbow", "chase", "sweep"] = "none"
    strobe: bool = False
    gobo: int = Field(0, ge=0, le=64)


class LookData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    groups: dict[Literal["par", "moving_head", "bar", "strobe"], GroupLook | None] = Field(
        default_factory=dict
    )
    # device id -> the spot (world metres) that head is aimed at in this look
    focus: dict[uuid.UUID, list[float]] = Field(default_factory=dict, max_length=512)


class LookBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    position: int | None = Field(None, ge=0, le=10000)
    data: LookData


class LookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    position: int
    data: dict
    updated_by: str
    updated_at: datetime


def _out(row: LightingLook) -> dict:
    return LookOut.model_validate(row).model_dump(mode="json")


def _user_name(user) -> str:
    return (getattr(user, "full_name", "") or getattr(user, "email", "") or "").strip()


async def _job(db: AsyncSession, job_id: uuid.UUID) -> None:
    if await audio_service.get_job(db, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")


@router.get("/jobs/{job_id}/lighting/looks", response_model=list[LookOut])
async def list_looks(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _job(db, job_id)
    rows = await db.scalars(
        select(LightingLook)
        .where(LightingLook.job_id == job_id)
        .order_by(LightingLook.position, LightingLook.name)
    )
    return [_out(r) for r in rows.all()]


@router.put("/jobs/{job_id}/lighting/looks/{look_id}", response_model=LookOut)
async def save_look(
    job_id: uuid.UUID,
    look_id: uuid.UUID,
    body: LookBody,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_editor),
) -> dict:
    """Save a look (new or changed). A look with the same name is replaced, as saving over it."""
    await _job(db, job_id)
    row = await db.get(LightingLook, look_id)
    if row is not None and row.job_id != job_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Look not found")
    name = body.name.strip()
    same_name = await db.scalar(
        select(LightingLook).where(
            LightingLook.job_id == job_id, LightingLook.name == name, LightingLook.id != look_id
        )
    )
    replaced = None
    if same_name is not None:
        replaced = same_name.id
        await db.delete(same_name)
    if row is None:
        count = await db.scalar(
            select(func.count()).select_from(LightingLook).where(LightingLook.job_id == job_id)
        )
        if count - (1 if replaced else 0) >= MAX_LOOKS:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"A job keeps at most {MAX_LOOKS} looks"
            )
        top = await db.scalar(
            select(func.max(LightingLook.position)).where(LightingLook.job_id == job_id)
        )
        row = LightingLook(id=look_id, job_id=job_id, position=(top or 0) + 1)
        db.add(row)
    row.name = name
    if body.position is not None:
        row.position = body.position
    row.data = body.data.model_dump(mode="json")
    row.updated_by = _user_name(user)
    row.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(row)
    if replaced is not None:
        await publish_job_event(job_id, "lighting.look.delete", {"id": str(replaced)})
    out = _out(row)
    await publish_job_event(job_id, "lighting.look.upsert", out)
    return out


@router.delete("/jobs/{job_id}/lighting/looks/{look_id}", status_code=204)
async def delete_look(
    job_id: uuid.UUID,
    look_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_editor),
) -> Response:
    await _job(db, job_id)
    row = await db.get(LightingLook, look_id)
    if row is not None and row.job_id == job_id:
        await db.delete(row)
        await db.commit()
        await publish_job_event(job_id, "lighting.look.delete", {"id": str(look_id)})
    return Response(status_code=204)
