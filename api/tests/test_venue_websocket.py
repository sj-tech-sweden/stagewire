"""The venue base-rig editor is authenticated-user only (no crew share-token fallback,
unlike jobs). The websocket must admit a token that resolves to an existing, active
account and reject everything else — matching ``get_current_user``."""

from sqlalchemy import delete

from app.core import db as db_mod
from app.domains.audio.ws import venue_ws
from app.domains.auth.models import User
from app.domains.auth.security import create_access_token, hash_password
from tests.live_socket import LiveSocket

VENUE_ID = "33333333-3333-3333-3333-333333333333"


async def _user_token(*, active: bool) -> str:
    async with db_mod.SessionLocal() as session:
        await session.execute(delete(User))
        user = User(
            email="venue@test.local",
            password_hash=hash_password("venpass"),
            full_name="Venue User",
            role="admin",
            is_active=active,
            is_admin=True,
            auth_source="local",
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return create_access_token(user.id, "venue@test.local", "admin")


async def test_venue_websocket_accepts_active_user_token_and_rejects_garbage():
    # A valid token for an existing, active account is admitted and stays open.
    admitted = LiveSocket(token=await _user_token(active=True))
    admitted.start(venue_ws, VENUE_ID)
    await admitted.send("ping")
    await admitted.finish()
    assert admitted.closed_code is None

    # A token that isn't a valid JWT is closed immediately.
    garbage = LiveSocket(token="not-a-real-token")
    garbage.start(venue_ws, VENUE_ID)
    await garbage.connection_refused()
    assert garbage.closed_code == 1008


async def test_venue_websocket_rejects_inactive_or_unknown_user():
    # An existing but deactivated account is rejected even with a valid JWT.
    inactive = LiveSocket(token=await _user_token(active=False))
    inactive.start(venue_ws, VENUE_ID)
    await inactive.connection_refused()
    assert inactive.closed_code == 1008

    # A token whose sub does not match any account is rejected.
    unknown = create_access_token(999999, "ghost@test.local", "admin")
    ghost = LiveSocket(token=unknown)
    ghost.start(venue_ws, VENUE_ID)
    await ghost.connection_refused()
    assert ghost.closed_code == 1008
