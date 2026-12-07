"""Drive a websocket endpoint on the test's own event loop, the way a real client would.

Starlette's TestClient runs the app on a second event loop in its own thread. On the Python 3.15 CI
runners that loop's teardown sometimes hangs (a cancelled aiosqlite rollback never resolves), so a
socket test fails only after pytest-timeout and a full retry of the suite. ``LiveSocket`` keeps the
endpoint on the pytest loop instead: the endpoint runs as a task, the test talks to it through
queues, and ``finish()`` awaits the task so nothing outlives the test.

The endpoints only use ``accept``, ``close``, ``query_params``, ``send_text`` and ``receive_text``,
so the fake implements exactly those.
"""

import asyncio
import json
from collections.abc import Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.core import db as db_mod

# Long enough for a loaded CI runner, short enough that a genuinely missing message fails fast
# instead of hanging until pytest-timeout.
TIMEOUT = 10.0

_DISCONNECT = object()


class LiveSocket:
    def __init__(self, *, token: str) -> None:
        self.query_params = {"token": token}
        # Everything the server sent, in order. ``wait_for`` walks it with a cursor.
        self.sent: list[dict[str, Any]] = []
        self.closed_code: int | None = None
        # The session the endpoint was given, so a test can inspect its transaction state.
        self.db: AsyncSession | None = None
        self._incoming: asyncio.Queue = asyncio.Queue()
        self._cursor = 0
        self._task: asyncio.Task | None = None

    # --- the server side of the socket, called by the endpoint -------------------------------

    async def accept(self) -> None:
        return None

    async def close(self, code: int = 1000) -> None:
        self.closed_code = code

    async def send_text(self, text: str) -> None:
        self.sent.append(json.loads(text))

    async def receive_text(self) -> str:
        item = await self._incoming.get()
        if item is _DISCONNECT:
            raise WebSocketDisconnect()
        return item

    # --- the test side ------------------------------------------------------------------------

    def start(self, endpoint: Callable[..., Any], *args: Any) -> None:
        """Run ``endpoint(self, *args, db)`` as a task, with a session as FastAPI injects one."""

        async def run() -> None:
            async with db_mod.SessionLocal() as db:
                self.db = db
                await endpoint(self, *args, db)

        self._task = asyncio.get_running_loop().create_task(run())

    async def send(self, kind: str, payload: dict[str, Any] | None = None) -> None:
        self._incoming.put_nowait(json.dumps({"type": kind, "payload": payload or {}}))

    async def wait_for(self, kind: str) -> dict[str, Any]:
        """The next message of ``kind``; anything earlier is skipped, as ``_receive_until`` did."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + TIMEOUT
        while True:
            while self._cursor < len(self.sent):
                message = self.sent[self._cursor]
                self._cursor += 1
                if message.get("type") == kind:
                    return message
            if self._task is not None and self._task.done():
                raise AssertionError(f"the socket ended before {kind!r}: {self.types()}")
            if loop.time() > deadline:
                raise AssertionError(f"never received {kind!r}: {self.types()}")
            await asyncio.sleep(0.01)

    def of_type(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in self.sent if m.get("type") == kind]

    def types(self) -> list[str]:
        return [str(m.get("type")) for m in self.sent]

    async def finish(self) -> None:
        """Disconnect and wait for the endpoint to finish, so its cleanup runs inside the test."""
        assert self._task is not None
        if not self._task.done():
            self._incoming.put_nowait(_DISCONNECT)
        await asyncio.wait_for(self._task, TIMEOUT)

    async def connection_refused(self) -> None:
        """For a rejected token: the endpoint closes the socket and returns without accepting."""
        assert self._task is not None
        await asyncio.wait_for(self._task, TIMEOUT)
