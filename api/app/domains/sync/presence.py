"""Which Links are connected, as every API worker sees it.

A Link's websocket lives on one worker, and ``manager.connections`` (sync/ws.py) only knows the
sockets of the worker it runs in. With several workers, a request that lands on another worker
would call a connected Link "not connected" (a 409 for restart or the console check, "offline" in
the utilities list). So the worker that holds the socket also keeps a short-lived key in the
shared realtime cache (Valkey), refreshed by the Link's own traffic (it pings every 30 s), and
every worker asks both: its own registry first, then the key.

The key outlives a worker that dies without closing its sockets by at most ``ONLINE_SECONDS``.
With one worker (or Valkey down, where the cache is per process) this is exactly the old check.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from uuid import UUID

# Three Link pings (30 s apart) may be missed before a Link counts as gone.
ONLINE_SECONDS = 95
# A busy Link sends many messages a second; the key is refreshed at most this often.
REFRESH_SECONDS = 20.0

_refreshed: dict[str, float] = {}


def _key(utility_id: str | UUID) -> str:
    return f"stagewire:link:online:{utility_id}"


def _bus():
    from app.domains.audio.ws import realtime_bus

    return realtime_bus


async def mark(utility_id: str | UUID) -> None:
    """The Link's socket is open on this worker (on connect, then on its traffic)."""
    _refreshed[str(utility_id)] = time.monotonic()
    # The value names this worker, so a worker whose old socket closes late never deletes the key
    # of a newer socket the Link opened on another worker (see ``clear``).
    await _bus().cache_set(_key(utility_id), _bus().sender_id, ONLINE_SECONDS)


async def refresh(utility_id: str | UUID) -> None:
    """``mark``, at most every ``REFRESH_SECONDS``: cheap to call on every message."""
    if time.monotonic() - _refreshed.get(str(utility_id), 0.0) >= REFRESH_SECONDS:
        await mark(utility_id)


async def clear(utility_id: str | UUID) -> None:
    """The socket closed and this worker holds no other one for the Link."""
    from app.domains.sync.ws import manager

    _refreshed.pop(str(utility_id), None)
    if str(utility_id) in manager.connections:
        return  # a newer socket of the same Link on this worker
    if await _bus().cache_get(_key(utility_id)) == _bus().sender_id:
        await _bus().cache_delete(_key(utility_id))


async def is_connected(utility_id: str | UUID) -> bool:
    """Whether the Link is connected to any worker."""
    from app.domains.sync.ws import manager

    if str(utility_id) in manager.connections:
        return True
    return await _bus().cache_get(_key(utility_id)) is not None


async def connected_ids(utility_ids: Iterable[str | UUID]) -> set[str]:
    """The ids, as strings, of those Links that are connected to any worker."""
    return {str(u) for u in utility_ids if await is_connected(u)}
