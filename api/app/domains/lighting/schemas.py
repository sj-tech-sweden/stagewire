from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# sACN's highest universe; Art-Net's 32768 fits under it. The live DMX monitor and the recordings
# use the same range (network.py, recordings.py).
MAX_UNIVERSE = 63999


class FixtureBase(BaseModel):
    device_name: str | None = None
    fixture_type_id: UUID | None = None
    fixture_mode_id: UUID | None = None
    rigging_point_id: UUID | None = None
    power_node_id: UUID | None = None
    power_connector: str | None = None
    universe: int | None = Field(None, ge=1, le=MAX_UNIVERSE)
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
    # colour temperature: DMX 0 = FixtureVisual.ctc_from_k, full = ctc_to_k
    "color_temp",
    # These three read their meaning from FixtureVisual.ranges (the DMX range per slot or state).
    "shutter",
    "color_wheel",
    "gobo_wheel",
]
# What a cell of a pixel fixture can hold: its own output and colour.
CellAttribute = Literal[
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
]
FixtureShape = Literal["par", "moving_head", "bar", "strobe"]


class VisualChannel(BaseModel):
    """One channel the 3D view reads: ``offset`` is 1-based within the mode."""

    offset: int = Field(..., ge=1, le=512)
    attribute: VisualAttribute


class CellChannel(BaseModel):
    offset: int = Field(..., ge=1, le=512)
    attribute: CellAttribute


class ShutterRange(BaseModel):
    """A shutter channel's DMX range: open, closed, or strobing from ``hz_from`` (at ``from``) to
    ``hz_to`` (at ``to``). A value in no range is drawn open."""

    from_: int = Field(..., ge=0, le=255, alias="from")
    to: int = Field(..., ge=0, le=255)
    kind: Literal["open", "closed", "strobe"]
    hz_from: float | None = Field(None, ge=0, le=60)
    hz_to: float | None = Field(None, ge=0, le=60)

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class ColourSlot(BaseModel):
    """A colour wheel slot; ``colour2`` for a split (half) colour. A value in no slot is white."""

    from_: int = Field(..., ge=0, le=255, alias="from")
    to: int = Field(..., ge=0, le=255)
    colour: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$")
    colour2: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class GoboSlot(BaseModel):
    """A gobo wheel slot: 0 = open, else the gobo's number on the wheel (the view draws a pattern
    per number; Stagewire has no gobo images). A value in no slot is open."""

    from_: int = Field(..., ge=0, le=255, alias="from")
    to: int = Field(..., ge=0, le=255)
    gobo: int = Field(..., ge=0, le=64)
    name: str = Field("", max_length=60)

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class VisualRanges(BaseModel):
    shutter: list[ShutterRange] = Field(default_factory=list, max_length=128)
    color_wheel: list[ColourSlot] = Field(default_factory=list, max_length=128)
    gobo_wheel: list[GoboSlot] = Field(default_factory=list, max_length=128)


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
    # How the real head turns: more DMX the other way (invert), and where DMX half points, in
    # degrees from the drawn centre (offset). The 3D view and its tap-to-aim DMX readout use them.
    pan_invert: bool = False
    tilt_invert: bool = False
    pan_offset_deg: float | None = Field(None, ge=-360, le=360)
    tilt_offset_deg: float | None = Field(None, ge=-360, le=360)
    # Colour temperature in kelvin: of the white emitter / lamp (white_k), and what a color_temp
    # channel runs between (ctc_from_k at DMX 0, ctc_to_k at full). None = plain white and
    # 6500 -> 2700.
    white_k: int | None = Field(None, ge=1000, le=20000)
    ctc_from_k: int | None = Field(None, ge=1000, le=20000)
    ctc_to_k: int | None = Field(None, ge=1000, le=20000)
    # shutter / wheel meanings, for the channels of those attributes
    ranges: VisualRanges = Field(default_factory=VisualRanges)
    # A pixel fixture's cells, left to right: each cell's own colour/dimmer channels. The
    # fixture-level channels (master dimmer, shutter, pan/tilt) act on every cell. [] = one beam.
    cells: list[list[CellChannel]] = Field(default_factory=list, max_length=128)
    # how the 3D view draws the fixture; None = from its channels (pan/tilt = moving head)
    shape: FixtureShape | None = None
    # width, height, depth in mm from the fixture library, for reference (the plot's own size wins)
    size_mm: list[int] | None = Field(None, min_length=3, max_length=3)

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
        if value is None:
            return {}
        if isinstance(value, dict) and value:
            # a stored layout that no longer passes (one an older import kept unchecked) reads as
            # no layout, so it can't break the whole fixture list it is in
            try:
                FixtureVisual.model_validate(value)
            except ValueError:
                return {}
        return value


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
    # the GDTF's own 3D model is stored (GET .../fixture-types/{id}/model)
    has_model: bool = False
    modes: list[FixtureModeRead] = []

    @field_validator("has_model", mode="before")
    @classmethod
    def _unflushed_has_no_model(cls, value):
        # a type built in memory (not yet flushed) has no column default applied yet
        return bool(value)


class StockwireTypeImport(BaseModel):
    product_id: str = Field(..., min_length=1, max_length=64)


class FixtureImportResult(BaseModel):
    created: int = 0
    devices_created: int = 0
    cleared: int = 0
    errors: list[str] = []


class QlcplusTypeFill(BaseModel):
    """A QLC+ library fixture to fill a type's 3D layouts from (exact maker and model)."""

    manufacturer: str = Field(..., min_length=1, max_length=255)
    model: str = Field(..., min_length=1, max_length=255)


class GdtfShareTypeFill(BaseModel):
    """A GDTF Share revision to fill a type's modes from (its ``rid`` in GDTF Share's list)."""

    rid: int = Field(..., ge=1)
