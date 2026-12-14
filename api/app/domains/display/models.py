"""Display screens and the per-job presets they can show (issue #199).

A screen is a browser on a stage monitor, FOH tablet or green-room TV. It pairs in two steps:
it generates a device token and registers it with a short pairing code, then an operator claims
that code in stagewire and binds the screen to a job. Only a SHA-256 hash of the token is stored,
so the token is the screen's sole credential and a database read cannot reconnect a screen.
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class DisplayScreen(Base):
    __tablename__ = "display_screens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Null until claimed: an unclaimed screen belongs to no job and is invisible to the job UI.
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("production_jobs.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    # The short code an operator types to claim the screen. Cleared on claim so it cannot be reused.
    pairing_code: Mapped[str | None] = mapped_column(String(8), nullable=True, unique=True)
    pairing_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # SHA-256 of the screen's device token. Set at pairing, so it identifies the screen before
    # and after the claim.
    device_token_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True, index=True
    )
    # A built-in preset id ("stage_tech") or the id of a ScreenPreset row, as a string.
    active_preset_id: Mapped[str] = mapped_column(String(64), nullable=False, default="stage_tech")
    # A per-screen grid that replaces the preset's grid while non-empty.
    custom_layout_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # The screen's UI language: "en", "sv" or "auto" (follow the screen browser's language, which is
    # what every screen did before this column existed). A screen has no login, so the operator
    # picks it here and it travels to the screen in the display.config payload.
    locale: Mapped[str] = mapped_column(
        String(8), nullable=False, default="auto", server_default="auto"
    )
    viewport_width: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    viewport_height: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )


class ScreenPreset(Base):
    """A custom preset an operator adds for one job (built-ins live in ``presets.py``)."""

    __tablename__ = "screen_presets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("production_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    grid_config_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )
