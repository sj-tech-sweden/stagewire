import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class FixtureType(Base):
    """A fixture model in the job's library, with its DMX modes and manual physical values."""

    __tablename__ = "fixture_types"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    venue_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(255), default="")
    manufacturer: Mapped[str] = mapped_column(String(255), default="")
    category: Mapped[str] = mapped_column(String(64), default="")
    source: Mapped[str] = mapped_column(String(32), default="manual")
    stockwire_product_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    power_watts: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")

    modes: Mapped[list["FixtureMode"]] = relationship(
        back_populates="fixture_type",
        cascade="all, delete-orphan",
        order_by="FixtureMode.position",
        lazy="selectin",
    )


class FixtureMode(Base):
    __tablename__ = "fixture_modes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    venue_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), nullable=True, index=True
    )
    fixture_type_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fixture_types.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(128), default="")
    footprint: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # The channels identify flashes (Link protocol 37): [{offset, value}], offset 1-based within
    # the mode. Set by an editor once per mode; Stagewire knows no channel layout of its own, and
    # identify refuses a fixture whose mode has none rather than guess a dimmer channel.
    identify_channels: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # What the 3D view needs to draw the fixture from live DMX (live lighting): {channels: [{offset,
    # attribute}], beam_deg, beam_full_deg, pan_deg, tilt_deg}. Filled from the GDTF in an MVR
    # import, or by an editor; {} = no layout, so the 3D view draws the fixture dark rather than
    # guess which channel is the dimmer. See schemas.FixtureVisual for the attributes.
    visual: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    fixture_type: Mapped[FixtureType] = relationship(back_populates="modes")


class LightingSyncAssignment(Base):
    """The Link that serves a job's lighting (the network check runs through it).

    ``utility_id`` is unique: a Link serves one job's lighting at a time, like one sound list per
    Link. Linking it to another job replaces this row (see ``network_router.link_lighting``).
    """

    __tablename__ = "lighting_sync_assignments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utility_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sync_utilities.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class LightingFixtureCheck(Base):
    """One fixture's result in a job's lamp check (#398): OK or faulty, with a note.

    Keyed by the fixture id (``attributes.fixture_id`` on its graph node), one row per fixture and
    job. A faulty unit can be sent to Stockwire as a defect report on the unit it is linked to;
    ``stockwire_defect_id`` keeps that report's id so it is sent once. A copied job does not take
    these rows with it: a check is about the units at one show.
    """

    __tablename__ = "lighting_fixture_checks"
    __table_args__ = (UniqueConstraint("job_id", "fixture_id", name="uq_lighting_fixture_check"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fixture_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    checked_by: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    stockwire_defect_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stockwire_sent_by: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    stockwire_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
