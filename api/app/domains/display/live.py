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

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.realtime_bus import RealtimeBus
from app.domains.micplan import ontime_block
from app.domains.micplan import service as micplan_service
from app.domains.micplan.live import moved_people
from app.domains.micplan.models import MicPlan

# Long enough that a briefly silent Link does not blank a screen, short enough that a show that
# ended does not keep showing its last clock.
TTL_SECONDS = 60
SECTIONS = (
    "ontime",
    "shure",
    "changeover",
    "mixer",
    "freeshow",
    "rundown",
    "custom",
    "link",
    "schedule",
    "line_check",
)
# The running order and custom fields change rarely and a Link can go quiet between shows, so they
# stay available much longer than the moment-to-moment sections.
LONG_LIVED_SECTIONS = frozenset({"rundown", "custom", "schedule"})
LONG_TTL_SECONDS = 600
# How many rundown entries a screen shows: the one running and the ones after it.
RUNDOWN_ITEMS = 6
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
    if section == "line_check":
        # a running check is shown for as long as it runs (issue #344); an ended one goes at once
        from app.domains.display.linecheck import LINE_CHECK_SECONDS

        ttl = LINE_CHECK_SECONDS if data.get("running") else 1
    else:
        ttl = LONG_TTL_SECONDS if section in LONG_LIVED_SECTIONS else TTL_SECONDS
    await _realtime().cache_set(_key(job_id, section), json.dumps(data), ttl)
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
    event_id = str(payload.get("event_id") or "") or None
    await push(
        db,
        job_id,
        "ontime",
        {
            "playback": playback if playback in PLAYBACK_STATES else "stop",
            "event_id": event_id,
            "event_title": str(payload.get("event_title") or "")[:200],
            "current_ms": _ms(payload.get("current_ms")),
            "duration_ms": _ms(payload.get("duration_ms")),
        },
    )
    # The changeover, the run of show and the custom fields all come from the rundown the plan
    # already holds, read against the event now.
    snapshot_data = row.snapshot or {}
    songs = snapshot_data.get("songs") or []
    # Which mics are own/role mics per song is not in the Ontime block, so it is read from the plan
    # (needs the channel list; a deleted list or a plan not accepted yet just excludes nothing).
    own_labels: dict[str, set[str]] | None = None
    try:
        channels = await micplan_service.load_channels(db, row.job_id, row.list_id)
        own_labels = micplan_service.own_mic_labels(row, channels)
    except HTTPException:
        pass
    await push(db, job_id, "changeover", changeover_section(songs, event_id, own_labels))
    # Link sends the running order with each timer message (protocol 18), so the run of show does
    # not wait for someone to read the rundown in the mic plan. Older Links fall back to the plan.
    schedule = _schedule_events(payload.get("schedule"))
    if schedule is not None:
        # The same shape the plan's songs have, so one rundown_section serves both sources.
        as_songs = [{"event_id": e["id"], "title": e["title"], "cue": e["cue"]} for e in schedule]
        await push(db, job_id, "rundown", rundown_section(as_songs, event_id))
        customs = {e["id"]: e["custom"] for e in schedule}
        labels = _labels(payload.get("custom_labels"))
        # Every song with its custom fields, for the mic plan card (the custom section is only the
        # running one).
        await push(db, job_id, "schedule", {"events": schedule, "labels": labels})
    else:
        await push(db, job_id, "rundown", rundown_section(songs, event_id))
        customs = snapshot_data.get("customs") or {}
        labels = {}
    await push(db, job_id, "custom", custom_section(customs, event_id, labels))


async def serves_mixer(
    db: AsyncSession, utility_id: uuid.UUID, job_id: uuid.UUID, list_id: uuid.UUID
) -> bool:
    """Whether this utility may report mixer data for the list.

    The Link a mic plan names for the list may; so may the Link the list is pushed to when that
    assignment has "mixer data without a mic plan" switched on (issue #343), or while a line check
    runs for the list (issue #344).
    """
    from app.domains.display import linecheck
    from app.domains.sync.models import SyncAssignment

    row = await micplan_service.find_row(db, job_id, list_id)
    if row is not None and row.utility_id == utility_id:
        return True
    assignment = await db.scalar(
        select(SyncAssignment).where(
            SyncAssignment.utility_id == utility_id,
            SyncAssignment.job_id == job_id,
            SyncAssignment.list_id == list_id,
            SyncAssignment.enabled.is_(True),
        )
    )
    if assignment is None:
        return False
    if assignment.mixer_without_plan:
        return True
    return bool((await linecheck.state(job_id, list_id))["running"])


