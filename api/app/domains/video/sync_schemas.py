"""Wire shapes for the video sync protocol.

Two directions are deliberately asymmetric. Stagewire -> utility carries the
full config including decrypted stream keys (the utility is an authenticated
sync target, not a crew view); utility -> Stagewire carries read-only telemetry
and proposed values with all secret fields stripped before validation.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domains.video.schemas import DeviceVideoConfig

_SECRET_KEYS = {"secret", "key", "password", "passphrase", "stream_key", "api_password"}


def strip_secrets(value):
    """Recursively drop secret-looking keys from an untrusted payload."""
    if isinstance(value, dict):
        return {k: strip_secrets(v) for k, v in value.items() if k.lower() not in _SECRET_KEYS}
    if isinstance(value, list):
        return [strip_secrets(item) for item in value]
    return value


class VideoSnapshotProfile(BaseModel):
    """A streaming destination as sent to the utility, including its key."""

    slot: str
    platform: str = ""
    protocol: str = "rtmp"
    primary_url: str = ""
    backup_url: str = ""
    bitrate_kbps: int | None = None
    quality: str = ""
    active: bool = False
    secret: str = ""


class VideoSnapshotDevice(BaseModel):
    device_id: UUID
    name: str
    kind: str
    identifier: str | None = None
    config: DeviceVideoConfig
    streaming: list[VideoSnapshotProfile] = Field(default_factory=list)
    # Source / MultiView labels keyed by "mv/<multiview>/<window>".
    labels: dict[str, str] = Field(default_factory=dict)


class VideoAssignmentSnapshot(BaseModel):
    job_id: UUID
    assignment_id: UUID
    revision: int
    devices: list[VideoSnapshotDevice] = Field(default_factory=list)


class VideoAssignmentCreate(BaseModel):
    utility_id: UUID
    job_id: UUID


class VideoAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    utility_id: UUID
    job_id: UUID
    enabled: bool
    device_count: int = 0
    last_pushed_at: datetime | None
    applied_revision: int
    last_error: str
    created_at: datetime


class TelemetryDevice(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=255)
    device_id: UUID | None = None
    transport: str | None = None
    stream_status: str | None = None
    bitrate_kbps: int | None = None
    dropped_frames: int | None = None
    remaining_seconds: int | None = None
    # Observed non-secret configuration, used to detect post-sync changes.
    config: dict = Field(default_factory=dict)
    streaming: list[dict] = Field(default_factory=list)
    labels: dict[str, str] = Field(default_factory=dict)
    observed_at: datetime | None = None

    @field_validator("config", "streaming", "labels", mode="before")
    @classmethod
    def _no_secrets(cls, value):
        # Preserve the declared shape: an empty list must stay a list, not turn
        # into the dict used for missing/None values.
        return {} if value is None else strip_secrets(value)


class VideoTelemetryIngest(BaseModel):
    assignment_id: UUID
    revision: int = -1
    devices: list[TelemetryDevice] = Field(default_factory=list, max_length=256)


class DiscoveryRequest(BaseModel):
    utility_id: UUID
    kind: str = Field("atem", pattern="^(atem)$")


class DiscoveryResult(BaseModel):
    request_id: str = Field(..., min_length=1, max_length=128)
    kind: str = Field("atem", pattern="^(atem)$")
    devices: list[dict] = Field(default_factory=list, max_length=256)


class VideoTelemetryOut(BaseModel):
    utility_id: UUID
    job_id: UUID | None
    identifier: str
    device_id: UUID | None
    payload: dict
    observed_at: datetime | None
    received_at: datetime


class VideoProposalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    assignment_id: UUID
    utility_id: UUID
    job_id: UUID
    identifier: str
    device_id: UUID | None
    kind: str
    path: str
    proposed: dict
    previous: dict
    status: str
    detected_at: datetime
    resolved_at: datetime | None
    created_at: datetime
