from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

from app.domains.audio.polygon import check_polygon
from app.domains.audio.surfaces import (
    MAX_CORNERS,
    MAX_SURFACES,
    EffectiveSurface,
    Surface,
    WallSide,
    check_surfaces,
    effective_surfaces,
    job_source,
)

FootprintShape = Literal["rectangular", "arena_circular", "amphitheater", "custom_polygon"]
StageShape = Literal["proscenium", "thrust", "arena_center", "runway", "custom_polygon"]
StairDir = Literal["front", "back", "left", "right"]


class StageStair(BaseModel):
    """A staircase on the floor next to (or over the edge of) the stage.

    ``x``/``y`` is the top-left corner of its footprint in stage-relative cm, ``w``/``h`` the
    footprint size, ``steps`` how many treads it is divided into, and ``dir`` the direction you walk
    down it (front = towards +y, the audience side). The footprint is floor space, not stage space.
    """

    id: str = Field(..., min_length=1, max_length=64)
    x: float
    y: float
    w: float = Field(..., gt=0)
    h: float = Field(..., gt=0)
    steps: int = Field(..., ge=1, le=20)
    dir: StairDir = "front"


class ProductionJobBase(BaseModel):
    title: str = Field(..., max_length=255)
    venue_name: str = ""
    event_date: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    stockwire_job_id: str | None = None
    notes: str = ""
    # Owned by stockwire-rental once the job is linked (see ProductionJob.company_name): typed here
    # only while the job is unlinked, then read-only and refreshed from the rental job.
    company_name: str = Field("", max_length=255)
    location_in_venue: str = Field("", max_length=255)
    stage_width_cm: float = 0.0
    stage_height_cm: float = 0.0
    venue_width_cm: float = 0.0
    venue_height_cm: float = 0.0
    stage_x_cm: float = 0.0
    stage_y_cm: float = 0.0
    venue_background_image_url: str = ""
    venue_footprint_shape: FootprintShape = "rectangular"
    venue_stage_shape: StageShape = "proscenium"
    audience_polygon: list[list[float]] = Field(default_factory=list)
    venue_footprint_polygon: list[list[float]] = Field(default_factory=list)
    venue_stage_polygon: list[list[float]] = Field(default_factory=list)
    venue_stage_deck_height_cm: float = Field(0.0, ge=0)
    venue_ceiling_height_cm: float = Field(0.0, ge=0)
    target_spl_db: float = Field(95.0, ge=0, le=160)
    listening_height_cm: float = Field(170.0, ge=0, le=1000)
    venue_stage_stairs: list[StageStair] = Field(default_factory=list, max_length=20)
    # Roofs and floors (audio/surfaces.py). Empty = derived from the flat fields; see
    # ``effective_surfaces`` on the read model for what the venue is actually made of.
    venue_surfaces: list[Surface] = Field(default_factory=list, max_length=MAX_SURFACES)
    # Snapshot of the venue's walls (audio/surfaces.py: false = open air; a material per side)
    venue_has_walls: bool = True
    venue_wall_sides: list[WallSide] = Field(default_factory=list, max_length=MAX_CORNERS)
    cable_plan: dict = Field(default_factory=dict)
    netbox_enabled: bool = False

    @field_validator("audience_polygon", "venue_footprint_polygon", "venue_stage_polygon")
    @classmethod
    def _check_polygons(cls, value):
        return check_polygon(value)


class ProductionJobCreate(ProductionJobBase):
    # Create the job already linked to this venue (it was silently ignored, so the app linked it in
    # a second request). Not a column write: the route links it like PUT /jobs/{id}/venue, which
    # also copies the venue's dimensions and seeds the job's graph from the venue's base rig.
    venue_id: UUID | None = None

    @field_validator("venue_surfaces")
    @classmethod
    def _check_surfaces(cls, value):
        return check_surfaces(value)


CopyPart = Literal["sound", "plot", "lights", "video", "power", "micplan", "notes", "displays"]


