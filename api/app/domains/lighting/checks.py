"""The lamp check (#398): walk the rig and mark each fixture OK or faulty, with a note.

Works without Link. Editors mark, everyone on the job sees it (``lighting.check.upsert`` /
``lighting.check.delete`` / ``lighting.check.reset`` in the job room, AGENTS.md section 11).

A faulty unit can be sent to Stockwire as a defect report, so the rental side sees it and not only
the show crew. Only a fixture linked to its Stockwire unit (``stockwire_device_id`` on its graph
node, set by "Link to Stockwire unit") can be sent: a fault is never guessed onto a unit. Sending
is an explicit editor action, once per check.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio import service as audio_service
from app.domains.audio.ws import publish_job_event
from app.domains.auth.deps import get_current_user, require_editor
from app.domains.graph import fixtures_native
from app.domains.lighting.models import LightingFixtureCheck

router = APIRouter(tags=["lighting"], dependencies=[Depends(get_current_user)])


class CheckBody(BaseModel):
    status: Literal["ok", "faulty"]
    note: str = Field(default="", max_length=2000)


class CheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fixture_id: uuid.UUID
    status: str
    note: str
    checked_by: str
    checked_at: datetime
    stockwire_defect_id: str | None = None
    stockwire_sent_by: str = ""
    stockwire_sent_at: datetime | None = None


def _out(row: LightingFixtureCheck) -> dict:
    return CheckOut.model_validate(row).model_dump(mode="json")


def _user_name(user) -> str:
    return (getattr(user, "full_name", "") or getattr(user, "email", "") or "").strip()


async def _job(db: AsyncSession, job_id: uuid.UUID):
    job = await audio_service.get_job(db, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")
    return job


async def _row(db: AsyncSession, job_id: uuid.UUID, fixture_id: uuid.UUID):
    return await db.scalar(
        select(LightingFixtureCheck).where(
            LightingFixtureCheck.job_id == job_id, LightingFixtureCheck.fixture_id == fixture_id
        )
    )


@router.get("/jobs/{job_id}/lighting/checks", response_model=list[CheckOut])
async def list_checks(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    """The job's lamp check, for fixtures still in the job (a removed fixture's row is left out)."""
    await _job(db, job_id)
    hosts = await fixtures_native.host_nodes(db, job_id)
    rows = (
        await db.scalars(select(LightingFixtureCheck).where(LightingFixtureCheck.job_id == job_id))
    ).all()
    return [_out(r) for r in rows if r.fixture_id in hosts]


@router.put("/jobs/{job_id}/lighting/checks/{fixture_id}", response_model=CheckOut)
async def set_check(
    job_id: uuid.UUID,
    fixture_id: uuid.UUID,
    body: CheckBody,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_editor),
) -> dict:
    """Mark a fixture OK or faulty. A report already sent to Stockwire stays recorded."""
    await _job(db, job_id)
    if fixture_id not in await fixtures_native.host_nodes(db, job_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fixture not found")
    row = await _row(db, job_id, fixture_id)
    if row is None:
        row = LightingFixtureCheck(job_id=job_id, fixture_id=fixture_id)
        db.add(row)
    row.status = body.status
    row.note = body.note.strip()
    row.checked_by = _user_name(user)
    row.checked_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(row)
    out = _out(row)
    await publish_job_event(job_id, "lighting.check.upsert", out)
    return out


@router.delete("/jobs/{job_id}/lighting/checks/{fixture_id}", status_code=204)
async def clear_check(
    job_id: uuid.UUID,
    fixture_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_editor),
) -> Response:
    """Take one fixture back to unchecked."""
    await _job(db, job_id)
    row = await _row(db, job_id, fixture_id)
    if row is not None:
        await db.delete(row)
        await db.commit()
        await publish_job_event(job_id, "lighting.check.delete", {"fixture_id": str(fixture_id)})
    return Response(status_code=204)


@router.delete("/jobs/{job_id}/lighting/checks", status_code=204)
async def reset_checks(
    job_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_editor),
) -> Response:
    """Start the lamp check over (reports already in Stockwire stay there)."""
    await _job(db, job_id)
    await db.execute(delete(LightingFixtureCheck).where(LightingFixtureCheck.job_id == job_id))
    await db.commit()
    await publish_job_event(job_id, "lighting.check.reset", {})
    return Response(status_code=204)


def _label(host) -> str:
    a = host.attributes or {}
    parts = [
        a.get("fixture_type") or host.name or "Fixture",
        a.get("location") or a.get("purpose") or "",
    ]
    universe, address = a.get("universe"), a.get("dmx_address")
    if isinstance(universe, int) and isinstance(address, int):
        parts.append(f"({universe}/{address})")
    return " ".join(p for p in parts if p)


@router.post("/jobs/{job_id}/lighting/checks/{fixture_id}/stockwire", response_model=CheckOut)
async def send_to_stockwire(
    job_id: uuid.UUID,
    fixture_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_editor),
) -> dict:
    """Send a faulty fixture to Stockwire as a defect report on the unit it is linked to."""
    from app.domains.stockwire.client import StockwireClient
    from app.domains.stockwire.config import load_integration_config

    job = await _job(db, job_id)
    host = (await fixtures_native.host_nodes(db, job_id)).get(fixture_id)
    row = await _row(db, job_id, fixture_id)
    if host is None or row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fixture not found")
    if row.status != "faulty":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Only a faulty fixture is sent to Stockwire"
        )
    if row.stockwire_defect_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already sent to Stockwire")
    unit = (host.stockwire_device_id or "").strip()
    if not unit.isdigit():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Link this fixture to its Stockwire unit first",
        )
    cfg = await load_integration_config(db)
    if not cfg.get("enabled"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The Stockwire integration is off"
        )
    by = _user_name(user)
    label = _label(host)
    description = "\n\n".join(
        p
        for p in (
            row.note,
            f"Reported from the lamp check in Stagewire job “{job.title}” by {by or 'unknown'}.",
        )
        if p
    )
    client = StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])
    try:
        report = await client.create_defect_report(
            {
                "device_id": int(unit),
                "title": f"Faulty: {label}"[:255],
                "description": description,
                "severity": "medium",
            }
        )
    except Exception as exc:  # network or rental refusal: tell the user, keep the check as is
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Stockwire refused: {exc}") from exc
    row.stockwire_defect_id = str(report.get("id") or "") or "sent"
    row.stockwire_sent_by = by
    row.stockwire_sent_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(row)
    out = _out(row)
    await publish_job_event(job_id, "lighting.check.upsert", out)
    return out