# How long a ``mixer.demand`` holds (issue #343). Screens send a heartbeat every 15 s and each one
# renews it, so this covers a lost heartbeat; when the last screen with a mixer widget goes, Link
# stops by itself within this time.
MIXER_DEMAND_SECONDS = 40


async def demand_mixer(db: AsyncSession, screen: Any) -> int:
    """Ask for mixer data for a screen's job when no mic plan may be live (issue #343).

    Called on a screen's hello and heartbeat. Only a screen whose view shows a mixer widget asks,
    and only lists whose assignment has "mixer data without a mic plan" on get asked for; so with
    the switch off, or no such screen online, Link reads nothing for them. Link uses the demand
    only for a list it has no live mic plan for (a live plan already sends the same data). Returns
    how many lists were asked for.
    """
    from app.domains.display import service
    from app.domains.sync.models import SyncAssignment
    from app.domains.sync.ws import publish_utility_event

    if screen.job_id is None or not await service.shows_meters(db, screen):
        return 0
    assignments = (
        await db.scalars(
            select(SyncAssignment).where(
                SyncAssignment.job_id == screen.job_id,
                SyncAssignment.enabled.is_(True),
                SyncAssignment.mixer_without_plan.is_(True),
            )
        )
    ).all()
    for assignment in assignments:
        await publish_utility_event(
            assignment.utility_id,
            {
                "type": "mixer.demand",
                "utility_only": True,
                "payload": {
                    "job_id": str(assignment.job_id),
                    "list_id": str(assignment.list_id),
                    "want": True,
                    "ttl_seconds": MIXER_DEMAND_SECONDS,
                },
            },
        )
    return len(assignments)


async def demand_job_mixer(db: AsyncSession, job_id: uuid.UUID) -> int:
    """Ask now for the job's mixer data if any online screen shows a mixer widget (issue #343).

    Used when the switch is turned on, so the screens fill without waiting up to a heartbeat.
    """
    from app.domains.display import service

    for screen in await service.list_screens(db, job_id):
        if service.status_of(screen, connected=False) == "online" and await service.shows_meters(
            db, screen
        ):
            return await demand_mixer(db, screen)
    return 0


async def ingest_mixer(
    db: AsyncSession, utility_id: uuid.UUID, payload: dict[str, Any]
) -> dict[str, Any] | None:
    """Record which strips are muted, for a channel list the utility serves.

    Returns the ``mixer.meters`` lease to send back to Link (issue #341), or None when the report
    was not accepted.
    """
    try:
        job_id = uuid.UUID(str(payload.get("job_id")))
        list_id = uuid.UUID(str(payload.get("list_id")))
    except ValueError:
        return None
    if not await serves_mixer(db, utility_id, job_id, list_id):
        return None
    channels = []
    for item in (payload.get("channels") or [])[:128]:
        if not isinstance(item, dict):
            continue
        number = _ms(item.get("number"))
        if number is None or not 1 <= number <= 512 or not isinstance(item.get("muted"), bool):
            continue
        signal = item.get("signal")
        clip = item.get("clip")
        channels.append(
            {
                "number": number,
                "muted": item["muted"],
                # None means no fresh reading, which is not the same as silence.
                "signal": signal if isinstance(signal, bool) else None,
                # Near full scale lately (issue #347). None: unknown (no reading, an older Link,
                # or a console that does not report its full scale), never "fine".
                "clip": clip if isinstance(clip, bool) else None,
            }
        )
    await push(db, job_id, "mixer", {"channels": channels})
    # a running line check ticks what was heard (issue #344)
    from app.domains.display import linecheck

    await linecheck.tick(db, job_id, list_id, channels)
    return await meter_lease(db, utility_id, job_id, list_id)


