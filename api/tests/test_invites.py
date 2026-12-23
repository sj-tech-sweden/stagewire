"""Invite and password reset links, and the server-side password rule (review 2026-12-23).

Self-hosted instances send no email, so an admin makes a one-time link: an invite creates a local
account with the invited email and role, a reset sets a new password on a local account and signs
out its other sessions. Covers: only admins make, list and revoke links; a link works once, until
it expires, and a newer link for the same person replaces the older one; SSO accounts get no reset
link; every place a password is set refuses one shorter than the minimum; and a password over
bcrypt's 72 bytes can be signed in with.
"""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core import db as db_mod
from app.domains.auth.models import User, UserInvite, UserSession
from app.domains.auth.security import create_access_token, hash_password
from app.main import app

BASE = "/api/v1"


def _client(headers: dict | None = None) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=headers)


async def _add_user(email: str, role: str = "manager", source: str = "local") -> User:
    async with db_mod.SessionLocal() as db:
        user = User(
            email=email,
            password_hash=hash_password("oldpassword"),
            full_name=email,
            role=role,
            is_active=True,
            is_admin=role == "admin",
            auth_source=source,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user


def _headers(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.email, user.role)}"}


async def test_invite_link_creates_an_account_once(auth_headers) -> None:
    manager = await _add_user("manager@test.local")
    async with _client(auth_headers) as admin, _client() as anon:
        # only admins make and list links
        async with _client(_headers(manager)) as m:
            assert (
                await m.post(f"{BASE}/auth/invites", json={"email": "x@y.z"})
            ).status_code == 403
            assert (await m.get(f"{BASE}/auth/invites")).status_code == 403
        taken = await admin.post(f"{BASE}/auth/invites", json={"email": "Manager@test.local"})
        assert taken.status_code == 409

        first = await admin.post(
            f"{BASE}/auth/invites", json={"email": " New@Test.local ", "role": "manager"}
        )
        assert first.status_code == 201
        second = (
            await admin.post(
                f"{BASE}/auth/invites", json={"email": "new@test.local", "role": "manager"}
            )
        ).json()
        assert second["email"] == "new@test.local" and second["purpose"] == "invite"
        # the newer link replaced the older one
        listed = (await admin.get(f"{BASE}/auth/invites")).json()
        assert [row["id"] for row in listed] == [second["id"]]
        assert "token" not in listed[0]
        stale = await anon.get(
            f"{BASE}/auth/invites/lookup", params={"token": first.json()["token"]}
        )
        assert stale.status_code == 404

        token = second["token"]
        look = await anon.get(f"{BASE}/auth/invites/lookup", params={"token": token})
        assert look.json()["email"] == "new@test.local" and look.json()["purpose"] == "invite"

        short = {"token": token, "password": "short", "first_name": "N"}
        assert (await anon.post(f"{BASE}/auth/invites/accept", json=short)).status_code == 422
        ok = await anon.post(
            f"{BASE}/auth/invites/accept",
            json={
                "token": token,
                "password": "a-good-pass",
                "first_name": "Ny",
                "last_name": "Kid",
            },
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["access_token"] and body["user"]["role"] == "manager"
        assert body["user"]["full_name"] == "Ny Kid"
        login = await anon.post(
            f"{BASE}/auth/login", json={"email": "new@test.local", "password": "a-good-pass"}
        )
        assert login.status_code == 200
        # used once: the link is dead and gone from the list
        again = await anon.post(
            f"{BASE}/auth/invites/accept", json={"token": token, "password": "another-pass"}
        )
        assert again.status_code == 404
        assert (await admin.get(f"{BASE}/auth/invites")).json() == []


async def test_reset_link_sets_password_and_signs_out(auth_headers) -> None:
    user = await _add_user("forgot@test.local")
    sso = await _add_user("sso@test.local", source="oidc")
    async with _client(auth_headers) as admin, _client() as anon:
        login = await anon.post(
            f"{BASE}/auth/login", json={"email": "forgot@test.local", "password": "oldpassword"}
        )
        assert login.status_code == 200
        assert (await admin.post(f"{BASE}/auth/users/{sso.id}/reset-link")).status_code == 409
        assert (await admin.post(f"{BASE}/auth/users/99999/reset-link")).status_code == 404

        link = (await admin.post(f"{BASE}/auth/users/{user.id}/reset-link")).json()
        assert link["purpose"] == "reset" and link["user_id"] == user.id
        ok = await anon.post(
            f"{BASE}/auth/invites/accept", json={"token": link["token"], "password": "brand-new-pw"}
        )
        assert ok.status_code == 200
        assert ok.json()["user"]["id"] == user.id
        old = await anon.post(
            f"{BASE}/auth/login", json={"email": "forgot@test.local", "password": "oldpassword"}
        )
        assert old.status_code == 401
    async with db_mod.SessionLocal() as db:
        # the earlier login's session is gone; only the one the link itself opened is left
        sessions = (
            await db.execute(select(UserSession).where(UserSession.user_id == user.id))
        ).scalars()
        assert len(sessions.all()) == 1


async def test_expired_and_revoked_links(auth_headers) -> None:
    async with _client(auth_headers) as admin, _client() as anon:
        expired = (
            await admin.post(f"{BASE}/auth/invites", json={"email": "late@test.local"})
        ).json()
        revoked = (
            await admin.post(f"{BASE}/auth/invites", json={"email": "gone@test.local"})
        ).json()
        async with db_mod.SessionLocal() as db:
            row = await db.get(UserInvite, uuid.UUID(expired["id"]))
            row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
            await db.commit()
        late = await anon.post(
            f"{BASE}/auth/invites/accept",
            json={"token": expired["token"], "password": "long-enough"},
        )
        assert late.status_code == 404
        assert (await admin.delete(f"{BASE}/auth/invites/{revoked['id']}")).status_code == 204
        gone = await anon.get(f"{BASE}/auth/invites/lookup", params={"token": revoked["token"]})
        assert gone.status_code == 404
        # the expired row is cleared by the list
        assert (await admin.get(f"{BASE}/auth/invites")).json() == []


async def test_password_minimum_everywhere(auth_headers) -> None:
    user = await _add_user("rule@test.local")
    async with _client(auth_headers) as admin:
        made = await admin.post(
            f"{BASE}/auth/users", json={"email": "short@test.local", "password": "1234567"}
        )
        assert made.status_code == 422
        edit = await admin.put(f"{BASE}/auth/users/{user.id}", json={"password": "abc"})
        assert edit.status_code == 422
        ok = await admin.put(f"{BASE}/auth/users/{user.id}", json={"password": "12345678"})
        assert ok.status_code == 200
    async with _client(_headers(user)) as me:
        own = await me.put(
            f"{BASE}/auth/me", json={"password": "tiny", "current_password": "12345678"}
        )
        assert own.status_code == 422
    # a password longer than bcrypt's 72 bytes (a password manager's) can be set AND used: it
    # could be set before but never signed in with, as only hashing pre-hashed it
    long_pw = "p" * 100
    async with _client(auth_headers) as admin:
        assert (
            await admin.put(f"{BASE}/auth/users/{user.id}", json={"password": long_pw})
        ).status_code == 200
    async with _client() as anon:
        signed = await anon.post(
            f"{BASE}/auth/login", json={"email": "rule@test.local", "password": long_pw}
        )
        assert signed.status_code == 200
        wrong = await anon.post(
            f"{BASE}/auth/login", json={"email": "rule@test.local", "password": long_pw + "x"}
        )
        assert wrong.status_code == 401
    # the old unchecked endpoints are gone
    async with _client() as anon:
        assert (
            await anon.post(f"{BASE}/auth/forgot-password", json={"email": "a@b.c"})
        ).status_code in (404, 405)
