"""Persistence for video integrations that must live outside the graph JSON.

Switcher buses, MultiViews and ports are stored on the compound graph device's
``attributes``/``ports`` (see the plan). Only two things need real rows:

* discovered local devices waiting to be assigned to a graph device — a queue,
  so telemetry never silently mutates an active job;
* stream keys/passwords — Fernet-encrypted at rest and never returned in API
  responses except through an authorised push to a sync target.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _utcnow() -> datetime:
    return datetime.now()


class VideoDiscoveredDevice(Base):
    __tablename__ = "video_discovered_devices"
    __table_args__ = (
        UniqueConstraint("job_id", "identifier", name="uq_video_discovered_job_identifier"),
        Index("ix_video_discovered_venue_identifier", "venue_id", "identifier"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    venue_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), nullable=True
    )
    # Stable identity from the device itself (IP + MAC + serial where available).
    identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(64), default="other", nullable=False)
    name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="unassigned", nullable=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("graph_devices.id", ondelete="SET NULL"), nullable=True
    )
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow, onupdate=_utcnow
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utcnow)


class VideoStreamSecret(Base):
    __tablename__ = "video_stream_secrets"
    __table_args__ = (UniqueConstraint("scope", "owner_id", "slot", name="uq_video_stream_secret"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # "job" or "venue"; rows are not attached by FK so a scope can be archived.
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    slot: Mapped[str] = mapped_column(String(64), nullable=False)
    secret_enc: Mapped[str] = mapped_column(String(1024), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow, onupdate=_utcnow
    )
