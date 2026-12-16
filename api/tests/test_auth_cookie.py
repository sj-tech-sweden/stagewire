"""Regression coverage for the httpOnly refresh-token cookie behaviour.

The cookie must be usable in non-production (dev/test, plain http) environments,
where ``secure_cookies`` is False. ``SameSite=None`` mandates ``Secure``, so a
None+insecure cookie is silently dropped by browsers — which used to break the
refresh flow (and the e2e recovery test) outside of production.
"""

from fastapi import Response

from app.core.config import get_settings
from app.domains.auth.router import _refresh_cookie_samesite, _set_refresh_cookie


def test_refresh_cookie_samesite_is_lax_when_insecure() -> None:
    # APP_ENV=test (conftest) => secure_cookies is False.
    settings = get_settings()
    assert settings.secure_cookies is False
    assert _refresh_cookie_samesite() == "lax"


def test_refresh_cookie_samesite_is_none_when_secure() -> None:
    settings = get_settings()
    original = settings.app_env
    try:
        settings.app_env = "production"
        assert settings.secure_cookies is True
        assert _refresh_cookie_samesite() == "none"
    finally:
        settings.app_env = original


def test_set_refresh_cookie_writes_lax_samesite_in_test_env() -> None:
    response = Response()
    _set_refresh_cookie(response, "test-refresh-token")
    set_cookie = response.headers.get("set-cookie", "")
    assert "refresh_token=test-refresh-token" in set_cookie
    assert "httponly" in set_cookie.lower()
    assert "samesite=lax" in set_cookie.lower()
    # Must never advertise SameSite=None without Secure in a non-prod context.
    assert "samesite=none" not in set_cookie.lower()


async def test_rotated_refresh_token_keeps_a_fixed_grace_window() -> None:
    """A rotated refresh token works for a short grace window (a phone suspended mid-refresh
    never stores the new cookie; two tabs refresh at once), and reusing it inside the window
    does not push the window out, so a leaked old token cannot be kept alive."""
    from datetime import UTC, datetime, timedelta

    from httpx import ASGITransport, AsyncClient

    from app.core import db as db_mod
    from app.domains.auth.models import User, UserSession
    from app.domains.auth.security import compute_refresh_token_hash, hash_password
    from app.main import app

    async with db_mod.SessionLocal() as db:
        db.add(
            User(
                email="grace@test.local",
                password_hash=hash_password("password1"),
                full_name="Grace",
                role="manager",
                is_active=True,
                auth_source="local",
            )
        )
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        login = await c.post(
            "/api/v1/auth/login", json={"email": "grace@test.local", "password": "password1"}
        )
        assert login.status_code == 200
        old = login.json()["refresh_token"]
        old_hash = compute_refresh_token_hash(old)

        async def old_expiry() -> datetime:
            async with db_mod.SessionLocal() as db:
                expires = (await db.get(UserSession, old_hash)).expires_at
            return expires if expires.tzinfo else expires.replace(tzinfo=UTC)

        first = await c.post("/api/v1/auth/refresh", headers={"X-Refresh-Token": old})
        assert first.status_code == 200
        window = await old_expiry()
        grace = get_settings().jwt_refresh_reuse_grace_seconds
        assert grace >= 120
        assert window <= datetime.now(UTC) + timedelta(seconds=grace)

        # Reused inside the window: still accepted, and the window stays where it was.
        again = await c.post("/api/v1/auth/refresh", headers={"X-Refresh-Token": old})
        assert again.status_code == 200
        assert await old_expiry() == window
