"""Account security fixes from the security review (2026-12-16).

Covers: a disabled account gets 403 at login (was a 500 from a typo); changing your own password
or email needs the current password and signs out your other sessions; a user can save their own
language; the last admin cannot be demoted, disabled or deleted; SSO role sync no longer demotes an
account whose groups map to nothing; SSO refuses to link an account by an unverified email; and
production refuses the development JWT secret.
"""

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core import db as db_mod
from app.core.config import DEV_JWT_SECRET, Settings
from app.domains.auth.models import User, UserSession
from app.domains.auth.security import hash_password
from app.domains.auth.sso import SSORuntimeConfig, claims_to_identity, upsert_external_user
from app.main import app

BASE = "/api/v1"


def _client(headers: dict | None = None) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=headers)


async def _add_user(email: str, role: str = "manager", *, active: bool = True) -> User:
    async with db_mod.SessionLocal() as db:
        user = User(
            email=email,
            password_hash=hash_password("oldpassword"),
            full_name=email,
            role=role,
            is_active=active,
            is_admin=role == "admin",
            auth_source="local",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user


async def _sessions(user_id: int) -> int:
    async with db_mod.SessionLocal() as db:
        return (
            await db.scalar(
                select(func.count()).select_from(UserSession).where(UserSession.user_id == user_id)
            )
        ) or 0


async def test_login_and_own_profile(auth_headers) -> None:
    await _add_user("disabled@test.local", active=False)
    user = await _add_user("self@test.local")
    async with _client() as c:
        disabled = await c.post(
            f"{BASE}/auth/login", json={"email": "disabled@test.local", "password": "oldpassword"}
        )
        assert disabled.status_code == 403

        login = {"email": "self@test.local", "password": "oldpassword"}
        token = (await c.post(f"{BASE}/auth/login", json=login)).json()["access_token"]
        await c.post(f"{BASE}/auth/login", json=login)  # a second device
        assert await _sessions(user.id) == 2
        me = {"Authorization": f"Bearer {token}"}

        # the language is saved for every role (it used the admin-only user endpoint before)
        lang = await c.put(f"{BASE}/auth/me", json={"preferred_language": "sv"}, headers=me)
        assert lang.status_code == 200 and lang.json()["preferred_language"] == "sv"
        assert lang.json()["email"] == "self@test.local"

        for body in ({"password": "newpassword1"}, {"email": "moved@test.local"}):
            refused = await c.put(f"{BASE}/auth/me", json=body, headers=me)
            assert refused.status_code == 403, body
            wrong = await c.put(
                f"{BASE}/auth/me", json={**body, "current_password": "nope"}, headers=me
            )
            assert wrong.status_code == 403, body

        changed = await c.put(
            f"{BASE}/auth/me",
            json={"password": "newpassword1", "current_password": "oldpassword"},
            headers=me,
        )
        assert changed.status_code == 200
        assert await _sessions(user.id) == 0
        assert (await c.post(f"{BASE}/auth/login", json=login)).status_code == 401


async def test_failed_sign_ins_are_rate_limited_per_account(auth_headers) -> None:
    """After LOGIN_MAX_FAILURES wrong passwords the account answers 429 (even to the right
    password) until the window ends; another account is not affected, and a success resets."""
    from app.domains.auth import ratelimit

    await _add_user("guessed@test.local")
    await _add_user("bystander@test.local")
    async with _client() as c:
        ok = {"email": "guessed@test.local", "password": "oldpassword"}
        wrong = {"email": "Guessed@test.local ", "password": "nope"}  # same account, any spelling
        for _ in range(ratelimit.LOGIN_MAX_FAILURES - 1):
            assert (await c.post(f"{BASE}/auth/login", json=wrong)).status_code == 401
        assert (await c.post(f"{BASE}/auth/login", json=ok)).status_code == 200  # resets
        for _ in range(ratelimit.LOGIN_MAX_FAILURES):
            assert (await c.post(f"{BASE}/auth/login", json=wrong)).status_code == 401
        locked = await c.post(f"{BASE}/auth/login", json=ok)
        assert locked.status_code == 429
        assert locked.headers["retry-after"] == str(ratelimit.LOGIN_WINDOW_SECONDS)
        other = {"email": "bystander@test.local", "password": "oldpassword"}
        assert (await c.post(f"{BASE}/auth/login", json=other)).status_code == 200
        # unknown accounts count too, so probing for addresses is limited the same way
        for _ in range(ratelimit.LOGIN_MAX_FAILURES):
            await c.post(f"{BASE}/auth/login", json={"email": "ghost@test.local", "password": "x"})
        ghost = await c.post(
            f"{BASE}/auth/login", json={"email": "ghost@test.local", "password": "x"}
        )
        assert ghost.status_code == 429


async def test_with_the_per_address_limit_one_address_cannot_spray_every_account(
    auth_headers, monkeypatch
) -> None:
    """Review 2026-12-23 (S5): one password tried across many accounts from one address is
    stopped once the address has LOGIN_ADDRESS_MAX_FAILURES failures, whatever the account."""
    from app.core.config import get_settings
    from app.domains.auth import ratelimit

    ratelimit.reset_local()
    monkeypatch.setattr(get_settings(), "login_limit_per_address", True)
    monkeypatch.setattr(get_settings(), "login_address_max_failures", 3)
    await _add_user("sprayed@test.local")
    async with _client() as c:
        for n in range(3):
            body = {"email": f"spray{n}@test.local", "password": "Summer2026"}
            assert (await c.post(f"{BASE}/auth/login", json=body)).status_code == 401
        ok = {"email": "sprayed@test.local", "password": "oldpassword"}
        assert (await c.post(f"{BASE}/auth/login", json=ok)).status_code == 429
    ratelimit.reset_local()


async def test_the_last_admin_stays(auth_headers) -> None:
    async with _client(auth_headers) as c:
        me = (await c.get(f"{BASE}/auth/me")).json()
        for body in ({"role": "manager"}, {"is_active": False}):
            response = await c.put(f"{BASE}/auth/users/{me['id']}", json=body)
            assert response.status_code == 409, body
        assert (await c.delete(f"{BASE}/auth/users/{me['id']}")).status_code == 409

        other = await _add_user("second-admin@test.local", "admin")
        assert (
            await c.put(f"{BASE}/auth/users/{other.id}", json={"role": "manager"})
        ).status_code == 200
        await c.put(f"{BASE}/auth/users/{other.id}", json={"role": "admin"})
        # with a second admin, stepping down is fine
        assert (
            await c.put(f"{BASE}/auth/users/{me['id']}", json={"role": "manager"})
        ).status_code == 200


def _runtime(**overrides) -> SSORuntimeConfig:
    values = {
        "enabled": True,
        "auto_create_users": True,
        "sync_roles_on_login": True,
        "default_role": "viewer",
        "group_role_map": {"stage-admins": "admin", "crew": "manager"},
        "oidc_providers": {},
        "saml_providers": {},
    }
    values.update(overrides)
    return SSORuntimeConfig(**values)


async def _sso(db, email: str, groups: list[str], *, verified: bool = True) -> User:
    return await upsert_external_user(
        db,
        provider_key="oidc",
        source="oidc",
        subject=f"sub-{email}",
        email=email,
        full_name="SSO Person",
        groups=groups,
        allow_auto_create=True,
        runtime=_runtime(),
        email_verified=verified,
    )


async def test_sso_role_sync_and_email_linking(auth_headers) -> None:
    async with db_mod.SessionLocal() as db:
        # the local admin signs in with SSO for the first time, in no mapped group: stays admin
        linked = await _sso(db, "admin@test.local", ["unrelated"])
        assert linked.role == "admin"
        # a mapped group still syncs
        crew = await _sso(db, "crew@test.local", ["crew"])
        assert crew.role == "manager"
        assert (await _sso(db, "crew@test.local", ["stage-admins"])).role == "admin"
        # a new account in no mapped group gets the default role
        assert (await _sso(db, "new@test.local", [])).role == "viewer"

    await _add_user("local-only@test.local")
    async with db_mod.SessionLocal() as db:
        with pytest.raises(HTTPException) as refused:
            await _sso(db, "local-only@test.local", [], verified=False)
        assert refused.value.status_code == 403

    class _Provider:
        subject_claim, email_claim, name_claim, group_claim = "sub", "email", "name", "groups"

    claims = {"sub": "x", "email": "a@b.c"}
    assert claims_to_identity(_Provider, claims)["email_verified"] is True
    unverified = {**claims, "email_verified": False}
    assert claims_to_identity(_Provider, unverified)["email_verified"] is False


def test_production_refuses_the_dev_jwt_secret() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(app_env="production", jwt_secret_key=DEV_JWT_SECRET)
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(app_env="production", jwt_secret_key="short")
    assert Settings(app_env="production", jwt_secret_key="x" * 40).is_production
    assert Settings(app_env="development", jwt_secret_key=DEV_JWT_SECRET)