async def ingest_selection(
    db: AsyncSession, utility_id: uuid.UUID, payload: dict[str, Any]
) -> bool:
    """Pass on which input channel is in PAFL on the console, for a list the utility serves.

    Issue #339: the channel list can follow the console's PAFL ("Follow console", off by default
    and per tab). It goes to the job room as ``mixer.selection`` and is never stored: it is not
    shared data, only a hint each tab may follow. Link sends it only when PAFL changes, so the
    ownership check (one row read) costs nothing worth caching. Returns whether it was passed on.
    """
    from app.domains.audio.ws import publish_job_event

    try:
        job_id = uuid.UUID(str(payload.get("job_id")))
        list_id = uuid.UUID(str(payload.get("list_id")))
    except ValueError:
        return False
    numbers = payload.get("numbers")
    if not isinstance(numbers, list):
        return False
    if not await serves_mixer(db, utility_id, job_id, list_id):
        return False
    # One input in PAFL is one channel, or two for the legs of a native stereo input. More than
    # that is not one input: passed on as none, never as a pick among them.
    clean = sorted(
        {n for n in (_ms(item) for item in numbers[:8]) if n is not None and 1 <= n <= 512}
    )
    if len(clean) > 2:
        clean = []
    await publish_job_event(job_id, "mixer.selection", {"list_id": str(list_id), "numbers": clean})
    return True


# Meter levels (issue #341, #342). Link reports ``mixer.status`` at least every few seconds; each
# accepted report renews a lease that tells Link whether any online screen shows a meter or any mic
# plan view is watching (``mixer.watch`` on the job socket), and remembers here where they go.
# ``mixer.levels`` (up to five a second) then goes straight to those screens and views: no database
# read and no cache write per frame. Levels are never cached, because a stale
# meter is worse than none. The table lives on the worker that holds the Link's socket, which is the
# worker that receives both messages; delivery to the screens still goes over the realtime bus.
METER_LEASE_SECONDS = 15
LEVEL_FLOOR_DB = -60
LEVEL_CEILING_DB = 24
# (utility id, list id) -> (job id, screen ids, mic plan views watching, lease end)
_meter_targets: dict[tuple[str, str], tuple[str, list[str], bool, float]] = {}


async def meter_lease(
    db: AsyncSession, utility_id: uuid.UUID, job_id: uuid.UUID, list_id: uuid.UUID
) -> dict[str, Any]:
    from app.domains.audio.ws import meters_watch_key
    from app.domains.display import service

    screens = await service.meter_screen_ids(db, job_id)
    watched = bool(await _realtime().cache_get(meters_watch_key(job_id)))
    key = (str(utility_id), str(list_id))
    if screens or watched:
        _meter_targets[key] = (
            str(job_id),
            screens,
            watched,
            time.monotonic() + METER_LEASE_SECONDS,
        )
    else:
        _meter_targets.pop(key, None)
    return {
        "job_id": str(job_id),
        "list_id": str(list_id),
        "want": bool(screens) or watched,
        "ttl_seconds": METER_LEASE_SECONDS,
    }


def _level(value: Any) -> int | None:
    number = _ms(value)
    return number if number is not None and LEVEL_FLOOR_DB <= number <= LEVEL_CEILING_DB else None


async def ingest_levels(utility_id: uuid.UUID, payload: dict[str, Any]) -> None:
    """Pass Link's meter levels to the screens and mic plan views that want them, while the
    lease holds."""
    from app.domains.audio.ws import publish_meter_levels
    from app.domains.display.ws import publish_display_event

    key = (str(utility_id), str(payload.get("list_id")))
    target = _meter_targets.get(key)
    if target is None:
        return
    job_id, screens, watched, ends = target
    if time.monotonic() > ends:
        _meter_targets.pop(key, None)
        return
    if str(payload.get("job_id")) != job_id:
        return
    channels = []
    for item in (payload.get("channels") or [])[:128]:
        if not isinstance(item, dict):
            continue
        number = _ms(item.get("number"))
        if number is None or not 1 <= number <= 512:
            continue
        # None means no fresh reading: the screen greys the meter out rather than showing silence.
        channels.append(
            {"number": number, "level": _level(item.get("level")), "peak": _level(item.get("peak"))}
        )
    message = {
        "type": "display.live",
        "payload": {
            "section": "mixer_levels",
            "data": {"channels": channels, "received_at": _now_ms()},
        },
    }
    for screen_id in screens:
        await publish_display_event(screen_id, message)
    if watched:
        # The mic plan views tell lists apart by ``list_id`` (a job can have several plans).
        await publish_meter_levels(job_id, {"list_id": key[1], **message["payload"]["data"]})


