"""DMX recordings for the 3D view: what the Link heard, played back there without a desk.

The web app records the live monitor's frames while live light is on (the levels it already
receives; Link is not asked for anything new) and saves them here, so the rig can be shown lit
later, or on another laptop, with no console or Link running. Nothing is sent to real fixtures.

Frames are ``[t_ms, universe, data]``: ``data`` is all 512 levels for a universe's first frame and
``[[channel, value], ...]`` changes after that (channel 1-based). Stored gzip'd. Editors save and
delete; everyone on the job sees the list (``lighting.recording.upsert`` / ``.delete``).
"""

import gzip
import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.core.body_limit import large_body
from app.core.db import get_db
from app.domains.audio import service as audio_service
from app.domains.audio.ws import publish_job_event
from app.domains.auth.deps import get_current_user, require_editor
from app.domains.lighting.models import LightingRecording

router = APIRouter(tags=["lighting"], dependencies=[Depends(get_current_user)])

MAX_DURATION_MS = 15 * 60 * 1000
MAX_FRAMES = 200_000
MAX_STORED_BYTES = 8 * 1024 * 1024
MAX_RECORDINGS = 50
# The request body as sent (JSON, before gzip). The reverse proxy allows far more on /api (MVR
# imports), and the whole body is parsed before the frame limits are checked, so cap it here. A
# full-length recording of 16 busy universes is well under this.
MAX_BODY_BYTES = 64 * 1024 * 1024


TOO_LARGE = "The recording is too large; record a shorter one"


async def _recording_body(request: Request) -> "RecordingBody":
    """The body, read only up to MAX_BODY_BYTES, then checked. FastAPI would read and parse the
    whole body before any check of ours could run."""
    length = request.headers.get("content-length")
    if length is not None and length.isdigit() and int(length) > MAX_BODY_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, TOO_LARGE)
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, TOO_LARGE)
        chunks.append(chunk)
    try:
        return RecordingBody.model_validate_json(b"".join(chunks))
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False)) from exc


def _check_frame(frame) -> tuple[int, int]:
    if not isinstance(frame, list) or len(frame) != 3:
        raise ValueError("A frame is [t_ms, universe, levels or changes]")
    t, universe, data = frame
    if not isinstance(t, int) or not 0 <= t <= MAX_DURATION_MS:
        raise ValueError("A frame's time is whole milliseconds within the recording")
    if not isinstance(universe, int) or not 1 <= universe <= 63999:
        raise ValueError("A frame's universe is 1 to 63999")
    if not isinstance(data, list) or len(data) > 512:
        raise ValueError("A frame holds at most 512 levels or changes")
    for item in data:
        if isinstance(item, int):
            ok = 0 <= item <= 255
        else:
            ok = (
                isinstance(item, list)
                and len(item) == 2
                and isinstance(item[0], int)
                and isinstance(item[1], int)
                and 1 <= item[0] <= 512
                and 0 <= item[1] <= 255
            )
        if not ok:
            raise ValueError("Levels are 0 to 255, changes [channel 1-512, level 0-255]")
    return t, universe


class RecordingBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    frames: list = Field(..., min_length=1, max_length=MAX_FRAMES)

    @field_validator("frames")
    @classmethod
    def _frames(cls, frames: list) -> list:
        last = -1
        for frame in frames:
            t, _ = _check_frame(frame)
            if t < last:
                raise ValueError("Frames are in time order")
            last = t
        return frames


class RecordingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    duration_ms: int
    universes: list[int]
    frame_count: int
    size_bytes: int
    created_by: str
    created_at: datetime


def _out(row: LightingRecording) -> dict:
    return RecordingOut.model_validate(row).model_dump(mode="json")


def _user_name(user) -> str:
    return (getattr(user, "full_name", "") or getattr(user, "email", "") or "").strip()


async def _job(db: AsyncSession, job_id: uuid.UUID) -> None:
    if await audio_service.get_job(db, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")


@router.get("/jobs/{job_id}/lighting/recordings", response_model=list[RecordingOut])
async def list_recordings(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _job(db, job_id)
    rows = await db.scalars(
        select(LightingRecording)
        .where(LightingRecording.job_id == job_id)
        .order_by(LightingRecording.created_at.desc())
    )
    return [_out(r) for r in rows.all()]


@router.post("/jobs/{job_id}/lighting/recordings", response_model=RecordingOut, status_code=201)
@large_body
async def save_recording(
    job_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_editor),
) -> dict:
    body = await _recording_body(request)
    await _job(db, job_id)
    count = await db.scalar(
        select(func.count())
        .select_from(LightingRecording)
        .where(LightingRecording.job_id == job_id)
    )
    if count >= MAX_RECORDINGS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"A job keeps at most {MAX_RECORDINGS} recordings; delete one first",
        )
    data = gzip.compress(json.dumps(body.frames, separators=(",", ":")).encode(), 6)
    if len(data) > MAX_STORED_BYTES:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, "The recording is too large; record a shorter one"
        )
    row = LightingRecording(
        job_id=job_id,
        name=body.name.strip(),
        duration_ms=body.frames[-1][0],
        universes=sorted({f[1] for f in body.frames}),
        frame_count=len(body.frames),
        size_bytes=len(data),
        data=data,
        created_by=_user_name(user),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    out = _out(row)
    await publish_job_event(job_id, "lighting.recording.upsert", out)
    return out


@router.get("/jobs/{job_id}/lighting/recordings/{recording_id}")
async def get_recording(
    job_id: uuid.UUID, recording_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> dict:
    """The recording with its frames, for playback."""
    await _job(db, job_id)
    row = await db.scalar(
        select(LightingRecording)
        .options(undefer(LightingRecording.data))
        .where(LightingRecording.id == recording_id, LightingRecording.job_id == job_id)
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recording not found")
    return {**_out(row), "frames": json.loads(gzip.decompress(row.data))}


@router.delete("/jobs/{job_id}/lighting/recordings/{recording_id}", status_code=204)
async def delete_recording(
    job_id: uuid.UUID,
    recording_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_editor),
) -> Response:
    await _job(db, job_id)
    row = await db.get(LightingRecording, recording_id)
    if row is not None and row.job_id == job_id:
        await db.delete(row)
        await db.commit()
        await publish_job_event(job_id, "lighting.recording.delete", {"id": str(recording_id)})
    return Response(status_code=204)
