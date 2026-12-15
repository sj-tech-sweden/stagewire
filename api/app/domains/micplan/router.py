"""REST surface for the Mic plan tab (one plan per job + channel list).

Reads and recompute never touch the channel list or Ontime; only ``accept`` does, and only for the
exact proposal the caller names. Every mutation publishes ``micplan.upsert`` (ids only) so other
people on the job re-read the plan.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio.models import ProductionJob
from app.domains.auth.deps import get_current_user
from app.domains.micplan import service
from app.domains.micplan.models import MicPlan
from app.domains.micplan.parsing import person_key
from app.domains.micplan.schemas import (
    CaptureRequest,
    DescribeRequest,
    FetchQueued,
    LockUpdate,
    ManualPlanUpdate,
    MicPlanConfigUpdate,
    PresetEdit,
    ProposalDecision,
    VersionCreate,
)
from app.domains.sync.models import SyncUtility
from app.domains.sync.ws import manager, publish_utility_event

router = APIRouter(
    prefix="/jobs/{job_id}/mic-plan/{list_id}",
    tags=["micplan"],
    dependencies=[Depends(get_current_user)],
)


async def _row(db: AsyncSession, job_id: UUID, list_id: UUID) -> MicPlan:
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    # load_channels (inside read_state) 404s on a list that is not in this job, but create the
    # row only after confirming the list exists so a typo cannot litter the table.
    await service.load_channels(db, job_id, list_id)
    return await service.get_or_create(db, job_id, list_id)


async def _state(db: AsyncSession, row: MicPlan) -> dict:
    return await service.read_state(db, row, set(manager.connections))


async def _send(utility_id: UUID | None, kind: str, payload: dict) -> bool:
    """Publish a utility-only message; returns whether a live socket is on this worker."""
    if utility_id is None:
        return False
    await publish_utility_event(
        utility_id, {"type": kind, "utility_only": True, "payload": payload}
    )
    return str(utility_id) in manager.connections


async def _push_watches(db: AsyncSession, *utility_ids: UUID | None) -> None:
    for utility_id in {u for u in utility_ids if u is not None}:
        await _send(utility_id, "ontime.watch", await service.watch_payload(db, utility_id))


async def _push_live(db: AsyncSession, *utility_ids: UUID | None) -> None:
    """Send Link the current live-name and preset tables (it caches them and works offline)."""
    for utility_id in {u for u in utility_ids if u is not None}:
        for payload in await service.live_payloads(db, utility_id):
            await _send(utility_id, "ontime.live", payload)
        for payload in await service.presets_payloads(db, utility_id):
            await _send(utility_id, "ontime.presets", payload)


@router.get("")
async def get_plan(job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    await service.load_channels(db, job_id, list_id)  # 404s when the list is not in this job
    # A read never creates a row: the tab reads every list it shows, and most are never set up.
    row = await service.find_row(db, job_id, list_id) or service.blank_row(job_id, list_id)
    return await _state(db, row)


@router.put("/config")
async def put_config(
    job_id: UUID,
    list_id: UUID,
    payload: MicPlanConfigUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    row = await _row(db, job_id, list_id)
    channel_ids = {c.id for c in await service.load_channels(db, job_id, list_id)}
    for role in payload.roles:
        if role.channel_id is not None and str(role.channel_id) not in channel_ids:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Role channel is not in this list"
            )
    if payload.utility_id is not None and payload.utility_id not in {
        u.id for u in await service.ontime_utilities(db)
    }:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That utility has no Ontime integration enabled"
        )

    # The changes field is plan-owned and fully replaced on accept, so it must not be a field the
    # plan reads (the soloists, the roles) or also writes (the lineup): that would overwrite its own
    # input or write one field twice.
    selected = payload.presets.common_channel_ids if payload.presets else None
    if selected is not None and not {str(c) for c in selected} <= channel_ids:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "A common-baseline channel is not in this list"
        )
    changes_name = payload.changes_field.strip().casefold()
    taken = {
        payload.solist_field.strip().casefold(),
        payload.write_field.strip().casefold(),
        *(r.field.strip().casefold() for r in payload.roles),
    }
    if changes_name and changes_name in taken:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The mic changes field must be a different field from the soloist, sound-notes "
            "and role fields",
        )

    before = service.config_of(row)
    old_utility = row.utility_id
    config = {
        "solist_field": payload.solist_field.strip(),
        "write_field": payload.write_field.strip(),
        "changes_field": payload.changes_field.strip(),
        "roles": [
            {"field": r.field.strip(), "channel_id": str(r.channel_id) if r.channel_id else None}
            for r in payload.roles
        ],
        # Stored as keys so matching never depends on how a name was typed.
        "ignored": sorted({person_key(n) for n in payload.ignored if person_key(n)}),
        "live_names": payload.live_names,
        # An omitted block keeps what is stored (see the schema); only the presets card sends it.
        "presets": (
            payload.presets.model_dump(mode="json")
            if payload.presets is not None
            else before["presets"]
        ),
        # Both omitted blocks keep what is stored (only the mic-need card sends them).
        "need": payload.need.model_dump() if payload.need is not None else before["need"],
        "person_types": (
            service.clean_person_types(payload.person_types)
            if payload.person_types is not None
            else before["person_types"]
        ),
        # Owned by their own endpoints (manual plan, lock, saved plans): this form never
        # sends them, so rebuilding the config here must not wipe them.
        "manual": before["manual"],
        "locked": before["locked"],
        "versions": before["versions"],
        # An omitted map keeps what is stored; a sent one replaces it (see the schema).
        "mic_preferences": (
            service.clean_mic_preferences(payload.mic_preferences, channel_ids)
            if payload.mic_preferences is not None
            else before["mic_preferences"]
        ),
    }
    # The stored rundown was parsed with the old field names, so a change of those (or of the
    # utility / rundown) invalidates it: clear it and refetch rather than trust stale keys.
    reparse = (
        [r["field"] for r in before["roles"]] != [r["field"] for r in config["roles"]]
        or before["solist_field"] != config["solist_field"]
        or before["write_field"] != config["write_field"]
        or before.get("changes_field") != config["changes_field"]
        or old_utility != payload.utility_id
        or row.rundown_id != payload.rundown_id
    )
    row.config = config
    row.utility_id = payload.utility_id
    row.rundown_id = payload.rundown_id
    if reparse:
        row.snapshot = {}
        row.proposal = None
        row.last_fetch = {}
        await db.commit()
    else:
        # Only a change to what the plan is built from counts as the user asking for a new
        # plan (and lifts the lock). Saving the connection form or the live-names switch
        # unchanged must not: a pending user-driven proposal keeps the lock lifted, so that
        # would quietly switch the lock off.
        plan_inputs = ("mic_preferences", "ignored", "person_types", "need", "roles")
        asked = any(before[k] != config[k] for k in plan_inputs)
        await service.recompute(db, row, commit=False, user_driven=asked)
        await db.commit()
    await db.refresh(row)
    # Mark the fetch as pending BEFORE anything is sent. A Link on the LAN can answer within
    # milliseconds, and its answer clears the flag; writing "pending" after the send let a fast
    # answer be overwritten, leaving the tab waiting forever for a rundown it already had.
    request = None
    if reparse and row.utility_id is not None:
        request = service.fetch_request(row)
        row.last_fetch = {
            "pending": True,
            "request_id": request["request_id"],
            "at": service._now(),
        }
        await db.commit()
        await db.refresh(row)
    # Link starts watching (and sends the rundown on its first pass); the old utility, if the
    # plan moved, is told to stop.
    await _push_watches(db, payload.utility_id, old_utility)
    await _push_live(db, payload.utility_id, old_utility)
    if request is not None:
        # Link only resends a rundown when its *revision* moves, and nothing changed in Ontime, so
        # the watch alone would leave the cleared plan empty until the show is edited. Ask now.
        await _send(row.utility_id, "ontime.fetch", request)
        await db.refresh(row)
    await service.publish_changed(row)
    return await _state(db, row)


@router.post("/fetch", status_code=status.HTTP_202_ACCEPTED)
async def fetch_rundown(
    job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)
) -> FetchQueued:
    row = await _row(db, job_id, list_id)
    if row.utility_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Choose a Link utility first")
    request = service.fetch_request(row)
    # Pending first, then send (see put_config): a fast Link's answer must land after the flag.
    row.last_fetch = {"pending": True, "request_id": request["request_id"], "at": service._now()}
    await db.commit()
    await db.refresh(row)
    connected = await _send(row.utility_id, "ontime.fetch", request)
    await db.refresh(row)
    await service.publish_changed(row)
    return FetchQueued(request_id=request["request_id"], utility_connected=connected)


@router.post("/presets/capture", status_code=status.HTTP_202_ACCEPTED)
async def capture_preset(
    job_id: UUID,
    list_id: UUID,
    payload: CaptureRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Ask Link to **read** a channel's settings from the console and store them.

    A person's preset is read from the mic they are on; a baseline from the mic itself. Link
    answers with ``preset.captured``; nothing is written to the console by a capture.
    """
    row = await _row(db, job_id, list_id)
    await service.lock_row(db, row)  # presets are one JSON column: serialise writers
    if row.utility_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Choose a Link utility first")
    channels = await service.load_channels(db, job_id, list_id)
    request = service.capture_request(
        row, channels, payload.kind, payload.key, str(payload.channel_id)
    )
    await db.commit()
    await db.refresh(row)
    await _send(row.utility_id, "preset.capture", request)
    await service.publish_changed(row)
    return await _state(db, row)


