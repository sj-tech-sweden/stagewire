"""Cached, background room-mode solves for rooms that are not a box (issue #269, phase 3).

A numerical solve (``mode_solver``) takes 10-60 s and a few hundred MB, so it is never done inside
a request. Instead:

1. The request makes the **key**: a hash of what the solve depends on (``mode_solver.room_input``:
   the roofs and floors, not their absorption, plus the solver version and its caps). The same room
   in a venue and in every job made from it shares one key, so it is solved once.
2. A cached result under the key is used as is (``status: ready``).
3. Otherwise the scope (``job:<id>`` / ``venue:<id>``) is added to the key's **waiters**, and the
   request answers ``status: computing``. If this worker gets the key's **lock** (``SET NX``, so two
   API containers never solve the same room), it starts the solve as a background task.
4. The task runs ``python -m app.domains.audio.mode_solver`` as a **child process**, one at a time
   per worker (a semaphore), so the memory is given back when it ends and requests are not slowed.
   The result is stored under the key, and every waiter gets an ``acoustics.ready`` event, which
   makes the dialog load the modes again. A failure is remembered for a while (``status: failed``)
   so one broken room does not start a new solve on every request.

Everything lives in Valkey (AGENTS.md §2: no in-process state). Without Valkey (``store`` is None,
also under ``APP_ENV=test``, or it does not answer: ``available``) the caller falls back to treating
the room as a box, the behaviour before phase 3. Tests install a ``MemoryStore``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
from typing import Protocol

from app.core.config import get_settings
from app.domains.audio import mode_solver

logger = logging.getLogger("stagewire.acoustics")

PREFIX = "stagewire:modes:"
RESULT_TTL_S = 30 * 24 * 3600  # an unchanged room keeps its modes for a month
LOCK_TTL_S = 15 * 60  # longer than any solve; a crashed worker's lock runs out by itself
# While a solve is queued or running, its lock and waiters are kept alive this often: a solve can
# wait behind others on the per-worker semaphore for longer than LOCK_TTL_S, and if the lock ran
# out meanwhile a second request would queue the same room again and the waiters (gone with their
# key) would never get acoustics.ready. A crashed worker stops refreshing, so its lock still ends.
LOCK_REFRESH_S = LOCK_TTL_S / 3
FAILED_TTL_S = 10 * 60
SOLVE_TIMEOUT_S = 10 * 60


class Store(Protocol):
    async def get(self, key: str) -> bytes | None: ...
    async def set(self, key: str, value: bytes, ttl: int) -> None: ...
    async def lock(self, key: str, ttl: int) -> bool: ...
    async def unlock(self, key: str) -> None: ...
    async def touch(self, key: str, ttl: int) -> None: ...
    async def add_waiter(self, key: str, waiter: str, ttl: int) -> None: ...
    async def pop_waiters(self, key: str) -> list[str]: ...


class ValkeyStore:
    """The cache in Valkey. Its own client: results are binary (the realtime bus decodes text)."""

    def __init__(self, url: str) -> None:
        from redis import asyncio as redis_asyncio

        self._client = redis_asyncio.Redis.from_url(url)

    async def get(self, key: str) -> bytes | None:
        return await self._client.get(key)

    async def set(self, key: str, value: bytes, ttl: int) -> None:
        await self._client.set(key, value, ex=ttl)

    async def lock(self, key: str, ttl: int) -> bool:
        return bool(await self._client.set(key, b"1", nx=True, ex=ttl))

    async def unlock(self, key: str) -> None:
        await self._client.delete(key)

    async def touch(self, key: str, ttl: int) -> None:
        await self._client.expire(key, ttl)

    async def add_waiter(self, key: str, waiter: str, ttl: int) -> None:
        await self._client.sadd(key, waiter)
        await self._client.expire(key, ttl)

    async def pop_waiters(self, key: str) -> list[str]:
        members = await self._client.smembers(key)
        await self._client.delete(key)
        return sorted(m.decode() if isinstance(m, bytes) else m for m in members)


class MemoryStore:
    """A store in this process's memory, for the test suite only (no TTLs)."""

    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}
        self.sets: dict[str, set[str]] = {}
        self.touched: list[str] = []  # keys whose TTL was refreshed, for the tests

    async def get(self, key: str) -> bytes | None:
        return self.values.get(key)

    async def set(self, key: str, value: bytes, ttl: int) -> None:
        self.values[key] = value

    async def lock(self, key: str, ttl: int) -> bool:
        if key in self.values:
            return False
        self.values[key] = b"1"
        return True

    async def unlock(self, key: str) -> None:
        self.values.pop(key, None)

    async def touch(self, key: str, ttl: int) -> None:
        self.touched.append(key)

    async def add_waiter(self, key: str, waiter: str, ttl: int) -> None:
        self.sets.setdefault(key, set()).add(waiter)

    async def pop_waiters(self, key: str) -> list[str]:
        return sorted(self.sets.pop(key, set()))


