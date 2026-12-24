from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FixtureBase(BaseModel):
    device_name: str | None = None
    fixture_type_id: UUID | None = None
    fixture_mode_id: UUID | None = None
    rigging_point_id: UUID | None = None
    power_node_id: UUID | None = None
    power_connector: str | None = None
    universe: int | None = Field(None, ge=1)
    dmx_address: int | None = Field(None, ge=1, le=512)
    fixture_type: str | None = None
    channel_mode: str | None = None
    footprint: int | None = Field(None, ge=1, le=512)
    location: str | None = None
    gel: str | None = None
    purpose: str | None = None
    notes: str | None = None


class FixtureCreate(FixtureBase):
    pass


class FixtureUpdate(FixtureBase):
    pass


class FixtureRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID | None = None
    position: int
    device_id: UUID | None = None
    device_name: str | None = None
    universe: int | None = None
    dmx_address: int | None = None
    fixture_type: str = ""
    channel_mode: str = ""
    footprint: int | None = None
    location: str = ""
    gel: str = ""
    purpose: str = ""
    notes: str = ""
    import_batch_id: UUID | None = None
    fixture_type_id: UUID | None = None
    fixture_mode_id: UUID | None = None
    rigging_point_id: UUID | None = None
    power_node_id: UUID | None = None
    power_connector: str = ""
    dmx_conflict: bool = False
    dmx_overflow: bool = False


class IdentifyChannel(BaseModel):
    """One channel identify drives: ``offset`` is 1-based within the mode, ``value`` the level."""

    offset: int = Field(..., ge=1, le=512)
    value: int = Field(255, ge=0, le=255)


# The channel attributes the 3D view understands (live lighting). Kept small on purpose: what a
# basic visualiser can show (output, colour, where the beam points, how wide). A "_fine" channel is
# the low byte of the one before it (16-bit). Shutter, gobos and colour wheels are left out: their
# DMX ranges differ per fixture, so a wrong reading would show light that is not there. Keep in
# step with web/src/utils/fixtureVisual.js VISUAL_ATTRIBUTES.
VisualAttribute = Literal[
    "dimmer",
    "dimmer_fine",
    "red",
    "green",
    "blue",
    "white",
    "amber",
    "lime",
    "uv",
    "cyan",
    "magenta",
    "yellow",
    "pan",
    "pan_fine",
    "tilt",
    "tilt_fine",
    "zoom",
]


class VisualChannel(BaseModel):
    """One channel the 3D view reads: ``offset`` is 1-based within the mode."""

    offset: int = Field(..., ge=1, le=512)
    attribute: VisualAttribute


class FixtureVisual(BaseModel):
    """How to draw a fixture of this mode from live DMX. Empty channels = no layout (drawn dark).

    Angles in degrees. ``beam_deg`` is the beam with the zoom channel at 0 (or the only beam
    without a zoom channel) and ``beam_full_deg`` the beam with it at full, which may be the
    narrower one; ``pan_deg``/``tilt_deg`` the full travel, so DMX half is the centre. None = the
    view's default (25 deg beam, 540 pan, 270 tilt).
    """

    channels: list[VisualChannel] = Field(default_factory=list, max_length=32)
    beam_deg: float | None = Field(None, gt=0, le=180)
    beam_full_deg: float | None = Field(None, gt=0, le=180)
    pan_deg: float | None = Field(None, gt=0, le=720)
    tilt_deg: float | None = Field(None, gt=0, le=720)

    @model_validator(mode="after")
    def _one_channel_per_attribute(self):
        seen = [c.attribute for c in self.channels]
        if len(seen) != len(set(seen)):
            raise ValueError("Each attribute can be on one channel only")
        return self


class FixtureModeCreate(BaseModel):
    name: str = Field("", max_length=128)
    footprint: int = Field(..., ge=1, le=512)


class FixtureModeUpdate(BaseModel):
    name: str | None = Field(None, max_length=128)
    footprint: int | None = Field(None, ge=1, le=512)
    identify_channels: list[IdentifyChannel] | None = Field(None, max_length=8)
    visual: FixtureVisual | None = None


class FixtureModeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    fixture_type_id: UUID
    name: str
    footprint: int
    position: int = 0
    identify_channels: list[IdentifyChannel] = []
    visual: FixtureVisual = Field(default_factory=FixtureVisual)

    @field_validator("identify_channels", mode="before")
    @classmethod
    def _none_is_empty(cls, value):
        # A mode built in memory (not yet flushed) has no column default applied yet.
        return [] if value is None else value

    @field_validator("visual", mode="before")
    @classmethod
    def _none_is_no_layout(cls, value):
        return {} if value is None else value


class FixtureTypeBase(BaseModel):
    name: str = ""
    manufacturer: str = ""
    weight_kg: float | None = Field(None, gt=0)
    power_watts: float | None = Field(None, gt=0)
    notes: str = ""


class FixtureTypeCreate(FixtureTypeBase):
    pass


class FixtureTypeUpdate(BaseModel):
    name: str | None = None
    manufacturer: str | None = None
    weight_kg: float | None = Field(None, gt=0)
    power_watts: float | None = Field(None, gt=0)
    notes: str | None = None


class FixtureTypeRead(FixtureTypeBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID | None = None
    venue_id: UUID | None = None
    category: str = ""
    source: str = "manual"
    stockwire_product_id: str | None = None
    modes: list[FixtureModeRead] = []


class StockwireTypeImport(BaseModel):
    product_id: str = Field(..., min_length=1, max_length=64)


class FixtureImportResult(BaseModel):
    created: int = 0
    devices_created: int = 0
    cleared: int = 0
    errors: list[str] = []
