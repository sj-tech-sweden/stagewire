"""Persistence for the mic plan.

One row per ``(job, channel list)``. Everything the planner needs lives in a few JSON columns so a
new role, field or warning never needs a migration:

- ``config``    what the user set up (field names, role -> channel mappings, ignored names).
- ``snapshot``  the last rundown read from Ontime, already parsed into songs.
- ``accepted``  the assignment the user last accepted; the next recompute keeps it where valid.
- ``proposal``  the pending suggestion awaiting accept / decline (``None`` when there is none).

``list_id`` is the public id of a graph channel-list node, not a foreign key, exactly like
``SyncAssignment``: lists live in ``graph_devices``.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class MicPlan(Base):
    __tablename__ = "mic_plans"
    __table_args__ = (UniqueConstraint("job_id", "list_id", name="uq_mic_plan_list"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    list_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    # The Link utility that can reach this list's Ontime. SET NULL so revoking a utility keeps the
    # plan (and the user's configuration) instead of deleting it.
    utility_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sync_utilities.id", ondelete="SET NULL"), nullable=True
    )
    rundown_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    accepted: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    proposal: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Outcome of the last fetch / Ontime write, for the tab to show without polling Link.
    last_fetch: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    last_write: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # The song Link last reported as running (``{"event_id", "at"}``); display only, Link applies
    # live names itself.
    live: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Person presets and mic baselines (opaque console blobs) plus the capture bookkeeping; see
    # docs/person-presets.md. Never serialised into the read model or onto the job room.
    presets: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
