from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VideoPatchPointBase(BaseModel):
    position: int = 0
    connector: str | None = None
    patch_label: str | None = None
    notes: str | None = None
    device_id: UUID | None = None
    source_port: str | None = None
    input_port: str | None = None
    # the socket within source_port / input_port when the port has several (issue #263)
    source_socket: int | None = None
    input_socket: int | None = None


class VideoPatchPointCreate(VideoPatchPointBase):
    pass


class VideoPatchPointUpdate(VideoPatchPointBase):
    position: int | None = None


class VideoPatchPointRead(VideoPatchPointBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    input_id: UUID


class VideoInputBase(BaseModel):
    input_number: int | None = Field(None, ge=1)
    source_label: str = ""
    source_type: str = "camera"
    connector: str = "sdi"
    notes: str = ""
    stockwire_product_id: str | None = None
    stockwire_product_name: str | None = None
    # Signal metadata for the video row. Stored as graph-node attributes (no dedicated column),
    # surfaced here so the legacy video-lists endpoint and exports stay truthful.
    resolution: str | None = None
    frame_rate: str | None = None
    signal_format: str | None = None
    color_space: str | None = None
    aspect_ratio: str | None = None


class VideoInputCreate(VideoInputBase):
    pass


class VideoInputUpdate(VideoInputBase):
    source_label: str | None = None
    source_type: str | None = None
    connector: str | None = None
    notes: str | None = None


class VideoInputRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    list_id: UUID
    input_number: int
    source_label: str
    source_type: str
    connector: str
    notes: str
    stockwire_product_id: str | None = None
    stockwire_product_name: str | None = None
    resolution: str | None = None
    frame_rate: str | None = None
    signal_format: str | None = None
    color_space: str | None = None
    aspect_ratio: str | None = None
    patch_points: list[VideoPatchPointRead] = []


class VideoOutputPatchPointBase(BaseModel):
    source_port: str | None = None
    input_port: str | None = None
    source_socket: int | None = None
    input_socket: int | None = None
    position: int = 0
    connector: str | None = None
    patch_label: str | None = None
    notes: str | None = None
    device_id: UUID | None = None


class VideoOutputPatchPointCreate(VideoOutputPatchPointBase):
    pass


class VideoOutputPatchPointUpdate(VideoOutputPatchPointBase):
    position: int | None = None


class VideoOutputPatchPointRead(VideoOutputPatchPointBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    output_id: UUID
    parent_id: UUID | None = None


class VideoOutputBase(BaseModel):
    output_number: int | None = Field(None, ge=1)
    name: str = ""
    destination_label: str = ""
    connector: str = "sdi"
    notes: str = ""
    resolution: str | None = None
    frame_rate: str | None = None
    signal_format: str | None = None
    color_space: str | None = None
    aspect_ratio: str | None = None


class VideoOutputCreate(VideoOutputBase):
    pass


class VideoOutputUpdate(VideoOutputBase):
    name: str | None = None
    destination_label: str | None = None
    connector: str | None = None
    notes: str | None = None


class VideoOutputRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    list_id: UUID
    output_number: int
    name: str
    destination_label: str
    connector: str
    notes: str
    resolution: str | None = None
    frame_rate: str | None = None
    signal_format: str | None = None
    color_space: str | None = None
    aspect_ratio: str | None = None
    patch_points: list[VideoOutputPatchPointRead] = []


class VideoBulkInputs(BaseModel):
    quantity: int = Field(4, ge=1, le=200)
    start_number: int = Field(1, ge=1)
    prefix: str = Field("Cam", max_length=255)
    source_type: str = "camera"
    connector: str = "sdi"
    device_id: UUID | None = None


class VideoBulkOutputs(BaseModel):
    quantity: int = Field(4, ge=1, le=200)
    start_number: int = Field(1, ge=1)
    prefix: str = Field("Out", max_length=255)
    connector: str = "sdi"
    device_id: UUID | None = None


class VideoInputListBase(BaseModel):
    name: str = Field("Camera inputs", max_length=255)


class VideoInputListCreate(VideoInputListBase):
    pass


class VideoInputListUpdate(BaseModel):
    name: str | None = Field(None, max_length=255)
    switcher_product_id: str | None = None
    switcher_product_name: str | None = None
    switcher_inputs: int | None = Field(None, ge=0)
    switcher_outputs: int | None = Field(None, ge=0)


class VideoInputListRead(VideoInputListBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID | None = None
    position: int
    switcher_product_id: str | None = None
    switcher_product_name: str | None = None
    switcher_inputs: int | None = None
    switcher_outputs: int | None = None
    inputs: list[VideoInputRead] = []
    outputs: list[VideoOutputRead] = []


class VideoChainStep(BaseModel):
    device_id: UUID
    connector: str | None = ""
    patch_label: str | None = ""
    notes: str | None = ""
    source_port: str | None = ""
    input_port: str | None = ""
    # Index of the earlier step this one takes its signal from. None means it takes it
    # straight from the output. Several steps can share a parent: a split or a passthrough.
    parent_index: int | None = None


class VideoChain(BaseModel):
    steps: list[VideoChainStep] = []


class VideoSheetRow(BaseModel):
    key: str
    list_name: str
    kind: str
    number: int
    label: str
    detail: str
    connector: str
    patch_label: str
    step: int
    steps: int
    notes: str


class VideoSheet(BaseModel):
    device_id: UUID
    name: str
    device_type: str
    rows: list[VideoSheetRow]


# --- Production switcher / recorder / encoder integration ---------------------------------

VIDEO_CONNECTORS = {"sdi", "hdmi", "ndi", "srt", "optical_fiber", "other"}
VIDEO_DIRECTIONS = {"in", "out", "both"}
BUS_KINDS = {"me", "program", "preview", "usk", "dsk", "aux", "media", "multiview"}
DEVICE_ROLES = {
    "switcher",
    "recorder",
    "player",
    "encoder",
    "converter",
    "camera",
    "display",
    "other",
}


class VideoPort(BaseModel):
    """Physical or network endpoint on a compound video device."""

    id: str = Field(..., max_length=128)
    connector: str = "sdi"
    direction: str = "both"
    formats: list[str] = Field(default_factory=list)
    label: str = ""


class VideoSwitcherBus(BaseModel):
    """Internal switcher layer, decoupled from physical sockets."""

    id: str = Field(..., max_length=128)
    kind: str = "aux"
    index: int = 0
    name: str = ""
    source: str | None = None
    color: str | None = None
    notes: str = ""


class MultiViewWindow(BaseModel):
    index: int = Field(..., ge=0)
    source: str | None = None
    label: str = ""
    # True when the label was derived from the source (autofill/picker) and
    # should follow later renames of that source. A hand-typed label stays put.
    label_follow: bool = False
    tally: bool = False
    audio_meter: bool = False


class MultiViewConfig(BaseModel):
    id: str = Field(..., max_length=128)
    name: str = ""
    layout: str = "2x2"
    windows: list[MultiViewWindow] = Field(default_factory=list, max_length=64)
    configurable_layout: bool = False


class StreamingProfile(BaseModel):
    """Non-secret part of an encoder destination; the key lives in VideoStreamSecret."""

    slot: str = Field(..., max_length=64)
    platform: str = ""
    protocol: str = "rtmp"
    primary_url: str = ""
    backup_url: str = ""
    bitrate_kbps: int | None = None
    quality: str = ""
    active: bool = False
    has_secret: bool = False


class StreamingProfileUpdate(BaseModel):
    platform: str | None = None
    protocol: str | None = None
    primary_url: str | None = None
    backup_url: str | None = None
    bitrate_kbps: int | None = None
    quality: str | None = None
    active: bool | None = None
    # Blank/None leaves an existing stored secret untouched.
    secret: str | None = None


class DeviceVideoConfig(BaseModel):
    role: str = "switcher"
    system_standard: str | None = None
    per_input_scalers: bool = False
    ports: list[VideoPort] = Field(default_factory=list)
    buses: list[VideoSwitcherBus] = Field(default_factory=list)
    multiviews: list[MultiViewConfig] = Field(default_factory=list)
    streaming: list[StreamingProfile] = Field(default_factory=list)
    tally_protocol: str | None = None
    sync_driver: str | None = None
    spec_source: str | None = None
    # The ATEM mixer this device represents, chosen in the video setup dialog.
    atem_host: str | None = None
    atem_model: str | None = None


class DeviceVideoConfigUpdate(BaseModel):
    role: str | None = None
    system_standard: str | None = None
    per_input_scalers: bool | None = None
    ports: list[VideoPort] | None = None
    buses: list[VideoSwitcherBus] | None = None
    multiviews: list[MultiViewConfig] | None = None
    tally_protocol: str | None = None
    sync_driver: str | None = None
    atem_host: str | None = None
    atem_model: str | None = None


class FormatIssue(BaseModel):
    severity: str
    message: str
    source_device_id: UUID | None = None
    source_port: str | None = None
    target_device_id: UUID | None = None
    target_port: str | None = None
    expected: str | None = None
    actual: str | None = None


class FormatValidation(BaseModel):
    standard: str | None = None
    per_input_scalers: bool = False
    issues: list[FormatIssue] = Field(default_factory=list)


class DiscoveredDevice(BaseModel):
    id: UUID
    identifier: str
    kind: str
    name: str
    status: str
    device_id: UUID | None = None
    payload: dict = Field(default_factory=dict)
    last_seen_at: datetime


class DiscoveryIngest(BaseModel):
    identifier: str = Field(..., max_length=255)
    kind: str = "other"
    name: str = ""
    ip: str | None = None
    mac: str | None = None
    serial: str | None = None
    capabilities: dict = Field(default_factory=dict)
    observed_at: datetime | None = None
