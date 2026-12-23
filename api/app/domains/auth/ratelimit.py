"""Slow down password guessing on ``POST /auth/login``.

Failed attempts are counted per account (the normalised email) in a fixed window. Once an account
has ``LOGIN_MAX_FAILURES`` failures in the window, further attempts on it are refused with 429 and
a ``Retry-After`` until the window ends, *before* the password is checked, so a correct guess in
that time gains nothing. A successful login clears the count.

Why per account and not per IP: the API usually sits behind an ingress or reverse proxy, so every
request can share one client address, and a per-IP limit would lock the whole crew out at once.
``X-Forwarded-For`` is set by the client unless a trusted proxy rewrites it, so it is no key either.
The cost of the per-account key is that someone can keep one account locked by failing on purpose;
the window is short, and an admin can still sign in on their own account.

With ``LOGIN_LIMIT_PER_ADDRESS`` on (the bundled self-hosting setup, where Caddy passes on the real
client address), failures are also counted per client address, with a higher limit
(``LOGIN_ADDRESS_MAX_FAILURES``): that stops one address trying a password across every account,
which the per-account limit cannot see.

The counter lives in Valkey so every API worker sees the same count (Samuel may run several). When
Valkey is off (tests, local dev without it) or unreachable, each worker counts in-process instead:
weaker with several workers, but never "no limit at all".
"""

from __future__ import annotations

import hashlib
import time

from fastapi import HTTPException, status

LOGIN_MAX_FAILURES = 10
LOGIN_WINDOW_SECONDS = 15 * 60

# in-process fallback: key -> (window start, failures)
_local: dict[str, tuple[float, int]] = {}


def _key(email: str) -> str:
    # hashed so the Valkey keyspace does not list everyone's email address
    digest = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:32]
    return f"stagewire:login-fail:{digest}"


def _address_key(address: str | None) -> str | None:
    from app.core.config import get_settings

    if not address or not get_settings().login_limit_per_address:
        return None
    digest = hashlib.sha256(address.encode("utf-8")).hexdigest()[:32]
    return f"stagewire:login-fail-addr:{digest}"


def _too_many() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many failed sign-ins. Wait a few minutes and try again.",
        headers={"Retry-After": str(LOGIN_WINDOW_SECONDS)},
    )


def _bus():
    from app.domains.audio.ws import realtime_bus

    return realtime_bus


def _local_count(key: str) -> int:
    started, count = _local.get(key, (0.0, 0))
    if time.monotonic() - started >= LOGIN_WINDOW_SECONDS:
        _local.pop(key, None)
        return 0
    return count


async def _failures(key: str) -> int:
    shared = await _bus().cache_get(key)
    if shared is not None:
        try:
            return int(shared)
        except ValueError:
            return 0
    return _local_count(key)


async def check(email: str, address: str | None = None) -> None:
    """Refuse (429) while this account, or this client address, is over its limit."""
    from app.core.config import get_settings

    if await _failures(_key(email)) >= LOGIN_MAX_FAILURES:
        raise _too_many()
    address_key = _address_key(address)
    if address_key and await _failures(address_key) >= get_settings().login_address_max_failures:
        raise _too_many()


async def _count(key: str) -> None:
    if await _bus().incr(key, LOGIN_WINDOW_SECONDS) is not None:
        return
    count = _local_count(key)
    started = _local.get(key, (time.monotonic(), 0))[0]
    _local[key] = (started, count + 1)


async def record_failure(email: str, address: str | None = None) -> None:
    await _count(_key(email))
    address_key = _address_key(address)
    if address_key:
        await _count(address_key)


async def clear(email: str) -> None:
    key = _key(email)
    _local.pop(key, None)
    await _bus().cache_delete(key)


def reset_local() -> None:
    """For tests: forget the in-process counts."""
    _local.clear()
