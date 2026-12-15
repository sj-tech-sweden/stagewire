"""Pairing, claim, presets and the config a screen renders (issue #199).

The device token is the screen's only credential. The display generates it, sends it once when it
registers for pairing, and the server keeps just its hash. That keeps the token out of the claim
flow and out of the realtime bus, and lets a screen reconnect after a reboot without anyone
re-claiming it.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio import service as audio_service
from app.domains.audio.schemas import ChannelListRead
from app.domains.display import live as live_telemetry
from app.domains.display import presets
from app.domains.display.models import DisplayScreen, ScreenPreset

# Without 0, O, 1, I or L, so a code read aloud or off a projector is not misread.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6
PAIRING_TTL = timedelta(minutes=15)
# A connected screen sends a heartbeat well inside this window, so a silent one reads offline.
ONLINE_WINDOW = timedelta(seconds=45)


class DisplayError(Exception):
    """A rejected request, carrying the HTTP status the router should answer with."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _now() -> datetime:
    return datetime.now(UTC)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


async def _prune_expired(db: AsyncSession) -> None:
    # Unclaimed screens whose code lapsed are dead weight: drop them so the table stays small
    # even though /display is public.
    await db.execute(
        delete(DisplayScreen).where(
            DisplayScreen.job_id.is_(None),
            DisplayScreen.pairing_expires_at.is_not(None),
            DisplayScreen.pairing_expires_at < _now(),
        )
    )


async def register_pairing(db: AsyncSession, device_token: str) -> DisplayScreen:
    """Start (or resume) pairing for a display's token.

    Re-registering the same token returns the same screen. A reloaded display keeps its code while
    that code is still valid, and gets a new one only once it has lapsed. A claimed screen simply
    reports that it is claimed.
    """
    await _prune_expired(db)
    token_hash = hash_token(device_token)
    screen = await db.scalar(
        select(DisplayScreen).where(DisplayScreen.device_token_hash == token_hash)
    )
    if screen is None:
        screen = DisplayScreen(device_token_hash=token_hash, name="")
        db.add(screen)
    code_still_valid = (
        screen.pairing_code is not None
        and screen.pairing_expires_at is not None
        and _aware(screen.pairing_expires_at) > _now()
    )
    if screen.job_id is None and not code_still_valid:
        code = None
        for _ in range(50):
            candidate = _new_code()
            taken = await db.scalar(
                select(DisplayScreen.id).where(DisplayScreen.pairing_code == candidate)
            )
            if taken is None:
                code = candidate
                break
        if code is None:
            raise DisplayError(503, "No free pairing code, try again")
        screen.pairing_code = code
        screen.pairing_expires_at = _now() + PAIRING_TTL
    screen.updated_at = _now()
    await db.commit()
    await db.refresh(screen)
    return screen


async def screen_for_token(db: AsyncSession, device_token: str | None) -> DisplayScreen | None:
    if not device_token:
        return None
    return await db.scalar(
        select(DisplayScreen).where(DisplayScreen.device_token_hash == hash_token(device_token))
    )


async def claim(
    db: AsyncSession,
    *,
    pairing_code: str,
    job_id: uuid.UUID,
    name: str,
    preset_id: str,
) -> DisplayScreen:
    code = pairing_code.strip().upper()
    screen = await db.scalar(select(DisplayScreen).where(DisplayScreen.pairing_code == code))
    if screen is None:
        raise DisplayError(404, "No screen is waiting for that code")
    if screen.pairing_expires_at is None or _aware(screen.pairing_expires_at) < _now():
        raise DisplayError(410, "That pairing code has expired; the screen must show a new one")
    if await preset_for(db, job_id, preset_id) is None:
        raise DisplayError(422, "That preset does not exist for this job")
    screen.job_id = job_id
    screen.name = name.strip()
    screen.active_preset_id = preset_id
    screen.pairing_code = None
    screen.pairing_expires_at = None
    screen.updated_at = _now()
    await db.commit()
    await db.refresh(screen)
    return screen


async def unpair(db: AsyncSession, screen: DisplayScreen) -> None:
    """Revoke a screen: its token stops working, and the display returns to pairing mode."""
    screen.job_id = None
    screen.device_token_hash = None
    screen.pairing_code = None
    screen.pairing_expires_at = None
    screen.last_seen_at = None
    screen.updated_at = _now()
    await db.commit()


async def list_screens(db: AsyncSession, job_id: uuid.UUID) -> list[DisplayScreen]:
    result = await db.scalars(
        select(DisplayScreen)
        .where(DisplayScreen.job_id == job_id)
        .order_by(DisplayScreen.created_at)
    )
    return list(result.all())


async def get_screen(db: AsyncSession, screen_id: uuid.UUID) -> DisplayScreen | None:
    return await db.get(DisplayScreen, screen_id)


