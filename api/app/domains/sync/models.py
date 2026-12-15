import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class SyncUtility(Base):
    """A registered local sync utility.

    The raw token is shown once at registration; only a lookup hash and a peppered
    verification hash are stored. ``revoked_at`` (rather than a hard delete) lets a
    live socket be rejected on its next message without losing the audit trail.
    """

    __tablename__ = "sync_utilities"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    token_lookup: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    token_hash: Mapped[str] = mapped_column(String(255))
    # Reported by sync.hello; informational for the UI, not used for authorisation.
    platform: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    version: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    console_model: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    capabilities: Mapped[dict] = mapped_column(JSON, default=dict)
    # Settings pushed from Stagewire. The utility applies them locally and echoes
    # the revision back, so the UI can show whether a connected client is in sync.
    ms_base_url: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    ms_api_user: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    # Fernet-encrypted at rest; decrypted only when building the WS snapshot.
    ms_api_password_enc: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    settings_revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    settings_acked_revision: Mapped[int] = mapped_column(Integer, default=-1, nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SyncAssignment(Base):
    """A job's channel list explicitly pushed to one utility.

    ``list_id`` is the public id of a graph-native channel-list node, not a foreign
    key: lists live in `graph_devices`, and an imported list keeps its legacy id.
    """

    __tablename__ = "sync_assignments"
    __table_args__ = (
        UniqueConstraint("utility_id", "job_id", "list_id", name="uq_sync_assignment"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utility_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sync_utilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    list_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, server_default=true()
    )
    # Issue #343: also send mutes, signal and meters for this list when no mic plan is live. Even
    # then Link reads the console only while a screen with a mixer widget asks (``mixer.demand``).
    mixer_without_plan: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default=false()
    )
    last_pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Revision the utility last confirmed applying; -1 means nothing applied yet.
    applied_revision: Mapped[int] = mapped_column(BigInteger, default=-1, nullable=False)
    last_error: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    # Per-scope fingerprints of what the utility was last sent (see service.scope_digests), so
    # Stagewire can tell which kinds of change have happened since. NULL on rows pushed before
    # this existed: those are "unknown" and never reported as stale until the next push.
    pushed_scopes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