def _default_store() -> Store | None:
    settings = get_settings()
    if settings.app_env.lower() == "test" or not settings.redis_url:
        return None
    try:
        return ValkeyStore(settings.redis_url)
    except Exception:  # noqa: BLE001 - no client: fall back to the box, never fail startup
        logger.warning(
            "room-mode cache unavailable; non-box rooms use the box formula", exc_info=True
        )
        return None


store: Store | None = _default_store()
# one solve at a time in this worker; created lazily so it binds to the running loop
_semaphore: asyncio.Semaphore | None = None
# the running solve tasks of this worker by key: kept so they are not garbage collected mid-run,
# and so the tests can await one. Not a cache: nothing is read from it to answer a request.
running: dict[str, asyncio.Task] = {}


async def available() -> bool:
    """A store is set and answers. An unreachable Valkey must not turn the dialog into an error:
    the caller then treats the room as a box, as when no store is configured at all."""
    if store is None:
        return False
    try:
        await asyncio.wait_for(store.get(f"{PREFIX}ping"), 2.0)
        return True
    except Exception:  # noqa: BLE001 - any transport error means "no cache right now"
        logger.warning("room-mode cache unreachable; using the box formula", exc_info=True)
        return False


def key_of(room: dict) -> str:
    digest = hashlib.sha256(json.dumps(room, sort_keys=True).encode()).hexdigest()
    return f"{PREFIX}{digest}"


async def _publish(waiter: str, key: str) -> None:
    from app.domains.audio.ws import publish_job_event, publish_venue_event

    scope, _, scope_id = waiter.partition(":")
    publish = publish_venue_event if scope == "venue" else publish_job_event
    await publish(scope_id, "acoustics.ready", {"key": key.removeprefix(PREFIX)})


async def run_solver(room: dict) -> bytes:
    """The solve in a child process: the room as JSON on stdin, the packed result on stdout."""
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.domains.audio.mode_solver",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(
            process.communicate(json.dumps(room).encode()), SOLVE_TIMEOUT_S
        )
    except TimeoutError:
        process.kill()
        await process.wait()
        raise
    if process.returncode != 0:
        raise RuntimeError(err.decode(errors="replace")[-2000:])
    return out


async def _keep_alive(key: str) -> None:
    while True:
        await asyncio.sleep(LOCK_REFRESH_S)
        await store.touch(f"{key}:lock", LOCK_TTL_S)
        await store.touch(f"{key}:waiters", LOCK_TTL_S)


async def _solve_and_store(key: str, room: dict) -> None:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(1)
    alive = asyncio.create_task(_keep_alive(key))
    try:
        async with _semaphore:
            try:
                data = await run_solver(room)
                await store.set(key, data, RESULT_TTL_S)
            except Exception:  # noqa: BLE001 - remembered as failed, the dialog says so
                logger.exception("room-mode solve failed")
                await store.set(f"{key}:failed", b"1", FAILED_TTL_S)
        for waiter in await store.pop_waiters(f"{key}:waiters"):
            await _publish(waiter, key)
    finally:
        alive.cancel()
        await store.unlock(f"{key}:lock")
        running.pop(key, None)


async def lookup(room: dict, waiter: str) -> tuple[str, mode_solver.Solved | None]:
    """``("ready", result)``, or ``("computing" | "failed", None)``; starts a solve when needed.
    Only call with a ``store`` set."""
    key = key_of(room)
    data = await store.get(key)
    if data is not None:
        return "ready", mode_solver.Solved(data)
    if await store.get(f"{key}:failed") is not None:
        return "failed", None
    await store.add_waiter(f"{key}:waiters", waiter, LOCK_TTL_S)
    # a solve that finished between the read above and joining the waiters has already notified
    # them, without us: read again rather than wait for an event that will not come
    data = await store.get(key)
    if data is not None:
        return "ready", mode_solver.Solved(data)
    if await store.lock(f"{key}:lock", LOCK_TTL_S):
        running[key] = asyncio.create_task(_solve_and_store(key, room))
    return "computing", None


async def cached(room: dict) -> mode_solver.Solved | None:
    """The result if it is already there (never starts a solve)."""
    data = await store.get(key_of(room)) if store is not None else None
    return mode_solver.Solved(data) if data is not None else None
