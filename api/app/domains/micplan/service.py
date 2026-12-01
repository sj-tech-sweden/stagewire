"""Mic plan orchestration: read the list + rundown, build a proposal, apply it on accept.

The invariant everything here protects: **nothing is written to the channel list or to Ontime until
the user accepts a proposal.** Fetching and recomputing only ever write the ``mic_plans`` row.

Who owns which names on a channel: ``performer_name`` is the text people see (and the stage plot
follows). The plan keeps *its* names separately in the channel attribute ``mic_plan_names`` and
writes ``performer_name`` as ``manual names + plan names``. So a hand-typed instrument player is
never lost, and a recompute only replaces the plan's share.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.ws import publish_job_event
from app.domains.graph import audio_native
from app.domains.graph import readers as graph_readers
from app.domains.graph.models import GraphDevice
from app.domains.micplan import ontime_block
from app.domains.micplan.models import MicPlan
from app.domains.micplan.parsing import (
    ParsedRundown,
    Song,
    parse_rundown,
    person_key,
    resolve_field_key,
    split_names,
)
from app.domains.micplan.solver import Mic, solve
from app.domains.sync.models import SyncUtility

DEFAULT_CONFIG: dict[str, Any] = {
    "solist_field": "Solist",
    "write_field": "Ljud",
    # Roles tie an Ontime field to an instrument mic. ``channel_id`` stays None until the user
    # picks which channel is, say, the piano mic. More roles are just more rows.
    "roles": [{"field": "Pianist", "channel_id": None}],
    "ignored": [],
}


def _now() -> str:
    return datetime.now(UTC).isoformat()


# --- row + config --------------------------------------------------------------------------


async def get_or_create(db: AsyncSession, job_id: UUID, list_id: UUID) -> MicPlan:
    row = await db.scalar(
        select(MicPlan).where(MicPlan.job_id == job_id, MicPlan.list_id == list_id)
    )
    if row is None:
        row = MicPlan(
            job_id=job_id,
            list_id=list_id,
            config=json.loads(json.dumps(DEFAULT_CONFIG)),
            snapshot={},
            accepted={},
            last_fetch={},
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


async def find_row(db: AsyncSession, job_id: UUID, list_id: UUID) -> MicPlan | None:
    return await db.scalar(
        select(MicPlan).where(MicPlan.job_id == job_id, MicPlan.list_id == list_id)
    )


def config_of(row: MicPlan) -> dict[str, Any]:
    """The stored config with defaults filled in, so old rows never miss a newer key."""
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    merged.update(row.config or {})
    return merged


# --- channels ------------------------------------------------------------------------------


@dataclass
class ChannelInfo:
    id: str
    number: int
    label: str  # source label, or "Mic <n>" when empty: what goes into the Ljud block
    applicable: bool
    performer: str  # performer_name as stored (manual + plan names)
    plan_names: list[str]  # names the plan wrote last time
    node: GraphDevice = field(repr=False, default=None)  # type: ignore[assignment]

    @property
    def manual(self) -> list[tuple[str, str]]:
        """Names typed by hand: ``performer_name`` minus the plan's own names."""
        owned = {person_key(n) for n in self.plan_names}
        return [(k, d) for k, d in split_names(self.performer) if k not in owned]


async def load_channels(db: AsyncSession, job_id: UUID, list_id: UUID) -> list[ChannelInfo]:
    container = await audio_native.find_node(db, audio_native.LIST, list_id, job_id)
    if container is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    view = await graph_readers.load_channel_list(db, job_id, container.id)
    if view is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    _list, channels, _outputs = view
    out: list[ChannelInfo] = []
    for channel in sorted(channels, key=lambda c: c.channel_number or 0):
        node = await db.get(GraphDevice, channel.id)
        if node is None:
            continue
        attrs = node.attributes or {}
        number = int(channel.channel_number or 0)
        out.append(
            ChannelInfo(
                id=str(node.id),
                number=number,
                label=str(attrs.get("source_label") or node.name or "").strip() or f"Mic {number}",
                applicable=bool(attrs.get("mic_plan_applicable")),
                performer=str(attrs.get("performer_name") or ""),
                plan_names=[str(n) for n in attrs.get("mic_plan_names") or []],
                node=node,
            )
        )
    return out


