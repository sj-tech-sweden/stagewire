"""Channel templates: what a stage plot item brings to the channel list (issue #323).

A template belongs to an *item type* (the plot element's ``element_type``: a preset such as
``drum_kit``, a mic/DI gear type such as ``mic_condenser``, or the ``performer`` object) and has
one or more *variants* (Drum kit: Jazz / Standard 5-piece / Metal), exactly one of them the
default. A variant is an ordered list of channels, each with a name, an input type, 48V, whether
it is a stereo source (it then takes an L/R pair, or a console's native stereo strip) and an
optional mic model (free text, or a Stockwire Rental product).

Storage and rights. The templates are company-wide: one ``app_settings`` row
(``channel_templates``) holding the edited set as JSON. Every logged-in user reads them (the add
dialog needs them); only admins save or reset them. With no row, or for an item type the row does
not mention, the shipped defaults below apply, so a new item type added in code gets its
templates without a data migration. A save replaces the whole set; a reset deletes the row.

Realtime. A save or reset publishes ``channel_templates.update`` with the full set to the
company-wide room (``/ws/instance``, ``audio.ws.publish_instance_event``), so an open Settings
page or add dialog in another browser follows at once (AGENTS.md section 11).

Input types are the channel list's own (``microphone`` / ``di`` / ``wireless``): line-level
sources (keys, playback, DJ) are DI channels.
"""

from __future__ import annotations

import json
import re
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.auth.deps import get_current_user, require_admin
from app.domains.auth.models import AppSetting

SETTINGS_KEY = "channel_templates"

# The item types that have templates, in the order Settings lists them. They are the
# ``element_type`` values the web places: instrument presets (web/src/utils/stagePlotPresets.js),
# mic / DI gear (web/src/utils/plotObjects.js GEAR_ELEMENTS) and the performer object.
ITEM_TYPES: tuple[str, ...] = (
    "drum_kit",
    "percussion_pad",
    "electric_guitar",
    "acoustic_guitar",
    "bass_guitar",
    "upright_bass",
    "guitar_amp",
    "keyboard",
    "grand_piano",
    "dj_rig",
    "laptop_tracks",
    "horn_brass",
    "bowed_string",
    "lectern",
    "vocal_mic_stand",
    "wireless_handheld",
    "performer",
    "choir",
    "microphone",
    "mic_condenser",
    "mic_lavalier",
    "mic_boundary",
    "mic_clip",
    "di",
)

