"""Operational bits for self-hosters (review 2026-12-23).

- The app reports APP_VERSION as its version (``/health/live`` is checked in test_api.py).
- A production app publishes no interactive API docs or OpenAPI schema.
- Stagewire's own INFO logs reach the log (nothing configured logging before, so they were lost).
- Signing in clears that user's expired refresh sessions, which nothing else removed.
"""

import logging
from datetime import UTC, datetime, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app import main as main_mod
from app.core import db as db_mod
from app.core.config import Settings
from app.core.logging import configure_logging
from app.domains.auth.models import User, UserSession
from app.domains.auth.security import hash_password
from app.main import app

BASE = "/api/v1"


def test_production_hides_the_api_docs(monkeypatch) -> None:
    prod = Settings(app_env="production", jwt_secret_key="k" * 40, app_version="stagewire-v9.9.9")
    monkeypatch.setattr(main_mod, "get_settings", lambda: prod)
    built = main_mod.create_app()
    assert built.docs_url is None and built.redoc_url is None and built.openapi_url is None
    assert built.version == "stagewire-v9.9.9"
    # development keeps them
    assert app.docs_url == "/docs" and app.openapi_url == "/openapi.json"


def test_info_logs_reach_a_handler() -> None:
    configure_logging("INFO")
    configure_logging("INFO")  # idempotent: one handler, not two
    root = logging.getLogger()
    ours = [h for h in root.handlers if getattr(h, "_stagewire", False)]
    assert len(ours) == 1
    assert root.level == logging.INFO
    assert logging.getLogger("app.domains.test").isEnabledFor(logging.INFO)


async def test_sign_in_clears_expired_sessions(auth_headers) -> None:
    async with db_mod.SessionLocal() as db:
        user = User(
            email="sessions@test.local",
            password_hash=hash_password("longenough"),
            full_name="S",
            role="viewer",
            is_active=True,
            auth_source="local",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        for n in range(3):
            db.add(
                UserSession(
                    session_id=f"expired-{n}",
                    user_id=user.id,
                    expires_at=datetime.now(UTC) - timedelta(days=1),
                )
            )
        await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        ok = await c.post(
            f"{BASE}/auth/login", json={"email": "sessions@test.local", "password": "longenough"}
        )
        assert ok.status_code == 200
    async with db_mod.SessionLocal() as db:
        left = await db.scalar(
            select(func.count()).select_from(UserSession).where(UserSession.user_id == user.id)
        )
    assert left == 1  # only the session this sign-in made
