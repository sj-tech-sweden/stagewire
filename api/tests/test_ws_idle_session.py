"""An idle websocket must not hold a database transaction (and so a pooled connection).

Every websocket handler takes a session from ``get_db`` to authenticate, and the first query starts
a transaction on it. Nothing ended it, so for as long as a browser tab (or a Link) stayed open that
session kept its connection checked out, "idle in transaction" on Postgres. The pool is small
(5 + 10 overflow), so about fifteen open tabs would have starved every REST request. These tests
spy on the session each handler is given and check it is out of its transaction once it is idle.
"""

import time

from httpx import ASGITransport, AsyncClient
from starlette.testclient import TestClient

from app.core import db as db_mod
from app.core.db import get_db
from app.main import app

BASE = "/api/v1"


class _SessionSpy:
    """Replaces ``get_db`` and remembers every session it hands out."""

    def __init__(self) -> None:
        self.sessions: list = []

    async def __call__(self):
        async with db_mod.SessionLocal() as session:
            self.sessions.append(session)
            yield session

    def wait_until_idle(self, timeout: float = 3.0) -> bool:
        """True once every session handed out is outside a transaction."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.sessions and not any(s.in_transaction() for s in self.sessions):
                return True
            time.sleep(0.02)
        return False


def _token(auth_headers: dict) -> str:
    return auth_headers["Authorization"].split(" ", 1)[1]


async def test_a_job_socket_holds_no_transaction_while_it_idles(auth_headers: dict) -> None:
    spy = _SessionSpy()
    app.dependency_overrides[get_db] = spy
    try:
        with TestClient(app) as client:
            with client.websocket_connect(f"{BASE}/ws/jobs/job-1?token={_token(auth_headers)}"):
                assert spy.wait_until_idle(), "the job socket kept its session's transaction open"
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_a_venue_socket_holds_no_transaction_while_it_idles(auth_headers: dict) -> None:
    spy = _SessionSpy()
    app.dependency_overrides[get_db] = spy
    try:
        with TestClient(app) as client:
            with client.websocket_connect(f"{BASE}/ws/venues/v-1?token={_token(auth_headers)}"):
                assert spy.wait_until_idle(), "the venue socket kept its session's transaction open"
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_a_utility_socket_holds_no_transaction_while_it_idles(auth_headers: dict) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        utility = (await api.post(f"{BASE}/sync/utilities", json={"name": "Idle"})).json()
    spy = _SessionSpy()
    app.dependency_overrides[get_db] = spy
    try:
        with TestClient(app) as client:
            with client.websocket_connect(
                f"{BASE}/ws/sync-utilities?token={utility['token']}"
            ) as ws:
                # the greeting (settings, replayed assignments) is read with the long-lived session
                ws.receive_json()
                assert spy.wait_until_idle(), "the utility socket kept its transaction open"
                # and after it has handled a message (a heartbeat reply touches the utility row)
                ws.send_json({"type": "sync.pong", "payload": {}})
                ws.send_json({"type": "sync.hello", "payload": {}})
                while ws.receive_json()["type"] != "sync.ready":
                    pass
                assert spy.wait_until_idle(), (
                    "the utility socket kept a transaction after a message"
                )
    finally:
        app.dependency_overrides.pop(get_db, None)
