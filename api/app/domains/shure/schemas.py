"""Pydantic v2 schemas for the Shure wireless REST surface and Link WS messages.

Only the wire/validation shapes live here. The data itself is stored as free-form JSON
attributes on ``GraphDevice`` rows (see ``service.py``), so there is no ORM model to read
from; every schema uses plain fields rather than ``from_attributes``.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# The three independent Shure CHAN_NAME policies. Mixing Station name sync is NOT one of
# these: it keeps its own per-list ``MicPlan.config.live_names`` toggle, so turning Shure
# naming off/on never requires (or changes) the console scribble-strip sync.
ShureNameMode = Literal["disabled", "static_patch", "dynamic_performer"]
SHURE_NAME_MODES: tuple[str, ...] = ("disabled", "static_patch", "dynamic_performer")
DEFAULT_SHURE_NAME_MODE: ShureNameMode = "disabled"
# A channel with SHURE_INHERIT_MODE uses its channel list's shure_default_name_mode. The
# server always resolves it before handing a mode to Link or the routing read.
SHURE_INHERIT_MODE = "inherit"
ShureStoredNameMode = Literal["inherit", "disabled", "static_patch", "dynamic_performer"]
LIST_DEFAULT_NAME_MODE_KEY = "shure_default_name_mode"

# Shure receivers speak the ASCII control protocol on this TCP port. It is a property of the
# protocol, not app configuration, so it is a constant; a receiver may override it per device.
SHURE_DEFAULT_PORT = 2202
# Free-form ``GraphDevice.kind`` for a Shure receiver unit (one output port per RF channel).
SHURE_KIND = "wireless_receiver"


class ShureReceiverCreate(BaseModel):
    """Body for adding a receiver to a job's graph."""

    name: str = Field(..., min_length=1, max_length=255)
    model: str = "ULXD4Q"
    ip: str = ""
    rf_band: str = ""
    channel_count: int = Field(2, ge=1, le=64)
    dante: bool = False
    encryption: bool = False
    port: int = Field(SHURE_DEFAULT_PORT, ge=1, le=65535)
    # Provenance when the receiver was prefilled from a Stockwire product. Stored as graph
    # attributes (not inside ``attributes.shure``) so it matches the channel/device convention.
    stockwire_product_id: str | None = None
    stockwire_product_name: str | None = None


class ShureReceiverModelCreate(BaseModel):
    """Body for adding a user-defined receiver model preset (global catalog)."""

    model: str = Field(..., min_length=1, max_length=64)
    channel_count: int = Field(2, ge=1, le=64)
    dante: bool = False
    encryption: bool = False


class ShureReceiverModelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    model: str
    channel_count: int
    dante: bool
    encryption: bool


class ShureRfBandCreate(BaseModel):
    """Body for adding a user-defined RF band preset (just the code)."""

    code: str = Field(..., min_length=1, max_length=64)


class ShureRfBandRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str


class ShureObservedSnapshot(BaseModel):
    """Snapshot of ONE Link ``shure.status`` receiver row, saved to ``attributes.shure.observed``.

    ``extra="allow`` keeps any telemetry a newer Link adds. ``channels`` stays a list of free
    dicts because Link reports them as such (and the web app has already split the combined
    ``group_channel`` string into ``group`` / ``channel_number`` before sending).
    """

    model_config = ConfigDict(extra="allow")

    device_id: str = ""
    ip: str = ""
    reachable: bool = False
    model: str = ""
    rf_band: str = ""
    firmware: str = ""
    error: str = ""
    channels: list[dict] = Field(default_factory=list)


class ShureReceiverRead(BaseModel):
    device_id: UUID
    name: str
    model: str = ""
    ip: str = ""
    port: int = SHURE_DEFAULT_PORT
    rf_band: str = ""
    channel_count: int = 1
    dante: bool = False
    encryption: bool = False
    # Provenance when this receiver was added from Stockwire (issue #198, phase 2).
    stockwire_product_id: str = ""
    stockwire_product_name: str = ""
    # Reserved for the deferred verification layer: what Link last observed on the LAN.
    observed: dict = Field(default_factory=dict)


class ShureChannelMapping(BaseModel):
    """One wireless channel resolved from the graph to a Mixing Station strip."""

    channel_id: UUID
    channel_number: int
    # Mixing Station addresses strips 0-based (``ch.{n-1}``), hence channel_number - 1.
    mixer_strip: int
    source_label: str = ""
    input_type: str = "wireless"
    receiver_id: str = ""
    receiver_channel: int = 0
    name_mode: ShureNameMode = DEFAULT_SHURE_NAME_MODE
    # True when the channel has no explicit mode and is inheriting the list default. The UI
    # shows "Use list default" in that case instead of the resolved value.
    name_mode_inherited: bool = False
    static_label: str = ""
    # The graph-resolved ConnectionEdge ids from the receiver output to this channel.
    path_edge_ids: list[str] = Field(default_factory=list)
    resolved: bool = False


