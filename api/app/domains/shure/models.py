"""Two independent, user-extendable catalogues for Shure receiver presets (issue #198).

Models and RF bands are picked SEPARATELY now: a model supplies the channel count and
Dante/encryption defaults, a band supplies only the RF band code. Built-ins ship in the web
app; these rows are the shared extension operators add when a model or band is missing. A
receiver ITSELF is still not a table row -- it stays a ``GraphDevice`` with free-form
``attributes.shure`` JSON (see ``service.py``).
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ShureReceiverModel(Base):
    """A user-added receiver model preset (name + per-unit defaults)."""

    __tablename__ = "shure_receiver_models"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    model: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    channel_count: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    dante: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    encryption: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )


class ShureRfBand(Base):
    """A user-added RF band preset (just the code, e.g. ``G57``)."""

    __tablename__ = "shure_rf_bands"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )
