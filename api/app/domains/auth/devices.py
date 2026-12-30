"""Connect a program (Stagewire Console, the lighting desk) without typing a password in it.

The program asks for a code, the person opens ``/connect`` in the browser where they are signed in,
compares the code and allows it, and the program collects an ordinary session of that account (the
OAuth device flow, RFC 8628, cut down to what we need). It works the same for local and SSO
accounts, the program never sees a password, and it can do what the account can do: a viewer's
console only reads.

Two secrets on purpose. ``user_code`` is short and shown on both screens; knowing it only lets
someone *offer* their own account. ``device_code`` is long, stays in the program, and is the only
thing the session is handed out for, once.

A request lives a few minutes in Valkey, so any API worker can answer; nothing is stored until the
session is made.
"""

import hashlib
import json
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.domains.auth.deps import get_current_user, viewer_allowed
from app.domains.auth.models import User
from app.domains.auth.schemas import Token

router = APIRouter(prefix="/auth/devices", tags=["auth"])

VALID_SECONDS = 600
POLL_SECONDS = 2
# Anyone can ask for a code (nobody is signed in yet), so the number that can be asked for in one
# window is capped: enough for any crew, too few to fill Valkey. Where the API sees real client
# addresses (LOGIN_LIMIT_PER_ADDRESS, the bundled self-hosting setup), one address may ask for
# MAX_PER_ADDRESS, so a stranger can't use up the instance's codes and keep every console out;
# the instance as a whole may then ask for more. Without real addresses every request would share
# the proxy's address, so only the instance-wide cap applies.
MAX_REQUESTS = 300
MAX_PER_ADDRESS = 20
MAX_REQUESTS_WITH_ADDRESSES = 2000
# no vowels (no words) and nothing that looks like something else
ALPHABET = "BCDFGHJKLMNPQRSTVWXZ23456789"


class DeviceStart(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class DeviceStarted(BaseModel):
    device_code: str
    user_code: str
    # where the person allows it, on the web app's own address
    path: str
    expires_in: int = VALID_SECONDS
    interval: int = POLL_SECONDS


class DeviceRequest(BaseModel):
    name: str
    user_code: str


class DeviceCollect(BaseModel):
    device_code: str = Field(min_length=1, max_length=128)


def _bus():
    from app.domains.audio.ws import realtime_bus

    return realtime_bus


def _device_key(device_code: str) -> str:
    # hashed, so what is in Valkey can't be used to collect a session
    return f"stagewire:device:{hashlib.sha256(device_code.encode()).hexdigest()}"


def _code_key(user_code: str) -> str:
    return f"stagewire:device-code:{user_code}"


def tidy_code(code: str) -> str:
    """As typed by a person: any case, with or without the dash."""
    letters = "".join(c for c in code.upper() if c in ALPHABET)
    return f"{letters[:4]}-{letters[4:8]}"


async def _find(user_code: str) -> tuple[str, dict]:
    """The waiting request with this code, as (its key, what is known), else 404."""
    key = await _bus().cache_get(_code_key(tidy_code(user_code)))
    raw = await _bus().cache_get(key) if key else None
    found = json.loads(raw) if raw else None
    if not found or found["state"] != "pending":
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "This code is not valid any more. Ask for a new one."
        )
    return key, found


# in-process fallback when Valkey is off (tests, local dev): key -> (window start, count)
_local_counts: dict[str, tuple[float, int]] = {}


async def _count(key: str) -> int:
    """One more ask under ``key`` in the current window, and how many there were in it."""
    shared = await _bus().incr(key, VALID_SECONDS)
    if shared is not None:
        return shared
    started, count = _local_counts.get(key, (time.monotonic(), 0))
    if time.monotonic() - started >= VALID_SECONDS:
        started, count = time.monotonic(), 0
    _local_counts[key] = (started, count + 1)
    return count + 1


def _too_many() -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Too many programs are asking to connect. Try again in a few minutes.",
        headers={"Retry-After": str(VALID_SECONDS)},
    )


@router.post("/start", response_model=DeviceStarted)
async def start(body: DeviceStart, request: Request) -> DeviceStarted:
    address = request.client.host if request.client else None
    limit = MAX_REQUESTS
    if address and get_settings().login_limit_per_address:
        digest = hashlib.sha256(address.encode()).hexdigest()[:32]
        if await _count(f"stagewire:device-starts-addr:{digest}") > MAX_PER_ADDRESS:
            raise _too_many()
        limit = MAX_REQUESTS_WITH_ADDRESSES
    if await _count("stagewire:device-starts") > limit:
        raise _too_many()
    device_code = secrets.token_urlsafe(32)
    user_code = tidy_code("".join(secrets.choice(ALPHABET) for _ in range(8)))
    key = _device_key(device_code)
    value = {"state": "pending", "name": body.name.strip(), "user_code": user_code}
    await _bus().cache_set(key, json.dumps(value), VALID_SECONDS)
    await _bus().cache_set(_code_key(user_code), key, VALID_SECONDS)
    return DeviceStarted(
        device_code=device_code, user_code=user_code, path=f"/connect?code={user_code}"
    )


@router.post("/collect", response_model=Token, responses={202: {"description": "Not allowed yet"}})
async def collect(body: DeviceCollect, response: Response, db: AsyncSession = Depends(get_db)):
    """Asked every ``interval`` seconds by the program: 202 while it waits, the session once it is
    allowed, 403 when it was refused and 404 when the time is up."""
    from app.domains.auth.router import _make_token_response

    key = _device_key(body.device_code)
    raw = await _bus().cache_get(key)
    if not raw:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The code has run out")
    found = json.loads(raw)
    if found["state"] == "pending":
        response.status_code = status.HTTP_202_ACCEPTED
        return Response(status_code=status.HTTP_202_ACCEPTED)
    # an answer is given once, whatever it is
    await _bus().cache_delete(key)
    user = await db.get(User, found["user_id"]) if found["state"] == "allowed" else None
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "It was not allowed")
    # the device list shows it by the name the program asked with ("Stagewire Console")
    return await _make_token_response(user, response, db, name=found["name"])


@router.get("/{user_code}", response_model=DeviceRequest)
async def look_up(user_code: str, _: User = Depends(get_current_user)) -> DeviceRequest:
    _, found = await _find(user_code)
    return DeviceRequest(name=found["name"], user_code=found["user_code"])


async def _answer(user_code: str, changes: dict) -> None:
    key, found = await _find(user_code)
    # the program asks every couple of seconds, so the answer need not wait long for it
    await _bus().cache_set(key, json.dumps({**found, **changes}), 60)
    await _bus().cache_delete(_code_key(found["user_code"]))


@router.post("/{user_code}/allow", status_code=status.HTTP_204_NO_CONTENT)
@viewer_allowed
async def allow(user_code: str, current_user: User = Depends(get_current_user)) -> None:
    """Give the program a session of this account. A viewer may: it gets no more than they have."""
    if not current_user.id:
        # an API key is not a person whose session could be handed on
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sign in with an account to allow it")
    await _answer(user_code, {"state": "allowed", "user_id": current_user.id})


@router.post("/{user_code}/refuse", status_code=status.HTTP_204_NO_CONTENT)
@viewer_allowed
async def refuse(user_code: str, _: User = Depends(get_current_user)) -> None:
    await _answer(user_code, {"state": "refused"})