class ShureReceiverSlot(BaseModel):
    """Who occupies one RF slot of a receiver, across ALL channel lists in the job.

    Receivers are job-scoped, so a slot bound by a channel in another list still counts as
    taken. Kept separate from ``channels[]`` (which is list-scoped) so the routing response's
    existing shape and every consumer of it are unchanged.
    """

    receiver_id: str
    channel: int
    channel_id: str
    channel_number: int = 0
    source_label: str = ""
    static_label: str = ""


class ShureRoutingRead(BaseModel):
    job_id: UUID
    list_id: UUID
    receivers: list[ShureReceiverRead] = Field(default_factory=list)
    channels: list[ShureChannelMapping] = Field(default_factory=list)
    receiver_slots: list[ShureReceiverSlot] = Field(default_factory=list)


class ShureConnectBody(BaseModel):
    """Bind a wireless channel to a receiver slot (receiver_id="" disconnects)."""

    channel_id: UUID
    receiver_id: str | None = None
    receiver_channel: int = Field(0, ge=0)
    name_mode: ShureStoredNameMode | None = None
    static_label: str | None = None


class ShureNameConfigBody(BaseModel):
    name_mode: ShureStoredNameMode
    static_label: str = ""


# --- Link <-> server wire messages ------------------------------------------------------------


class ShureAssignmentReceiver(BaseModel):
    device_id: str
    name: str = ""
    model: str = ""
    ip: str = ""
    port: int = SHURE_DEFAULT_PORT
    rf_band: str = ""
    channel_count: int = 1
    dante: bool = False


class ShureAssignmentChannel(BaseModel):
    channel_number: int
    mixer_strip: int
    receiver_id: str
    receiver_channel: int
    name_mode: ShureNameMode
    static_label: str = ""
    source_label: str = ""
    path_edge_ids: list[str] = Field(default_factory=list)


class ShureAssignment(BaseModel):
    """``shure.assignment`` payload, one per served job (utility_only on the WS)."""

    job_id: str
    receivers: list[ShureAssignmentReceiver] = Field(default_factory=list)
    channels: list[ShureAssignmentChannel] = Field(default_factory=list)
    # Informational only: the per-list Mixing Station live-names switch. Shure naming is
    # independent of it and is never gated on this value.
    live_names: bool = True


class ShureReceiverStatusIngest(BaseModel):
    model_config = ConfigDict(extra="allow")

    device_id: str = ""
    ip: str = ""
    reachable: bool = False
    model: str = ""
    rf_band: str = ""
    firmware: str = ""
    channels: list[dict] = Field(default_factory=list)
    error: str = ""


class ShureStatusIngest(BaseModel):
    """Link's lightweight Shure receiver/metering report (no showday dashboard).

    ``extra="allow`` keeps a newer Link's extra fields from being dropped while still
    validating the fields the server relies on. Malformed reports are ignored, never fatal.
    """

    model_config = ConfigDict(extra="allow")

    job_id: UUID
    receivers: list[ShureReceiverStatusIngest] = Field(default_factory=list)
    names: list[dict] = Field(default_factory=list)
    error: str = ""


class ShureDiscoveredDevice(BaseModel):
    model_config = ConfigDict(extra="allow")

    identifier: str = ""
    ip: str = ""
    model: str = ""
    rf_band: str = ""
    channel_count: int = 0
    firmware: str = ""


class ShureDiscoveryResult(BaseModel):
    """Link's answer to ``shure.discover``.

    ``ranges`` / ``scanned`` / ``total`` say what was swept (Link protocol 27+), so the setup UI
    can say "Scanned 192.168.1.0/24 (254 addresses)". ``error`` explains a range Link could not
    parse. An older Link sends only ``devices``; the defaults keep that valid.
    """

    request_id: str = Field(default="", max_length=64)
    kind: str = "shure"
    devices: list[ShureDiscoveredDevice] = Field(default_factory=list, max_length=1024)
    ranges: list[str] = Field(default_factory=list, max_length=64)
    scanned: int = Field(default=0, ge=0)
    total: int = Field(default=0, ge=0)
    error: str = Field(default="", max_length=512)


class ShureDiscoveryProgress(BaseModel):
    """``shure.discover.progress`` from Link (protocol 27+): how far a scan has come."""

    request_id: str = Field(default="", max_length=64)
    kind: str = "shure"
    ranges: list[str] = Field(default_factory=list, max_length=64)
    scanned: int = Field(default=0, ge=0)
    total: int = Field(default=0, ge=0)
    found: int = Field(default=0, ge=0)


class ShureDiscoverBody(BaseModel):
    """A discovery request targets ONE utility, mirroring video.discover (§11).

    ``ranges`` is the operator's optional IP range text (``192.168.1.0/24``, ``10.0.0.5-40``, one
    IP, several separated by commas). Empty means "this Link's own networks". Link parses and
    bounds it; the API only caps its length, so a Link with newer syntax needs no API change.
    """

    utility_id: UUID
    ranges: str = Field(default="", max_length=256)
