from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.domains.audio.polygon import check_polygon
from app.domains.audio.schemas import StageStair
from app.domains.audio.surfaces import (
    MAX_CORNERS,
    MAX_SURFACES,
    EffectiveSurface,
    Surface,
    WallSide,
    check_surfaces,
    effective_surfaces,
    venue_source,
)
from app.domains.graph.schemas import Domain, Port, Signal

FootprintShape = Literal["rectangular", "arena_circular", "amphitheater", "custom_polygon"]
StageShape = Literal["proscenium", "thrust", "arena_center", "runway", "custom_polygon"]


class VenueBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    notes: str = ""
    venue_width_cm: float = Field(0.0, ge=0)
    venue_height_cm: float = Field(0.0, ge=0)
    stage_x_cm: float = Field(0.0, ge=0)
    stage_y_cm: float = Field(0.0, ge=0)
    stage_width_cm: float = Field(0.0, ge=0)
    stage_height_cm: float = Field(0.0, ge=0)
    footprint_shape: FootprintShape = "rectangular"
    stage_shape: StageShape = "proscenium"
    background_image_url: str = Field("", max_length=1024)
    audience_polygon: list[list[float]] = Field(default_factory=list)
    # Custom footprints/stages are drawn as polygons (venue cm for the footprint,
    # stage-relative cm for the stage) when the matching *_shape is "custom_polygon".
    footprint_polygon: list[list[float]] = Field(default_factory=list)
    stage_polygon: list[list[float]] = Field(default_factory=list)
    stage_deck_height_cm: float = Field(0.0, ge=0)
    ceiling_height_cm: float = Field(0.0, ge=0)
    target_spl_db: float = Field(95.0, ge=0, le=160)
    listening_height_cm: float = Field(170.0, ge=0, le=1000)
    stage_stairs: list[StageStair] = Field(default_factory=list, max_length=20)
    # Roofs and floors (audio/surfaces.py). Empty = derived from the flat fields; see
    # ``effective_surfaces`` on the read model for what the venue is actually made of.
    surfaces: list[Surface] = Field(default_factory=list, max_length=MAX_SURFACES)
    # The walls on the footprint's outline (audio/surfaces.py): whether there are any (false = open
    # air) and a material per side, in outline order.
    has_walls: bool = True
    wall_sides: list[WallSide] = Field(default_factory=list, max_length=MAX_CORNERS)
    # Cable raceways and routing settings for the venue's Standard Base Rig, mirroring a job's
    # cable_plan (a `cableways` array plus routing `settings`). Jobs start from these cableways and
    # add their own runs, so the venue owns the fixed infrastructure (trays, conduits).
    cable_plan: dict = Field(default_factory=dict)

    @field_validator("audience_polygon")
    @classmethod
    def _check_audience_polygon(cls, value):
        return check_polygon(value)

    @field_validator("footprint_polygon", "stage_polygon")
    @classmethod
    def _check_custom_polygons(cls, value):
        return check_polygon(value)


class VenueCreate(VenueBase):
    @field_validator("surfaces")
    @classmethod
    def _check_surfaces(cls, value):
        return check_surfaces(value)


class VenueUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    notes: str | None = None
    venue_width_cm: float | None = Field(None, ge=0)
    venue_height_cm: float | None = Field(None, ge=0)
    stage_x_cm: float | None = Field(None, ge=0)
    stage_y_cm: float | None = Field(None, ge=0)
    stage_width_cm: float | None = Field(None, ge=0)
    stage_height_cm: float | None = Field(None, ge=0)
    footprint_shape: FootprintShape | None = None
    stage_shape: StageShape | None = None
    background_image_url: str | None = Field(None, max_length=1024)
    audience_polygon: list[list[float]] | None = None
    footprint_polygon: list[list[float]] | None = None
    stage_polygon: list[list[float]] | None = None
    stage_deck_height_cm: float | None = Field(None, ge=0)
    ceiling_height_cm: float | None = Field(None, ge=0)
    target_spl_db: float | None = Field(None, ge=0, le=160)
    listening_height_cm: float | None = Field(None, ge=0, le=1000)
    stage_stairs: list[StageStair] | None = Field(None, max_length=20)
    # Roofs and floors (audio/surfaces.py). Empty = derived from the flat fields; see
    # ``effective_surfaces`` on the read model for what the venue is actually made of.
    surfaces: list[Surface] | None = Field(None, max_length=MAX_SURFACES)
    has_walls: bool | None = None
    wall_sides: list[WallSide] | None = Field(None, max_length=MAX_CORNERS)
    # Cable raceways + routing settings for the venue's Standard Base Rig. Mirrors the job's
    # `cable_plan`. An explicit `null` resets to the empty plan ({}) rather than writing NULL,
    # because the column is NOT NULL.
    cable_plan: dict | None = None

    @field_validator("audience_polygon")
    @classmethod
    def _check_audience_polygon(cls, value):
        return check_polygon(value)

    @field_validator("surfaces")
    @classmethod
    def _check_surfaces(cls, value):
        # an explicit null clears them (back to derived), like an empty list
        return check_surfaces(value) if value is not None else []

    @field_validator("wall_sides")
    @classmethod
    def _check_wall_sides(cls, value):
        # an explicit null resets every side to the default material
        return value if value is not None else []

    @field_validator("cable_plan")
    @classmethod
    def _check_cable_plan(cls, value):
        # Explicit null means "reset"; a missing field is handled by exclude_unset upstream.
        return value if value is not None else {}

    @field_validator("footprint_polygon", "stage_polygon")
    @classmethod
    def _check_custom_polygons(cls, value):
        return check_polygon(value)