# --- planning ------------------------------------------------------------------------------


def parsed_from_snapshot(snapshot: dict[str, Any]) -> ParsedRundown:
    songs = [Song(**song) for song in snapshot.get("songs") or []]
    return ParsedRundown(songs=songs, display=dict(snapshot.get("display") or {}))


def _plan_inputs(config: dict[str, Any], channels: list[ChannelInfo]):
    """Translate channels + config into the solver's pins, role mics and mic pool."""
    pins: dict[str, str] = {}
    for channel in channels:
        for key, _display in channel.manual:
            pins.setdefault(key, channel.id)
    roles = {
        r["field"]: str(r["channel_id"])
        for r in config.get("roles") or []
        if r.get("field") and r.get("channel_id")
    }
    mics = [Mic(id=c.id, label=c.label) for c in channels if c.applicable]
    ignored = {person_key(n) for n in config.get("ignored") or []}
    return pins, roles, mics, ignored


def build_proposal(
    row: MicPlan, channels: list[ChannelInfo], *, resolved_roles: dict[str, str]
) -> dict[str, Any] | None:
    """Run the solver and describe exactly what accepting would change; ``None`` if nothing."""
    snapshot = row.snapshot or {}
    if not snapshot.get("songs"):
        return None
    config = config_of(row)
    parsed = parsed_from_snapshot(snapshot)
    display = parsed.display
    pins, _roles_by_field, mics, ignored = _plan_inputs(config, channels)
    # The solver is keyed by the role's *stored* field key (what the songs carry), so map each
    # configured role onto its resolved Ontime key.
    role_mics = {
        resolved_roles[r["field"]]: str(r["channel_id"])
        for r in config.get("roles") or []
        if r.get("channel_id") and r["field"] in resolved_roles
    }
    previous = {p: cid for p, cid in (row.accepted or {}).get("assignments", {}).items() if cid}
    plan = solve(
        parsed.songs, mics, pins=pins, role_mics=role_mics, ignored=ignored, previous=previous
    )
    by_id = {c.id: c for c in channels}

    def shown(key: str) -> str:
        return display.get(key) or key

    def mic_label(mic_id: str) -> str:
        channel = by_id.get(mic_id)
        return channel.label if channel else mic_id

    # Names the plan wants on each channel, in order of first appearance in the show.
    wanted: dict[str, list[str]] = {}
    for use in plan.uses:
        if use.via == "pin":
            continue  # manual names are not the plan's to write
        names = wanted.setdefault(use.mic_id, [])
        if shown(use.person) not in names:
            names.append(shown(use.person))
    # Whoever an Ontime role field names (the pianists) is the performer of that instrument's mic,
    # whether or not they also sing solo. A soloist who plays is already listed through the role
    # use above; this adds the players who never sing, in order of first appearance in the show.
    for song in parsed.songs:
        for role_key, channel_id in role_mics.items():
            for person in song.roles.get(role_key, []):
                if person in ignored:
                    continue
                names = wanted.setdefault(channel_id, [])
                if shown(person) not in names:
                    names.append(shown(person))

    channel_changes = []
    for channel in channels:
        # A name already typed by hand on this channel is not repeated by the plan.
        manual_keys = {k for k, _d in channel.manual}
        after = [n for n in wanted.get(channel.id, []) if person_key(n) not in manual_keys]
        if after == channel.plan_names:
            continue
        manual = [d for _k, d in channel.manual]
        performer_after = ", ".join(manual + after)
        channel_changes.append(
            {
                "channel_id": channel.id,
                "number": channel.number,
                "label": channel.label,
                "plan_before": channel.plan_names,
                "plan_after": after,
                "performer_before": channel.performer,
                "performer_after": performer_after,
            }
        )

    write_key = (snapshot.get("keys") or {}).get("write")
    songs_preview, ontime_writes = [], []
    uses_by_song: dict[str, list] = {}
    for use in plan.uses:
        uses_by_song.setdefault(use.song_id, []).append(use)
    for song in parsed.songs:
        uses = {u.person: u for u in uses_by_song.get(song.event_id, [])}
        ordered = [uses[p] for p in song.soloists if p in uses]
        if not ordered and not ontime_block.current_block(song.ljud):
            continue
        block = ontime_block.format_block([(shown(u.person), mic_label(u.mic_id)) for u in ordered])
        value = ontime_block.replace_block(song.ljud, block)
        songs_preview.append(
            {
                "event_id": song.event_id,
                "title": song.title,
                "cue": song.cue,
                "uses": [
                    {"person": shown(u.person), "mic": mic_label(u.mic_id), "via": u.via}
                    for u in ordered
                ],
                "ljud_before": song.ljud,
                "ljud_after": value,
            }
        )
        if write_key and value != song.ljud.strip():
            ontime_writes.append(
                {
                    "event_id": song.event_id,
                    "title": song.title,
                    "expected": song.ljud,
                    "value": value,
                }
            )

    if not channel_changes and not ontime_writes and plan.feasible:
        return None

    def names(detail: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in detail.items():
            if key == "mic_id":
                out["mic"] = mic_label(value)
            elif key == "persons" and isinstance(value, list):
                out["persons"] = [shown(p) for p in value]
            elif key in ("from", "to") and isinstance(value, str):
                out[key] = shown(value)
            else:
                out[key] = value
        return out

    fingerprint = hashlib.sha1(
        json.dumps([channel_changes, ontime_writes], sort_keys=True).encode()
    ).hexdigest()
    return {
        "id": str(uuid.uuid4()),
        "created_at": _now(),
        "snapshot_revision": snapshot.get("revision"),
        "fingerprint": fingerprint,
        "feasible": plan.feasible,
        "exact": plan.exact,
        "needed_mics": plan.needed_mics,
        "unassigned": [shown(p) for p in plan.unassigned],
        "warnings": [{"kind": w.kind, "detail": names(w.detail)} for w in plan.warnings],
        "assignments": [
            {"person": shown(p), "key": p, "channel_id": cid, "mic": mic_label(cid)}
            for p, cid in plan.assignments.items()
        ],
        "songs": songs_preview,
        "channel_changes": channel_changes,
        "ontime_writes": ontime_writes,
        "write_key": write_key,
        "accept_assignments": plan.assignments,
    }


def _resolved_roles(config: dict[str, Any], keys: dict[str, Any]) -> dict[str, str]:
    return dict((keys or {}).get("roles") or {})


async def recompute(
    db: AsyncSession, row: MicPlan, *, commit: bool = True
) -> dict[str, Any] | None:
    """Rebuild the pending proposal from the stored rundown and the current channels.

    A proposal the user already declined is not re-offered until it actually changes
    (``dismissed`` holds its fingerprint), so a rundown poll never nags.
    """
    channels = await load_channels(db, row.job_id, row.list_id)
    config = config_of(row)
    proposal = build_proposal(
        row,
        channels,
        resolved_roles=_resolved_roles(config, (row.snapshot or {}).get("keys") or {}),
    )
    if proposal and proposal["fingerprint"] == (row.accepted or {}).get("dismissed"):
        proposal = None
    row.proposal = proposal
    if commit:
        await db.commit()
        await db.refresh(row)
    return proposal


# --- Link ingest ---------------------------------------------------------------------------


def _resolve_keys(config: dict[str, Any], custom_fields: dict[str, Any]) -> tuple[dict, list[str]]:
    """Resolve the configured field names to Ontime's stored keys; report any that are missing."""
    missing: list[str] = []
    solist = resolve_field_key(custom_fields, config["solist_field"])
    write = resolve_field_key(custom_fields, config["write_field"])
    if solist is None:
        missing.append(config["solist_field"])
    roles: dict[str, str] = {}
    for role in config.get("roles") or []:
        resolved = resolve_field_key(custom_fields, role["field"])
        if resolved is None:
            missing.append(role["field"])
        else:
            roles[role["field"]] = resolved
    return {"solist": solist, "write": write, "roles": roles}, missing


async def ingest_rundown(
    db: AsyncSession, utility_id: UUID, payload: dict[str, Any]
) -> MicPlan | None:
    """Store a rundown (or an error) Link read, then recompute the proposal.

    A utility may only report for a plan that is bound to it.
    """
    try:
        job_id, list_id = UUID(str(payload.get("job_id"))), UUID(str(payload.get("list_id")))
    except ValueError:
        return None
    row = await find_row(db, job_id, list_id)
    if row is None or row.utility_id != utility_id:
        return None
    if not payload.get("ok"):
        row.last_fetch = {"ok": False, "error": str(payload.get("error") or "")[:500], "at": _now()}
        await db.commit()
        await db.refresh(row)
        return row

    config = config_of(row)
    keys, missing = _resolve_keys(config, payload.get("custom_fields") or {})
    if keys["solist"] is None:
        row.last_fetch = {
            "ok": False,
            "error": f"Ontime has no custom field named '{config['solist_field']}'",
            "at": _now(),
        }
        await db.commit()
        await db.refresh(row)
        return row
    parsed = parse_rundown(
        payload.get("rundown") or {},
        solist_key=keys["solist"],
        role_keys=list(keys["roles"].values()),
        write_key=keys["write"] or "",
    )
    rundown = payload.get("rundown") or {}
    row.snapshot = {
        "fetched_at": _now(),
        "rundown_id": payload.get("rundown_id") or rundown.get("id") or "",
        "revision": rundown.get("revision"),
        "loaded": bool(payload.get("loaded")),
        "rundowns": payload.get("rundowns") or [],
        "keys": keys,
        "missing_fields": missing,
        "songs": [song.__dict__ for song in parsed.songs],
        "display": parsed.display,
    }
    row.last_fetch = {"ok": True, "at": _now()}
    await db.flush()
    await recompute(db, row, commit=False)
    await db.commit()
    await db.refresh(row)
    return row


async def ingest_write_result(
    db: AsyncSession, utility_id: UUID, payload: dict[str, Any]
) -> MicPlan | None:
    """Record per-song outcomes of an accepted Ontime write."""
    try:
        job_id, list_id = UUID(str(payload.get("job_id"))), UUID(str(payload.get("list_id")))
    except ValueError:
        return None
    row = await find_row(db, job_id, list_id)
    pending = (row.last_write or {}) if row else {}
    if (
        row is None
        or row.utility_id != utility_id
        or pending.get("request_id") != payload.get("request_id")
    ):
        return None
    results = [r for r in payload.get("results") or [] if isinstance(r, dict)]
    written = {r.get("event_id") for r in results if r.get("status") == "written"}
    titles = {w["event_id"]: w["title"] for w in pending.get("writes") or []}
    values = {w["event_id"]: w["value"] for w in pending.get("writes") or []}
    row.last_write = {
        "request_id": pending.get("request_id"),
        "status": "done" if payload.get("ok") else "failed",
        "error": str(payload.get("error") or "")[:500],
        "at": _now(),
        "results": [
            {
                "event_id": r.get("event_id"),
                "title": titles.get(r.get("event_id"), ""),
                "status": r.get("status"),
            }
            for r in results
        ],
    }
    # Mirror what we just wrote into the stored rundown so an immediate recompute does not
    # propose the same write again before Link's next poll delivers the new revision.
    snapshot = dict(row.snapshot or {})
    songs = [dict(s) for s in snapshot.get("songs") or []]
    for song in songs:
        if song["event_id"] in written:
            song["ljud"] = values[song["event_id"]]
    snapshot["songs"] = songs
    row.snapshot = snapshot
    await db.commit()
    await db.refresh(row)
    return row


# --- accept / decline ----------------------------------------------------------------------


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


async def accept(
    db: AsyncSession, row: MicPlan, proposal_id: str
) -> tuple[MicPlan, dict[str, Any] | None]:
    """Apply the pending proposal to the channel list, and return the Ontime write to send.

    Re-checks every channel against what the preview showed: if someone edited a performer name
    meanwhile, nothing is applied and the caller must recompute (409).
    """
    proposal = row.proposal
    if not proposal or proposal.get("id") != proposal_id:
        raise _conflict("This suggestion is out of date; recompute it.")
    if not proposal.get("feasible"):
        # A partial plan (someone left without a mic) is shown for information only.
        raise _conflict("Not enough microphones for this show; tick more channels first.")
    channels = {c.id: c for c in await load_channels(db, row.job_id, row.list_id)}
    for change in proposal["channel_changes"]:
        current = channels.get(change["channel_id"])
        if (
            current is None
            or current.performer != change["performer_before"]
            or current.plan_names != change["plan_before"]
        ):
            raise _conflict("A channel changed since this suggestion was made; recompute it.")

    from app.domains.graph.router import _device_payload

    touched: list[GraphDevice] = []
    for change in proposal["channel_changes"]:
        node = channels[change["channel_id"]].node
        attrs = dict(node.attributes or {})
        if change["plan_after"]:
            attrs["mic_plan_names"] = change["plan_after"]
        else:
            attrs.pop("mic_plan_names", None)
        if change["performer_after"]:
            attrs["performer_name"] = change["performer_after"]
        else:
            attrs.pop("performer_name", None)
        node.attributes = attrs
        touched.append(node)
    await db.flush()
    for node in touched:
        # The stage plot's performer elements follow a channel's performer name.
        await audio_native.plot_native_performer(db, node)

    row.accepted = {"assignments": proposal.get("accept_assignments") or {}, "at": _now()}
    row.proposal = None
    write_request = None
    writes = proposal.get("ontime_writes") or []
    if writes and proposal.get("write_key"):
        request_id = uuid.uuid4().hex
        write_request = {
            "request_id": request_id,
            "job_id": str(row.job_id),
            "list_id": str(row.list_id),
            "rundown_id": (row.snapshot or {}).get("rundown_id") or row.rundown_id,
            "write_key": proposal["write_key"],
            "writes": [
                {"event_id": w["event_id"], "expected": w["expected"], "value": w["value"]}
                for w in writes
            ],
        }
        row.last_write = {
            "request_id": request_id,
            "status": "pending",
            "at": _now(),
            "writes": [
                {"event_id": w["event_id"], "title": w["title"], "value": w["value"]}
                for w in writes
            ],
        }
    await db.commit()
    for node in touched:
        await db.refresh(node)
        await publish_job_event(row.job_id, "graph.device.upsert", _device_payload(node))
    await db.refresh(row)
    return row, write_request


async def decline(db: AsyncSession, row: MicPlan, proposal_id: str) -> MicPlan:
    """Dismiss the pending proposal; the same suggestion is not offered again."""
    proposal = row.proposal
    if not proposal or proposal.get("id") != proposal_id:
        raise _conflict("This suggestion is out of date.")
    accepted = dict(row.accepted or {})
    accepted["dismissed"] = proposal["fingerprint"]
    row.accepted = accepted
    row.proposal = None
    await db.commit()
    await db.refresh(row)
    return row


def retry_write_request(row: MicPlan) -> dict[str, Any] | None:
    """Rebuild the Ontime write for a failed/offline attempt from what was last accepted."""
    last = row.last_write or {}
    if not last.get("writes"):
        return None
    songs = {s["event_id"]: s for s in (row.snapshot or {}).get("songs") or []}
    write_key = ((row.snapshot or {}).get("keys") or {}).get("write")
    if not write_key:
        return None
    request_id = uuid.uuid4().hex
    writes = []
    for item in last["writes"]:
        song = songs.get(item["event_id"])
        if song is None or song.get("ljud") == item["value"]:
            continue  # gone, or already in place
        writes.append(
            {"event_id": item["event_id"], "expected": song.get("ljud", ""), "value": item["value"]}
        )
    if not writes:
        return None
    return {
        "request_id": request_id,
        "job_id": str(row.job_id),
        "list_id": str(row.list_id),
        "rundown_id": (row.snapshot or {}).get("rundown_id") or row.rundown_id,
        "write_key": write_key,
        "writes": writes,
    }


# --- utilities -----------------------------------------------------------------------------


async def ontime_utilities(db: AsyncSession) -> list[SyncUtility]:
    """Registered, non-revoked utilities that have the Ontime integration enabled."""
    rows = await db.scalars(
        select(SyncUtility).where(SyncUtility.revoked_at.is_(None)).order_by(SyncUtility.name)
    )
    return [u for u in rows.all() if "ontime" in ((u.settings or {}).get("domains") or [])]


async def watch_payload(db: AsyncSession, utility_id: UUID) -> dict[str, Any]:
    """The plans one utility must keep an eye on (sent on connect, refresh and config change)."""
    rows = await db.scalars(select(MicPlan).where(MicPlan.utility_id == utility_id))
    return {
        "watches": [
            {"job_id": str(r.job_id), "list_id": str(r.list_id), "rundown_id": r.rundown_id}
            for r in rows.all()
        ]
    }


def fetch_request(row: MicPlan) -> dict[str, Any]:
    return {
        "request_id": uuid.uuid4().hex,
        "job_id": str(row.job_id),
        "list_id": str(row.list_id),
        "rundown_id": row.rundown_id,
    }


# --- read model ----------------------------------------------------------------------------


async def read_state(db: AsyncSession, row: MicPlan, connected: set[str]) -> dict[str, Any]:
    """Everything the Mic plan tab renders, in one authenticated read."""
    channels = await load_channels(db, row.job_id, row.list_id)
    snapshot = row.snapshot or {}
    config = config_of(row)
    display = snapshot.get("display") or {}
    ignored = {person_key(n) for n in config.get("ignored") or []}
    pins: dict[str, str] = {}
    for channel in channels:
        for key, _d in channel.manual:
            pins.setdefault(key, channel.id)
    accepted = (row.accepted or {}).get("assignments", {})
    counts: dict[str, int] = {}
    for song in snapshot.get("songs") or []:
        for person in song.get("soloists") or []:
            counts[person] = counts.get(person, 0) + 1
    people = [
        {
            "key": key,
            "display": display.get(key, key),
            "songs": counts.get(key, 0),
            "ignored": key in ignored,
            "pin_channel_id": pins.get(key),
            "accepted_channel_id": accepted.get(key),
        }
        for key in sorted(counts, key=lambda k: (-counts[k], k))
    ]
    utilities = [
        {
            "id": str(u.id),
            "name": u.name,
            "connected": str(u.id) in connected,
            # Link advertises "ontime" in its hello. A build without it silently ignores every
            # ontime.* message, so the tab uses this to say "update Link" instead of waiting.
            # Unknown (never connected since the field existed) is treated as unsupported.
            "supports_ontime": bool((u.capabilities or {}).get("ontime")),
            "version": u.version or "",
        }
        for u in await ontime_utilities(db)
    ]
    return {
        "id": str(row.id),
        "job_id": str(row.job_id),
        "list_id": str(row.list_id),
        "utility_id": str(row.utility_id) if row.utility_id else None,
        "rundown_id": row.rundown_id,
        "config": config,
        "snapshot": {
            "fetched_at": snapshot.get("fetched_at"),
            "rundown_id": snapshot.get("rundown_id"),
            "loaded": snapshot.get("loaded"),
            "rundowns": snapshot.get("rundowns") or [],
            "missing_fields": snapshot.get("missing_fields") or [],
            "song_count": len(snapshot.get("songs") or []),
        },
        "people": people,
        "channels": [
            {
                "id": c.id,
                "number": c.number,
                "label": c.label,
                "applicable": c.applicable,
                "performer_name": c.performer,
                "plan_names": c.plan_names,
                "manual_names": [d for _k, d in c.manual],
            }
            for c in channels
        ],
        "proposal": row.proposal,
        "last_fetch": row.last_fetch or {},
        "last_write": row.last_write,
        "utilities": utilities,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def publish_changed(row: MicPlan) -> None:
    """Tell everyone viewing the job to re-read the plan.

    The payload deliberately carries only ids: the job room also reaches read-only crew sockets,
    and the plan (singers, mics, rundown songs) must only be served through the authenticated
    GET, never broadcast.
    """
    await publish_job_event(
        row.job_id,
        "micplan.upsert",
        {
            "list_id": str(row.list_id),
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        },
    )
