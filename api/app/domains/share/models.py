"""Share links for the crew mobile view, so a link can be listed and revoked (wider release).

A share link is a signed JWT (``auth.security.create_share_token``). Since a JWT cannot be taken
back, each new link carries a ``jti`` that names a row here; the share endpoints admit the token
only while that row exists and is not revoked. Links minted before this table existed carry no
``jti``: they keep working until they expire, unless an editor uses "revoke all links" for the
job, which refuses every such old token issued before ``ShareLinkReset.revoked_before``.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ShareLink(Base):
    __tablename__ = "share_links"

    # The token's ``jti``.
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    can_bind_assets: Mapped[bool] = mapped_column(Boolean, default=False)
    locale: Mapped[str | None] = mapped_column(String(8), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ShareLinkReset(Base):
    """Per job: share tokens without a ``jti`` issued before ``revoked_before`` are refused."""

    __tablename__ = "share_link_resets"

    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("production_jobs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    revoked_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