class ProductionJobCopy(BaseModel):
    """``POST /jobs/{id}/copy`` (#381): a new job made from this one (see audio/job_copy.py)."""

    # The new job's title; not used (and not needed) when copying into ``into_job_id``.
    title: str | None = Field(None, min_length=1, max_length=255)
    event_date: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    # Copy into this existing, still empty job instead of a new one: the job a Stockwire deeplink
    # just made for a rental job (it keeps its own title, dates, venue and Stockwire link).
    into_job_id: UUID | None = None
    # The parts to copy; all of them unless the request names fewer.
    parts: list[CopyPart] = Field(
        default_factory=lambda: [
            "sound",
            "plot",
            "lights",
            "video",
            "power",
            "micplan",
            "notes",
            "displays",
        ]
    )
    # True: the source job's venue (and its own stage shape). False: ``venue_id``, or no venue.
    keep_venue: bool = True
    venue_id: UUID | None = None

    @model_validator(mode="after")
    def _title_for_a_new_job(self):
        if self.into_job_id is None and not self.title:
            raise ValueError("title is required for a new job")
        return self


class ProductionJobUpdate(BaseModel):
    title: str | None = None
    venue_name: str | None = None
    event_date: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    stockwire_job_id: str | None = None
    notes: str | None = None
    company_name: str | None = Field(None, max_length=255)
    location_in_venue: str | None = Field(None, max_length=255)
    stage_width_cm: float | None = Field(None, ge=0)
    stage_height_cm: float | None = Field(None, ge=0)
    stage_x_cm: float | None = Field(None, ge=0)
    stage_y_cm: float | None = Field(None, ge=0)
    venue_width_cm: float | None = Field(None, ge=0)
    venue_height_cm: float | None = Field(None, ge=0)
    venue_footprint_shape: FootprintShape | None = None
    venue_stage_shape: StageShape | None = None
    cable_plan: dict | None = None
    audience_polygon: list[list[float]] | None = None
    venue_footprint_polygon: list[list[float]] | None = None
    venue_stage_polygon: list[list[float]] | None = None
    venue_stage_deck_height_cm: float | None = Field(None, ge=0)
    venue_ceiling_height_cm: float | None = Field(None, ge=0)
    target_spl_db: float | None = Field(None, ge=0, le=160)
    listening_height_cm: float | None = Field(None, ge=0, le=1000)
    venue_stage_stairs: list[StageStair] | None = Field(None, max_length=20)
    # Roofs and floors (audio/surfaces.py). Empty = derived from the flat fields; see
    # ``effective_surfaces`` on the read model for what the venue is actually made of.
    venue_surfaces: list[Surface] | None = Field(None, max_length=MAX_SURFACES)
    venue_has_walls: bool | None = None
    venue_wall_sides: list[WallSide] | None = Field(None, max_length=MAX_CORNERS)
    netbox_enabled: bool | None = None

    @field_validator("venue_surfaces")
    @classmethod
    def _check_surfaces(cls, value):
        return check_surfaces(value)

    @field_validator("audience_polygon", "venue_footprint_polygon", "venue_stage_polygon")
    @classmethod
    def _check_polygons(cls, value):
        return check_polygon(value)


