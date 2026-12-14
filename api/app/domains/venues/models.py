import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Venue(Base):
    """A reusable venue template (shared across all users).

    Jobs copy these dimensions when a venue is assigned, so editing a venue only
    changes other jobs when it is explicitly propagated.
    """

    __tablename__ = "venues"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # The stockwire-rental venue this venue is (#293), remembered after the user answers the
    # "which Stockwire venue is this?" question once, so later jobs at the venue do not ask
    # again. Unique: one rental venue maps to at most one Stagewire venue.
    stockwire_venue_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True, index=True
    )
    venue_width_cm: Mapped[float] = mapped_column(Float, default=0.0)
    venue_height_cm: Mapped[float] = mapped_column(Float, default=0.0)
    stage_x_cm: Mapped[float] = mapped_column(Float, default=0.0)
    stage_y_cm: Mapped[float] = mapped_column(Float, default=0.0)
    stage_width_cm: Mapped[float] = mapped_column(Float, default=0.0)
    stage_height_cm: Mapped[float] = mapped_column(Float, default=0.0)
    footprint_shape: Mapped[str] = mapped_column(String(32), default="rectangular", nullable=False)
    stage_shape: Mapped[str] = mapped_column(String(32), default="proscenium", nullable=False)
    background_image_url: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    audience_polygon: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    footprint_polygon: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    stage_polygon: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Stage deck height above the floor, and the staircases up to it. A stair is a footprint
    # rectangle on the floor placed anywhere (stage-relative cm, see audio.schemas.StageStair), so
    # it need not span a whole side of the stage. The plot shows the stage outline (usable on-stage
    # area) and the stairs' footprints (floor they take) separately.
    stage_deck_height_cm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    stage_stairs: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Floor-to-ceiling height of the room. 0 = not filled in. The room-modes calculation and the
    # 3D speaker coverage both need it; jobs get a snapshot (ProductionJob.venue_ceiling_height_cm).
    ceiling_height_cm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # Roofs and floors as planar polygons with a height per corner (audio/surfaces.py, #269).
    # Empty = not drawn yet: they are derived from the footprint, ceiling and deck fields above.
    surfaces: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # The walls stand on the footprint's outline (audio/surfaces.py wall_outline). has_walls false =
    # open air (they reflect nothing); wall_sides = one {material, absorption} per outline edge, in
    # outline order (missing = the default material). Used by the level map's reflections.
    has_walls: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    wall_sides: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Inputs of the speaker level map (audio/acoustics.py): the level every seat should reach and
    # the height of the listener's ears. Stored here (not per browser) so the PDF report and
    # co-editors use the same ones; a job copies its venue's when the venue is assigned.
    target_spl_db: Mapped[float] = mapped_column(Float, default=95.0, nullable=False)
    listening_height_cm: Mapped[float] = mapped_column(Float, default=170.0, nullable=False)
    # Cable raceways and routing settings for the venue's Standard Base Rig, stored the same way as
    # a job's cable_plan (a `cableways` array plus routing `settings`). Jobs clone the venue's
    # cableways as a starting point and add their own runs on top, so the venue defines the fixed
    # infrastructure (trays, conduits) and each job extends it.
    cable_plan: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    propagated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(), onupdate=lambda: datetime.now()
    )


class VenuePowerGroup(Base):
    """A node in the venue's power supply tree.

    The tree has five kinds, which together model how a real installation (and its temporary
    extensions) are wired:

    - ``incoming``: the mains — a supply root with no parent. Its load is the whole subtree.
    - ``generator``: a temporary second supply root (hired when the venue power is not enough). No
      parent; its load is computed independently so the per-source over-limit check compares mains
      against generator.
    - ``panel``: a permanent distribution board. It hangs off a supply root or another board and
      *contains* circuits. It carries the board's main breaker rating.
    - ``breakout``: a temporary distro box (the kind you hire). Wired like a panel but flagged
      ``temporary``; it also *contains* circuits.
    - ``group``: a fused circuit inside a panel/breakout. Outlets connect to groups (not to boards),
      and the group's rating is the fuse/breaker for everything on its outlets.

    ``is_incoming`` mirrors ``kind == 'incoming'`` so existing callers can keep spotting the mains
    supply root. ``temporary`` flags hired equipment (generators, breakouts, cables) that is not
    part of the venue's permanent install. ``parent_id`` is self-referential and set NULL if the
    parent is removed (a detached board becomes top-level).
    """

    __tablename__ = "venue_power_groups"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    venue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255), default="")
    rating_amps: Mapped[float | None] = mapped_column(Float, nullable=True)
    phases: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # Which phase a one-phase group is on (L1 when not set); a three-phase group spreads its load.
    phase: Mapped[str | None] = mapped_column(String(2), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    # What this node is in the supply tree (see class docstring): 'incoming' (mains) | 'generator'
    # (temporary supply) | 'panel' (permanent board) | 'breakout' (temporary distro) | 'group'
    # (fused circuit). kind drives both the icon in the UI and which parents are allowed.
    kind: Mapped[str] = mapped_column(String(16), default="group", nullable=False, index=True)
    # Temporary equipment (a hired generator, a breakout distro, etc.) is drawn distinctly and is
    # not part of the venue's permanent install. Most useful on generators/breakouts.
    temporary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # The power tree is nested: a board may hang under the incoming supply, a generator, another
    # board, or a breakout. parent_id is self-referential and set NULL if the parent is removed.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("venue_power_groups.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_incoming: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class VenuePowerOutlet(Base):
    """A mains outlet that belongs to a venue, and where it sits on the stage plot (cm)."""

    __tablename__ = "venue_power_outlets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    venue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255), default="")
    connector: Mapped[str] = mapped_column(String(64), default="")
    rating_amps: Mapped[float | None] = mapped_column(Float, nullable=True)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("venue_power_groups.id", ondelete="SET NULL"), nullable=True, index=True
    )
    x_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    y_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
