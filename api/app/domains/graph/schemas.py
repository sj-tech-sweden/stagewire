from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer

Domain = Literal["audio", "lighting", "video", "power", "rigging", "other"]
Signal = Literal["audio", "video", "dmx", "power", "data", "link"]


class Port(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    # "both" is a bidirectional connector. topology.validate_edge already accepts "both" on either
    # end of an edge, and the legacy connector-group editor splits such a group into an in/out
    # pair on write; the schema used to be the only place that rejected it. Template-made video
    # devices keep a single "both" port (see docs/freeshow-bridge.md).
    direction: Literal["in", "out", "both"]
    signal: Signal | None = None
    connector: str | None = None
    channels: int | None = Field(default=None, ge=1)
    max_connections: int | None = Field(default=None, ge=1)
    # An interface name (e.g. "dSnake", "dSnake Expander"); a port without one has no label. The
    # frontend sends null for those, so this must accept Optional rather than a bare str.
    label: str | None = None
    # dSnake link role (see audio/dsnake.py): "uplink" attaches a box to its parent, "downlink"
    # offers a chain downstream (a console dSNAKE/SLink port, a stagebox EXPANDER), "monitor" feeds
    # a personal monitor system (ME). Optional: devices made before roles existed are inferred.
    role: Literal["uplink", "downlink", "monitor"] | None = None
    # The longest cable allowed on this link in metres (from the catalog, or typed); the dSnake
    # hop check uses it instead of the 100 m default. Absent when unknown.
    max_cable_m: float | None = Field(default=None, gt=0, le=1000)
    # --- Video I/O metadata (issue #195) -----------------------------------------------------
    # A connector's signal standard, resolution/frame-rate hint and logical role. All are hints:
    # nothing validates a cable against them, they simply make the I/O patch readable. Optional,
    # and omitted from stored JSON when unset (see the serializer) so old ports gain no null keys.
    protocol: str | None = Field(default=None, max_length=32)
    resolution: str | None = Field(default=None, max_length=32)
    frame_rate: str | None = Field(default=None, max_length=32)
    video_role: Literal["pgm", "aux", "confidence", "camera", "playback"] | None = None
    # Optional per-connector FreeShow target. The device-level binding (what a Link correlates
    # against its local FreeShow instance) lives in attributes.freeshow and is surfaced below.
    freeshow_output_id: str | None = Field(default=None, max_length=128)
    stage_layout: str | None = Field(default=None, max_length=128)

    @model_serializer(mode="wrap")
    def _omit_unset_optionals(self, handler):
        # Unset role / cable limit / video metadata are simply absent, so ports stored before they
        # existed (and the exact port shapes clients and tests already rely on) do not gain
        # ``null`` keys. The original optional fields (signal, connector, ...) keep their stored
        # null keys — changing those would rewrite every existing port on the next save.
        data = handler(self)
        for key in (
            "role",
            "max_cable_m",
            "protocol",
            "resolution",
            "frame_rate",
            "video_role",
            "freeshow_output_id",
            "stage_layout",
        ):
            if data.get(key) is None:
                data.pop(key, None)
        return data


class GraphDeviceBase(BaseModel):
    domain: Domain
    kind: str = Field(default="", max_length=64)
    name: str = Field(min_length=1, max_length=255)
    notes: str = ""
    position: int = 0
    attributes: dict = Field(default_factory=dict)
    ports: list[Port] = Field(default_factory=list)
    canvas_x_cm: float | None = None
    canvas_y_cm: float | None = None
    canvas_rotation: float = 0.0
    # the floor it stands on (GraphDevice.canvas_level); None = auto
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


class GraphDeviceCreate(GraphDeviceBase):
    pass


class GraphDeviceUpdate(BaseModel):
    domain: Domain | None = None
    kind: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    notes: str | None = None
    position: int | None = None
    attributes: dict | None = None
    ports: list[Port] | None = None
    canvas_x_cm: float | None = None
    canvas_y_cm: float | None = None
    canvas_rotation: float | None = None
    # an explicit null puts it back on auto
    canvas_level: str | None = Field(default=None, max_length=64)
    canvas_elevation_cm: float | None = Field(default=None, ge=0, le=100000)
    size_z_cm: float | None = Field(default=None, gt=0, le=100000)
    canvas_pitch: float | None = Field(default=None, ge=-90, le=90)
    canvas_roll: float | None = Field(default=None, ge=-180, le=180)
    case_parent_id: UUID | None = None
    stockwire_product_id: str | None = None
    stockwire_product_name: str | None = None
    stockwire_device_id: str | None = None
    stockwire_booked: bool | None = None
    expected_revision: int = Field(ge=1)

    @field_validator("canvas_pitch", "canvas_roll")
    @classmethod
    def _angle_not_null(cls, value: float | None) -> float:
        # Optional so a PATCH may leave them out, but the columns are NOT NULL (an angle of 0 is
        # "level"): an explicit null would only fail later as a 500 on flush, so refuse it here.
        if value is None:
            raise ValueError("send 0 for level, not null")
        return value


class AssetBind(BaseModel):
    """Bind a scanned/typed code or a selected Stockwire inventory asset.

    Resolution against Stockwire is best-effort; the raw ``code`` is always kept separately for
    crew scan lookup. ``asset_id`` identifies a picker selection when present.
    """

    code: str = Field(min_length=1, max_length=255)
    asset_id: str | None = Field(default=None, max_length=255)
    tag: str | None = None
    serial: str | None = None
    barcode: str | None = None
    qr_code: str | None = None
    rfid: str | None = None
    description: str | None = None
    expected_revision: int = Field(ge=1)


class GraphDeviceRead(GraphDeviceBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID | None = None
    venue_id: UUID | None = None
    stockwire_request_status: str | None = None
    legacy_ref: str | None = None
    # Stored on the node's ``attributes`` (not a column); surfaced here so the frontend can
    # find the gear a channel/video list auto-minted (e.g. a mixer) and avoid creating duplicates.
    sound_list_id: UUID | None = None
    video_list_id: UUID | None = None
    # The optional FreeShow endpoint binding, copied out of ``attributes`` by ``_device_payload``.
    # Declared here (not just added to the dict) because Pydantic's response_model would otherwise
    # drop it as an unknown extra on every read — exactly the reason sound_list_id lives here too.
    freeshow: dict | None = None
    created_at: datetime
    revision: int


class ConnectionEdgeBase(BaseModel):
    signal: Signal
    src_device_id: UUID
    src_port: str
    dst_device_id: UUID
    dst_port: str
    channels: int = Field(default=1, ge=1)
    phase: Literal["L1", "L2", "L3"] | None = None
    cable_label: str = ""
    notes: str = ""
    attributes: dict = Field(default_factory=dict)


class ConnectionEdgeCreate(ConnectionEdgeBase):
    pass


class ConnectionEdgeUpdate(BaseModel):
    channels: int | None = Field(default=None, ge=1)
    phase: Literal["L1", "L2", "L3"] | None = None
    cable_label: str | None = None
    notes: str | None = None
    attributes: dict | None = None
    expected_revision: int = Field(ge=1)


class ConnectionEdgeRead(ConnectionEdgeBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID | None = None
    venue_id: UUID | None = None
    revision: int


class GraphRead(BaseModel):
    devices: list[GraphDeviceRead]
    edges: list[ConnectionEdgeRead]


class IssueRead(BaseModel):
    code: str
    message: str
    edge_id: str | None = None
    device_id: str | None = None


class HopRead(BaseModel):
    depth: int
    device_id: str
    edge: ConnectionEdgeRead


class TraceRead(BaseModel):
    root: str
    direction: Literal["upstream", "downstream"]
    hops: list[HopRead]
    truncated: bool = False
    issues: list[IssueRead] = []


class PhaseLoadRead(BaseModel):
    L1: float
    L2: float
    L3: float
    imbalance_pct: float
    limit_w: float


class BackfillRead(BaseModel):
    devices: int
    edges: int
    skipped: int
    updated: int = 0
    removed: int = 0
    notes: list[str] = []


class StockwireSpecsFillRead(BaseModel):
    """Result of "Update from Stockwire": how many Stockwire-linked devices were looked at, how many
    gained size / weight / power, and how many products Stockwire could not return."""

    checked: int
    updated: int
    failed_products: int = 0


# --- patching (issue #263) --------------------------------------------------------------------


class PatchEnd(BaseModel):
    """One side of a patch: a device's port and, on a multi-socket port, the socket."""

    device_id: UUID
    port_id: str = Field(min_length=1, max_length=64)
    socket: int | None = Field(default=None, ge=1)


class PatchOwner(BaseModel):
    """The chain a patch belongs to: a channel's input chain or a bus's output chain."""

    kind: Literal["channel", "output"]
    id: UUID


class PatchRequest(BaseModel):
    """``POST /graph/patch``: src (an output socket) -> dst (an input socket).

    With an ``owner`` the patch is written into that chain; without one it is a plain cable.
    ``move`` frees whatever holds either socket instead of answering 409 ``socket_in_use``.
    """

    src: PatchEnd
    dst: PatchEnd
    signal: Literal["audio", "video"] = "audio"
    owner: PatchOwner | None = None
    move: bool = False
    connector: str | None = Field(default=None, max_length=64)
    patch_label: str | None = Field(default=None, max_length=255)


class PatchResult(BaseModel):
    owner: PatchOwner | None = None
    edge_id: UUID | None = None
    # other channels / buses the move took the socket from
    moved: list[str] = []