class ProductionJobRead(ProductionJobBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    venue_id: UUID | None = None
    created_at: datetime
    # Read-only, filled from the linked rental job (stockwire/job_sync.py).
    contact_name: str = ""
    stockwire_status: str = ""
    stockwire_synced_at: datetime | None = None

    # What the job's venue is made of: the stored surfaces, or (while none are stored) the ones
    # derived from the footprint, ceiling and deck fields, plus a sloped floor per stair. Read-only.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def effective_surfaces(self) -> list[EffectiveSurface]:
        return effective_surfaces(job_source(self))


class TrashedJobRead(BaseModel):
    """A job in the trash, as the trash list shows it."""

    id: UUID
    title: str
    venue_name: str = ""
    event_date: datetime | None = None
    deleted_at: datetime
    deleted_by: str = ""
    # when it is removed for good unless restored first
    purge_after: datetime


class AudioChannelPatchBase(BaseModel):
    channel_number: int
    source_label: str = ""
    input_type: str | None = None
    device: str | None = None
    stand_type: str = ""
    instrument_group: Literal[
        "drums", "percussion", "bass", "guitars", "keys", "brass", "vocals", "playback", "other"
    ] = "other"
    performer_name: str | None = None
    wireless_pack: str | None = None
    wireless_frequency_mhz: float | None = None
    wireless_group: str | None = None
    wireless_channel: str | None = None
    # Shure wireless integration (issue #198): receiver binding and the independent per-channel
    # CHAN_NAME mode. These live in the channel's graph attributes, not in a legacy column.
    receiver_id: str | None = None
    receiver_channel: int | None = None
    shure_name_mode: str | None = None
    shure_static_label: str | None = None
    phantom_power: bool = False
    stereo: bool = False
    stereo_channel: int | None = None
    notes: str = ""
    color_code: str | None = None
    tap_point: str | None = None
    bus_tap_points: dict | None = None
    stockwire_asset_id: str | None = None
    stockwire_product_id: str | None = None
    stockwire_product_name: str | None = None
    stand_product_id: str | None = None
    stand_product_name: str | None = None


class AudioChannelPatchCreate(AudioChannelPatchBase):
    pass


class AudioChannelPatchUpdate(AudioChannelPatchBase):
    channel_number: int | None = None
    expected_revision: int = Field(ge=1)


class AudioChannelPatchRead(AudioChannelPatchBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    channel_list_id: UUID
    revision: int
    patch_points: list["ChannelPatchPointRead"] = []
    # Read-only: set through the console endpoints (link/unlink, soft patch, direct out) so the
    # pairing invariants hold; the create/update schemas deliberately do not accept them.
    is_stereo_linked: bool = False
    stereo_link_role: Literal["primary", "secondary"] | None = None
    stereo_partner_id: UUID | None = None
    dsp_source: dict | None = None
    direct_out: dict | None = None


class PointSockets(BaseModel):
    """The exact sockets a patch point is on (issue #263; see ``audio_native.SOCKET_KEYS``).

    ``in_*`` is where the signal enters the point's device, ``out_*`` where it leaves it. On an
    update an explicit null clears a socket.
    """

    in_port: str | None = Field(None, max_length=64)
    in_socket: int | None = Field(None, ge=1)
    out_port: str | None = Field(None, max_length=64)
    out_socket: int | None = Field(None, ge=1)


class ChannelPatchPointBase(PointSockets):
    position: int = 0
    point_type: str | None = None
    connector: str | None = None
    patch_label: str | None = None
    notes: str | None = None
    device_id: UUID | None = None


class ChannelPatchPointCreate(ChannelPatchPointBase):
    pass


class ChannelPatchPointUpdate(ChannelPatchPointBase):
    position: int | None = None
    point_type: str | None = None
    expected_revision: int = Field(ge=1)


class ChannelPatchPointRead(ChannelPatchPointBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    channel_id: UUID
    revision: int


class OutputPatchPointBase(PointSockets):
    position: int = 0
    point_type: str | None = None
    connector: str | None = None
    patch_label: str | None = None
    notes: str | None = None
    parallel: bool = False
    parent_id: UUID | None = None
    bus_connector: str | None = None
    device_id: UUID | None = None


class OutputPatchPointCreate(OutputPatchPointBase):
    pass


class OutputPatchPointUpdate(OutputPatchPointBase):
    position: int | None = None
    point_type: str | None = None
    expected_revision: int = Field(ge=1)


class OutputPatchPointRead(OutputPatchPointBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    output_id: UUID
    revision: int


class ChannelListOutputBase(BaseModel):
    name: str = "Output"
    position: int = 0
    mode: str = "mono"
    # what the bus is for; only the bus-pool budget cares (a role the console does not allow is
    # reported there). Defaults to aux so plain lists behave as before.
    role: str = "aux"
    connector: str | None = None
    notes: str = ""
    color_code: str | None = None
    tap_point: str | None = None


def _check_bus_mode(value: str | None) -> str | None:
    # Validated on write only: rows written before the digital-console work may hold other text
    # in ``mode`` and the Read model must keep serving them.
    if value is not None and value not in ("mono", "stereo", "lcr"):
        raise ValueError("mode must be mono, stereo or lcr")
    return value


def _check_bus_role(value: str | None) -> str | None:
    if value is not None and value not in ("aux", "group", "matrix", "main", "fx_send"):
        raise ValueError("role must be aux, group, matrix, main or fx_send")
    return value


class ChannelListOutputCreate(ChannelListOutputBase):
    _mode = field_validator("mode")(_check_bus_mode)
    _role = field_validator("role")(_check_bus_role)


class ChannelListOutputUpdate(ChannelListOutputBase):
    name: str | None = None
    position: int | None = None
    connector: str | None = None
    notes: str | None = None
    color_code: str | None = None
    role: str | None = None
    expected_revision: int = Field(ge=1)
    _mode = field_validator("mode")(_check_bus_mode)
    _role = field_validator("role")(_check_bus_role)


class ChannelListOutputRead(ChannelListOutputBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    channel_list_id: UUID
    revision: int
    points: list[OutputPatchPointRead] = []
    # Read-only: the physical output socket this bus leaves from (set via the console endpoints)
    out_socket: dict | None = None
    # Read-only: every endpoint the bus leaves from ({id, refs:[{device_id, port_id, socket}]}); a
    # stereo bus endpoint has two refs (L, R), an LCR one three
    out_endpoints: list[dict] | None = None


class PatchSheetChannel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: str = "channel"
    channel_id: UUID
    channel_number: int
    source_label: str
    output_name: str | None = None
    input_type: str | None = None
    device: str | None = None
    phantom_power: bool = False
    notes: str = ""
    direction: str = "in"
    chain_label: str | None = None
    point: ChannelPatchPointRead


class PatchSheetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    device_id: UUID
    point_type: str
    channels: list[PatchSheetChannel] = []


class ChannelListBase(BaseModel):
    name: str
    position: int = 0
    mixer_product_id: str | None = None
    mixer_product_name: str | None = None
    mixer_inputs: int | None = None
    mixer_buses: int | None = None
    # digital-console profile (console.MixerProfile as JSON); null/absent = simple console
    mixer_profile: dict | None = None
    bundled_accessories: list[dict] | None = None
    talkback_presets: list[dict] | None = None


def _check_profile(value: dict | None) -> dict | None:
    # Validated on write (create and update) so a malformed profile can never be stored and then
    # silently read back as "simple console"; the stored form is the normalised model.
    from app.domains.audio.console import MixerProfile

    return MixerProfile.model_validate(value).model_dump() if value is not None else None


def _check_accessories(value: list[dict] | None) -> list[dict] | None:
    # sync-stockwire does int() on these; reject junk here instead of 500-ing the sync later
    if value is None:
        return None
    cleaned = []
    for item in value:
        try:
            cleaned.append(
                {
                    "product_id": int(item["product_id"]),
                    "name": str(item.get("name") or ""),
                    "quantity": max(int(item.get("quantity") or 1), 1),
                }
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("each accessory needs a numeric product_id and quantity") from exc
    return cleaned


class ChannelListCreate(ChannelListBase):
    _profile = field_validator("mixer_profile")(_check_profile)
    _accessories = field_validator("bundled_accessories")(_check_accessories)


class ChannelListUpdate(ChannelListBase):
    _profile = field_validator("mixer_profile")(_check_profile)
    _accessories = field_validator("bundled_accessories")(_check_accessories)
    name: str | None = None
    position: int | None = None
    mixer_product_id: str | None = None
    mixer_product_name: str | None = None
    mixer_inputs: int | None = None
    mixer_buses: int | None = None
    mixer_profile: dict | None = None
    bundled_accessories: list[dict] | None = None
    talkback_presets: list[dict] | None = None


class ChannelListRead(ChannelListBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID | None = None
    created_at: datetime
    channels: list[AudioChannelPatchRead] = []
    outputs: list[ChannelListOutputRead] = []


class ExportPluginInfo(BaseModel):
    key: str
    label: str
    description: str
    media_type: str
    file_extension: str


class StagePlotElementBase(BaseModel):
    element_type: str
    # the element's main channel; ``linked_channel_ids`` is its whole ordered channel list (a drum
    # kit owns several, issue #322) and its first entry is always ``linked_channel_id``
    linked_channel_id: UUID | None = None
    linked_channel_ids: list[UUID] | None = None
    linked_patch_point_id: UUID | None = None
    linked_device_id: UUID | None = None
    position_x: float = 0.0
    position_y: float = 0.0
    rotation: float = 0.0
    width_cm: float = 60.0
    # the footprint's front-to-back size; height_cm is its old name, still accepted and reported
    # (for a screen: its picture height when one is set; graph/placement.py)
    depth_cm: float = 60.0
    height_cm: float = 60.0
    label: str = ""
    image_url: str = ""
    # Stageplot preset instance (issue #241). Empty preset_id / colour on legacy plots: the reader
    # then derives the look from element_type, so old saved plots render exactly as before.
    preset_id: str = ""
    directional: bool = False
    color: str = ""
    scale: float = 1.0
    stack_order: float = 0.0
    linked_output_point_id: UUID | None = None
    linked_video_input_id: UUID | None = None
    linked_lens_device_id: UUID | None = None
    focal_mm: float | None = None
    coverage_angle_h: float = 0.0
    coverage_distance_m: float = 0.0
    # Acoustic model inputs (audio/acoustics.py). 0 = not filled in; heights are above the floor.
    # Plain floats here on purpose: this base is also the READ model, and the graph attributes a
    # read is built from can hold any number (the inspector writes them without going through
    # this schema). A bound on the read side would turn one stray value into a 500 for the whole
    # plot. The bounds live on the write models (``_AcousticBounds``); ``emitter_for`` clamps too.
    mount_height_cm: float = 0.0
    tilt_deg: float = 0.0  # downwards positive
    coverage_angle_v: float = 0.0
    sensitivity_db: float = 0.0  # dB SPL at 1 W / 1 m
    rated_power_w: float = 0.0
    graph_device_id: UUID | None = None
    graph_source_id: UUID | None = None
    graph_source_role: str | None = None


class _AcousticBounds(BaseModel):
    """The limits of the acoustic inputs, applied to what a client writes (not to what is read)."""

    mount_height_cm: float = Field(0.0, ge=0, le=100000)
    tilt_deg: float = Field(0.0, ge=-90, le=90)
    coverage_angle_v: float = Field(0.0, ge=0, le=360)
    sensitivity_db: float = Field(0.0, ge=0, le=140)
    rated_power_w: float = Field(0.0, ge=0, le=1000000)


class StagePlotElementCreate(_AcousticBounds, StagePlotElementBase):
    pass


class StagePlotElementUpdate(_AcousticBounds, StagePlotElementBase):
    element_type: str | None = None


class StagePlotElementRead(StagePlotElementBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID | None = None
    # the floor (level) it stands on, None = auto (issue #269). Read only here: it is the graph
    # node's ``canvas_level``, written through the graph like the rest of the canvas placement.
    canvas_level: str | None = None
    # the rest of its 3D placement (graph/placement.py); tilt_deg / mount_height_cm above are
    # derived from these for the old shape
    canvas_elevation_cm: float | None = None
    size_z_cm: float | None = None
    canvas_pitch: float = 0.0
    canvas_roll: float = 0.0


class AudioDevicePort(BaseModel):
    direction: str = "in"  # 'in' | 'out'
    connector: str = ""
    count: int = 0
    # Optional extras of a connector group. Without them a device made through this legacy create
    # route lost its interface name ("dSnake Expander"), its signal and its chain role. Absent
    # keys keep the old behaviour exactly.
    label: str | None = None
    signal: str | None = None
    role: str | None = None
    max_cable_m: float | None = None


class AudioDevicePortRead(BaseModel):
    """What a legacy device read shows of a port: the established three fields only.

    The extras a create may carry (``label``, ``signal``, ``role``, ``max_cable_m``) live on the
    graph port; this read shape stays exactly as clients and tests already rely on it.
    """

    direction: str = "in"
    connector: str = ""
    count: int = 0


class AudioDeviceBase(BaseModel):
    name: str = ""
    device_type: str = "other"
    position: int = 0
    notes: str = ""
    ports: list[AudioDevicePort] | None = []
    stockwire_product_id: str | None = None
    stockwire_product_name: str | None = None
    sound_list_id: UUID | None = None
    video_list_id: UUID | None = None
    width_cm: float | None = Field(None, gt=0)
    # the box's front-to-back size on the plot; height_cm is its old name (same value)
    depth_cm: float | None = Field(None, gt=0)
    height_cm: float | None = Field(None, gt=0)
    # its own vertical size: the graph node's size_z_cm column (graph/placement.py), e.g. a
    # Stockwire product's height
    size_z_cm: float | None = Field(None, gt=0, le=100000)
    sensor_width_mm: float | None = Field(None, gt=0)
    focal_min_mm: float | None = Field(None, gt=0)
    focal_max_mm: float | None = Field(None, gt=0)
    max_distance_m: float | None = Field(None, gt=0)
    throw_ratio_min: float | None = Field(None, gt=0)
    throw_ratio_max: float | None = Field(None, gt=0)
    image_aspect_ratio: float | None = Field(None, gt=0)
    # a projector's lens shift range (% of the image, either way) and keystone range (degrees,
    # either way); 0 = it has none (graph/devices_native.py SPEC_FIELDS)
    lens_shift_v_max_pct: float | None = Field(None, ge=0, le=200)
    lens_shift_h_max_pct: float | None = Field(None, ge=0, le=200)
    keystone_v_max_deg: float | None = Field(None, ge=0, le=89)
    keystone_h_max_deg: float | None = Field(None, ge=0, le=89)
    weight_kg: float | None = Field(None, gt=0)
    power_watts: float | None = Field(None, gt=0)
    fixture_type: str | None = None
    channel_mode: str | None = None
    footprint_channels: int | None = Field(None, ge=1)
    default_gel: str | None = None
    power_inlet: str | None = None


class AudioDeviceCreate(AudioDeviceBase):
    pass


class AudioDeviceUpdate(AudioDeviceBase):
    name: str | None = None
    device_type: str | None = None
    position: int | None = None
    notes: str | None = None
    input_override: int | None = Field(None, ge=0)
    output_override: int | None = Field(None, ge=0)


class AudioDeviceRead(AudioDeviceBase):
    model_config = ConfigDict(from_attributes=True)

    # reads show the established {direction, connector, count} shape (see AudioDevicePortRead)
    ports: list[AudioDevicePortRead] | None = []
    id: UUID
    job_id: UUID | None = None
    patch_point_count: int = 0
    input_override: int | None = None
    output_override: int | None = None
    input_default: int | None = None
    output_default: int | None = None
    input_count: int | None = None
    output_count: int | None = None
    input_source: str | None = None
    output_source: str | None = None
    stockwire_inputs: int | None = None
    stockwire_outputs: int | None = None
    stockwire_connectors: list[str] = []
    weight_kg_effective: float | None = None
    weight_source: str | None = None
    power_watts_effective: float | None = None
    power_source: str | None = None


__all__ = [
    "ProductionJobBase",
    "ProductionJobCreate",
    "ProductionJobUpdate",
    "ProductionJobRead",
    "AudioChannelPatchBase",
    "AudioChannelPatchCreate",
    "AudioChannelPatchUpdate",
    "AudioChannelPatchRead",
    "ChannelPatchPointBase",
    "ChannelPatchPointCreate",
    "ChannelPatchPointUpdate",
    "ChannelPatchPointRead",
    "OutputPatchPointBase",
    "OutputPatchPointCreate",
    "OutputPatchPointUpdate",
    "OutputPatchPointRead",
    "ChannelListOutputBase",
    "ChannelListOutputCreate",
    "ChannelListOutputUpdate",
    "ChannelListOutputRead",
    "PatchSheetChannel",
    "PatchSheetRead",
    "ExportPluginInfo",
    "StagePlotElementBase",
    "StagePlotElementCreate",
    "StagePlotElementUpdate",
    "StagePlotElementRead",
    "AudioDeviceBase",
    "AudioDeviceCreate",
    "AudioDeviceUpdate",
    "AudioDeviceRead",
]

AudioChannelPatchRead.model_rebuild()
ChannelListOutputRead.model_rebuild()
