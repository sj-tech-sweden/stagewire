"""Line-check checklist (issue #344).

While a line check runs for a channel list, every channel is ticked the first time Link reports
signal on it (``mixer.status``, ``signal: true``), so the crew can see at a glance which inputs have
been heard and which are still missing. Read only: nothing is written to the console.

The check is live state, not data: it lives in Valkey (``realtime_bus`` cache, shared by every API
worker) for at most ``LINE_CHECK_SECONDS`` and then ends by itself, so a check nobody ended does
not tick on through the show. Starting again resets it. Every change goes to the job's open tabs as
``line_check.update`` and to its screens as the ``line_check`` live section (AGENTS.md section 11).

A tick needs mixer data, which only flows while something asks for it: a live mic plan, a screen
with a mixer widget (issue #343), or the running check itself. Starting a check sends the list's
Link a ``mixer.demand`` for as long as the check can run, and ending it sends ``want: false``
(decided 2026-12-15: a line check is often run from a laptop with no screen up, and starting one is
an explicit ask). While a check runs, the Link the list is pushed to may report for it
(``live.serves_mixer``), with or without the "without a mic plan" switch.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

# A line check is minutes, not a show: one left running ends by itself after this.
LINE_CHECK_SECONDS = 2 * 60 * 60


def _key(job_id: uuid.UUID | str, list_id: uuid.UUID | str) -> str:
    return f"stagewire:linecheck:{job_id}:{list_id}"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _idle(list_id: uuid.UUID | str) -> dict[str, Any]:
    return {
        "list_id": str(list_id),
        "running": False,
        "started_at": None,
        "ends_at": None,
        "seen": {},
    }


async def state(job_id: uuid.UUID | str, list_id: uuid.UUID | str) -> dict[str, Any]:
    """The list's check: ``{list_id, running, started_at, ends_at, seen: {number: ms}}``."""
    from app.domains.display.live import _realtime

    raw = await _realtime().cache_get(_key(job_id, list_id))
    if not raw:
        return _idle(list_id)
    try:
        value = json.loads(raw)
    except ValueError:
        return _idle(list_id)
    if not isinstance(value, dict) or not value.get("running"):
        return _idle(list_id)
    if int(value.get("ends_at") or 0) <= _now_ms():
        return _idle(list_id)
    return value


async def _store(db: AsyncSession, job_id: uuid.UUID | str, value: dict[str, Any]) -> None:
    from app.domains.audio.ws import publish_job_event
    from app.domains.display.live import _realtime, push

    ttl = max(1, (int(value.get("ends_at") or 0) - _now_ms()) // 1000) if value["running"] else 1
    await _realtime().cache_set(_key(job_id, value["list_id"]), json.dumps(value), ttl)
    await publish_job_event(job_id, "line_check.update", value)
    await push(db, job_id, "line_check", await _section(db, job_id))


async def _section(db: AsyncSession, job_id: uuid.UUID | str) -> dict[str, Any]:
    """The screens' ``line_check`` section: every running check of the job, by list.

    One section per job holds all lists, so a check on the monitor list never replaces (or, when
    it ends, blanks) the FOH check the screens are showing. ``running`` is whether any runs.
    """
    from app.domains.audio import service as audio_service

    checks: dict[str, dict[str, Any]] = {}
    for channel_list in await audio_service.list_channel_lists(db, uuid.UUID(str(job_id))):
        value = await state(job_id, channel_list.id)
        if value["running"]:
            checks[str(channel_list.id)] = value
    return {"running": bool(checks), "checks": checks}


async def start(db: AsyncSession, job_id: uuid.UUID, list_id: uuid.UUID) -> dict[str, Any]:
    """Start a check for the list, or start it over: nothing is ticked."""
    now = _now_ms()
    value = {
        "list_id": str(list_id),
        "running": True,
        "started_at": now,
        "ends_at": now + LINE_CHECK_SECONDS * 1000,
        "seen": {},
    }
    await _store(db, job_id, value)
    await _demand(db, job_id, list_id, want=True)
    return value


async def _demand(db: AsyncSession, job_id: uuid.UUID, list_id: uuid.UUID, *, want: bool) -> None:
    """Ask (or stop asking) the Links the list is pushed to for its mixer data."""
    from sqlalchemy import select

    from app.domains.sync.models import SyncAssignment
    from app.domains.sync.ws import publish_utility_event

    utilities = (
        await db.scalars(
            select(SyncAssignment.utility_id).where(
                SyncAssignment.job_id == job_id,
                SyncAssignment.list_id == list_id,
                SyncAssignment.enabled.is_(True),
            )
        )
    ).all()
    payload: dict[str, Any] = {"job_id": str(job_id), "list_id": str(list_id), "want": want}
    if want:
        payload["ttl_seconds"] = LINE_CHECK_SECONDS
    for utility_id in utilities:
        await publish_utility_event(
            utility_id, {"type": "mixer.demand", "utility_only": True, "payload": payload}
        )


async def end(db: AsyncSession, job_id: uuid.UUID, list_id: uuid.UUID) -> dict[str, Any]:
    value = _idle(list_id)
    await _store(db, job_id, value)
    await _demand(db, job_id, list_id, want=False)
    # That also ended a demand the screens held for the list (Link keeps one per list): ask again
    # now for screens that show mixer data, instead of leaving them empty until their heartbeat.
    from app.domains.display import live as display_live

    await display_live.demand_job_mixer(db, job_id)
    return value


async def tick(
    db: AsyncSession, job_id: uuid.UUID, list_id: uuid.UUID, channels: list[dict[str, Any]]
) -> bool:
    """Tick the channels Link reports signal on, if a check runs. Returns whether any was new.

    Only ``signal: true`` counts; ``None`` (no fresh reading) is never taken as heard. A channel
    stays ticked when it goes quiet again: the check asks "has it been heard", not "is it on now".
    """
    heard = [c["number"] for c in channels if c.get("signal") is True]
    if not heard:
        return False
    value = await state(job_id, list_id)
    if not value["running"]:
        return False
    seen = value["seen"]
    now = _now_ms()
    new = [n for n in heard if str(n) not in seen]
    if not new:
        return False
    for number in new:
        seen[str(number)] = now
    await _store(db, job_id, value)
    return True