class VenueRead(VenueBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    propagated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    # The remembered stockwire-rental venue (#293); set and cleared through /stockwire/venue-links.
    stockwire_venue_id: str | None = None

    # What the venue is made of: the stored surfaces, or (while none are stored) the ones derived
    # from the footprint, ceiling and deck fields, plus a sloped floor per stair. Read-only.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def effective_surfaces(self) -> list[EffectiveSurface]:
        return effective_surfaces(venue_source(self))


class SurfaceMaterialRead(BaseModel):
    key: str
    absorption: float
    kinds: list[str]


class JobVenueAssign(BaseModel):
    venue_id: UUID | None = None


class VenuePropagate(BaseModel):
    scope: Literal["all", "newer"]


class VenueSocketConflict(BaseModel):
    """A socket the venue rig wanted that a job had already patched to something else (#267).

    The job keeps its patch; the venue's hop was copied without that socket.
    """

    job_id: str
    job_title: str = ""
    device: str = ""
    socket: str = ""
    venue: str = ""  # who wanted it in the venue rig ("Ch 1 Lectern")
    job: str = ""  # who holds it in the job


class VenuePropagateResult(BaseModel):
    updated: int
    conflicts: list[VenueSocketConflict] = []


class VenuePowerGroupBase(BaseModel):
    name: str = ""
    rating_amps: float | None = Field(None, gt=0)
    phases: int = Field(1, ge=1, le=3)
    phase: Literal["L1", "L2", "L3"] | None = None
    notes: str = ""
    # kind classifies the node in the supply tree: 'incoming' (mains) | 'generator' (temporary
    # supply) | 'panel' (permanent board) | 'breakout' (temporary distro) | 'group' (fused circuit
    # inside a panel/breakout that outlets plug into). Kept in sync with is_incoming for 'incoming'.
    kind: Literal["incoming", "generator", "panel", "breakout", "group"] = "group"
    # Temporary equipment (a hired generator, a breakout distro, ...) is not part of the venue's
    # permanent install and is drawn distinctly in the UI.
    temporary: bool = False
    # parent_id nests a board/breakout under a supply root or another board; for a 'group' the
    # parent is the panel/breakout it belongs to. null = top level.
    parent_id: UUID | None = None
    # True for the single mains supply the venue draws from (its load is the sum of every outlet).
    is_incoming: bool = False


class VenuePowerGroupCreate(VenuePowerGroupBase):
    pass


class VenuePowerGroupUpdate(BaseModel):
    name: str | None = None
    rating_amps: float | None = Field(None, gt=0)
    phases: int | None = Field(None, ge=1, le=3)
    phase: Literal["L1", "L2", "L3"] | None = None
    notes: str | None = None
    kind: Literal["incoming", "generator", "panel", "breakout", "group"] | None = None
    temporary: bool | None = None
    parent_id: UUID | None = None
    is_incoming: bool | None = None


class VenuePowerGroupRead(VenuePowerGroupBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    venue_id: UUID


class VenuePowerOutletBase(BaseModel):
    name: str = ""
    connector: str = ""
    rating_amps: float | None = None
    group_id: UUID | None = None
    x_cm: float | None = None
    y_cm: float | None = None
    notes: str = ""


class VenuePowerOutletCreate(VenuePowerOutletBase):
    pass


class VenuePowerOutletUpdate(BaseModel):
    name: str | None = None
    connector: str | None = None
    rating_amps: float | None = None
    group_id: UUID | None = None
    x_cm: float | None = None
    y_cm: float | None = None
    notes: str | None = None


class VenuePowerOutletRead(VenuePowerOutletBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    venue_id: UUID


class VenuePowerElementLoad(BaseModel):
    """The load drawn through one supply element (outlet or group) and whether it is over limit."""

    id: UUID
    watts: float
    amps: float
    over: bool


class VenuePowerLoadRead(BaseModel):
    """Device-driven load for a venue's power supply, computed server-side and shared by the venue
    Standard Base Rig and the job workspace so both show the same over-limit check."""

    outlets: list[VenuePowerElementLoad] = Field(default_factory=list)
    groups: list[VenuePowerElementLoad] = Field(default_factory=list)
    # One entry per supply root (the mains 'incoming' plus any 'generator'). Each carries the load
    # of its whole subtree and is 'over' when that load exceeds the root's rating, so the UI can
    # compare per-source: a job whose venue power is not enough can lean on a generator instead.
    supplies: list[VenuePowerElementLoad] = Field(default_factory=list)
    total_watts: float = 0.0
    total_amps: float = 0.0


# --- Standard Base Rig -------------------------------------------------------------------------
# A venue's Standard Base Rig is a graph (devices + connection edges) owned by the venue rather
# than by a job. It is stored in the same unified `graph_*` tables and cloned onto a job when the
# venue is assigned. The write schemas mirror the job graph's device/edge shapes so the same
# editor can drive both; the client keeps device/edge ids stable across a GET -> edit -> PUT round
# trip, which avoids any id remapping on the server.


class VenueBaseRigDeviceWrite(BaseModel):
    id: UUID
    domain: Domain
    kind: str = ""
    name: str
    notes: str = ""
    position: int = 0
    attributes: dict = Field(default_factory=dict)
    ports: list[Port] = Field(default_factory=list)
    canvas_x_cm: float | None = None
    canvas_y_cm: float | None = None
    canvas_rotation: float = 0.0
    canvas_level: str | None = Field(default=None, max_length=64)
    # its place in 3D (graph/placement.py): bottom above its floor and vertical size (None = the
    # type's default), pitch (+ = front down) and roll (+ = right side down) in degrees
    canvas_elevation_cm: float | None = Field(default=None, ge=0, le=100000)
    size_z_cm: float | None = Field(default=None, gt=0, le=100000)
    canvas_pitch: float = Field(default=0.0, ge=-90, le=90)
    canvas_roll: float = Field(default=0.0, ge=-180, le=180)
    case_parent_id: UUID | None = None
    stockwire_product_id: str | None = None
    stockwire_product_name: str | None = None
    stockwire_device_id: str | None = None
    stockwire_booked: bool | None = None


class VenueBaseRigEdgeWrite(BaseModel):
    id: UUID
    signal: Signal
    src_device_id: UUID
    src_port: str
    dst_device_id: UUID
    dst_port: str
    channels: int = 1
    phase: Literal["L1", "L2", "L3"] | None = None
    cable_label: str = ""
    notes: str = ""
    attributes: dict = Field(default_factory=dict)


class VenueBaseRigWrite(BaseModel):
    devices: list[VenueBaseRigDeviceWrite] = Field(default_factory=list)
    edges: list[VenueBaseRigEdgeWrite] = Field(default_factory=list)
