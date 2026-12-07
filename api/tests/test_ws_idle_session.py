"""An idle websocket must not hold a database transaction (and so a pooled connection).

Every websocket handler takes a session from ``get_db`` to authenticate, and the first query starts
a transaction on it. Nothing ended it, so for as long as a browser tab (or a Link) stayed open that
session kept its connection checked out, "idle in transaction" on Postgres. The pool is small
(5 + 10 overflow), so about fifteen open tabs would have starved every REST request. These tests
check the session each handler is given is out of its transaction once it is idle.
"""

import asyncio

from httpx import ASGITransport, AsyncClient

from app.domains.audio.ws import job_ws, venue_ws
from app.domains.sync.ws import sync_utility_ws
from app.main import app
from tests.live_socket import LiveSocket

BASE = "/api/v1"


def _token(auth_headers: dict) -> str:
    return auth_headers["Authorization"].split(" ", 1)[1]


async def _wait_until_idle(socket: LiveSocket, timeout: float = 3.0) -> bool:
    """True once the endpoint's session is outside a transaction."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if socket.db is not None and not socket.db.in_transaction():
            return True
        await asyncio.sleep(0.02)
    return False


async def test_a_job_socket_holds_no_transaction_while_it_idles(auth_headers: dict) -> None:
    socket = LiveSocket(token=_token(auth_headers))
    socket.start(job_ws, "job-1")
    assert await _wait_until_idle(socket), "the job socket kept its session's transaction open"
    await socket.finish()


async def test_a_venue_socket_holds_no_transaction_while_it_idles(auth_headers: dict) -> None:
    socket = LiveSocket(token=_token(auth_headers))
    socket.start(venue_ws, "v-1")
    assert await _wait_until_idle(socket), "the venue socket kept its session's transaction open"
    await socket.finish()


async def test_a_utility_socket_holds_no_transaction_while_it_idles(auth_headers: dict) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        utility = (await api.post(f"{BASE}/sync/utilities", json={"name": "Idle"})).json()
    socket = LiveSocket(token=utility["token"])
    socket.start(sync_utility_ws)
    # the greeting (settings, replayed assignments) is read with the long-lived session
    await socket.wait_for("sync.settings")
    assert await _wait_until_idle(socket), "the utility socket kept its transaction open"
    # and after it has handled a message (a heartbeat reply touches the utility row)
    await socket.send("sync.pong")
    await socket.send("sync.hello")
    await socket.wait_for("sync.ready")
    assert await _wait_until_idle(socket), "the utility socket kept a transaction after a message"
    await socket.finish()