def _bars(value: Any) -> int | None:
    """Battery bars are 0-5 on Shure's receivers; anything else is not a reading."""
    number = _ms(value)
    return number if number is not None and 0 <= number <= 5 else None


def changeover_section(
    songs: list[dict[str, Any]],
    event_id: str | None,
    own_labels: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """Who joins, who leaves and who swaps mic between the event now and the one after it.

    ``songs`` is the rundown in running order, as the mic plan snapshot holds it. Each song's
    people and mics are the tagged block in its ``ljud`` field (what the plan wrote to Ontime), and
    its mic-change text is its ``changes`` field. Nothing is stored: this is recomputed on every
    timer message, so a changed rundown is reflected at the next one.

    ``own_labels`` is ``{event_id: {mic labels}}`` of the mics that are own/role mics in that song
    (``micplan.service.own_mic_labels``). The Ontime block does not mark them, so the caller passes
    them in; those mics are never reported as handovers (the one mic-change rule). Without it
    (None, e.g. no accepted plan) nothing is excluded.
    """
    empty: dict[str, Any] = {
        "current": None,
        "next": None,
        "people_in": [],
        "people_out": [],
        "mic_changes": [],
        "handovers": [],
        "changes": "",
    }
    index = next((i for i, s in enumerate(songs) if s.get("event_id") == event_id), None)
    if index is None:
        return empty
    current = songs[index]
    following = songs[index + 1] if index + 1 < len(songs) else None
    if following is None:
        return {**empty, "current": _song_ref(current)}
    now_list = ontime_block.parse_block(current.get("ljud") or "")
    next_list = ontime_block.parse_block(following.get("ljud") or "")
    # The person-keyed views below keep one mic per person (the last one listed); the handovers
    # are built from the raw pair lists so a person on two mics loses neither.
    now_pairs = dict(now_list)
    next_pairs = dict(next_list)
    return {
        "current": _song_ref(current),
        "next": _song_ref(following),
        "people_in": [{"person": p, "mic": m} for p, m in next_pairs.items() if p not in now_pairs],
        "people_out": [
            {"person": p, "mic": m} for p, m in now_pairs.items() if p not in next_pairs
        ],
        "mic_changes": [
            {"person": p, "from": now_pairs[p], "to": m}
            for p, m in next_pairs.items()
            if p in now_pairs and now_pairs[p] != m
        ],
        "handovers": _block_handovers(
            now_list, next_list, (own_labels or {}).get(str(following.get("event_id") or ""))
        ),
        "changes": str(following.get("changes") or "")[:300],
    }


def _block_handovers(
    now_pairs: list[tuple[str, str]],
    next_pairs: list[tuple[str, str]],
    own_next: set[str] | None = None,
) -> list[dict[str, str]]:
    """Mics held by one person now and someone else next: ``Anna -> Bo`` on that mic.

    The Ontime block only knows ``(person, mic label)`` pairs, so they are inverted to
    mic -> people from the raw lists (a person on two mics appears under both; a shared mic lists
    everyone on it). Compared as sets of people, reporting only who actually moves
    (``micplan.live.moved_people``): ``Anna / Bo`` -> ``Anna`` is Bo leaving, not a handover. A mic
    nobody held (an idle pickup) is not a handover here; the widget's ``people_in`` shows it. A mic
    in ``own_next`` (own/role mic of the next song) is never handed over.
    """

    def by_mic(pairs: list[tuple[str, str]]) -> dict[str, list[str]]:
        holders: dict[str, list[str]] = {}
        for person, mic in pairs:
            if person not in holders.setdefault(mic, []):
                holders[mic].append(person)
        return holders

    now_by_mic, next_by_mic = by_mic(now_pairs), by_mic(next_pairs)
    out: list[dict[str, str]] = []
    for mic, people in next_by_mic.items():
        if mic not in now_by_mic or mic in (own_next or set()):
            continue
        arriving, leaving = moved_people(" / ".join(now_by_mic[mic]), " / ".join(people))
        if arriving and leaving:
            out.append({"mic": mic, "from": " / ".join(leaving), "to": " / ".join(arriving)})
    return out


def rundown_section(songs: list[dict[str, Any]], event_id: str | None) -> dict[str, Any]:
    """The run of show from the event now: the running entry and the ones after it."""
    index = next((i for i, s in enumerate(songs) if s.get("event_id") == event_id), None)
    start = index if index is not None else 0
    items = []
    for position, song in enumerate(songs[start : start + RUNDOWN_ITEMS], start=start):
        items.append({**_song_ref(song), "current": position == index})
    return {"items": items, "running": index is not None}


def custom_section(
    customs: dict[str, dict[str, str]],
    event_id: str | None,
    labels: dict[str, str] | None = None,
) -> dict[str, Any]:
    """The custom fields of the event now, plus every field key the show uses (for the editor)."""
    fields = customs.get(event_id or "", {}) if event_id else {}
    keys = sorted({key for event in customs.values() for key in event})
    return {
        "event_id": event_id or None,
        "fields": [{"key": k, "value": v} for k, v in sorted(fields.items()) if v],
        "keys": keys,
        "labels": {key: (labels or {}).get(key, key) for key in keys},
    }


def _labels(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(k)[:64]: str(v)[:120] for k, v in list(value.items())[:60]}


def _schedule_events(value: Any) -> list[dict[str, Any]] | None:
    """The running order Link sent, validated; None when there is none (an older Link)."""
    if not isinstance(value, list):
        return None
    events: list[dict[str, Any]] = []
    for item in value[:120]:
        if not isinstance(item, dict) or not str(item.get("id") or ""):
            continue
        custom = item.get("custom") if isinstance(item.get("custom"), dict) else {}
        events.append(
            {
                "id": str(item["id"])[:64],
                "title": str(item.get("title") or "")[:200],
                "cue": str(item.get("cue") or "")[:40],
                "custom": {str(k)[:64]: str(v)[:300] for k, v in list(custom.items())[:20]},
            }
        )
    return events


async def refresh_link_health(db: AsyncSession, utility_id: uuid.UUID) -> None:
    """Tell each job's screens whether the Link serving it is connected and current.

    Called on connect, on hello, and on disconnect, so an offline Link shows on the screens without
    waiting for its next message.
    """
    from app.domains.sync import service as sync_service
    from app.domains.sync.models import SyncUtility
    from app.domains.sync.schemas import link_is_outdated
    from app.domains.sync.ws import manager as sync_manager
    from app.domains.video import sync_service as video_sync

    utility = await db.get(SyncUtility, utility_id)
    if utility is None:
        return
    # A Link serves a job through its sync and video assignments, and also through the mic plan it
    # is configured for. All three count, or a Link that only runs the plan shows as absent.
    jobs = (
        {a.job_id for a in await sync_service.list_assignments(db, utility_id=utility_id)}
        | {a.job_id for a in await video_sync.list_assignments(db, utility_id=utility_id)}
        | set(
            (
                await db.scalars(
                    select(MicPlan.job_id).where(MicPlan.utility_id == utility_id).distinct()
                )
            ).all()
        )
    )
    section = {
        "name": utility.name,
        "connected": str(utility_id) in sync_manager.connections,
        "outdated": link_is_outdated(utility.capabilities or {}),
        "version": utility.version,
        "last_seen_at": utility.last_seen_at.isoformat() if utility.last_seen_at else None,
    }
    for job_id in jobs:
        await push(db, job_id, "link", section)


def _song_ref(song: dict[str, Any]) -> dict[str, str]:
    return {
        "event_id": str(song.get("event_id") or ""),
        "title": str(song.get("title") or "")[:200],
        "cue": str(song.get("cue") or "")[:40],
    }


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
                        "battery_bars": _bars(channel.get("battery_bars")),
                    }
                    for channel in receiver.get("channels") or []
                ],
            }
        )
    return {"receivers": receivers}
