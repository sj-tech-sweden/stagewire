"""Live telemetry for display screens (issue #199, phase 2).

Link reports the timer (``ontime.playback``) and receiver state (``shure.status``) for a job. The
latest value of each section is kept for a short time in the realtime cache, so a screen that
pairs or reconnects gets it straight away, on any worker. Every change is also pushed to the job's
screens as ``display.live``. Values are only cached, never written to the database: they are the
state of a show that is happening now, and they go stale in seconds.
"""

import json
import time
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.realtime_bus import RealtimeBus
from app.domains.micplan import service as micplan_service

# Long enough that a briefly silent Link does not blank a screen, short enough that a show that
# ended does not keep showing its last clock.
TTL_SECONDS = 60
SECTIONS = ("ontime", "shure")
PLAYBACK_STATES = ("play", "pause", "armed", "stop", "roll")

_bus: RealtimeBus | None = None


def _realtime() -> RealtimeBus:
    # Imported on first use: the audio websocket module imports the sync and display code.
    global _bus
    if _bus is None:
        from app.domains.audio.ws import realtime_bus

        _bus = realtime_bus
    return _bus


def _key(job_id: uuid.UUID | str, section: str) -> str:
    return f"stagewire:live:{job_id}:{section}"


def _ms(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _now_ms() -> int:
    return int(time.time() * 1000)


async def snapshot(job_id: uuid.UUID | str) -> dict[str, dict]:
    """The latest value of every live section of a job, as last cached."""
    values: dict[str, dict] = {}
    for section in SECTIONS:
        raw = await _realtime().cache_get(_key(job_id, section))
        if not raw:
            continue
        try:
            values[section] = json.loads(raw)
        except ValueError:
            continue
    return values


async def push(db: AsyncSession, job_id: uuid.UUID | str, section: str, data: dict) -> None:
    """Cache one section's value and send it to every screen of the job."""
    from app.domains.display import service
    from app.domains.display.ws import publish_display_event

    data = {**data, "received_at": _now_ms()}
    await _realtime().cache_set(_key(job_id, section), json.dumps(data), TTL_SECONDS)
    for screen in await service.list_screens(db, uuid.UUID(str(job_id))):
        await publish_display_event(
            screen.id, {"type": "display.live", "payload": {"section": section, "data": data}}
        )


async def ingest_ontime(db: AsyncSession, utility_id: uuid.UUID, payload: dict[str, Any]) -> None:
    """Record the timer Link reports for one channel list, if that utility serves the list."""
    try:
        job_id = uuid.UUID(str(payload.get("job_id")))
        list_id = uuid.UUID(str(payload.get("list_id")))
    except ValueError:
        return
    row = await micplan_service.find_row(db, job_id, list_id)
    if row is None or row.utility_id != utility_id:
        return
    playback = str(payload.get("playback") or "stop")
    await push(
        db,
        job_id,
        "ontime",
        {
            "playback": playback if playback in PLAYBACK_STATES else "stop",
            "event_id": str(payload.get("event_id") or "") or None,
            "event_title": str(payload.get("event_title") or "")[:200],
            "current_ms": _ms(payload.get("current_ms")),
            "duration_ms": _ms(payload.get("duration_ms")),
        },
    )


def shure_section(report: dict[str, Any]) -> dict[str, Any]:
    """The receivers and channels a screen shows, from a shure.status report."""
    receivers = []
    for receiver in report.get("receivers") or []:
        receivers.append(
            {
                "device_id": str(receiver.get("device_id") or ""),
                "model": str(receiver.get("model") or ""),
                "reachable": bool(receiver.get("reachable")),
                "channels": [
                    {
                        "channel": _ms(channel.get("channel")) or 0,
                        "name": str(channel.get("chan_name") or ""),
                        "frequency_mhz": channel.get("frequency_mhz"),
                        "rf_lvl": _ms(channel.get("rf_lvl")),
                        "audio_lvl": _ms(channel.get("audio_lvl")),
                    }
                    for channel in receiver.get("channels") or []
                ],
            }
        )
    return {"receivers": receivers}
