"""Request bodies for the display REST API (issue #199)."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class PairingRequest(BaseModel):
    # The display's own token: generated on the screen, sent once, and stored only as a hash.
    device_token: str = Field(min_length=16, max_length=128)


class ClaimRequest(BaseModel):
    pairing_code: str = Field(min_length=4, max_length=12)
    job_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    preset_id: str = Field(default="stage_tech", min_length=1, max_length=64)


class ScreenUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    preset_id: str | None = Field(default=None, min_length=1, max_length=64)
    # A per-screen grid replacing the preset's; an empty object clears it.
    custom_layout: dict | None = None
    # "auto" follows the screen browser's language (the default).
    locale: Literal["auto", "en", "sv"] | None = None


class BannerIn(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    tone: Literal["info", "warn", "alert"] = "info"
    # None keeps the banner until the screen's operator dismisses it.
    seconds: int | None = Field(default=None, ge=1, le=3600)


class BulkBanner(BannerIn):
    job_id: uuid.UUID
    # None sends to every paired screen of the job.
    screen_ids: list[uuid.UUID] | None = None


class BulkPreset(BaseModel):
    job_id: uuid.UUID
    screen_ids: list[uuid.UUID] = Field(min_length=1)
    preset_id: str = Field(min_length=1, max_length=64)


class PresetCreate(BaseModel):
    job_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    grid: dict


class PresetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    grid: dict | None = None