@router.post("/presets/describe", status_code=status.HTTP_202_ACCEPTED)
async def describe_presets(
    job_id: UUID,
    list_id: UUID,
    payload: DescribeRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Ask Link for the console's description of a channel's parameters (min, max, unit, step).

    Read only. The editor uses it to offer the right ranges; it is cached with the plan.
    """
    row = await _row(db, job_id, list_id)
    await service.lock_row(db, row)  # presets are one JSON column: serialise writers
    if row.utility_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Choose a Link utility first")
    channels = await service.load_channels(db, job_id, list_id)
    request = service.describe_request(row, channels, str(payload.channel_id))
    await db.commit()
    await db.refresh(row)
    await _send(row.utility_id, "preset.describe", request)
    return await _state(db, row)


@router.get("/presets/values")
async def get_preset_values(
    job_id: UUID,
    list_id: UUID,
    kind: str,
    key: str = "",
    db: AsyncSession = Depends(get_db),
) -> dict:
    """The editable settings of one captured preset (not the whole console blob)."""
    if kind not in ("person", "baseline", "common"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown kind")
    row = await _row(db, job_id, list_id)
    return service.editable_values(row, kind, key)


@router.put("/presets/values")
async def put_preset_values(
    job_id: UUID,
    list_id: UUID,
    payload: PresetEdit,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Change values of a captured preset; Link is sent the new table at once."""
    row = await _row(db, job_id, list_id)
    await service.lock_row(db, row)  # presets are one JSON column: serialise writers
    service.apply_edits(row, payload.kind, payload.key, payload.values)
    await db.commit()
    await db.refresh(row)
    await _push_live(db, row.utility_id)
    await service.publish_changed(row)
    return service.editable_values(row, payload.kind, payload.key)


@router.post("/presets/people/{key}/revert")
async def revert_person_preset(
    job_id: UUID, list_id: UUID, key: str, db: AsyncSession = Depends(get_db)
) -> dict:
    """Undo what the show changed in a person's preset (back to the version before it)."""
    row = await _row(db, job_id, list_id)
    await service.lock_row(db, row)  # presets are one JSON column: serialise writers
    service.revert_person(row, key)
    await db.commit()
    await db.refresh(row)
    await _push_live(db, row.utility_id)
    await service.publish_changed(row)
    return await _state(db, row)


@router.delete("/presets/people/{key}")
async def delete_person_preset(
    job_id: UUID, list_id: UUID, key: str, db: AsyncSession = Depends(get_db)
) -> dict:
    row = await _row(db, job_id, list_id)
    await service.lock_row(db, row)  # presets are one JSON column: serialise writers
    if not service.delete_preset(row, "person", service.person_key(key)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No preset for that person")
    await db.commit()
    await db.refresh(row)
    await _push_live(db, row.utility_id)
    await service.publish_changed(row)
    return await _state(db, row)


@router.delete("/presets/common")
async def delete_common_baseline(
    job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)
) -> dict:
    row = await _row(db, job_id, list_id)
    await service.lock_row(db, row)  # presets are one JSON column: serialise writers
    if not service.delete_preset(row, "common", "common"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No common baseline")
    await db.commit()
    await db.refresh(row)
    await _push_live(db, row.utility_id)
    await service.publish_changed(row)
    return await _state(db, row)


@router.delete("/presets/baselines/{channel_id}")
async def delete_baseline(
    job_id: UUID, list_id: UUID, channel_id: UUID, db: AsyncSession = Depends(get_db)
) -> dict:
    row = await _row(db, job_id, list_id)
    await service.lock_row(db, row)  # presets are one JSON column: serialise writers
    if not service.delete_preset(row, "baseline", str(channel_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No baseline for that mic")
    await db.commit()
    await db.refresh(row)
    await _push_live(db, row.utility_id)
    await service.publish_changed(row)
    return await _state(db, row)


@router.post("/suggest")
async def suggest(job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Recompute from the stored rundown and the channels as they are now (writes nothing else)."""
    row = await _row(db, job_id, list_id)
    accepted = dict(row.accepted or {})
    # An explicit request overrides an earlier "decline": the user wants to see it again.
    accepted.pop("dismissed", None)
    row.accepted = accepted
    await service.recompute(db, row, user_driven=True)
    await service.publish_changed(row)
    return await _state(db, row)


@router.post("/accept")
async def accept(
    job_id: UUID,
    list_id: UUID,
    payload: ProposalDecision,
    db: AsyncSession = Depends(get_db),
) -> dict:
    row = await _row(db, job_id, list_id)
    utility = await db.get(SyncUtility, row.utility_id) if row.utility_id else None
    protocol = (utility.capabilities or {}).get("protocol") if utility else None
    row, write_request = await service.accept(
        db,
        row,
        payload.proposal_id,
        link_protocol=protocol if isinstance(protocol, int) else None,
    )
    # The accepted assignment is what live names follow, so Link needs the new table now.
    await _push_live(db, row.utility_id)
    if write_request is not None:
        connected = await _send(row.utility_id, "ontime.write", write_request)
        if not connected:
            # No live socket on *this* worker. With several workers the Valkey bridge may still
            # deliver it, so this is "queued", not "failed"; the real result replaces it, and
            # Retry stays available if Link never answers. Channel changes are already applied.
            # Re-read first: with several workers Link's answer may already have landed (status
            # "done"/"failed") and must not be overwritten by "queued".
            await db.refresh(row)
            if (row.last_write or {}).get("status") == "pending":
                row.last_write = {**(row.last_write or {}), "status": "queued"}
                await db.commit()
                await db.refresh(row)
    await service.publish_changed(row)
    return await _state(db, row)


@router.put("/manual")
async def put_manual(
    job_id: UUID,
    list_id: UUID,
    payload: ManualPlanUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Set who gets which mic by hand. Builds a proposal; accepting it applies it."""
    row = await _row(db, job_id, list_id)
    channel_ids = {c.id for c in await service.load_channels(db, job_id, list_id)}
    for mic in payload.assignments.values():
        if mic is not None and str(mic) not in channel_ids:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Mic is not in this list")
    manual = service.clean_manual(payload.assignments, channel_ids)
    row = await service.set_manual(db, row, manual)
    await service.publish_changed(row)
    return await _state(db, row)


@router.put("/lock")
async def put_lock(
    job_id: UUID,
    list_id: UUID,
    payload: LockUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    row = await _row(db, job_id, list_id)
    row = await service.set_locked(db, row, payload.locked)
    await service.publish_changed(row)
    return await _state(db, row)


@router.post("/versions", status_code=status.HTTP_201_CREATED)
async def save_version(
    job_id: UUID,
    list_id: UUID,
    payload: VersionCreate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Save the accepted plan under a name."""
    row = await _row(db, job_id, list_id)
    service.save_version(row, payload.name)
    await db.commit()
    await db.refresh(row)
    await service.publish_changed(row)
    return await _state(db, row)


@router.delete("/versions/{version_id}")
async def delete_version(
    job_id: UUID, list_id: UUID, version_id: str, db: AsyncSession = Depends(get_db)
) -> dict:
    row = await _row(db, job_id, list_id)
    service.delete_version(row, version_id)
    await db.commit()
    await db.refresh(row)
    await service.publish_changed(row)
    return await _state(db, row)


@router.post("/versions/{version_id}/restore")
async def restore_version(
    job_id: UUID, list_id: UUID, version_id: str, db: AsyncSession = Depends(get_db)
) -> dict:
    """Come back to a saved plan as a proposal: it changes nothing until accepted."""
    row = await _row(db, job_id, list_id)
    channel_ids = {c.id for c in await service.load_channels(db, job_id, list_id)}
    row, missing = await service.restore_version(db, row, version_id, channel_ids)
    await service.publish_changed(row)
    state = await _state(db, row)
    state["restore_missing"] = missing
    return state


@router.post("/decline")
async def decline(
    job_id: UUID,
    list_id: UUID,
    payload: ProposalDecision,
    db: AsyncSession = Depends(get_db),
) -> dict:
    row = await _row(db, job_id, list_id)
    row = await service.decline(db, row, payload.proposal_id)
    await service.publish_changed(row)
    return await _state(db, row)


@router.post("/retry-write")
async def retry_write(job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Re-send the Ontime write of an accepted plan that was offline or failed."""
    row = await _row(db, job_id, list_id)
    request = service.retry_write_request(row)
    if request is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing left to write to Ontime")
    row.last_write = {
        **(row.last_write or {}),
        "request_id": request["request_id"],
        "status": "pending",
    }
    await db.commit()
    await db.refresh(row)
    await _send(row.utility_id, "ontime.write", request)
    await service.publish_changed(row)
    return await _state(db, row)
