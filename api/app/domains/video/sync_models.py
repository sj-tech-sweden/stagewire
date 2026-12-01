"""Persistence for the video side of Stagewire Link.

Audio sync keeps its registry in ``app.domains.sync``. Video needs its own rows
because an assignment is per *job* (all of that job's video devices), telemetry
is per discovered device, and a post-sync device change must be staged as an
approval-gated proposal before it is ever written back into the graph.

These tables live in the video domain so the video Alembic revision owns their
schema and the existing ``import app.domains.video.models`` registration hook
covers them in the sqlite test suite. They reference ``sync_utilities`` but do
not alter the audio assignment tables.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class VideoSyncAssignment(Base):
    """A job's video devices explicitly pushed to one local sync utility.

    ``last_snapshot`` is the exact, secret-stripped shape we last sent. Kept so
    telemetry can be compared against *what the utility was told*, not against a
    later Stagewire edit — the difference is precisely a post-sync device change.
    """

    __tablename__ = "video_sync_assignments"
    __table_args__ = (UniqueConstraint("utility_id", "job_id", name="uq_video_sync_assignment"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utility_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sync_utilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, server_default=true()
    )
    # Snapshot sent on the last push; secrets are deliberately excluded.
    last_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    last_pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_revision: Mapped[int] = mapped_column(BigInteger, default=-1, nullable=False)
    last_error: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class VideoSyncTelemetry(Base):
    """Latest read-only device state reported by a utility, per identifier."""

    __tablename__ = "video_sync_telemetry"
    __table_args__ = (
        UniqueConstraint("utility_id", "identifier", name="uq_video_sync_telemetry"),
        Index("ix_video_sync_telemetry_job", "job_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utility_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sync_utilities.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False
    )
    # Stable identity reported by the device (IP / serial / MAC), not a graph id.
    identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("graph_devices.id", ondelete="SET NULL"), nullable=True
    )
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class VideoSyncProposal(Base):
    """A device change observed after sync, awaiting a human's decision.

    Telemetry is read-only: nothing here is applied until ``approve`` is called
    explicitly. Status transitions are pending -> approved | rejected.
    """

    __tablename__ = "video_sync_proposals"
    __table_args__ = (
        UniqueConstraint(
            "assignment_id", "identifier", "kind", "path", "status", name="uq_video_sync_proposal"
        ),
        Index("ix_video_sync_proposals_job_status", "job_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("video_sync_assignments.id", ondelete="CASCADE"), nullable=False
    )
    utility_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sync_utilities.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False
    )
    identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    # Where the proposed value lands: a streaming slot, a config field or a
    # multiview window (e.g. "mv/1/0").
    path: Mapped[str] = mapped_column(String(255), nullable=False)
    proposed: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    previous: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
