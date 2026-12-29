import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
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
    # a FixtureTypeModel row (the GDTF's own 3D model) exists for this type
    has_model: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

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


class LightingLook(Base):
    """A simple look for the job's 3D view (no DMX is sent): a colour, level, position and effect
    per kind of fixture, and spots that single heads are aimed at.

    ``data`` is the look as the web app's utils/simpleLooks.js keeps it: ``{groups: {par|
    moving_head|bar|strobe: {...} | null}, focus: {device id: [x, y, z]}}``. Shared with everyone
    on the job (``lighting.look.upsert`` / ``lighting.look.delete``); a copied job takes its looks
    with its lights.
    """

    __tablename__ = "lighting_looks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_by: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class LightingRecording(Base):
    """DMX recorded from the Link's live monitor in the 3D view, to play back there without a desk.

    ``data`` is gzip'd JSON: ``[[t_ms, universe, levels | changes], ...]``, where the first frame
    of a universe has all 512 ``levels`` and later ones only ``[[channel, value], ...]`` changes
    (see recordings.py). Nothing is sent to the rig on playback; the view only draws it.
    """

    __tablename__ = "lighting_recordings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    universes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    frame_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, deferred=True)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class FixtureTypeModel(Base):
    """The 3D model from a fixture type's GDTF (gdtf_models.extract_model), drawn as its body.

    ``parts`` is the geometry tree (names, parents, matrices, which part pans and tilts) and
    ``files`` a zip of its glb meshes, read only when the model is asked for. One per type; a new
    GDTF fill replaces it. ``FixtureType.has_model`` says there is one without loading it.
    """

    __tablename__ = "fixture_type_models"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    fixture_type_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fixture_types.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    parts: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    files: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, deferred=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class OwnFixture(Base):
    """A fixture the company described itself, for use in every job and venue (own_fixtures.py).

    Not a FixtureType: those belong to one job or venue. Using an own fixture there copies its
    modes into a FixtureType, so a planned job does not change when the fixture is corrected.
    """

    __tablename__ = "own_fixtures"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # "maker\tname" in small letters: one entry per fixture
    key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    manufacturer: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    power_watts: Mapped[float | None] = mapped_column(Float, nullable=True)
    # [{name, footprint, visual}], visual as in FixtureMode.visual
    modes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # The same modes as Stagewire Console describes them, which says more than the 3D view needs.
    # Only the console reads it: another console gets the fixture back exactly as it was made.
    console: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    updated_by: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
