import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ProductionJob(Base):
    __tablename__ = "production_jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    stockwire_job_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    venue_name: Mapped[str] = mapped_column(String(255), default="")
    event_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Inclusive rental date range used for Stockwire availability checks. Stored as plain
    # dates (not datetimes) because the Stockwire availability endpoint takes $date bounds.
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Trash: a deleted job is only marked (``deleted_at``) and hidden everywhere; it can be restored
    # for ``service.TRASH_DAYS`` days, then it is removed for good. ``deleted_by`` is the name shown
    # in the trash list. See ``service.trash_job``.
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    deleted_by: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    stage_width_cm: Mapped[float] = mapped_column(Float, default=0.0)
    stage_height_cm: Mapped[float] = mapped_column(Float, default=0.0)
    venue_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("venues.id", ondelete="SET NULL"), nullable=True, index=True
    )
    venue_width_cm: Mapped[float] = mapped_column(Float, default=0.0)
    venue_height_cm: Mapped[float] = mapped_column(Float, default=0.0)
    stage_x_cm: Mapped[float] = mapped_column(Float, default=0.0)
    stage_y_cm: Mapped[float] = mapped_column(Float, default=0.0)
    venue_background_image_url: Mapped[str] = mapped_column(String(1024), default="")
    venue_footprint_shape: Mapped[str] = mapped_column(
        String(32), default="rectangular", nullable=False
    )
    venue_stage_shape: Mapped[str] = mapped_column(String(32), default="proscenium", nullable=False)
    audience_polygon: Mapped[list] = mapped_column(JSON, default=list)
    venue_footprint_polygon: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    venue_stage_polygon: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Snapshot of the venue's stage deck height and stairs (see Venue.stage_stairs).
    venue_stage_deck_height_cm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # Snapshot of the venue's ceiling height (0 = unknown); see Venue.ceiling_height_cm.
    venue_ceiling_height_cm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # Snapshot of the venue's roofs and floors (see Venue.surfaces); empty = derived.
    venue_surfaces: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Snapshot of the venue's walls (see Venue.has_walls / Venue.wall_sides).
    venue_has_walls: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    venue_wall_sides: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Inputs of the speaker level map (audio/acoustics.py): the level every seat should reach and
    # the height of the listener's ears. Stored here (not per browser) so the PDF report and
    # co-editors use the same ones; a job copies its venue's when the venue is assigned.
    target_spl_db: Mapped[float] = mapped_column(Float, default=95.0, nullable=False)
    listening_height_cm: Mapped[float] = mapped_column(Float, default=170.0, nullable=False)
    venue_stage_stairs: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    cable_plan: Mapped[dict] = mapped_column(JSON, default=dict)
    # Per-job NetBox integration toggle. The global integration must also be
    # enabled; this lets individual jobs opt out (or in) of device mirroring and
    # IP assignment even when NetBox is configured globally.
    netbox_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default=false()
    )
    # Job details that stockwire-rental owns once the job is linked (#293). They can be typed on an
    # unlinked job and are sent along when the rental job is created; after linking they are
    # read-only here and refreshed from the rental job each time the job is opened
    # (stockwire/job_sync.py). Stored, not fetched per view, so reports and the crew view work
    # without reaching stockwire-rental.
    company_name: Mapped[str] = mapped_column(
        String(255), default="", server_default="", nullable=False
    )
    contact_name: Mapped[str] = mapped_column(
        String(255), default="", server_default="", nullable=False
    )
    location_in_venue: Mapped[str] = mapped_column(
        String(255), default="", server_default="", nullable=False
    )
    # The rental job's status ("draft", "confirmed", "cancelled", ...); "" when not linked.
    stockwire_status: Mapped[str] = mapped_column(
        String(32), default="", server_default="", nullable=False
    )
    stockwire_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )


class StockwireRequirementLink(Base):
    """Maps a Stagewire-created rental requirement back to the thing that created it.

    ``source`` is the provenance the sync uses to decide what it may delete:

    * ``sync`` — a product-level requirement created by ``sync_job_to_stockwire``.
      These are the only requirements the sync is allowed to remove, and only
      when the Stagewire gear behind them is gone.
    * ``request`` — a requirement created by the explicit "request to add" flow.
      It is recorded so it is never mistaken for sync-owned, but it is a request
      to the rental company, not a mirror of the plot, so the sync leaves it be.

    Requirements a human added in the rental job have no link row at all and are
    therefore never touched by either path. Never delete a requirement by product
    match: two people can need the same product for different reasons.
    """

    __tablename__ = "stockwire_requirement_links"
    __table_args__ = (UniqueConstraint("job_id", "item_key", name="uq_stockwire_link_job_item"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    venue_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), nullable=True, index=True
    )
    item_key: Mapped[str] = mapped_column(String(255), nullable=False)
    product_id: Mapped[str] = mapped_column(String(64), nullable=False)
    product_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    rental_requirement_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, default="sync", server_default="sync"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )


class ConsoleBaseFile(Base):
    """A user-supplied console base scene imported for a channel list.

    Qu ``.DAT`` scenes and Mixing Station ``.msz`` presets are proprietary, so
    Stagewire patches a copy supplied by the user rather than generating one from
    scratch. One file per (list, kind); the bytes are stored verbatim so the
    exporter can patch only the fields it understands.
    """

    __tablename__ = "console_base_files"

    # No foreign key to the list's graph node, on purpose (and none in the database, where the
    # migration never made one): undo history does not record this table, so a cascade would lose
    # the file when a list is deleted, and undoing the delete would bring the list back without it.
    # The file goes with its job or venue. The primary key keeps one file per (list, kind).
    list_node_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), primary_key=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    venue_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), nullable=True, index=True
    )
    filename: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )


class WwbShowFile(Base):
    """The Shure Wireless Workbench ``.shw`` show file imported for a channel list.

    Kept so the same file can be re-exported with Stagewire's coordinated frequencies
    written back into it (round-tripping through WWB). Keyed one-to-one by the channel
    list's graph node id.
    """

    __tablename__ = "wwb_show_files"

    list_node_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("graph_devices.id", ondelete="CASCADE"), primary_key=True
    )
    # Owned by exactly one context: a job or a venue. A venue's Standard Base Rig keeps its
    # own .shw files, so the storage row is scoped the same way as the lighting library.
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    venue_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), nullable=True, index=True
    )
    filename: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )
