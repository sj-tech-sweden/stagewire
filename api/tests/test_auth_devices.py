"""Connecting a program to an account without a password in it (auth/devices.py).

Covers the whole way: ask, look up, allow, collect once, and use and refresh the session; a refusal;
codes that are wrong or used; who may allow (a viewer yes, an API key no, nobody signed out)."""

import json

from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.audio.ws import realtime_bus
from app.domains.auth.models import User
from app.domains.auth.security import create_access_token
from app.main import app

BASE = "/api/v1/auth"


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _ask(client: AsyncClient) -> dict:
    started = await client.post(f"{BASE}/devices/start", json={"name": "Console at FOH"})
    assert started.status_code == 200, started.text
    return started.json()


async def test_a_program_gets_a_session_once_it_is_allowed(auth_headers) -> None:
    async with _client() as client:
        asked = await _ask(client)
        code, device = asked["user_code"], {"device_code": asked["device_code"]}
        assert asked["path"] == f"/connect?code={code}"
        # the long code is not kept anywhere as it is
        assert asked["device_code"] not in json.dumps(realtime_bus._cache)

        waiting = await client.post(f"{BASE}/devices/collect", json=device)
        assert (waiting.status_code, waiting.content) == (202, b"")
        assert (await client.get(f"{BASE}/devices/{code}")).status_code == 401
        assert (await client.post(f"{BASE}/devices/{code}/allow")).status_code == 401

        # as a person may type it
        typed = code.lower().replace("-", " ")
        shown = await client.get(f"{BASE}/devices/{typed}", headers=auth_headers)
        assert shown.json() == {"name": "Console at FOH", "user_code": code}
        allowed = await client.post(f"{BASE}/devices/{code}/allow", headers=auth_headers)
        assert allowed.status_code == 204
        # the code on the screen is used up
        again = await client.post(f"{BASE}/devices/{code}/allow", headers=auth_headers)
        assert again.status_code == 404

        session = await client.post(f"{BASE}/devices/collect", json=device)
        assert session.status_code == 200, session.text
        token = session.json()
        assert token["user"]["email"] == "admin@test.local"
        assert (await client.post(f"{BASE}/devices/collect", json=device)).status_code == 404
        client.cookies.clear()  # a program keeps the token itself
        me = await client.get(
            f"{BASE}/me", headers={"Authorization": f"Bearer {token['access_token']}"}
        )
        assert me.status_code == 200
        fresh = await client.post(
            f"{BASE}/refresh", headers={"X-Refresh-Token": token["refresh_token"]}
        )
        assert fresh.status_code == 200 and fresh.json()["refresh_token"] != token["refresh_token"]


async def test_refused_wrong_and_who_may_allow(auth_headers) -> None:
    async with _client() as client:
        asked = await _ask(client)
        url = f"{BASE}/devices/{asked['user_code']}"
        assert (await client.post(f"{url}/refuse", headers=auth_headers)).status_code == 204
        device = {"device_code": asked["device_code"]}
        assert (await client.post(f"{BASE}/devices/collect", json=device)).status_code == 403
        assert (await client.post(f"{BASE}/devices/collect", json=device)).status_code == 404
        assert (
            await client.get(f"{BASE}/devices/BCDF-GHJK", headers=auth_headers)
        ).status_code == 404

        # an API key has no account to hand on
        key = await client.post(
            f"{BASE}/api-keys",
            json={"name": "script", "is_admin": True, "raw_key": "k" * 32},
            headers=auth_headers,
        )
        assert key.status_code in (200, 201), key.text
        asked = await _ask(client)
        url = f"{BASE}/devices/{asked['user_code']}"
        by_key = await client.post(f"{url}/allow", headers={"X-API-Key": "k" * 32})
        assert by_key.status_code == 403

        # a viewer may: the program can then read, as they can
        async with db_mod.SessionLocal() as db:
            viewer = User(email="viewer@test.local", role="viewer", is_active=True)
            db.add(viewer)
            await db.commit()
            await db.refresh(viewer)
        headers = {
            "Authorization": f"Bearer {create_access_token(viewer.id, viewer.email, 'viewer')}"
        }
        assert (await client.post(f"{url}/allow", headers=headers)).status_code == 204
        session = await client.post(
            f"{BASE}/devices/collect", json={"device_code": asked["device_code"]}
        )
        assert session.json()["user"]["role"] == "viewer"
