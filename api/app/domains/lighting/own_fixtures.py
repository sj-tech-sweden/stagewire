"""The company's own fixtures: ones that no library has, described once and used in every job.

Stagewire Console sends them here (its fixture editor), with every channel. A job or venue then
takes one into its own fixture library, where it is an ordinary type with modes, and 3D layouts
that the live light in the 3D view reads. That is a copy: correcting the fixture here changes
nothing in a job that is already planned until somebody takes it in again.

They belong to no job or venue, so changes go to the instance room
(``lighting.own_fixture.upsert`` / ``lighting.own_fixture.delete``, AGENTS.md section 11).
"""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio.ws import publish_instance_event
from app.domains.auth.deps import get_current_user, require_editor
from app.domains.graph.derive import DeriveEdgesRoute
from app.domains.lighting import router as lighting_router
from app.domains.lighting import schemas, service
from app.domains.lighting.models import OwnFixture

# DeriveEdgesRoute: taking a fixture into a job can change its fixtures, so it holds the job lock
router = APIRouter(
    tags=["lighting"], dependencies=[Depends(get_current_user)], route_class=DeriveEdgesRoute
)

MAX_FIXTURES = 2000
# A fixture with 512 channels in a handful of modes is well below this
MAX_CONSOLE_BYTES = 2_000_000


