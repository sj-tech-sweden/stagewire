"""Mic plan orchestration: read the list + rundown, build a proposal, apply it on accept.

The invariant everything here protects: **nothing is written to the channel list or to Ontime until
the user accepts a proposal.** Fetching and recomputing only ever write the ``mic_plans`` row.

Who owns which names on a channel: ``performer_name`` is the text people see (and the stage plot
follows). The plan keeps *its* names separately in the channel attribute ``mic_plan_names`` and
writes ``performer_name`` as ``manual names + plan names``. So a hand-typed instrument player is
never lost, and a recompute only replaces the plan's share.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.ws import publish_job_event
from app.domains.graph import audio_native, plot_native
from app.domains.graph import readers as graph_readers
from app.domains.graph.ids import public_id
from app.domains.graph.models import GraphDevice
from app.domains.micplan import micneed, ontime_block
from app.domains.micplan.live import (
    format_changes,
    handovers,
    live_tables,
    next_switch,
    song_changes,
)
from app.domains.micplan.models import MicPlan
from app.domains.micplan.parsing import (
    ParsedRundown,
    Song,
    parse_rundown,
    person_key,
    resolve_field_key,
    split_names,
)
from app.domains.micplan.solver import Mic, MicPref, solve
from app.domains.sync.models import SyncUtility
from app.domains.sync.schemas import link_is_outdated

DEFAULT_CONFIG: dict[str, Any] = {
    "solist_field": "Solist",
    "write_field": "Ljud",
    # Where the crew-facing mic *changes* go ("Mic 1: Anna → Cia; Mic 3: Dan", versus the previous
    # song). Ljud keeps the full lineup for the sound technician; this field is plan-owned and
    # fully replaced. Empty = do not write it.
    "changes_field": "Mikbyten",
    # Roles tie an Ontime field to an instrument mic. ``channel_id`` stays None until the user
    # picks which channel is, say, the piano mic. More roles are just more rows.
    "roles": [{"field": "Pianist", "channel_id": None}],
    "ignored": [],
    # Soft mic preferences, mic channel id -> {"person_key", "person_keys", "priority" (the
    # mic's rank), "strength" (of the wish)} (see solver.MicPref).
    "mic_preferences": {},
    # The manual plan: person key -> mic channel id, set by hand. Several persons on one mic is a
    # group that shares it. Hard for the solver (``solver.solve(forced=...)``) but, like every
    # plan change, it only reaches the channel list and Ontime through an accepted proposal.
    "manual": {},
    # Locked: the solver never moves anyone who already has an accepted mic (a changed rundown
    # can only add people), see ``solver.solve(lock_previous=...)``. On by default so an accepted
    # plan cannot drift without approval; it does nothing until a plan is accepted, and the user
    # can switch it off per list (the choice is kept: ``config_of`` only fills in missing keys).
    "locked": True,
    # Named saved plans to come back to: [{id, name, saved_at, assignments, manual, display}].
    # Restoring one only builds a proposal; see ``restore_version``.
    "versions": [],
    # Live names: while Ontime runs a song, Link names each mic after who is on it and puts the
    # default channel name back when the mic is idle. On by default (it only acts on an accepted
    # plan); this is the per-list kill switch.
    "live_names": True,
    # "How many mics does the show need" rules and per-person mic types (see micneed.py). The
    # defaults match MicNeedConfig; a handheld is the default type so only exceptions are stored.
    "need": {
        "gap_songs": 1,
        "max_people_per_mic": None,
        "allow_change": False,
        "spare_mics": 0,
        "spare_percent": 0,
    },
    "person_types": {},
    # Person presets (docs/person-presets.md): off by default. ``scope`` is the console's own bit
    # mask; the default is EQ + Dyn on a GLD (bits 4 and 3), never faders.
    "presets": {
        "enabled": False,
        "scope": (1 << 3) | (1 << 4),
        "reapply_same": False,
        "common_channel_ids": None,
        "learn": False,
        "fade_enabled": False,
        "fade_ms": 400,
        "fade_sections": ["eq"],
    },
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


def blank_row(job_id: UUID, list_id: UUID) -> MicPlan:
    """An unsaved, default plan: what a list that was never set up looks like.

    The tab (and its attention badge) reads every list it shows; creating a database row for each
    list merely *viewed* would litter the table, so reads of an unconfigured list return this
    transient object and only a real change (config, fetch, ...) persists a row.
    """
    return MicPlan(
        id=uuid.uuid4(),
        job_id=job_id,
        list_id=list_id,
        config=json.loads(json.dumps(DEFAULT_CONFIG)),
        snapshot={},
        accepted={},
        last_fetch={},
    )


async def find_row(db: AsyncSession, job_id: UUID, list_id: UUID) -> MicPlan | None:
    return await db.scalar(
        select(MicPlan).where(MicPlan.job_id == job_id, MicPlan.list_id == list_id)
    )


async def lock_row(db: AsyncSession, row: MicPlan) -> MicPlan:
    """Re-read the row under a row lock before changing it.

    The captured presets, the cue report, the learned presets and the editor all read-modify-write
    one JSON column, from REST requests and from the Link socket at the same time. Without this the
    later commit silently erased the other's change (an edit lost to a cue report). The lock
    serialises them on PostgreSQL; SQLite (the tests) has no row locks and ignores it.
    """
    await db.refresh(row, with_for_update=True)
    return row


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
    mic_prefs = {
        mic_id: MicPref(
            person_key=pref.get("person_key") or None,
            person_keys=tuple(pref.get("person_keys") or ()),
            priority=pref.get("priority", 0),
            strength=pref.get("strength"),
        )
        for mic_id, pref in (config.get("mic_preferences") or {}).items()
        if isinstance(pref, dict)
    }
    return pins, roles, mics, ignored, mic_prefs


def clean_person_types(types: dict[str, str]) -> dict[str, str]:
    """Stored as person keys; a handheld is the default so it is not stored."""
    return {
        person_key(name): kind
        for name, kind in types.items()
        if person_key(name) and kind != micneed.DEFAULT_TYPE
    }


def need_view(row: MicPlan, channels: list[ChannelInfo], config: dict[str, Any]) -> dict[str, Any]:
    """The mic count the tab shows. Pure and CPU-bound (run it off the event loop)."""
    snapshot = row.snapshot or {}
    if not snapshot.get("songs"):
        return {"available": False}
    parsed = parsed_from_snapshot(snapshot)
    pins, _by_field, _mics, ignored, _prefs = _plan_inputs(config, channels)
    resolved = _resolved_roles(config, snapshot.get("keys") or {})
    channel_ids = {c.id for c in channels}
    role_mics = {
        resolved[r["field"]]: str(r["channel_id"])
        for r in config.get("roles") or []
        if r.get("channel_id") and r["field"] in resolved and str(r["channel_id"]) in channel_ids
    }
    rules = {**DEFAULT_CONFIG["need"], **(config.get("need") or {})}
    result = micneed.calculate(
        parsed.songs,
        pins=pins,
        role_mics=role_mics,
        ignored=ignored,
        types=config.get("person_types") or {},
        params=micneed.NeedParams(
            gap_songs=rules["gap_songs"],
            max_people_per_mic=rules["max_people_per_mic"],
            allow_change=rules["allow_change"],
            spare_mics=rules["spare_mics"],
            spare_percent=rules["spare_percent"],
        ),
    )
    display = parsed.display
    # The ticked mics that are really in the shared pool: a pinned or role mic is never lent out.
    own_ids = set(pins.values()) | set(role_mics.values())
    pool = sum(1 for c in channels if c.applicable and c.id not in own_ids)
    return {
        "available": True,
        "exact": result.exact,
        "needed": result.needed,
        "spares": result.spares,
        "total": result.total,
        "own_mics": result.own_mics,
        "one_per_person": result.one_per_person,
        # ticked mics in the shared pool, and how many more would cover the need plus spares
        "pool": pool,
        "missing": max(0, result.total - pool),
        "types": [
            {
                "type": t.type,
                "needed": t.needed,
                "lower_bound": t.lower_bound,
                "spares": t.spares,
                "exact": t.exact,
                "people": len(t.people),
                "mics": [[display.get(k) or k for k in group] for group in t.mics],
            }
            for t in result.types
        ],
    }


def clean_mic_preferences(
    preferences: dict[str, Any], channel_ids: set[str]
) -> dict[str, dict[str, Any]]:
    """The preference map as it is stored.

    Names are stored as keys (matching never depends on how a name was typed), a preference that
    says nothing (no person, no rank) is dropped so the config stays small, and a channel that is
    no longer in the list is forgotten rather than kept as a dangling id.
    """
    cleaned: dict[str, dict[str, Any]] = {}
    for channel_id, pref in preferences.items():
        keys = list(
            dict.fromkeys(
                k for k in (person_key(n) for n in [*pref.person_keys, pref.person_key or ""]) if k
            )
        )
        # An older client sends one ``priority``: with people named it was the wish's strength.
        # Store the two parts separately from now on.
        if keys and pref.strength is None:
            rank, strength = 0, pref.priority
        else:
            rank, strength = pref.priority, (pref.strength or 0) if keys else 0
        if channel_id not in channel_ids or not (keys or rank):
            continue
        # ``person_key`` (the first) stays for readers of the older single-person form.
        cleaned[channel_id] = {
            "person_key": keys[0] if keys else None,
            "person_keys": keys,
            "priority": rank,
            "strength": strength,
        }
    return cleaned


def build_proposal(
    row: MicPlan,
    channels: list[ChannelInfo],
    *,
    resolved_roles: dict[str, str],
    user_driven: bool = False,
) -> dict[str, Any] | None:
    """Run the solver and describe exactly what accepting would change; ``None`` if nothing.

    ``user_driven`` says the plan is being rebuilt because the user asked for it (a changed
    preference, Suggest, a manual change, a saved plan): the lock then does not hold anyone in
    place, so what they asked for can be proposed (and still needs their accept). The lock exists to
    keep a *rundown* change from quietly reshuffling an accepted plan.
    """
    snapshot = row.snapshot or {}
    if not snapshot.get("songs"):
        return None
    config = config_of(row)
    parsed = parsed_from_snapshot(snapshot)
    display = parsed.display
    pins, _roles_by_field, mics, ignored, mic_prefs = _plan_inputs(config, channels)
    # The solver is keyed by the role's *stored* field key (what the songs carry), so map each
    # configured role onto its resolved Ontime key.
    # A role whose channel was deleted since is ignored: its id would otherwise end up as the
    # "mic label" in the text written to Ontime.
    channel_ids = {c.id for c in channels}
    role_mics = {
        resolved_roles[r["field"]]: str(r["channel_id"])
        for r in config.get("roles") or []
        if r.get("channel_id")
        and r["field"] in resolved_roles
        and str(r["channel_id"]) in channel_ids
    }
    previous = {p: cid for p, cid in (row.accepted or {}).get("assignments", {}).items() if cid}
    forced = _forced(config, channel_ids, pins)
    plan = solve(
        parsed.songs,
        mics,
        pins=pins,
        role_mics=role_mics,
        ignored=ignored,
        previous=previous,
        mic_prefs=mic_prefs,
        forced=forced,
        lock_previous=bool(config.get("locked")) and not user_driven,
    )
    # What accepting stores and what live names read: the manual groups count like any other
    # assignment, or their mics would stay unnamed while their people are on stage.
    all_assignments = {**forced, **{p: cid for p, cid in plan.assignments.items() if cid}}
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
    changes_key = (snapshot.get("keys") or {}).get("changes")
    # What the plan makes of each song once accepted, as "who changes mic compared with the previous
    # song". Built from this proposal's own assignment (the same one ``accept`` stores), not from
    # ``row.accepted`` which still holds the old plan.
    changes_text: dict[str, str] = {}
    if changes_key:
        table, own, _plays_only = live_tables(
            parsed.songs,
            pins=pins,
            role_mics=role_mics,
            assignments=all_assignments,
            ignored=ignored,
            display=display,
            number_of={c.id: c.number for c in channels},
        )
        # People on their own mic (pinned, or a role like the piano) are not mic changes: they keep
        # their mic, so the Mikbyten field leaves them out. They stay in the Ljud block and table.
        per_song = song_changes(
            [s.event_id for s in parsed.songs],
            table,
            {c.number: c.label for c in channels},
            own,
        )
        changes_text = {sid: format_changes(items) for sid, items in per_song.items()}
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
                "changes_before": song.changes,
                "changes_after": changes_text.get(song.event_id, ""),
            }
        )
        if write_key and value != song.ljud.strip():
            ontime_writes.append(
                {
                    "event_id": song.event_id,
                    "title": song.title,
                    "expected": song.ljud,
                    "value": value,
                    "key": write_key,
                }
            )
    if changes_key:
        # Plan-owned field: its whole text is the changes line. A song with no changes gets an
        # empty value so a stale line from an earlier plan is cleared, but an already-empty field
        # is left alone (no pointless write). Each write is guarded by the text the preview saw.
        for song in parsed.songs:
            text = changes_text.get(song.event_id, "")
            if text != song.changes.strip():
                ontime_writes.append(
                    {
                        "event_id": song.event_id,
                        "title": song.title,
                        "expected": song.changes,
                        "value": text,
                        "key": changes_key,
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
        # kept while pending: a rundown poll must not swap in a locked plan under the request
        "user_driven": user_driven,
        "feasible": plan.feasible,
        "exact": plan.exact,
        "needed_mics": plan.needed_mics,
        "unassigned": [shown(p) for p in plan.unassigned],
        "warnings": [{"kind": w.kind, "detail": names(w.detail)} for w in plan.warnings],
        "assignments": [
            {"person": shown(p), "key": p, "channel_id": cid, "mic": mic_label(cid)}
            # the review lists the hand-set groups too, or they would apply without being shown
            for p, cid in all_assignments.items()
        ],
        "songs": songs_preview,
        "channel_changes": channel_changes,
        "ontime_writes": ontime_writes,
        "write_key": write_key,
        "accept_assignments": all_assignments if plan.feasible else plan.assignments,
        # What every channel looked like when this was built (see ``channels_fingerprint``).
        "channels_fingerprint": channels_fingerprint(channels),
    }


def _forced(config: dict[str, Any], channel_ids: set[str], pins: dict[str, str]) -> dict[str, str]:
    """The manual plan the solver may use: only mics still in the list, never over a typed name."""
    return {
        person: mic
        for person, mic in (config.get("manual") or {}).items()
        if mic in channel_ids and person not in pins
    }


def clean_manual(manual: dict[str, Any], channel_ids: set[str]) -> dict[str, str]:
    """The manual map as stored: keys normalised, empty entries dropped, mics must exist."""
    cleaned: dict[str, str] = {}
    for name, mic in manual.items():
        key = person_key(name)
        if key and mic and str(mic) in channel_ids:
            cleaned[key] = str(mic)
    return cleaned


MAX_VERSIONS = 30


async def set_manual(db: AsyncSession, row: MicPlan, manual: dict[str, str]) -> MicPlan:
    """Replace the manual plan and rebuild the proposal. Nothing is applied until it is accepted."""
    config = config_of(row)
    config["manual"] = manual
    return await _config_changed(db, row, config, "manual")


async def set_locked(db: AsyncSession, row: MicPlan, locked: bool) -> MicPlan:
    config = config_of(row)
    config["locked"] = locked
    return await _config_changed(db, row, config, None)


async def _config_changed(
    db: AsyncSession, row: MicPlan, config: dict[str, Any], reason: str | None
) -> MicPlan:
    row.config = config
    # A change of the plan's inputs makes an earlier "no thanks" moot: the new suggestion may look
    # the same as the declined one yet follow from different rules.
    accepted = dict(row.accepted or {})
    accepted.pop("dismissed", None)
    row.accepted = accepted
    await recompute(db, row, commit=False, reason=reason, user_driven=True)
    await db.commit()
    await db.refresh(row)
    return row


def save_version(row: MicPlan, name: str) -> dict[str, Any]:
    """Store the accepted plan under a name. Only what was accepted is saved, never a proposal."""
    config = config_of(row)
    assignments = {p: c for p, c in ((row.accepted or {}).get("assignments") or {}).items() if c}
    if not assignments and not config["manual"]:
        raise _conflict("There is no accepted plan to save yet; accept one first.")
    if len(config["versions"]) >= MAX_VERSIONS:
        raise _conflict(f"At most {MAX_VERSIONS} saved plans; delete one first.")
    display = (row.snapshot or {}).get("display") or {}
    keys = set(assignments) | set(config["manual"])
    version = {
        "id": uuid.uuid4().hex,
        "name": name.strip(),
        "saved_at": _now(),
        "assignments": assignments,
        "manual": dict(config["manual"]),
        "display": {k: display.get(k, k) for k in keys},
    }
    config["versions"] = [*config["versions"], version]
    row.config = config
    return version


def delete_version(row: MicPlan, version_id: str) -> None:
    config = config_of(row)
    kept = [v for v in config["versions"] if v.get("id") != version_id]
    if len(kept) == len(config["versions"]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Saved plan not found")
    config["versions"] = kept
    row.config = config


async def restore_version(
    db: AsyncSession, row: MicPlan, version_id: str, channel_ids: set[str]
) -> tuple[MicPlan, int]:
    """Go back to a saved plan *as a proposal*: the user still reviews and accepts it.

    Every person the saved plan had on a mic becomes a manual assignment, so the proposal
    reproduces it exactly instead of letting the solver re-decide. A person whose mic is gone from
    the list is dropped (the solver places them) and counted in the second return value.
    """
    config = config_of(row)
    version = next((v for v in config["versions"] if v.get("id") == version_id), None)
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Saved plan not found")
    wanted = {**(version.get("manual") or {}), **(version.get("assignments") or {})}
    config["manual"] = {p: m for p, m in wanted.items() if m in channel_ids}
    missing = len(wanted) - len(config["manual"])
    row = await _config_changed(db, row, config, "restore")
    return row, missing


def channels_fingerprint(channels: list[ChannelInfo]) -> str:
    """A hash of everything about the list's channels that the plan depends on.

    ``accept`` compares it with the channels as they are *now*. Checking only the channels a
    proposal changes would miss an edit elsewhere that invalidates it: a mic unticked or relabelled
    after the preview (the names would go to a mic no longer in the pool, and the Ontime text would
    carry the old label), or a name typed by hand on another channel (a pin the plan never saw).
    """
    state = sorted([c.id, c.applicable, c.label, c.performer, list(c.plan_names)] for c in channels)
    return hashlib.sha1(json.dumps(state, sort_keys=True).encode()).hexdigest()


def _resolved_roles(config: dict[str, Any], keys: dict[str, Any]) -> dict[str, str]:
    return dict((keys or {}).get("roles") or {})


async def recompute(
    db: AsyncSession,
    row: MicPlan,
    *,
    commit: bool = True,
    reason: str | None = None,
    user_driven: bool = False,
) -> dict[str, Any] | None:
    """Rebuild the pending proposal from the stored rundown and the current channels.

    A proposal the user already declined is not re-offered until it actually changes
    (``dismissed`` holds its fingerprint), so a rundown poll never nags.

    ``reason="rundown"`` marks a proposal that appeared because the rundown changed under an
    already accepted plan: the tab uses it to ask the user to look again.

    ``user_driven`` lifts the lock for this rebuild (see ``build_proposal``). It also stays
    lifted while a proposal the user asked for is still pending: otherwise the next rundown
    poll would rebuild it locked and the move they asked for would silently disappear.
    Accepting or declining clears the proposal, and the lock holds again.
    """
    channels = await load_channels(db, row.job_id, row.list_id)
    config = config_of(row)
    user_driven = user_driven or bool((row.proposal or {}).get("user_driven"))
    # The solver is CPU-bound (up to a few hundred thousand search nodes on a large show with too
    # few mics). Run it off the event loop so a big plan cannot freeze every realtime socket on
    # this worker. It only reads plain, already-loaded data, never the database.
    proposal = await asyncio.to_thread(
        build_proposal,
        row,
        channels,
        resolved_roles=_resolved_roles(config, (row.snapshot or {}).get("keys") or {}),
        user_driven=user_driven,
    )
    if proposal and proposal["fingerprint"] == (row.accepted or {}).get("dismissed"):
        proposal = None
    existing = row.proposal
    if (
        proposal
        and existing
        and existing.get("fingerprint") == proposal["fingerprint"]
        and existing.get("channels_fingerprint") == proposal["channels_fingerprint"]
        and existing.get("feasible") == proposal["feasible"]
    ):
        # Nothing the user would see has changed: keep the proposal they may be looking at. A fresh
        # id on every recompute made an open review dialog fail its Accept with "out of date"
        # whenever Link re-sent the same rundown, and dropped the reason the tab was flagged.
        proposal = existing
        if user_driven and not existing.get("user_driven"):
            proposal = {**existing, "user_driven": True}
    if proposal and reason and not proposal.get("reason"):
        proposal = {**proposal, "reason": reason}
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
    changes = None
    if config.get("changes_field"):
        changes = resolve_field_key(custom_fields, config["changes_field"])
        if changes is None:
            # Not fatal: Ljud still works. Reported so the user knows to create the field.
            missing.append(config["changes_field"])
    if solist is None:
        missing.append(config["solist_field"])
    if write is None:
        # Without it names still go to the channel list, but nothing can be written to Ontime;
        # say so instead of silently proposing no Ontime changes.
        missing.append(config["write_field"])
    roles: dict[str, str] = {}
    for role in config.get("roles") or []:
        resolved = resolve_field_key(custom_fields, role["field"])
        if resolved is None:
            missing.append(role["field"])
        else:
            roles[role["field"]] = resolved
    # The changes field is plan-owned and fully replaced, so it must never be a field the plan
    # reads or writes elsewhere. The config is validated, but Ontime matches by key *or* label, so
    # two different names can still resolve to one field: refuse that here too.
    in_use = {solist, write, *roles.values()} - {None}
    if changes is not None and changes in in_use:
        missing.append(f"{config['changes_field']} (is already used for another field)")
        changes = None
    return {"solist": solist, "write": write, "changes": changes, "roles": roles}, missing


def _clean_rundown_list(value: Any) -> list[dict[str, str]]:
    """``[{id, title}]`` from what Link reported, bounded: it feeds a dropdown, nothing else."""
    if not isinstance(value, list):
        return []
    out: list[dict[str, str]] = []
    for item in value[:100]:
        if isinstance(item, dict) and item.get("id"):
            out.append({"id": str(item["id"])[:64], "title": str(item.get("title") or "")[:200]})
    return out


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
        if payload.get("code"):
            # e.g. "rundown_missing": the UI says "pick another rundown" instead of a raw error
            row.last_fetch["code"] = str(payload["code"])[:40]
        listed = _clean_rundown_list(payload.get("rundowns"))
        if listed:
            # Keep Ontime's real list even though this fetch failed: when the saved rundown id is
            # gone the picker is the only way out, and it is fed from the snapshot. Only the list
            # is updated; songs and the rest of an earlier good read stay as they were.
            row.snapshot = {**(row.snapshot or {}), "rundowns": listed}
        await db.commit()
        await db.refresh(row)
        return row
    # A reply that was already in flight when the user switched rundown must not be filed under the
    # new one: it would be parsed with the new fields and later writes would target the old
    # rundown. (An empty ``rundown_id`` on the plan means "whichever is loaded": accept any.)
    reported = str(payload.get("rundown_id") or (payload.get("rundown") or {}).get("id") or "")
    if row.rundown_id and reported != row.rundown_id:
        return None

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
        changes_key=keys["changes"] or "",
    )
    rundown = payload.get("rundown") or {}
    # Did the songs actually change under a plan the user already accepted? Only then is a new
    # suggestion worth flagging ("check the mic plan again"); a re-sent identical rundown, or a
    # first read, is not.
    previous_songs = (row.snapshot or {}).get("songs")
    new_songs = [song.__dict__ for song in parsed.songs]
    rundown_changed = (
        bool((row.accepted or {}).get("assignments"))
        and previous_songs is not None
        and previous_songs != new_songs
    )
    row.snapshot = {
        "fetched_at": _now(),
        "rundown_id": payload.get("rundown_id") or rundown.get("id") or "",
        "revision": rundown.get("revision"),
        "loaded": bool(payload.get("loaded")),
        "rundowns": payload.get("rundowns") or [],
        "keys": keys,
        "missing_fields": missing,
        "songs": new_songs,
        "customs": parsed.customs,
        "display": parsed.display,
    }
    row.last_fetch = {"ok": True, "at": _now()}
    await db.flush()
    await recompute(db, row, commit=False, reason="rundown" if rundown_changed else None)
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
    keys = (row.snapshot or {}).get("keys") or {}
    default_key = keys.get("write")

    def slot(item: dict[str, Any]) -> tuple[str, str]:
        # A song can carry two writes (Ljud and the changes field), so results are matched by
        # event *and* field. Writes stored before the changes field existed have no key.
        return str(item.get("event_id")), str(item.get("key") or default_key or "")

    written = {slot(r) for r in results if r.get("status") == "written"}
    titles = {slot(w): w["title"] for w in pending.get("writes") or []}
    values = {slot(w): w["value"] for w in pending.get("writes") or []}
    row.last_write = {
        "request_id": pending.get("request_id"),
        "status": "done" if payload.get("ok") else "failed",
        "error": str(payload.get("error") or "")[:500],
        "at": _now(),
        # Keep what was accepted (with the text the user previewed) so a retry after a stale or
        # failed result still has it; dropping it made Retry answer "nothing to write".
        "writes": pending.get("writes") or [],
        "results": [
            {
                "event_id": r.get("event_id"),
                "key": slot(r)[1],
                "field": "changes" if slot(r)[1] and slot(r)[1] == keys.get("changes") else "main",
                "title": titles.get(slot(r), ""),
                "status": r.get("status"),
            }
            for r in results
        ],
        "skipped_for_old_link": pending.get("skipped_for_old_link", 0),
    }
    # Mirror what we just wrote into the stored rundown so an immediate recompute does not
    # propose the same write again before Link's next poll delivers the new revision.
    snapshot = dict(row.snapshot or {})
    songs = [dict(s) for s in snapshot.get("songs") or []]
    for song in songs:
        for attr, key in (("ljud", default_key), ("changes", keys.get("changes"))):
            if key and (song["event_id"], key) in written:
                song[attr] = values[(song["event_id"], key)]
    snapshot["songs"] = songs
    row.snapshot = snapshot
    await db.commit()
    await db.refresh(row)
    return row


# --- accept / decline ----------------------------------------------------------------------


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


# A Link older than this ignores the per-write ``key`` and would put every value into the single
# ``write_key`` field (Ljud). Writes to any other field must therefore never reach it.
MIN_LINK_PROTOCOL_FOR_FIELD_KEYS = 3


async def accept(
    db: AsyncSession, row: MicPlan, proposal_id: str, *, link_protocol: int | None = None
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
    loaded = await load_channels(db, row.job_id, row.list_id)
    channels = {c.id: c for c in loaded}
    # Compare *every* channel with what the preview saw, not just the ones it changes: a mic
    # unticked or relabelled since, or a name typed by hand on another channel (a pin the plan
    # never saw), would otherwise let a stale plan through. A proposal stored before this check
    # existed has no fingerprint and is treated as stale too.
    changed = [
        c
        for c in proposal["channel_changes"]
        if (cur := channels.get(c["channel_id"])) is None
        or cur.performer != c["performer_before"]
        or cur.plan_names != c["plan_before"]
    ]
    if changed or proposal.get("channels_fingerprint") != channels_fingerprint(loaded):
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
        # The stage plot's performer elements follow a channel's performer name. Pass the name
        # explicitly (even an empty one): the helper used by plain edits skips a cleared name and
        # would leave the old label on the plot.
        await plot_native.performer_from_channel(
            db,
            node.job_id,
            public_id(node),
            (node.attributes or {}).get("performer_name") or "",
        )

    row.accepted = {"assignments": proposal.get("accept_assignments") or {}, "at": _now()}
    row.proposal = None
    write_request = None
    writes = proposal.get("ontime_writes") or []
    skipped_for_old_link = 0
    if (
        writes
        and proposal.get("write_key")
        and (link_protocol is None or link_protocol < MIN_LINK_PROTOCOL_FOR_FIELD_KEYS)
    ):
        # Keep only the main field; the changes field needs a newer Link (see the constant above).
        kept = [
            w for w in writes if (w.get("key") or proposal["write_key"]) == proposal["write_key"]
        ]
        skipped_for_old_link = len(writes) - len(kept)
        writes = kept
    if writes and proposal.get("write_key"):
        request_id = uuid.uuid4().hex
        write_request = {
            "request_id": request_id,
            "job_id": str(row.job_id),
            "list_id": str(row.list_id),
            "rundown_id": (row.snapshot or {}).get("rundown_id") or row.rundown_id,
            "write_key": proposal["write_key"],
            "writes": [
                {
                    "event_id": w["event_id"],
                    "expected": w["expected"],
                    "value": w["value"],
                    "key": w.get("key") or proposal["write_key"],
                }
                for w in writes
            ],
        }
        row.last_write = {
            "request_id": request_id,
            "status": "pending",
            "at": _now(),
            # ``expected`` is the text the user previewed: a retry must be guarded by that, not by
            # whatever the field says later (which would defeat the stale check).
            "writes": [
                {
                    "event_id": w["event_id"],
                    "title": w["title"],
                    "expected": w["expected"],
                    "value": w["value"],
                    "key": w.get("key") or proposal["write_key"],
                }
                for w in writes
            ],
            "skipped_for_old_link": skipped_for_old_link,
        }
    await db.commit()
    for node in touched:
        await db.refresh(node)
        await publish_job_event(row.job_id, "graph.device.upsert", _device_payload(node))
    # The plot's performer elements were relabelled too; other clients must hear about them.
    linked = {str(public_id(n)) for n in touched}
    for element in await plot_native.element_nodes(db, row.job_id, None):
        attrs = element.attributes or {}
        if attrs.get("element_type") == "performer" and attrs.get("linked_channel_id") in linked:
            await db.refresh(element)
            await publish_job_event(row.job_id, "graph.device.upsert", _device_payload(element))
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
    changes_key = ((row.snapshot or {}).get("keys") or {}).get("changes")
    for item in last["writes"]:
        song = songs.get(item["event_id"])
        item_key = item.get("key") or write_key
        # The text this write is judged against lives in a different song field per target field.
        current = (song or {}).get("changes" if item_key == changes_key else "ljud", "")
        if song is None or current == item["value"]:
            continue  # gone, or already in place
        if "expected" in item and current.strip() != str(item["expected"]).strip():
            # Edited in Ontime since the preview: sending the old text would overwrite that edit.
            # Skip it; Link's next poll refreshes the song and a new suggestion replaces it.
            continue
        writes.append(
            {
                "event_id": item["event_id"],
                # the text the user previewed, so Link's own stale check stays meaningful
                "expected": item.get("expected", current),
                "value": item["value"],
                "key": item_key,
            }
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


# --- person presets ------------------------------------------------------------------------

# A GLD channel blob (EQ + Dyn) is a few KB; refuse anything absurd rather than store it.
MAX_BLOB_BYTES = 512 * 1024
# One capture at a time per plan; a request older than this is treated as lost (Link was off).
CAPTURE_TIMEOUT_SECONDS = 30


def presets_of(row: MicPlan) -> dict[str, Any]:
    """The stored presets with every key present (the column is NULL until the first capture)."""
    data = dict(row.presets or {})
    data.setdefault("people", {})
    data.setdefault("baselines", {})
    return data


def _age_seconds(iso: str | None) -> float:
    try:
        return (datetime.now(UTC) - datetime.fromisoformat(str(iso))).total_seconds()
    except (TypeError, ValueError):
        return float("inf")


def capture_request(
    row: MicPlan, channels: list[ChannelInfo], kind: str, key: str, channel_id: str
) -> dict[str, Any]:
    """Validate a capture request, record it as pending and return the message for Link.

    Raises 404 / 409 / 422 for a channel that is not in the list, a person the rundown does not
    name, or a capture already running. Writes nothing to the console: Link only *reads* it.
    """
    channel = next((c for c in channels if c.id == channel_id), None)
    if channel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That channel is not in this list")
    snapshot = row.snapshot or {}
    if kind == "person":
        key = person_key(key)
        if key not in (snapshot.get("display") or {}):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown person")
    else:
        key = "common" if kind == "common" else channel_id
    data = presets_of(row)
    pending = data.get("pending")
    if pending and _age_seconds(pending.get("at")) < CAPTURE_TIMEOUT_SECONDS:
        raise _conflict("A capture is already running; wait for it to finish.")
    scope = int(config_of(row)["presets"]["scope"])
    request = {
        "request_id": uuid.uuid4().hex,
        "job_id": str(row.job_id),
        "list_id": str(row.list_id),
        "kind": kind,
        "key": key,
        "channel_number": channel.number,
        "scope": scope,
    }
    data["pending"] = {
        "request_id": request["request_id"],
        "kind": kind,
        "key": key,
        "channel_id": channel_id,
        "label": channel.label,
        "number": channel.number,
        "scope": scope,
        "at": _now(),
    }
    row.presets = data
    return request


async def ingest_captured(
    db: AsyncSession, utility_id: UUID, payload: dict[str, Any]
) -> MicPlan | None:
    """Store the blob Link read from the console (or the error), for the pending request only."""
    try:
        job_id, list_id = UUID(str(payload.get("job_id"))), UUID(str(payload.get("list_id")))
    except ValueError:
        return None
    row = await find_row(db, job_id, list_id)
    if row is None or row.utility_id != utility_id:
        return None
    await lock_row(db, row)  # the presets may have changed since this row was loaded
    data = presets_of(row)
    pending = data.get("pending")
    if not pending or pending.get("request_id") != payload.get("request_id"):
        return None  # an answer to a request we no longer wait for
    data["pending"] = None
    outcome: dict[str, Any] = {
        "kind": pending["kind"],
        "key": pending["key"],
        "label": pending["label"],
        "at": _now(),
    }
    blob = payload.get("blob")
    problem = None
    if not payload.get("ok"):
        problem = str(payload.get("error") or "Link could not read the console")[:300]
    elif (
        not isinstance(blob, dict)
        or not isinstance(blob.get("data"), dict)
        or not isinstance(blob.get("scope"), int)
    ):
        problem = "Link sent something that is not a channel preset"
    elif len(json.dumps(blob)) > MAX_BLOB_BYTES:
        problem = "The captured preset is unreasonably large"
    if problem:
        data["last_capture"] = {**outcome, "ok": False, "error": problem}
    else:
        entry = {
            "blob": blob,
            "scope": blob["scope"],
            "captured_at": _now(),
            "source": pending["label"],
        }
        if pending["kind"] == "common":
            data["common"] = entry
        else:
            slot = "people" if pending["kind"] == "person" else "baselines"
            data[slot] = {**data[slot], pending["key"]: entry}
        data["last_capture"] = {**outcome, "ok": True}
        if not (data.get("definitions") or {}).get("sections"):
            # The console's parameter ranges are not known yet: ask for them now, from the channel
            # that was just read, so the editor has them the first time it is opened.
            data["want_describe"] = {"channel_id": pending["channel_id"]}
    row.presets = data
    await db.commit()
    await db.refresh(row)
    return row


async def auto_describe(db: AsyncSession, row: MicPlan) -> dict[str, Any] | None:
    """The ``preset.describe`` message to send after a capture that left the ranges unknown.

    Clears the flag, so one capture asks once; returns ``None`` when nothing is wanted.
    """
    data = presets_of(row)
    wanted = data.pop("want_describe", None)
    if not wanted:
        return None
    try:
        channels = await load_channels(db, row.job_id, row.list_id)
        request = describe_request(row, channels, str(wanted["channel_id"]))
    except HTTPException:
        row.presets = data
        await db.commit()
        return None
    # describe_request stored the pending request on the row; keep the flag cleared with it
    stored = presets_of(row)
    stored.pop("want_describe", None)
    row.presets = stored
    await db.commit()
    return request


async def ingest_learned(
    db: AsyncSession, utility_id: UUID, payload: dict[str, Any]
) -> MicPlan | None:
    """Store a person's preset as the show changed it (reported by Link).

    **Persons only**: baselines (the common one and a mic's own) are locked to what the user
    captured or edited and are never updated from the show. Accepted only while learning is switched
    on and presets are enabled, for a person the rundown names, under the list's current scope. The
    version it replaces is kept once (``previous``) for an undo.
    """
    try:
        job_id, list_id = UUID(str(payload.get("job_id"))), UUID(str(payload.get("list_id")))
    except ValueError:
        return None
    row = await find_row(db, job_id, list_id)
    if row is None or row.utility_id != utility_id:
        return None
    await lock_row(db, row)  # the presets may have changed since this row was loaded
    cfg = config_of(row)["presets"]
    if not (cfg.get("enabled") and cfg.get("learn")):
        return None
    key = person_key(str(payload.get("key") or ""))
    if key not in ((row.snapshot or {}).get("display") or {}):
        return None
    blob = payload.get("blob")
    if (
        not isinstance(blob, dict)
        or not isinstance(blob.get("data"), dict)
        or blob.get("scope") != int(cfg["scope"])
        or len(json.dumps(blob)) > MAX_BLOB_BYTES
    ):
        return None
    data = presets_of(row)
    old = data["people"].get(key)
    if old and json.dumps(old.get("blob"), sort_keys=True) == json.dumps(blob, sort_keys=True):
        return None  # nothing new: a re-sent report must not push the undo copy out
    entry = {
        "blob": blob,
        "scope": blob["scope"],
        "captured_at": (old or {}).get("captured_at") or _now(),
        "learned_at": _now(),
        "source": f"Mic {int(payload.get('channel_number') or 0)} (show)",
        # keep the version from before the show's first change, not every intermediate tweak
        "previous": (old or {}).get("previous")
        or ({k: old[k] for k in ("blob", "scope", "captured_at", "source")} if old else None),
    }
    data["people"] = {**data["people"], key: entry}
    row.presets = data
    await db.commit()
    await db.refresh(row)
    return row


def revert_person(row: MicPlan, key: str) -> None:
    """Put a person's preset back to the version before the show changed it."""
    data = presets_of(row)
    key = person_key(key)
    entry = data["people"].get(key)
    if not entry or not entry.get("previous"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing to undo for that person")
    restored = {**entry["previous"], "previous": None, "learned_at": None}
    data["people"] = {**data["people"], key: restored}
    row.presets = data


async def ingest_preset_report(
    db: AsyncSession, utility_id: UUID, payload: dict[str, Any]
) -> MicPlan | None:
    """Keep Link's account of the last cue (what it applied, restored or could not do).

    Display only, like ``ontime.now``: Link already acted on the console, so a lost or late report
    changes nothing there. Only what the tab shows is kept, with sizes bounded, because the text
    comes from the venue LAN.
    """
    try:
        job_id, list_id = UUID(str(payload.get("job_id"))), UUID(str(payload.get("list_id")))
    except ValueError:
        return None
    row = await find_row(db, job_id, list_id)
    if row is None or row.utility_id != utility_id:
        return None
    await lock_row(db, row)  # the presets may have changed since this row was loaded
    event_id = str(payload.get("event_id") or "") or None
    song = next(
        (s for s in (row.snapshot or {}).get("songs") or [] if s.get("event_id") == event_id), None
    )

    def rows(key: str, fields: tuple[str, ...]) -> list[dict[str, Any]]:
        out = []
        value = payload.get(key)
        # a malformed (or newer) Link may send something that is not a list: ignore it, never raise
        # inside the socket loop
        for item in (value if isinstance(value, list) else [])[:50]:
            if isinstance(item, dict):
                out.append({f: str(item[f])[:80] for f in fields if f in item})
        return out

    data = presets_of(row)
    data["report"] = {
        "event_id": event_id,
        "title": song.get("title") if song else None,
        "at": _now(),
        "applied": rows("applied", ("mic", "person", "status")),
        "restored": rows("restored", ("mic", "status")),
        "problems": rows("problems", ("mic", "person", "what")),
    }
    row.presets = data
    await db.commit()
    await db.refresh(row)
    return row


# The only parts of a captured blob the editor may change, and only existing scalar leaves of them.
# Where each section's values live inside ``blob["data"]``. ``routing`` (the input's source socket,
# i.e. the physical patch) and ``name`` are deliberately not editable.
EDITABLE_LOCATIONS: dict[str, tuple[str, ...]] = {
    "eq": ("eq", "generic"),
    "dyn": ("dyn", "generic"),
    "gate": ("gate", "generic"),
    "headamp": ("headamp",),
    "cfg": ("cfg", "generic"),
    "delay": ("delay", "generic"),
    "main": ("main", "generic"),
    "sends": ("sends", "generic"),
}
EDITABLE_SECTIONS = tuple(EDITABLE_LOCATIONS)
MAX_EDITS = 400  # a full set of sends alone is 72 values


def _container(data: dict[str, Any], section: str) -> dict[str, Any] | None:
    """The dict holding a section's values inside a blob's ``data`` (or ``None``)."""
    node: Any = data
    for step in EDITABLE_LOCATIONS[section]:
        node = node.get(step) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else None


def _find_entry(row: MicPlan, kind: str, key: str) -> tuple[dict[str, Any], str, str | None]:
    """The stored entry for a person / mic / the common baseline, plus where it lives.

    Returns ``(entry, slot, key)``; raises 404 when nothing was captured there yet.
    """
    data = presets_of(row)
    if kind == "common":
        entry, slot, key = data.get("common"), "common", None
    elif kind == "person":
        key = person_key(key)
        entry, slot = data["people"].get(key), "people"
    else:
        entry, slot = data["baselines"].get(key), "baselines"
    if not entry:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing captured there yet")
    return entry, slot, key


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def editable_values(row: MicPlan, kind: str, key: str) -> dict[str, Any]:
    """What the editor shows: the scalar settings of the editable sections, never the whole blob."""
    entry, _slot, _key = _find_entry(row, kind, key)
    data = (entry.get("blob") or {}).get("data") or {}
    values: dict[str, dict[str, Any]] = {}
    for section in EDITABLE_SECTIONS:
        generic = _container(data, section)
        if generic is not None:
            values[section] = {
                k: v for k, v in generic.items() if isinstance(v, bool) or _is_number(v)
            }
    definitions = (presets_of(row).get("definitions") or {}).get("sections")
    return {
        "values": values,
        "definitions": definitions,
        "scope": entry.get("scope"),
        "source": entry.get("source"),
        "captured_at": entry.get("captured_at"),
        "edited_at": entry.get("edited_at"),
    }


def apply_edits(
    row: MicPlan, kind: str, key: str, edits: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Merge validated edits into a stored blob; raises 422 for anything it cannot take.

    The blob stays opaque except for the whitelist above: an edit may only **change an existing
    scalar** under ``data.<section>.generic``, keeping its type (a switch stays a switch, a number a
    finite number) and, when the console's description is known, staying inside its min/max. It can
    neither add nor remove keys, so an edit cannot produce a blob the console would reject.
    """
    entry, slot, found_key = _find_entry(row, kind, key)
    blob = json.loads(json.dumps(entry["blob"]))  # a copy: the stored one is replaced atomically
    definitions = (presets_of(row).get("definitions") or {}).get("sections") or {}
    count = 0
    for section, changes in edits.items():
        if section not in EDITABLE_SECTIONS:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"'{section}' cannot be edited"
            )
        generic = _container(blob.get("data") or {}, section)
        if generic is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"This preset has no '{section}' settings"
            )
        for name, new in changes.items():
            count += 1
            current = generic.get(name)
            if name not in generic or not (isinstance(current, bool) or _is_number(current)):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, f"'{section}.{name}' is not editable"
                )
            if isinstance(current, bool) != isinstance(new, bool):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, f"'{section}.{name}' has the wrong type"
                )
            if _is_number(new):
                if isinstance(new, float) and not math.isfinite(new):
                    raise HTTPException(
                        status.HTTP_422_UNPROCESSABLE_CONTENT, f"'{section}.{name}' is not a number"
                    )
                limits = (definitions.get(section) or {}).get(name) or {}
                low, high = limits.get("min"), limits.get("max")
                if (_is_number(low) and new < low) or (_is_number(high) and new > high):
                    raise HTTPException(
                        status.HTTP_422_UNPROCESSABLE_CONTENT,
                        f"'{section}.{name}' must be between {low} and {high}",
                    )
            generic[name] = new
    if count > MAX_EDITS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Too many edits at once")
    data = presets_of(row)
    updated = {**entry, "blob": blob, "edited_at": _now()}
    if slot == "common":
        data["common"] = updated
    else:
        data[slot] = {**data[slot], found_key: updated}
    row.presets = data
    return updated


def describe_request(row: MicPlan, channels: list[ChannelInfo], channel_id: str) -> dict[str, Any]:
    """The message asking Link to describe a channel's parameters; records it as pending."""
    channel = next((c for c in channels if c.id == channel_id), None)
    if channel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That channel is not in this list")
    data = presets_of(row)
    request_id = uuid.uuid4().hex
    data["pending_describe"] = {"request_id": request_id, "at": _now()}
    row.presets = data
    return {
        "request_id": request_id,
        "job_id": str(row.job_id),
        "list_id": str(row.list_id),
        "channel_number": channel.number,
        "scope": int(config_of(row)["presets"]["scope"]),
    }


async def ingest_described(
    db: AsyncSession, utility_id: UUID, payload: dict[str, Any]
) -> MicPlan | None:
    """Keep the console's description of the editable parameters (min, max, unit, step, title)."""
    try:
        job_id, list_id = UUID(str(payload.get("job_id"))), UUID(str(payload.get("list_id")))
    except ValueError:
        return None
    row = await find_row(db, job_id, list_id)
    if row is None or row.utility_id != utility_id:
        return None
    await lock_row(db, row)  # the presets may have changed since this row was loaded
    data = presets_of(row)
    pending = data.get("pending_describe")
    if not pending or pending.get("request_id") != payload.get("request_id"):
        return None
    data["pending_describe"] = None
    sections: dict[str, dict[str, dict[str, Any]]] = {}
    if payload.get("ok"):
        for section, params in (payload.get("sections") or {}).items():
            if section not in EDITABLE_SECTIONS or not isinstance(params, dict):
                continue
            kept: dict[str, dict[str, Any]] = {}
            for name, spec in list(params.items())[:200]:
                if not isinstance(spec, dict):
                    continue
                kept[str(name)[:80]] = {
                    "title": str(spec.get("title") or name)[:60],
                    "type": str(spec.get("type") or "")[:20],
                    "unit": str(spec.get("unit") or "")[:12],
                    **{k: spec[k] for k in ("min", "max", "delta") if _is_number(spec.get(k))},
                }
            sections[section] = kept
    data["definitions"] = {"sections": sections, "fetched_at": _now()} if sections else None
    if sections:
        data.pop("want_describe", None)  # the ranges are known now: nothing left to ask for
    row.presets = data
    await db.commit()
    await db.refresh(row)
    return row


def delete_preset(row: MicPlan, kind: str, key: str) -> bool:
    """Forget a person's preset or a mic's baseline; False when there was none."""
    data = presets_of(row)
    if kind == "common":
        if not data.get("common"):
            return False
        data["common"] = None
        row.presets = data
        return True
    slot = "people" if kind == "person" else "baselines"
    if key not in data[slot]:
        return False
    data[slot] = {k: v for k, v in data[slot].items() if k != key}
    row.presets = data
    return True


def presets_payload(row: MicPlan, channels: list[ChannelInfo]) -> dict[str, Any]:
    """What Link needs to apply and restore presets on its own (cached on its disk).

    Only blobs captured with the list's **current** scope are sent: one captured under another
    scope would apply a different set of parameters than the baseline restores, so it is withheld
    (the tab shows it as out of date until it is captured again). ``enabled`` also requires an
    accepted plan: with no plan there is no one to apply a preset for.
    """
    cfg = config_of(row)["presets"]
    scope = int(cfg["scope"])
    data = presets_of(row)
    number_of = {c.id: c.number for c in channels}
    return {
        "job_id": str(row.job_id),
        "list_id": str(row.list_id),
        "enabled": bool(cfg["enabled"]) and bool((row.accepted or {}).get("at")),
        "scope": scope,
        "reapply_same": bool(cfg["reapply_same"]),
        # Link watches the mics people are on and reports tweaks (persons only, never baselines)
        "learn": bool(cfg.get("learn")),
        # Fade between presets: which sections to ramp, and how long. The rest (and any section the
        # console cannot set live) is applied instantly; an empty ``fade_sections`` snaps instead.
        "fade_enabled": bool(cfg.get("fade_enabled")),
        "fade_ms": int(cfg.get("fade_ms") or 400),
        "fade_sections": list(cfg.get("fade_sections") or ["eq"]),
        "people": {
            key: entry["blob"]
            for key, entry in data["people"].items()
            if entry.get("scope") == scope
        },
        "baselines": {
            str(number_of[cid]): entry["blob"]
            for cid, entry in data["baselines"].items()
            if cid in number_of and entry.get("scope") == scope
        },
        # One shared baseline: a single blob plus the mics it covers (``None`` = every mic in the
        # plan), so it is not duplicated per channel. A mic's own baseline wins over it.
        "common": _common_payload(data, cfg, number_of, scope),
    }


def _common_payload(
    data: dict[str, Any], cfg: dict[str, Any], number_of: dict[str, int], scope: int
) -> dict[str, Any] | None:
    entry = data.get("common")
    if not entry or entry.get("scope") != scope:
        return None
    selected = cfg.get("common_channel_ids")
    return {
        "blob": entry["blob"],
        "numbers": None
        if selected is None
        else sorted(number_of[str(c)] for c in selected if str(c) in number_of),
    }


async def presets_payloads(db: AsyncSession, utility_id: UUID) -> list[dict[str, Any]]:
    """``ontime.presets`` payloads for every plan bound to one utility."""
    rows = (await db.scalars(select(MicPlan).where(MicPlan.utility_id == utility_id))).all()
    out = []
    for row in rows:
        try:
            out.append(presets_payload(row, await load_channels(db, row.job_id, row.list_id)))
        except HTTPException:
            continue
    return out


def _presets_view(row: MicPlan, channels: list[ChannelInfo], utility_caps: dict) -> dict[str, Any]:
    """Metadata for the tab: who has a preset, which mic a baseline, when. **Never the blobs.**"""
    cfg = config_of(row)["presets"]
    scope = int(cfg["scope"])
    data = presets_of(row)
    channel_ids = {c.id for c in channels}

    def meta(entry: dict[str, Any]) -> dict[str, Any]:
        return {
            "captured_at": entry.get("captured_at"),
            "source": entry.get("source"),
            "learned_at": entry.get("learned_at"),
            # the version before the show changed it, so a bad tweak can be undone
            "can_revert": bool(entry.get("previous")),
            "bytes": len(json.dumps(entry.get("blob") or {})),
            # captured under another scope than the list's current one: withheld from Link
            "stale": entry.get("scope") != scope,
        }

    pending = data.get("pending")
    if pending and _age_seconds(pending.get("at")) >= CAPTURE_TIMEOUT_SECONDS:
        pending = None
    return {
        "scopes": list((utility_caps or {}).get("preset_scopes") or []),
        "people": {k: meta(v) for k, v in data["people"].items()},
        "baselines": {k: meta(v) for k, v in data["baselines"].items() if k in channel_ids},
        "common": meta(data["common"]) if data.get("common") else None,
        "pending": ({k: pending[k] for k in ("kind", "key", "label", "at")} if pending else None),
        "last_capture": data.get("last_capture"),
        "report": data.get("report"),
        # whether the console's parameter descriptions are known (the editor needs them for ranges)
        "described": bool((data.get("definitions") or {}).get("sections")),
    }


# --- live names ----------------------------------------------------------------------------


def live_payload(
    row: MicPlan,
    channels: list[ChannelInfo],
    own_out: dict[str, set[int]] | None = None,
    plays_only_out: dict[str, set[int]] | None = None,
) -> dict[str, Any]:
    """The table Link follows while Ontime plays: per song, who is on which channel number.

    Built from the *accepted* assignment only (never the pending proposal), so a suggestion nobody
    accepted can never act on a strip during a show. ``enabled`` means "a plan was accepted": the
    table is then always sent, because person presets and learning need to know who is on which mic
    **whether or not strips are renamed**. ``names`` is the per-list live-names switch: when false
    Link must not rename strips (and puts default names back on any it renamed earlier).

    "Accepted" is the recorded acceptance (``accepted["at"]``), not "has shared-mic assignments":
    a show where every singer is pinned or on a role mic accepts a plan with no shared mics at all,
    and its singers still take their mics' names.
    """
    config = config_of(row)
    snapshot = row.snapshot or {}
    accepted = {p: cid for p, cid in (row.accepted or {}).get("assignments", {}).items() if cid}
    pins, _roles, _mics, ignored, _mic_prefs = _plan_inputs(config, channels)
    keys = (snapshot.get("keys") or {}).get("roles") or {}
    channel_ids = {c.id for c in channels}
    role_mics = {
        keys[r["field"]]: str(r["channel_id"])
        for r in config.get("roles") or []
        if r.get("channel_id") and r["field"] in keys and str(r["channel_id"]) in channel_ids
    }
    songs = parsed_from_snapshot(snapshot).songs
    was_accepted = bool((row.accepted or {}).get("at"))
    enabled = was_accepted
    table: dict[str, list[dict[str, Any]]] = {}
    if enabled:
        table, own, plays_only = live_tables(
            songs,
            pins=pins,
            role_mics=role_mics,
            assignments=accepted,
            ignored=ignored,
            display=snapshot.get("display") or {},
            number_of={c.id: c.number for c in channels},
        )
        if own_out is not None:
            # For the crew's change lists only; never part of what Link receives.
            own_out.update(own)
        if plays_only_out is not None:
            plays_only_out.update(plays_only)
    return {
        "job_id": str(row.job_id),
        "list_id": str(row.list_id),
        "enabled": enabled,
        "names": bool(config.get("live_names")),
        "rundown_id": snapshot.get("rundown_id") or row.rundown_id,
        "songs": table,
    }


def own_mic_labels(row: MicPlan, channels: list[ChannelInfo]) -> dict[str, set[str]]:
    """``{event_id: {mic labels}}`` of own/role mics per song of the accepted plan.

    The same ``own`` set ``live_tables`` computes (everyone on the mic is pinned or on a role mic),
    translated from channel numbers to the mic labels the Ontime ``[Mic: ...]`` block carries, for
    the display changeover widget which only sees that block.
    """
    own: dict[str, set[int]] = {}
    live_payload(row, channels, own_out=own)
    label_of = {c.number: c.label for c in channels}
    return {
        event_id: {label_of[n] for n in numbers if n in label_of}
        for event_id, numbers in own.items()
    }


async def live_payloads(db: AsyncSession, utility_id: UUID) -> list[dict[str, Any]]:
    """``ontime.live`` payloads for every plan bound to one utility (sent on connect/refresh)."""
    rows = (await db.scalars(select(MicPlan).where(MicPlan.utility_id == utility_id))).all()
    out = []
    for row in rows:
        try:
            out.append(live_payload(row, await load_channels(db, row.job_id, row.list_id)))
        except HTTPException:
            continue  # the list was deleted; there is nothing to name
    return out


async def crew_plan(db: AsyncSession, job_id: UUID) -> list[dict[str, Any]]:
    """The accepted mic plan of every plan of a job, for the crew's read-only Mic plan tab.

    Unlike ``crew_switches`` (only the running and next song) this is the **whole show**: every song
    in running order with who is on which mic. That is deliberate: it is what the crew reads to know
    their mics, and the crew link is for them. What it still never carries: suggestions nobody
    accepted, presets, Ontime connection details or which utility is bound. ``mics`` lists the mics
    that carry someone in at least one song (idle spares would only be noise); ``songs`` lists every
    playable song, also those with no solo mic, so the cue list stays complete and a running song
    can always be found in it. Which song is running comes from ``crew_switches``, which already
    serves it.

    Built from the same ``live_payload`` table Link follows, so what the crew reads is exactly what
    the console shows, including two singers sharing one mic in one song (joined with " / ").
    """
    rows = (await db.scalars(select(MicPlan).where(MicPlan.job_id == job_id))).all()
    out: list[dict[str, Any]] = []
    for row in rows:
        try:
            channels = await load_channels(db, row.job_id, row.list_id)
        except HTTPException:
            continue
        plays_only: dict[str, set[int]] = {}
        payload = live_payload(row, channels, plays_only_out=plays_only)
        if not payload["enabled"]:
            continue  # only an accepted plan is the plan; a suggestion is nobody's mic
        label_of = {c.number: c.label for c in channels}
        table = payload["songs"]
        songs = parsed_from_snapshot(row.snapshot or {}).songs
        used = sorted({e["channel_number"] for entries in table.values() for e in entries})
        container = await audio_native.find_node(db, audio_native.LIST, row.list_id, row.job_id)
        out.append(
            {
                "list_id": str(row.list_id),
                "list_name": container.name if container is not None else "",
                "mics": [{"number": n, "label": label_of.get(n, f"Mic {n}")} for n in used],
                "songs": [
                    {
                        "event_id": song.event_id,
                        "title": song.title,
                        "cue": song.cue,
                        "mics": [
                            {
                                "number": e["channel_number"],
                                "label": label_of.get(
                                    e["channel_number"], f"Mic {e['channel_number']}"
                                ),
                                "name": e["name"],
                                # sits there but does not sing (a pianist): the crew plan says so
                                "plays_only": e["channel_number"]
                                in plays_only.get(song.event_id, set()),
                            }
                            for e in table.get(song.event_id, [])
                        ],
                    }
                    for song in songs
                ],
            }
        )
    return out


async def crew_switches(db: AsyncSession, job_id: UUID) -> list[dict[str, Any]]:
    """The running and next song's mic changes for every live-enabled plan of a job.

    Served to the crew (share-token) view, so it carries **only** the running and the next song:
    titles, the mic labels that change and who they change to. Never the whole show, and never
    anything the job room broadcasts (that room only announces ``micplan.upsert`` with ids).
    """
    rows = (await db.scalars(select(MicPlan).where(MicPlan.job_id == job_id))).all()
    out: list[dict[str, Any]] = []
    for row in rows:
        try:
            channels = await load_channels(db, row.job_id, row.list_id)
        except HTTPException:
            continue
        own: dict[str, set[int]] = {}
        payload = live_payload(row, channels, own)
        if not payload["enabled"]:
            continue
        songs = (row.snapshot or {}).get("songs") or []
        titles = {s["event_id"]: s.get("title") or "" for s in songs}
        switch = next_switch(
            [s["event_id"] for s in songs],
            payload["songs"],
            (row.live or {}).get("event_id"),
            {c.number: c.label for c in channels},
            own,
        )
        container = await audio_native.find_node(db, audio_native.LIST, row.list_id, row.job_id)
        out.append(
            {
                "list_id": str(row.list_id),
                "list_name": container.name if container is not None else "",
                "now": {"event_id": switch["now"], "title": titles.get(switch["now"] or "")}
                if switch["now"]
                else None,
                "next": {"event_id": switch["next"], "title": titles.get(switch["next"] or "")}
                if switch["next"]
                else None,
                "changes": switch["changes"],
            }
        )
    return out


async def ingest_now(db: AsyncSession, utility_id: UUID, payload: dict[str, Any]) -> MicPlan | None:
    """Record which song Link sees running, for the tab's "Now playing" line.

    Informational only: Link already applied the names locally, so a lost or late report never
    changes what is on the console. Returns the row only when the running song changed.
    """
    try:
        job_id, list_id = UUID(str(payload.get("job_id"))), UUID(str(payload.get("list_id")))
    except ValueError:
        return None
    row = await find_row(db, job_id, list_id)
    if row is None or row.utility_id != utility_id:
        return None
    event_id = str(payload.get("event_id") or "") or None
    if (row.live or {}).get("event_id") == event_id:
        return None
    row.live = {"event_id": event_id, "at": _now()}
    await db.commit()
    await db.refresh(row)
    return row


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
            "manual_channel_id": config["manual"].get(key),
        }
        for key in sorted(counts, key=lambda k: (-counts[k], k))
    ]
    utility_rows = await ontime_utilities(db)  # once: the plan's own Link is picked from these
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
            "outdated": link_is_outdated(u.capabilities),
            # Carried whole so the preset UI can read the Link's protocol (fade gating) without a
            # second registry fetch; the sync-utilities store mirrors this shape.
            "capabilities": u.capabilities or {},
        }
        for u in utility_rows
    ]
    container = await audio_native.find_node(db, audio_native.LIST, row.list_id, row.job_id)
    return {
        "handovers": _handovers_view(row, channels),
        "id": str(row.id),
        "job_id": str(row.job_id),
        "list_id": str(row.list_id),
        "list_name": container.name if container is not None else "",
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
        "live": _live_view(row, channels),
        "overview": overview_view(row, channels, config),
        # CPU-bound search: keep it off the event loop, like the solver in recompute.
        "need": await asyncio.to_thread(need_view, row, channels, config),
        "presets": _presets_view(
            row,
            channels,
            next(
                (u.capabilities or {} for u in utility_rows if u.id == row.utility_id),
                {},
            ),
        ),
        "utilities": utilities,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def overview_view(
    row: MicPlan, channels: list[ChannelInfo], config: dict[str, Any]
) -> dict[str, Any]:
    """The whole show as a song x mic table, for the read-only Overview on the Mic plan tab.

    ``source`` says which assignment the table shows: ``accepted`` (the plan Link follows) or
    ``proposal`` (the pending suggestion, so a plan can be studied before it is accepted), else
    ``none`` with no rows. Cells come from ``live_tables``, the same per-song table Link and the
    crew view use, so the overview can never disagree with what the console gets (two people on one
    mic in one song are joined with " / ", a pianist who does not sing is flagged ``plays_only``).
    Whether a mic *changes person* between songs is derived client-side from consecutive rows
    (``web/src/utils/micPlanOverview.js``), so it also follows the running order as it is edited.
    Each cell says whether the mic is ``own`` (pinned person or role mic) in that song, because the
    one mic-change rule (see ``live._changes``) never counts those. The first song counts like any
    other (every non-own mic in it is a pickup from idle), the same as the report.
    Only mics that carry someone in at least one song become columns: idle spares are noise here.
    """
    snapshot = row.snapshot or {}
    accepted = {p: cid for p, cid in (row.accepted or {}).get("assignments", {}).items() if cid}
    if (row.accepted or {}).get("at"):
        source, assignments = "accepted", accepted
    elif (row.proposal or {}).get("accept_assignments"):
        source = "proposal"
        assignments = {p: c for p, c in row.proposal["accept_assignments"].items() if c}
    else:
        return {"source": "none", "mics": [], "songs": []}
    pins, _roles, _mics, ignored, _prefs = _plan_inputs(config, channels)
    keys = (snapshot.get("keys") or {}).get("roles") or {}
    channel_ids = {c.id for c in channels}
    role_mics = {
        keys[r["field"]]: str(r["channel_id"])
        for r in config.get("roles") or []
        if r.get("channel_id") and r["field"] in keys and str(r["channel_id"]) in channel_ids
    }
    songs = parsed_from_snapshot(snapshot).songs
    table, own, plays_only = live_tables(
        songs,
        pins=pins,
        role_mics=role_mics,
        assignments=assignments,
        ignored=ignored,
        display=snapshot.get("display") or {},
        number_of={c.id: c.number for c in channels},
    )
    label_of = {c.number: c.label for c in channels}
    used = sorted({e["channel_number"] for entries in table.values() for e in entries})
    return {
        "source": source,
        "mics": [{"number": n, "label": label_of.get(n, f"Mic {n}")} for n in used],
        "songs": [
            {
                "event_id": song.event_id,
                "title": song.title,
                "cue": song.cue,
                "cells": [
                    {
                        "number": e["channel_number"],
                        "name": e["name"],
                        "plays_only": e["channel_number"] in plays_only.get(song.event_id, set()),
                        # Own/role mic in this song (pinned person, piano): never a "switch".
                        "own": e["channel_number"] in own.get(song.event_id, set()),
                    }
                    for e in table.get(song.event_id, [])
                ],
            }
            for song in songs
        ],
    }


def _handovers_view(row: MicPlan, channels: list[ChannelInfo]) -> list[dict[str, Any]]:
    """Person-to-person mic handovers of the accepted plan, for the tab's mic tiles.

    Each item is ``{event_id, title, channel_id, number, label, from, to}``. Empty until a plan is
    accepted (a suggestion is nobody's mic). Derived on every read, so there is nothing to sync.
    """
    own: dict[str, set[int]] = {}
    table = live_payload(row, channels, own)["songs"]
    if not table:
        return []
    songs = (row.snapshot or {}).get("songs") or []
    titles = {s.get("event_id"): s.get("title") or "" for s in songs}
    by_number = {c.number: c for c in channels}
    label_of = {c.number: c.label for c in channels}
    order = [s["event_id"] for s in songs if "event_id" in s]
    return [
        {
            "event_id": h["event_id"],
            "title": titles.get(h["event_id"], ""),
            "channel_id": by_number[h["number"]].id if h["number"] in by_number else None,
            "number": h["number"],
            "label": h["label"],
            "from": h["from"],
            "to": h["to"],
        }
        for h in handovers(order, table, label_of, own)
    ]


def _live_view(row: MicPlan, channels: list[ChannelInfo]) -> dict[str, Any]:
    """The running song as Link last reported it: its title and who is on each mic right now.

    ``mics`` comes from the same per-song table Link follows (``live_payload``), so the tab shows
    exactly what Link puts on the console, including the "only singers" rule.
    """
    event_id = (row.live or {}).get("event_id")
    song = next(
        (s for s in (row.snapshot or {}).get("songs") or [] if s.get("event_id") == event_id), None
    )
    mics: list[dict[str, Any]] = []
    if song is not None:
        by_number = {c.number: c for c in channels}
        table = live_payload(row, channels)["songs"].get(event_id) or []
        mics = [
            {
                "channel_id": by_number[e["channel_number"]].id,
                "number": e["channel_number"],
                "label": by_number[e["channel_number"]].label,
                "name": e["name"],
            }
            for e in table
            if e["channel_number"] in by_number
        ]
    return {
        "event_id": event_id,
        "title": song.get("title") if song else None,
        "in_plan": song is not None,
        "mics": mics,
        "at": (row.live or {}).get("at"),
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
