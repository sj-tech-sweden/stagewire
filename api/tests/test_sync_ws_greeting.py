"""A utility socket whose greeting fails must not stay registered as connected."""

import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.websockets import WebSocketDisconnect

from app.core import db as db_mod
from app.domains.sync.ws import manager, sync_utility_ws
from app.main import app

BASE = "/api/v1"


@pytest.fixture
async def client(auth_headers):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as c:
        yield c


class DeadSocket:
    """A websocket that accepts and then fails on the first send, as a socket the utility closed
    during the handshake does. The handler is called directly with it: forcing a server-side
    exception through Starlette's TestClient leaves its portal and the SQLite connection in a state
    that blocks the *next* test on Python 3.15 (a CI hang), and adds nothing to what is tested."""

    def __init__(self, token: str) -> None:
        self.query_params = {"token": token}
        self.sent = 0

    async def accept(self) -> None:
        return None

    async def close(self, code: int = 1000) -> None:
        return None

    async def send_text(self, _text: str) -> None:
        self.sent += 1
        raise RuntimeError("socket closed during the handshake")

    async def receive_text(self) -> str:
        raise WebSocketDisconnect()


async def test_a_greeting_that_fails_leaves_no_stale_connection(client):
    # Regression: the settings / assignments / watches sent right after connecting ran before the
    # receive loop's try/finally. If one of them failed (the utility closed during the handshake)
    # the connection stayed in the registry, so the utility looked connected until it
    # reconnected and replaced the stale entry.
    utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Greeting"})).json()
    socket = DeadSocket(utility["token"])

    async with db_mod.SessionLocal() as db:
        with pytest.raises(RuntimeError, match="handshake"):
            await sync_utility_ws(socket, db)  # type: ignore[arg-type]

    assert socket.sent == 1  # it did get as far as the greeting
    assert utility["id"] not in manager.connections
    await client.delete(f"{BASE}/sync/utilities/{utility['id']}")


class QuietSocket(DeadSocket):
    """A utility that connects, takes its greeting, then disconnects without saying anything."""

    def __init__(self, token: str) -> None:
        super().__init__(token)
        self.messages: list[dict] = []

    async def send_text(self, text: str) -> None:
        self.messages.append(json.loads(text))

    async def receive_text(self) -> str:
        # While the handler waits for the utility it must be registered as connected.
        self.registered_while_waiting = self.utility_id in manager.connections
        raise WebSocketDisconnect()


async def test_a_healthy_connect_is_registered_while_connected_and_cleaned_up_after(client):
    # Driven with a fake socket rather than Starlette's TestClient: a client that connects and
    # closes without sending anything makes TestClient's shutdown wait forever on Python 3.15 (a
    # CI hang) because of the handler's fire-and-forget presence task, which says nothing about
    # the app itself.
    utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Healthy"})).json()
    socket = QuietSocket(utility["token"])
    socket.utility_id = utility["id"]

    async with db_mod.SessionLocal() as db:
        await sync_utility_ws(socket, db)  # type: ignore[arg-type]
    await asyncio.sleep(0)  # let the fire-and-forget "disconnected" presence task finish

    assert socket.messages[0]["type"] == "sync.settings"  # the greeting came first
    assert socket.registered_while_waiting is True
    assert utility["id"] not in manager.connections
    await client.delete(f"{BASE}/sync/utilities/{utility['id']}")