InputType = Literal["microphone", "di", "wireless"]
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class TemplateChannel(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    input_type: InputType = "microphone"
    phantom_power: bool = False
    # a stereo source: an L/R pair of channels ("OH" -> "OH L" / "OH R"), or one native stereo
    # strip of the console when an empty one is free
    stereo: bool = False
    # the mic (or DI box) model: free text, and the Stockwire product when one was picked
    mic_name: str = Field(default="", max_length=128)
    mic_product_id: str | None = Field(default=None, max_length=64)

    # mode="before" so the length limits apply to the trimmed text: a name of only spaces is
    # refused instead of saved as an empty channel name
    @field_validator("name", "mic_name", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class TemplateVariant(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=64)
    default: bool = False
    channels: list[TemplateChannel] = Field(default_factory=list, max_length=64)

    @field_validator("id")
    @classmethod
    def _slug(cls, value: str) -> str:
        if not _SLUG.match(value):
            raise ValueError("a variant id is lowercase letters, digits, '-' and '_'")
        return value


class ItemTemplate(BaseModel):
    item_type: str
    variants: list[TemplateVariant] = Field(min_length=1, max_length=20)

    @field_validator("item_type")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in ITEM_TYPES:
            raise ValueError(f"unknown item type {value!r}")
        return value

    @model_validator(mode="after")
    def _one_default(self) -> ItemTemplate:
        ids = [v.id for v in self.variants]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{self.item_type}: two variants share an id")
        defaults = sum(1 for v in self.variants if v.default)
        if defaults != 1:
            raise ValueError(f"{self.item_type}: exactly one variant must be the default")
        return self


class ChannelTemplates(BaseModel):
    items: list[ItemTemplate]

    @model_validator(mode="after")
    def _unique_items(self) -> ChannelTemplates:
        types = [i.item_type for i in self.items]
        if len(set(types)) != len(types):
            raise ValueError("an item type is listed twice")
        return self

    def variant(self, item_type: str, variant_id: str | None) -> TemplateVariant | None:
        """The variant by id, or the item's default when ``variant_id`` is None."""
        item = next((i for i in self.items if i.item_type == item_type), None)
        if item is None:
            return None
        if variant_id is None:
            return next(v for v in item.variants if v.default)
        return next((v for v in item.variants if v.id == variant_id), None)


# --- shipped defaults -------------------------------------------------------------------------


def _ch(name: str, kind: str = "microphone", *, p48: bool = False, stereo: bool = False) -> dict:
    return {"name": name, "input_type": kind, "phantom_power": p48, "stereo": stereo}


def _item(item_type: str, *variants: tuple[str, str, list[dict]]) -> dict:
    """``variants`` are (id, name, channels); the first is the default."""
    return {
        "item_type": item_type,
        "variants": [
            {"id": vid, "name": name, "default": index == 0, "channels": channels}
            for index, (vid, name, channels) in enumerate(variants)
        ],
    }


_OH = _ch("OH", p48=True, stereo=True)
DEFAULTS: list[dict] = [
    _item(
        "drum_kit",
        (
            "standard",
            "Standard 5-piece",
            [
                _ch("Kick"),
                _ch("Snare"),
                _ch("Hi-Hat", p48=True),
                _ch("Tom 1"),
                _ch("Tom 2"),
                _ch("Floor Tom"),
                _OH,
            ],
        ),
        ("jazz", "Jazz", [_ch("Kick"), _ch("Snare"), _OH]),
        (
            "metal",
            "Metal",
            [
                _ch("Kick In"),
                _ch("Kick Out 1"),
                _ch("Kick Out 2"),
                _ch("Snare Top"),
                _ch("Snare Bottom"),
                _ch("Hi-Hat", p48=True),
                _ch("Tom 1"),
                _ch("Tom 2"),
                _ch("Tom 3"),
                _ch("Tom 4"),
                _OH,
                _ch("Ride", p48=True),
            ],
        ),
    ),
    _item(
        "percussion_pad",
        ("stereo", "Stereo out", [_ch("Perc Pad", "di", stereo=True)]),
        ("mono", "Mono out", [_ch("Perc Pad", "di")]),
    ),
    _item(
        "electric_guitar",
        ("amp", "Amp mic", [_ch("Gtr Amp")]),
        ("modeler", "Modeler (stereo DI)", [_ch("Gtr", "di", stereo=True)]),
    ),
    _item(
        "acoustic_guitar",
        ("di", "DI", [_ch("Ac Gtr", "di")]),
        ("di_mic", "DI + mic", [_ch("Ac Gtr DI", "di"), _ch("Ac Gtr Mic", p48=True)]),
    ),
    _item(
        "bass_guitar",
        ("di", "DI", [_ch("Bass DI", "di")]),
        ("di_amp", "DI + amp mic", [_ch("Bass DI", "di"), _ch("Bass Amp")]),
    ),
    _item(
        "upright_bass",
        ("di", "Pickup DI", [_ch("Upright Bass", "di")]),
        ("di_mic", "DI + mic", [_ch("Upright DI", "di"), _ch("Upright Mic", p48=True)]),
    ),
    _item(
        "guitar_amp",
        ("one", "One mic", [_ch("Gtr Amp")]),
        ("two", "Two mics", [_ch("Gtr Amp 1"), _ch("Gtr Amp 2", p48=True)]),
    ),
    _item(
        "keyboard",
        ("stereo", "Stereo", [_ch("Keys", "di", stereo=True)]),
        ("mono", "Mono", [_ch("Keys", "di")]),
        (
            "two",
            "Two keyboards",
            [_ch("Keys 1", "di", stereo=True), _ch("Keys 2", "di", stereo=True)],
        ),
    ),
    _item(
        "grand_piano",
        ("pair", "Stereo pair", [_ch("Piano", p48=True, stereo=True)]),
        ("one", "One mic", [_ch("Piano", p48=True)]),
    ),
    _item("dj_rig", ("stereo", "Stereo", [_ch("DJ", "di", stereo=True)])),
    _item(
        "laptop_tracks",
        ("tracks", "Tracks", [_ch("Tracks", "di", stereo=True)]),
        ("tracks_click", "Tracks + click", [_ch("Tracks", "di", stereo=True), _ch("Click", "di")]),
    ),
    _item("horn_brass", ("one", "One mic", [_ch("Brass")])),
    _item("bowed_string", ("clip", "Clip mic", [_ch("Strings", p48=True)])),
    _item("lectern", ("gooseneck", "Gooseneck", [_ch("Lectern", p48=True)])),
    _item("vocal_mic_stand", ("vocal", "Vocal", [_ch("Vocal")])),
    _item("wireless_handheld", ("vocal", "Vocal", [_ch("Vocal", "wireless")])),
    _item(
        "performer",
        ("vocal", "Singer", [_ch("Vocal")]),
        ("none", "No channel", []),
    ),
    # A choir is one item (Samuel, 2026-12-25), usually with area mics over the rows. How many is
    # the user's choice; "one mic per singer" is added by the web's add dialog on top of these,
    # since it depends on the headcount (web/src/components/PlaceItemDialog.vue PER_SINGER).
    _item(
        "choir",
        ("lcr", "Three area mics", [_ch(f"Choir {s}", p48=True) for s in ("L", "C", "R")]),
        ("lr", "Two area mics", [_ch(f"Choir {s}", p48=True) for s in ("L", "R")]),
        ("one", "One area mic", [_ch("Choir", p48=True)]),
        ("four", "Four area mics", [_ch(f"Choir {n}", p48=True) for n in range(1, 5)]),
        ("none", "No channel", []),
    ),
    _item("microphone", ("one", "One channel", [_ch("Mic")])),
    _item("mic_condenser", ("one", "One channel", [_ch("Mic", p48=True)])),
    _item("mic_lavalier", ("one", "One channel", [_ch("Lav", "wireless")])),
    _item("mic_boundary", ("one", "One channel", [_ch("Boundary", p48=True)])),
    _item("mic_clip", ("one", "One channel", [_ch("Clip Mic", p48=True)])),
    _item(
        "di",
        ("mono", "Mono", [_ch("DI", "di")]),
        ("stereo", "Stereo", [_ch("DI", "di", stereo=True)]),
    ),
]


def default_templates() -> ChannelTemplates:
    return ChannelTemplates.model_validate({"items": DEFAULTS})


def _merged(stored: ChannelTemplates | None) -> ChannelTemplates:
    """The stored items, and the defaults for every item type the stored set leaves out, in
    ``ITEM_TYPES`` order."""
    by_type = {i.item_type: i for i in default_templates().items}
    if stored is not None:
        by_type.update({i.item_type: i for i in stored.items})
    return ChannelTemplates(items=[by_type[t] for t in ITEM_TYPES if t in by_type])


async def load_templates(db: AsyncSession) -> ChannelTemplates:
    row = await db.scalar(select(AppSetting).where(AppSetting.key == SETTINGS_KEY))
    stored = None
    if row is not None:
        try:
            stored = ChannelTemplates.model_validate(json.loads(row.value))
        except ValueError:
            # A row that no longer validates (an item type removed in code, say) falls back to the
            # defaults rather than breaking every add dialog; the next save rewrites it.
            stored = None
    return _merged(stored)


async def _publish(templates: ChannelTemplates) -> None:
    from app.domains.audio.ws import publish_instance_event

    await publish_instance_event("channel_templates.update", templates)


router = APIRouter(prefix="/settings/channel-templates", tags=["settings"])


@router.get("", response_model=ChannelTemplates, dependencies=[Depends(get_current_user)])
async def get_channel_templates(db: AsyncSession = Depends(get_db)) -> ChannelTemplates:
    """The company's channel templates (the defaults for anything not edited)."""
    return await load_templates(db)


@router.put("", response_model=ChannelTemplates, dependencies=[Depends(require_admin)])
async def save_channel_templates(
    payload: ChannelTemplates, db: AsyncSession = Depends(get_db)
) -> ChannelTemplates:
    """Replace the company's channel templates (admin)."""
    value = payload.model_dump_json()
    row = await db.scalar(select(AppSetting).where(AppSetting.key == SETTINGS_KEY))
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=value))
    else:
        row.value = value
    await db.commit()
    templates = await load_templates(db)
    await _publish(templates)
    return templates


@router.delete("", response_model=ChannelTemplates, dependencies=[Depends(require_admin)])
async def reset_channel_templates(db: AsyncSession = Depends(get_db)) -> ChannelTemplates:
    """Go back to the shipped defaults (admin)."""
    await db.execute(delete(AppSetting).where(AppSetting.key == SETTINGS_KEY))
    await db.commit()
    templates = default_templates()
    await _publish(templates)
    return templates
