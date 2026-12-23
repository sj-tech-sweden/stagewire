"""Minting, checking and revoking crew share links (see ``share.models``)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.domains.auth.security import create_share_token
from app.domains.share.models import ShareLink, ShareLinkReset

# Revoked or expired rows are kept a day for the list's sake, then pruned when a new link is made.
# A missing row refuses its token just like a revoked one, so pruning never revives a link.
PRUNE_AFTER = timedelta(days=1)


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    # SQLite (the test suite) hands back naive datetimes; Postgres keeps the zone.
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


async def mint_share_link(
    db: AsyncSession,
    job_id: UUID,
    *,
    created_by: int | None,
    ttl_minutes: int | None,
    locale: str | None,
    can_bind_assets: bool,
) -> tuple[ShareLink, str]:
    """Store a new link row and return it with its signed token (the row id is the ``jti``)."""
    if ttl_minutes is None:
        ttl_minutes = get_settings().share_token_ttl_minutes
    now = _now()
    await db.execute(
        delete(ShareLink).where(
            ShareLink.job_id == job_id,
            or_(
                ShareLink.revoked_at < now - PRUNE_AFTER,
                ShareLink.expires_at < now - PRUNE_AFTER,
            ),
        )
    )
    link = ShareLink(
        job_id=job_id,
        created_by=created_by,
        can_bind_assets=can_bind_assets,
        locale=(locale or None) and locale[:8],
        expires_at=now + timedelta(minutes=ttl_minutes) if ttl_minutes > 0 else None,
        created_at=now,
    )
    db.add(link)
    await db.flush()
    token = create_share_token(
        job_id,
        ttl_minutes=ttl_minutes,
        locale=locale,
        can_bind_assets=can_bind_assets,
        jti=str(link.id),
    )
    await db.commit()
    return link, token


async def check_share_link(db: AsyncSession, claims: dict) -> None:
    """Raise ``ValueError`` when a verified share token has been revoked.

    A token with a ``jti`` is live only while its row exists and is not revoked. An older token
    without one is live unless the job's links were all revoked after it was issued.
    """
    jti = claims.get("jti")
    if jti:
        try:
            link_id = UUID(str(jti))
        except ValueError as exc:
            raise ValueError("Invalid share token") from exc
        link = await db.get(ShareLink, link_id)
        if (
            link is None
            or link.revoked_at is not None
            or str(link.job_id) != str(claims.get("job_id"))
        ):
            raise ValueError("This share link was revoked")
        return
    try:
        job_id = UUID(str(claims.get("job_id")))
    except ValueError as exc:
        raise ValueError("Invalid share token") from exc
    reset = await db.get(ShareLinkReset, job_id)
    if reset is None:
        return
    issued = claims.get("iat")
    if not isinstance(issued, int | float):
        raise ValueError("This share link was revoked")
    if datetime.fromtimestamp(issued, UTC) <= _aware(reset.revoked_before):
        raise ValueError("This share link was revoked")


async def list_live_links(db: AsyncSession, job_id: UUID) -> list[ShareLink]:
    now = _now()
    rows = (
        await db.scalars(
            select(ShareLink)
            .where(ShareLink.job_id == job_id, ShareLink.revoked_at.is_(None))
            .order_by(ShareLink.created_at.desc())
        )
    ).all()
    return [row for row in rows if row.expires_at is None or _aware(row.expires_at) > now]


async def revoke_link(db: AsyncSession, link: ShareLink) -> None:
    if link.revoked_at is None:
        link.revoked_at = _now()
    await db.commit()


async def revoke_all_links(db: AsyncSession, job_id: UUID) -> int:
    """Revoke every link of the job, the older ones without a row included."""
    now = _now()
    result = await db.execute(
        update(ShareLink)
        .where(ShareLink.job_id == job_id, ShareLink.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    reset = await db.get(ShareLinkReset, job_id)
    if reset is None:
        db.add(ShareLinkReset(job_id=job_id, revoked_before=now))
    else:
        reset.revoked_before = now
    await db.commit()
    return result.rowcount or 0
