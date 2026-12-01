"""A utility socket whose greeting fails must not stay registered as connected."""

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.testclient import TestClient

from app.domains.sync.ws import manager
from app.main import app

BASE = "/api/v1"


@pytest.fixture
async def client(auth_headers):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as c:
        yield c


async def test_a_greeting_that_fails_leaves_no_stale_connection(client, monkeypatch):
    # Regression: the settings / assignments / watches sent right after connecting ran before the
    # receive loop's try/finally. If one of them failed (the utility closed during the handshake)
    # the connection stayed in the registry, so the utility looked connected until it
    # reconnected and replaced the stale entry.
    utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Greeting"})).json()

    def boom(_utility):
        raise RuntimeError("greeting failed")

    monkeypatch.setattr("app.domains.sync.service.settings_payload", boom)
    with TestClient(app) as test_client:
        try:
            with test_client.websocket_connect(
                f"{BASE}/ws/sync-utilities?token={utility['token']}"
            ) as ws:
                ws.receive_json()
        except Exception:  # noqa: BLE001 - the server aborts the socket; that is the point
            pass

    assert utility["id"] not in manager.connections
    await client.delete(f"{BASE}/sync/utilities/{utility['id']}")


async def test_a_healthy_connect_is_still_registered_and_cleaned_up(client):
    utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Healthy"})).json()
    with TestClient(app) as test_client:
        with test_client.websocket_connect(
            f"{BASE}/ws/sync-utilities?token={utility['token']}"
        ) as ws:
            assert ws.receive_json()["type"] == "sync.settings"
            assert utility["id"] in manager.connections
    assert utility["id"] not in manager.connections
    await client.delete(f"{BASE}/sync/utilities/{utility['id']}")
