"""Where an account is signed in, and signing one of those places out (whole-app review 2026-12-30).

A signed-in browser or program is one family of refresh sessions (``UserSession.family_id``): the
token is replaced on every refresh, the family stays. The list shows one line per family, with the
name it got at sign-in ("Stagewire Console" from the device flow, or the browser and system from
the User-Agent), when it signed in and when it last refreshed.

Signing a family out deletes its rows, so it cannot refresh any more. Its access token (a JWT, valid
``JWT_ACCESS_EXPIRE_MINUTES``) carries the family as ``sid``, and a short-lived Valkey key marks the
family as gone, so ``get_current_user`` and the sockets refuse that token at once instead of an hour
later. A token without ``sid`` (signed before this change) runs out on its own.
"""

import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.domains.auth.deps import get_current_user, viewer_allowed
from app.domains.auth.models import User, UserSession
from app.domains.auth.security import compute_refresh_token_hash

router = APIRouter(prefix="/auth/sessions", tags=["auth"])

BROWSERS = (
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
SYSTEMS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Mac OS X", "macOS"),
    ("Macintosh", "macOS"),
    ("Windows", "Windows"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
)


def device_name(user_agent: str | None) -> str:
    """A short name a person recognises, such as "Firefox on Windows". Only for showing: the
    header is the client's to set."""
    agent = user_agent or ""
    browser = next((name for mark, name in BROWSERS if mark in agent), "")
    system = next((name for mark, name in SYSTEMS if mark in agent), "")
    if browser and system:
        return f"{browser} on {system}"
    if browser or system:
        return browser or system
    # a program (curl, Python, Link ...): its first word, without the version
    first = re.split(r"[\s/;(]", agent.strip(), maxsplit=1)[0]
    return first[:60]


def _revoked_key(family_id: str) -> str:
    return f"stagewire:session-revoked:{family_id}"


def _bus():
    from app.domains.audio.ws import realtime_bus

    return realtime_bus


async def is_revoked(payload: dict) -> bool:
    """Was the family of this access token signed out? (Tokens without one: no.)"""
    family = payload.get("sid")
    return bool(family) and await _bus().cache_get(_revoked_key(str(family))) is not None


async def sign_out_families(db: AsyncSession, user_id: int, families: list[str]) -> None:
    """Delete the families' sessions and refuse their access tokens from now on. Commits."""
    if not families:
        return
    await db.execute(
        delete(UserSession).where(
            UserSession.user_id == user_id, UserSession.family_id.in_(families)
        )
    )
    await db.commit()
    # an access token lives this long at most, so the mark is not needed any longer
    seconds = get_settings().jwt_access_expire_minutes * 60 + 60
    for family in families:
        await _bus().cache_set(_revoked_key(family), "1", seconds)


async def _current_family(request: Request, db: AsyncSession) -> str | None:
    """The family of the caller's own refresh token (the cookie lives on /api/v1/auth)."""
    token = request.cookies.get("refresh_token") or request.headers.get("X-Refresh-Token")
    if not token:
        return None
    row = await db.get(UserSession, compute_refresh_token_hash(token))
    return row.family_id if row is not None else None


class SignedIn(BaseModel):
    id: str
    name: str
    started_at: datetime | None
    last_used_at: datetime
    current: bool


@router.get("", response_model=list[SignedIn])
async def list_sessions(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SignedIn]:
    """Where this account is signed in, the most recently used first."""
    now = datetime.now(UTC)
    rows = await db.execute(
        select(
            UserSession.family_id,
            func.max(UserSession.name),
            func.min(UserSession.started_at),
            func.max(UserSession.created_at),
        )
        .where(UserSession.user_id == current_user.id, UserSession.expires_at > now)
        .group_by(UserSession.family_id)
        .order_by(func.max(UserSession.created_at).desc())
    )
    mine = await _current_family(request, db)
    return [
        SignedIn(
            id=family,
            name=name or "",
            started_at=started,
            last_used_at=last,
            current=family == mine,
        )
        for family, name, started, last in rows.all()
    ]


@router.delete("/{family_id}", status_code=status.HTTP_204_NO_CONTENT)
@viewer_allowed
async def sign_out_one(
    family_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Sign out one place this account is signed in (its own account only, so viewers may)."""
    found = await db.scalar(
        select(UserSession.session_id).where(
            UserSession.user_id == current_user.id, UserSession.family_id == family_id
        )
    )
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not signed in there")
    await sign_out_families(db, current_user.id, [family_id])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/sign-out-others", status_code=status.HTTP_204_NO_CONTENT)
@viewer_allowed
async def sign_out_others(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Sign out everywhere but here."""
    mine = await _current_family(request, db)
    families = (
        await db.scalars(
            select(UserSession.family_id).where(UserSession.user_id == current_user.id).distinct()
        )
    ).all()
    await sign_out_families(db, current_user.id, [f for f in families if f != mine])
    return Response(status_code=status.HTTP_204_NO_CONTENT)
