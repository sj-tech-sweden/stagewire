"""Global, user-extendable catalogue of Shure receiver model / RF-band presets.

Built-in presets live in the web app (``web/src/utils/shureReceiverPresets.js``); these rows
are the shared extension operators add when a model or band is missing. A receiver ITSELF is
still not a table row: it stays a ``GraphDevice`` with free-form ``attributes.shure`` JSON
(see ``service.py``). Only this catalogue is relational, because it is edited by people in
every job and therefore needs a single, shared source of truth.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ShureReceiverPreset(Base):
    __tablename__ = "shure_receiver_presets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    rf_band: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    channel_count: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    dante: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    encryption: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now()
    )

    # A (model, band) pair is one preset. The router also compares case-insensitively so
    # "ulxd4q"/"G50" and "ULXD4Q"/"g50" cannot both land as separate rows.
    __table_args__ = (
        UniqueConstraint("model", "rf_band", name="uq_shure_receiver_preset_model_band"),
    )
