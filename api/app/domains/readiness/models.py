"""Acknowledged readiness warnings (issue #379).

A warning on the "Ready for show" page can be marked "known, fine for this show". The mark is
stored per job under the finding's ``key`` (``code:target``, stable while the item exists), so it
survives reloads and reaches every open tab. Blockers are never acknowledged: the API refuses it.

A mark whose finding has gone (the problem was fixed, or the item deleted) is simply not shown;
if the same problem comes back on the same item it is shown as acknowledged again, which is what
"known for this show" means.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ReadinessAck(Base):
    __tablename__ = "readiness_acks"
    __table_args__ = (UniqueConstraint("job_id", "key", name="uq_readiness_ack_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(255), nullable=False)
    # who marked it, as a display name (kept when the account is later removed)
    acknowledged_by: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    acknowledged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