class OwnFixtureMode(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    footprint: int = Field(..., ge=1, le=512)
    visual: schemas.FixtureVisual = Field(default_factory=schemas.FixtureVisual)

    @model_validator(mode="after")
    def _channels_are_inside(self):
        channels = [*self.visual.channels, *(c for cell in self.visual.cells for c in cell)]
        if any(c.offset > self.footprint for c in channels):
            raise ValueError("A 3D view channel lies past the mode's channel count")
        return self


class OwnFixtureBody(BaseModel):
    manufacturer: str = Field("", max_length=255)
    name: str = Field(..., max_length=255)
    weight_kg: float | None = Field(None, gt=0)
    power_watts: float | None = Field(None, gt=0)
    modes: list[OwnFixtureMode] = Field(..., min_length=1, max_length=64)
    console: list[dict[str, Any]] = Field(default_factory=list, max_length=64)
    # Without it a fixture that is here already is not replaced (409), so the console can ask first
    replace: bool = False

    @field_validator("manufacturer", "name")
    @classmethod
    def _trimmed(cls, value: str) -> str:
        return " ".join(value.split())

    @model_validator(mode="after")
    def _makes_sense(self):
        if not self.name:
            raise ValueError("The fixture needs a name")
        names = [m.name.casefold() for m in self.modes]
        if len(names) != len(set(names)):
            raise ValueError("Two modes have the same name")
        if len(json.dumps(self.console)) > MAX_CONSOLE_BYTES:
            raise ValueError("The fixture is too big")
        return self


class OwnFixtureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    manufacturer: str
    name: str
    weight_kg: float | None
    power_watts: float | None
    modes: list[OwnFixtureMode]
    updated_by: str
    updated_at: datetime


class OwnFixtureForConsole(OwnFixtureOut):
    console: list[dict[str, Any]]


class OwnFixtureUse(BaseModel):
    id: uuid.UUID


def _key(manufacturer: str, name: str) -> str:
    return f"{manufacturer}\t{name}".casefold()[:512]


def _user_name(user) -> str:
    return (getattr(user, "full_name", "") or getattr(user, "email", "") or "").strip()


async def _get(db: AsyncSession, fixture_id: uuid.UUID) -> OwnFixture:
    row = await db.get(OwnFixture, fixture_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fixture not found")
    return row


@router.get("/lighting/own-fixtures", response_model=list[OwnFixtureOut])
async def list_own_fixtures(db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(OwnFixture).order_by(OwnFixture.key))
    return rows.all()


@router.get("/lighting/own-fixtures/console", response_model=list[OwnFixtureForConsole])
async def list_for_console(db: AsyncSession = Depends(get_db)):
    """The same with every channel as Stagewire Console describes it."""
    rows = await db.scalars(select(OwnFixture).order_by(OwnFixture.key))
    return rows.all()


@router.put("/lighting/own-fixtures", response_model=OwnFixtureOut)
async def save_own_fixture(
    body: OwnFixtureBody, db: AsyncSession = Depends(get_db), user=Depends(require_editor)
):
    """Add a fixture, or replace the one of the same maker and name when ``replace`` says so."""
    key = _key(body.manufacturer, body.name)
    taken = HTTPException(status.HTTP_409_CONFLICT, "This fixture is in Stagewire already")
    row = await db.scalar(select(OwnFixture).where(OwnFixture.key == key))
    if row is not None and not body.replace:
        raise taken
    if row is None:
        if (await db.scalar(select(func.count()).select_from(OwnFixture))) >= MAX_FIXTURES:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Stagewire keeps at most {MAX_FIXTURES} own fixtures",
            )
        row = OwnFixture(key=key)
        db.add(row)
    row.manufacturer = body.manufacturer
    row.name = body.name
    # The console may not know these, and somebody may have looked them up before
    row.weight_kg = body.weight_kg or row.weight_kg
    row.power_watts = body.power_watts or row.power_watts
    row.modes = [
        {
            "name": m.name,
            "footprint": m.footprint,
            "visual": service.checked_visual(m.visual.model_dump(exclude_none=True)),
        }
        for m in body.modes
    ]
    row.console = body.console
    row.updated_by = _user_name(user)
    row.updated_at = datetime.now(UTC)
    try:
        await db.commit()
    except IntegrityError as exc:  # two consoles sent the same new fixture at once
        await db.rollback()
        raise taken from exc
    await db.refresh(row)
    out = OwnFixtureOut.model_validate(row)
    await publish_instance_event("lighting.own_fixture.upsert", out)
    return out


@router.delete("/lighting/own-fixtures/{fixture_id}", status_code=204)
async def delete_own_fixture(
    fixture_id: uuid.UUID, db: AsyncSession = Depends(get_db), _user=Depends(require_editor)
) -> Response:
    """Jobs that use it keep their copy."""
    row = await db.get(OwnFixture, fixture_id)
    if row is not None:
        await db.delete(row)
        await db.commit()
        await publish_instance_event("lighting.own_fixture.delete", {"id": str(fixture_id)})
    return Response(status_code=204)


async def _use(db: AsyncSession, own: OwnFixture, job_id=None, venue_id=None):
    """Put an own fixture in the library of a job or a venue, on its type of that name if any."""
    fixture_type = await service.find_or_create_type(
        db, job_id, own.name, source="own", venue_id=venue_id
    )
    fixture_type.manufacturer = own.manufacturer or fixture_type.manufacturer
    fixture_type.weight_kg = own.weight_kg or fixture_type.weight_kg
    fixture_type.power_watts = own.power_watts or fixture_type.power_watts
    modes = {m["name"]: (m["footprint"], m.get("visual") or {}) for m in own.modes}
    nodes = []
    for mode in fixture_type.modes:
        # The count may be what was corrected. The mode then drops what lies past it, and the
        # fixtures patched with it follow (their addresses stay; an overlap shows as a conflict).
        same = next((n for n in modes if n.casefold() == mode.name.casefold()), None)
        if same is not None and mode.footprint != modes[same][0]:
            service.fit_mode_to_footprint(mode, modes[same][0])
            nodes += await service.follow_mode_footprint(db, mode)
    read = await service.apply_library(db, fixture_type, own.manufacturer, modes)
    await lighting_router._publish(job_id, venue_id, "lighting.fixture_type.upsert", read)
    await lighting_router.publish_fixture_nodes(job_id, venue_id, nodes)
    return read


@router.post(
    "/jobs/{job_id}/fixture-types/from-own",
    response_model=schemas.FixtureTypeRead,
    status_code=status.HTTP_201_CREATED,
)
async def use_in_job(
    job_id: uuid.UUID,
    body: OwnFixtureUse,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_editor),
):
    await lighting_router._job_or_404(db, job_id)
    return await _use(db, await _get(db, body.id), job_id=job_id)


@router.post(
    "/venues/{venue_id}/fixture-types/from-own",
    response_model=schemas.FixtureTypeRead,
    status_code=status.HTTP_201_CREATED,
)
async def use_in_venue(
    venue_id: uuid.UUID,
    body: OwnFixtureUse,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_editor),
):
    await lighting_router._venue_or_404(db, venue_id)
    return await _use(db, await _get(db, body.id), venue_id=venue_id)