def status_of(screen: DisplayScreen, connected: bool) -> str:
    if screen.job_id is None:
        return "pairing"
    if connected:
        return "online"
    if screen.last_seen_at is not None and _now() - _aware(screen.last_seen_at) < ONLINE_WINDOW:
        return "online"
    return "offline"


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def screen_read(screen: DisplayScreen, *, connected: bool) -> dict[str, Any]:
    return {
        "id": str(screen.id),
        "job_id": str(screen.job_id) if screen.job_id else None,
        "name": screen.name,
        "status": status_of(screen, connected),
        "active_preset_id": screen.active_preset_id,
        "locale": screen.locale or "auto",
        "custom_layout": screen.custom_layout_json or None,
        "viewport": {"width": screen.viewport_width, "height": screen.viewport_height},
        "last_seen_at": screen.last_seen_at.isoformat() if screen.last_seen_at else None,
        "pairing_code": screen.pairing_code if screen.job_id is None else None,
    }


async def record_seen(
    db: AsyncSession, screen: DisplayScreen, viewport: dict | None = None
) -> None:
    screen.last_seen_at = _now()
    if isinstance(viewport, dict):
        screen.viewport_width = _bounded(viewport.get("width"))
        screen.viewport_height = _bounded(viewport.get("height"))
    await db.commit()


def _bounded(value: Any) -> int:
    return value if isinstance(value, int) and 0 <= value <= 20000 else 0


async def meter_screen_ids(db: AsyncSession, job_id: uuid.UUID) -> list[str]:
    """The job's online screens whose view shows live meters (issue #341).

    Link only sends meter levels while this is non-empty, so a job whose screens show no meter
    widget, or whose screens are all off, costs nothing. Online is read from ``last_seen_at``, which
    every worker sees (a screen's socket can be on another worker than the Link's).
    """
    wanted: list[str] = []
    for screen in await list_screens(db, job_id):
        if status_of(screen, connected=False) != "online":
            continue
        if await shows_meters(db, screen):
            wanted.append(str(screen.id))
    return wanted


async def shows_meters(db: AsyncSession, screen: DisplayScreen) -> bool:
    """Whether the screen's current view has a widget that shows mixer data (mutes, meters)."""
    grid = (
        screen.custom_layout_json
        or (await preset_for(db, screen.job_id, screen.active_preset_id) or {}).get("grid")
        or presets.BUILTIN_BY_ID[presets.DEFAULT_PRESET_ID]["grid"]
    )
    return any(w.get("type") in presets.METER_WIDGETS for w in grid.get("widgets") or [])


async def preset_for(
    db: AsyncSession, job_id: uuid.UUID | None, preset_id: str
) -> dict[str, Any] | None:
    """A built-in preset, or a job's custom preset, as ``{id, name, grid}``; None if unknown."""
    builtin = presets.BUILTIN_BY_ID.get(preset_id)
    if builtin is not None:
        return {"id": builtin["id"], "name": builtin["name"], "grid": builtin["grid"]}
    if job_id is None:
        return None
    try:
        custom_id = uuid.UUID(preset_id)
    except ValueError:
        return None
    row = await db.scalar(
        select(ScreenPreset).where(ScreenPreset.id == custom_id, ScreenPreset.job_id == job_id)
    )
    if row is None:
        return None
    return {"id": str(row.id), "name": row.name, "grid": row.grid_config_json}


async def list_presets(db: AsyncSession, job_id: uuid.UUID) -> list[dict[str, Any]]:
    custom = await db.scalars(
        select(ScreenPreset).where(ScreenPreset.job_id == job_id).order_by(ScreenPreset.created_at)
    )
    rows = [
        {
            "id": str(row.id),
            "name": row.name,
            "grid": row.grid_config_json,
            "builtin": False,
        }
        for row in custom.all()
    ]
    builtin = [{**p, "builtin": True} for p in presets.BUILTIN_PRESETS]
    return builtin + rows


async def create_preset(db: AsyncSession, job_id: uuid.UUID, name: str, grid: Any) -> ScreenPreset:
    try:
        clean = presets.validate_grid(grid)
    except ValueError as exc:
        raise DisplayError(422, str(exc)) from exc
    row = ScreenPreset(job_id=job_id, name=name.strip(), grid_config_json=clean)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def update_preset(
    db: AsyncSession, job_id: uuid.UUID, preset_id: uuid.UUID, name: str | None, grid: Any
) -> ScreenPreset | None:
    row = await db.scalar(
        select(ScreenPreset).where(ScreenPreset.id == preset_id, ScreenPreset.job_id == job_id)
    )
    if row is None:
        return None
    if name is not None:
        row.name = name.strip()
    if grid is not None:
        try:
            row.grid_config_json = presets.validate_grid(grid)
        except ValueError as exc:
            raise DisplayError(422, str(exc)) from exc
    await db.commit()
    await db.refresh(row)
    return row


async def preview_data(db: AsyncSession, job_id: uuid.UUID) -> dict[str, Any]:
    """The planning and live data a view is drawn with, and each widget's source, for the editor."""
    return {
        "planning": await planning_snapshot(db, job_id),
        "live": await live_telemetry.snapshot(job_id),
        "widget_sources": presets.WIDGET_SOURCES,
    }


async def delete_preset(db: AsyncSession, job_id: uuid.UUID, preset_id: uuid.UUID) -> bool:
    row = await db.scalar(
        select(ScreenPreset).where(ScreenPreset.id == preset_id, ScreenPreset.job_id == job_id)
    )
    if row is None:
        return False
    # Screens still on the deleted preset fall back to the default rather than going blank.
    for screen in await list_screens(db, job_id):
        if screen.active_preset_id == str(preset_id):
            screen.active_preset_id = presets.DEFAULT_PRESET_ID
    await db.delete(row)
    await db.commit()
    return True


async def plan_uses(db: AsyncSession, job_id: uuid.UUID) -> dict[str, dict[str, Any]]:
    """Per channel list: the planned mics of each song, and the songs themselves.

    The songs are the mic plan's own rundown, so the card has a source when Link has not sent the
    running order (an older Link). ``uses`` is song event id -> person / mic pairs.
    """
    from app.domains.micplan.models import MicPlan
    from app.domains.micplan.ontime_block import parse_block

    rows = await db.scalars(select(MicPlan).where(MicPlan.job_id == job_id))
    out: dict[str, dict[str, Any]] = {}
    for row in rows.all():
        snapshot = row.snapshot or {}
        customs = snapshot.get("customs") or {}
        per_song: dict[str, list[dict[str, str]]] = {}
        songs: list[dict[str, Any]] = []
        for song in snapshot.get("songs") or []:
            event_id = str(song.get("event_id") or "")
            pairs = parse_block(str(song.get("ljud") or ""))
            if pairs:
                per_song[event_id] = [{"person": person, "mic": mic} for person, mic in pairs]
            songs.append(
                {
                    "event_id": event_id,
                    "title": str(song.get("title") or "")[:200],
                    "cue": str(song.get("cue") or "")[:40],
                    "custom": customs.get(event_id) or {},
                }
            )
        out[str(row.list_id)] = {"uses": per_song, "songs": songs}
    return out


async def planning_snapshot(db: AsyncSession, job_id: uuid.UUID) -> list[dict[str, Any]]:
    """The mic and performer board: each channel list with its channels' planned mics and people."""
    board = []
    uses = await plan_uses(db, job_id)
    for channel_list in await audio_service.list_channel_lists(db, job_id):
        read = ChannelListRead.model_validate(channel_list).model_dump(mode="json")
        board.append(
            {
                "id": read["id"],
                "name": read["name"],
                "uses": uses.get(read["id"], {}).get("uses", {}),
                "songs": uses.get(read["id"], {}).get("songs", []),
                "channels": [
                    {
                        "channel_number": ch["channel_number"],
                        "source_label": ch["source_label"],
                        "performer_name": ch["performer_name"] or "",
                        "instrument_group": ch["instrument_group"],
                        "wireless_pack": ch["wireless_pack"] or "",
                        "wireless_frequency_mhz": ch["wireless_frequency_mhz"],
                        "wireless_channel": ch["wireless_channel"] or "",
                        "receiver_id": ch["receiver_id"] or "",
                        "receiver_channel": ch["receiver_channel"],
                    }
                    for ch in read["channels"]
                ],
            }
        )
    return board


async def build_config(db: AsyncSession, screen: DisplayScreen) -> dict[str, Any]:
    """Everything a screen needs to render its current view, sent whole on every change."""
    preset = await preset_for(db, screen.job_id, screen.active_preset_id)
    grid = (screen.custom_layout_json or (preset or {}).get("grid")) or presets.BUILTIN_BY_ID[
        presets.DEFAULT_PRESET_ID
    ]["grid"]
    # Each widget says where its data comes from, so a screen can tell planning from live telemetry.
    widgets = [
        {**widget, "source": presets.WIDGET_SOURCES.get(widget["type"], "link")}
        for widget in grid["widgets"]
    ]
    return {
        "screen": {
            "id": str(screen.id),
            "name": screen.name,
            "job_id": str(screen.job_id) if screen.job_id else None,
            "preset_id": screen.active_preset_id,
            # Sent whole with the config, so changing it live-updates the screen's language.
            "locale": screen.locale or "auto",
        },
        "preset": {"id": (preset or {}).get("id", ""), "name": (preset or {}).get("name", "")},
        "grid": {"widgets": widgets},
        "planning": await planning_snapshot(db, screen.job_id) if screen.job_id else [],
        "live": await live_telemetry.snapshot(screen.job_id) if screen.job_id else {},
    }
