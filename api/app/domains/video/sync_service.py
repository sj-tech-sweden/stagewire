"""Video Link protocol service: snapshots, telemetry and sync-back proposals.

The service never writes to a device. It builds what Stagewire sends, records
what a utility reports, and stages observed differences as proposals. A write
back into the graph happens only through :func:`resolve_proposal` with
``approve=True`` — i.e. after a human has said yes.
"""

import copy
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.graph.models import GraphDevice
from app.domains.video import integration
from app.domains.video.models import VideoDiscoveredDevice
from app.domains.video.schemas import DeviceVideoConfigUpdate, StreamingProfileUpdate
from app.domains.video.sync_models import (
    VideoSyncAssignment,
    VideoSyncProposal,
    VideoSyncTelemetry,
)
from app.domains.video.sync_schemas import (
    VideoAssignmentSnapshot,
    VideoSnapshotDevice,
    VideoSnapshotProfile,
    VideoTelemetryIngest,
    strip_secrets,
)

CONFIG_FIELDS = ("role", "system_standard", "per_input_scalers")
STREAM_FIELDS = (
    "platform",
    "protocol",
    "primary_url",
    "backup_url",
    "bitrate_kbps",
    "quality",
    "active",
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def get_assignment(db: AsyncSession, assignment_id: UUID) -> VideoSyncAssignment | None:
    return await db.get(VideoSyncAssignment, assignment_id)


async def list_assignments(
    db: AsyncSession, *, utility_id: UUID | None = None, job_id: UUID | None = None
) -> list[VideoSyncAssignment]:
    query = select(VideoSyncAssignment)
    if utility_id is not None:
        query = query.where(VideoSyncAssignment.utility_id == utility_id)
    if job_id is not None:
        query = query.where(VideoSyncAssignment.job_id == job_id)
    return list((await db.scalars(query.order_by(VideoSyncAssignment.created_at))).all())


async def find_assignment(
    db: AsyncSession, utility_id: UUID, job_id: UUID
) -> VideoSyncAssignment | None:
    return (
        await db.scalars(
            select(VideoSyncAssignment).where(
                VideoSyncAssignment.utility_id == utility_id,
                VideoSyncAssignment.job_id == job_id,
            )
        )
    ).first()


async def delete_assignment(db: AsyncSession, assignment: VideoSyncAssignment) -> None:
    # Proposals and telemetry cascade with the assignment; no orphaned prompts.
    await db.delete(assignment)
    await db.commit()


async def build_snapshot(
    db: AsyncSession, *, job_id: UUID, assignment_id: UUID, revision: int
) -> VideoAssignmentSnapshot:
    """Build the payload sent to a utility, including decrypted stream keys.

    This payload is delivered only to the authenticated utility socket (never to
    UI observers or the browser-facing job room). The copy stored on the
    assignment for later comparison has the keys removed.
    """
    devices = (
        await db.scalars(
            select(GraphDevice).where(GraphDevice.job_id == job_id, GraphDevice.domain == "video")
        )
    ).all()
    staged = {
        (row.device_id, row.identifier): row.payload
        for row in (
            await db.scalars(
                select(VideoDiscoveredDevice).where(VideoDiscoveredDevice.job_id == job_id)
            )
        ).all()
    }
    snapshot_devices: list[VideoSnapshotDevice] = []
    for device in devices:
        kind = str(device.kind or "")
        if kind.startswith("video_"):
            continue  # list/input/output bookkeeping nodes are not physical devices
        config = integration.config_of(device)
        identifier = None
        for (device_id, ident), _payload in staged.items():
            if device_id == device.id:
                identifier = ident
                break
        if identifier is None:
            attrs = device.attributes or {}
            identifier = (
                str(attrs.get("ip") or attrs.get("serial") or attrs.get("mac") or device.name or "")
                or None
            )
        streaming: list[VideoSnapshotProfile] = []
        for profile in config.streaming:
            streaming.append(
                VideoSnapshotProfile(
                    **profile.model_dump(exclude={"has_secret"}),
                    secret=await integration.streaming_secret(db, device, profile.slot),
                )
            )
        labels: dict[str, str] = {}
        for view in config.multiviews:
            for window in view.windows:
                labels[f"mv/{view.id}/{window.index}"] = window.label
        snapshot_devices.append(
            VideoSnapshotDevice(
                device_id=device.id,
                name=device.name,
                kind=kind,
                identifier=identifier,
                config=config,
                streaming=streaming,
                labels=labels,
            )
        )
    return VideoAssignmentSnapshot(
        job_id=job_id,
        assignment_id=assignment_id,
        revision=revision,
        devices=snapshot_devices,
    )


def snapshot_for_storage(snapshot: VideoAssignmentSnapshot) -> dict:
    """Strip secrets before storing the snapshot used for change detection."""
    data = snapshot.model_dump(mode="json")
    for device in data.get("devices", []):
        for profile in device.get("streaming", []):
            profile.pop("secret", None)
    return data


async def mark_pushed(
    db: AsyncSession, assignment: VideoSyncAssignment, snapshot: VideoAssignmentSnapshot
) -> None:
    assignment.last_snapshot = snapshot_for_storage(snapshot)
    assignment.last_pushed_at = _utcnow()
    assignment.last_error = ""
    await db.commit()


async def record_status(
    db: AsyncSession, assignment: VideoSyncAssignment, *, applied_revision: int, last_error: str
) -> None:
    assignment.applied_revision = applied_revision
    assignment.last_error = last_error[:1024]
    await db.commit()


async def _match_device(
    db: AsyncSession, job_id: UUID, identifier: str, explicit_id: UUID | None
) -> GraphDevice | None:
    if explicit_id is not None:
        device = await db.get(GraphDevice, explicit_id)
        if device is not None and device.job_id == job_id:
            return device
    staged = (
        await db.scalars(
            select(VideoDiscoveredDevice).where(
                VideoDiscoveredDevice.job_id == job_id,
                VideoDiscoveredDevice.identifier == identifier,
            )
        )
    ).first()
    if staged is not None and staged.device_id is not None:
        device = await db.get(GraphDevice, staged.device_id)
        if device is not None and device.job_id == job_id:
            return device
    wanted = identifier.casefold()
    for device in (
        await db.scalars(
            select(GraphDevice).where(GraphDevice.job_id == job_id, GraphDevice.domain == "video")
        )
    ).all():
        attrs = device.attributes or {}
        values = [
            attrs.get("ip"),
            attrs.get("mac"),
            attrs.get("serial"),
            attrs.get("identifier"),
            device.name,
        ]
        if any(str(value).casefold() == wanted for value in values if value):
            return device
    return None


async def _propose(
    db: AsyncSession,
    *,
    assignment: VideoSyncAssignment,
    device: GraphDevice | None,
    identifier: str,
    kind: str,
    path: str,
    proposed: dict,
    previous: dict,
) -> VideoSyncProposal | None:
    existing = (
        await db.scalars(
            select(VideoSyncProposal).where(
                VideoSyncProposal.assignment_id == assignment.id,
                VideoSyncProposal.identifier == identifier,
                VideoSyncProposal.kind == kind,
                VideoSyncProposal.path == path,
                VideoSyncProposal.status == "pending",
            )
        )
    ).first()
    if existing is not None:
        # Re-observed: refresh the payload and timestamp instead of spamming a
        # new prompt on every telemetry poll.
        existing.proposed = proposed
        existing.previous = previous
        existing.detected_at = _utcnow()
        await db.commit()
        return None
    proposal = VideoSyncProposal(
        assignment_id=assignment.id,
        utility_id=assignment.utility_id,
        job_id=assignment.job_id,
        identifier=identifier,
        device_id=device.id if device is not None else None,
        kind=kind,
        path=path,
        proposed=proposed,
        previous=previous,
    )
    db.add(proposal)
    await db.commit()
    return proposal


async def ingest_telemetry(
    db: AsyncSession, utility_id: UUID | str, payload: VideoTelemetryIngest
) -> list[VideoSyncProposal]:
    """Store reported state and stage any change from what Stagewire pushed."""
    # The socket keeps one session for as long as it is open, and the baseline changes in other
    # sessions (a push, an approval). Without a fresh read, a resolved change is proposed again.
    assignment = await db.get(VideoSyncAssignment, payload.assignment_id, populate_existing=True)
    # The WebSocket passes the utility id as a string; REST callers pass a UUID.
    # Normalise up front so SQLAlchemy comparisons and the ownership check agree.
    if isinstance(utility_id, str):
        utility_id = UUID(utility_id)
    if assignment is None or assignment.utility_id != utility_id:
        raise LookupError("Video sync assignment not found for this utility")

    pushed: dict[str, dict] = {}
    for device in (assignment.last_snapshot or {}).get("devices", []):
        if device.get("identifier"):
            pushed[device["identifier"].casefold()] = device
        pushed[str(device.get("device_id"))] = device

    proposals: list[VideoSyncProposal] = []
    for item in payload.devices:
        device = await _match_device(db, assignment.job_id, item.identifier, item.device_id)
        data = item.model_dump(mode="json")
        row = (
            await db.scalars(
                select(VideoSyncTelemetry).where(
                    VideoSyncTelemetry.utility_id == utility_id,
                    VideoSyncTelemetry.identifier == item.identifier,
                )
            )
        ).first()
        if row is None:
            row = VideoSyncTelemetry(
                utility_id=utility_id,
                job_id=assignment.job_id,
                identifier=item.identifier,
                payload=data,
                observed_at=item.observed_at,
            )
            db.add(row)
        else:
            row.payload = data
            row.job_id = assignment.job_id  # The utility may have changed to another job.
            row.device_id = device.id if device is not None else None
            row.observed_at = item.observed_at
            row.received_at = _utcnow()
        await db.flush()

        baseline = pushed.get(item.identifier.casefold()) or (
            pushed.get(str(device.id)) if device is not None else None
        )
        if baseline is None:
            # Unknown device: telemetry is still recorded for the UI, but there
            # is nothing authoritative to compare it with yet.
            continue

        current_profiles = {
            str(profile.get("slot")): profile for profile in baseline.get("streaming", [])
        }
        for observed in item.streaming:
            slot = str(observed.get("slot") or "")
            if not slot:
                continue
            before = current_profiles.get(slot)
            if before is None:
                continue
            changed = {
                key: observed[key]
                for key in STREAM_FIELDS
                if key in observed and observed[key] != before.get(key)
            }
            if changed:
                proposal = await _propose(
                    db,
                    assignment=assignment,
                    device=device,
                    identifier=item.identifier,
                    kind="streaming",
                    path=slot,
                    proposed={"value": changed, "slot": slot},
                    previous={key: before.get(key) for key in changed},
                )
                if proposal:
                    proposals.append(proposal)

        current_labels = baseline.get("labels", {}) or {}
        for path, label in item.labels.items():
            if path in current_labels and current_labels[path] != label:
                proposal = await _propose(
                    db,
                    assignment=assignment,
                    device=device,
                    identifier=item.identifier,
                    kind="label",
                    path=path,
                    proposed={"value": label},
                    previous={"value": current_labels[path]},
                )
                if proposal:
                    proposals.append(proposal)

        current_config = baseline.get("config", {}) or {}
        for key in CONFIG_FIELDS:
            if key not in item.config or key not in current_config:
                continue
            if item.config[key] != current_config.get(key):
                proposal = await _propose(
                    db,
                    assignment=assignment,
                    device=device,
                    identifier=item.identifier,
                    kind="config",
                    path=key,
                    proposed={"value": item.config[key]},
                    previous={"value": current_config.get(key)},
                )
                if proposal:
                    proposals.append(proposal)

    await db.commit()
    return proposals


async def list_telemetry(
    db: AsyncSession, *, job_id: UUID | None = None, utility_id: UUID | None = None
) -> list[VideoSyncTelemetry]:
    query = select(VideoSyncTelemetry)
    if job_id is not None:
        query = query.where(VideoSyncTelemetry.job_id == job_id)
    if utility_id is not None:
        query = query.where(VideoSyncTelemetry.utility_id == utility_id)
    return list((await db.scalars(query.order_by(VideoSyncTelemetry.received_at.desc()))).all())


async def list_proposals(
    db: AsyncSession, *, job_id: UUID | None = None, status: str | None = None
) -> list[VideoSyncProposal]:
    query = select(VideoSyncProposal)
    if job_id is not None:
        query = query.where(VideoSyncProposal.job_id == job_id)
    if status is not None:
        query = query.where(VideoSyncProposal.status == status)
    return list((await db.scalars(query.order_by(VideoSyncProposal.detected_at.desc()))).all())


async def resolve_proposal(
    db: AsyncSession, proposal: VideoSyncProposal, utility_id: UUID, *, approve: bool
) -> VideoSyncProposal:
    """Approve (write back to the graph) or reject a pending change."""
    if proposal.utility_id != utility_id:
        raise LookupError("Proposal not found for this utility")
    if proposal.status != "pending":
        raise ValueError("Proposal has already been resolved")
    if approve:
        await _apply(db, proposal)
        proposal.status = "approved"
    else:
        proposal.status = "rejected"
    # Adopt the observed value into the comparison baseline. Without this, a
    # device that keeps reporting the same change would raise the same prompt
    # again on every telemetry poll — including for changes the user rejected.
    _adopt_baseline(await db.get(VideoSyncAssignment, proposal.assignment_id), proposal)
    proposal.resolved_at = _utcnow()
    await db.commit()
    return proposal


def _adopt_baseline(assignment: VideoSyncAssignment | None, proposal: VideoSyncProposal) -> None:
    """Fold a resolved change into the stored snapshot so it is not re-prompted."""
    if assignment is None:
        return
    value = (proposal.proposed or {}).get("value")
    # JSON columns are not change-tracked when mutated in place; assign a copy so
    # the final commit actually persists the new baseline.
    snapshot = copy.deepcopy(assignment.last_snapshot or {})
    devices = snapshot.get("devices", [])
    for device in devices:
        same_identifier = (
            str(device.get("identifier") or "").casefold() == proposal.identifier.casefold()
        )
        same_device = proposal.device_id is not None and str(device.get("device_id")) == str(
            proposal.device_id
        )
        if not (same_identifier or same_device):
            continue
        if proposal.kind == "config":
            device.setdefault("config", {})[proposal.path] = value
        elif proposal.kind == "label":
            device.setdefault("labels", {})[proposal.path] = value
        elif proposal.kind == "streaming":
            for profile in device.get("streaming", []):
                if str(profile.get("slot")) == proposal.path:
                    device["streaming"] = [
                        dict(item) if item is not profile else {**item, **(value or {})}
                        for item in device.get("streaming", [])
                    ]
                    break
        break
    assignment.last_snapshot = snapshot


async def _apply(db: AsyncSession, proposal: VideoSyncProposal) -> None:
    if proposal.device_id is None:
        raise ValueError("Proposal has no matching Stagewire device to update")
    device = await db.get(GraphDevice, proposal.device_id)
    if device is None or device.job_id != proposal.job_id:
        raise ValueError("The device is no longer on this job")
    proposed = proposal.proposed or {}
    if proposal.kind == "streaming":
        values = dict(proposed.get("value") or {})
        # A proposal never carries a secret; reject one that somehow does.
        if strip_secrets(values) != values:
            raise ValueError("Proposal contains secret material")
        await integration.save_streaming_profile(
            db, device, proposal.path, StreamingProfileUpdate.model_validate(values)
        )
    elif proposal.kind == "config":
        if proposal.path not in CONFIG_FIELDS:
            raise ValueError("Unsupported config field")
        update = DeviceVideoConfigUpdate.model_validate({proposal.path: proposed.get("value")})
        await integration.save_config(db, device, update)
    elif proposal.kind == "label":
        parts = proposal.path.split("/")
        if len(parts) != 3 or parts[0] != "mv":
            raise ValueError("Invalid multiview label path")
        config = integration.config_of(device)
        try:
            window_index = int(parts[2])
        except ValueError as exc:
            raise ValueError("Invalid multiview window index") from exc
        changed = False
        for view in config.multiviews:
            if str(view.id) != parts[1]:
                continue
            for window in view.windows:
                if window.index == window_index:
                    window.label = str(proposed.get("value") or "")
                    changed = True
        if not changed:
            raise ValueError("Multiview window no longer exists")
        await integration.save_config(
            db,
            device,
            DeviceVideoConfigUpdate(multiviews=config.multiviews),
        )
    else:
        raise ValueError("Unsupported proposal kind")


def proposal_fingerprint(proposal: VideoSyncProposal) -> dict:
    """Small payload for the browser event; no secrets by construction."""
    return {
        "id": str(proposal.id),
        "job_id": str(proposal.job_id),
        "kind": proposal.kind,
        "path": proposal.path,
        "identifier": proposal.identifier,
        "status": proposal.status,
    }


async def save_discovery_results(
    db: AsyncSession, utility_id: UUID, request_id: str, kind: str, devices: list[dict]
) -> None:
    """Stage Link's on-device discovery results for the setup dialog to pick from."""
    for item in devices:
        identifier = str(item.get("identifier") or item.get("ip") or "")
        if not identifier:
            continue
        payload = {**item, "request_id": request_id, "utility_id": str(utility_id)}
        row = (
            await db.scalars(
                select(VideoDiscoveredDevice).where(
                    VideoDiscoveredDevice.job_id.is_(None),
                    VideoDiscoveredDevice.kind == kind,
                    VideoDiscoveredDevice.identifier == identifier,
                )
            )
        ).first()
        if row is None:
            row = VideoDiscoveredDevice(
                job_id=None,
                kind=kind,
                identifier=identifier,
                name=str(item.get("hostname") or item.get("model") or identifier),
                status="discovered",
                payload=payload,
            )
            db.add(row)
        else:
            row.name = str(item.get("hostname") or item.get("model") or identifier)
            row.payload = payload
            # VideoDiscoveredDevice uses a naive DateTime column; mixing aware
            # values breaks the asyncpg insert on Postgres.
            row.last_seen_at = datetime.now()
    await db.commit()


async def list_discovery_results(
    db: AsyncSession, utility_id: UUID, kind: str | None = None
) -> list[dict]:
    query = select(VideoDiscoveredDevice).where(VideoDiscoveredDevice.job_id.is_(None))
    if kind is not None:
        query = query.where(VideoDiscoveredDevice.kind == kind)
    rows = (await db.scalars(query.order_by(VideoDiscoveredDevice.last_seen_at.desc()))).all()
    return [
        {
            "identifier": row.identifier,
            "kind": row.kind,
            "name": row.name,
            "status": row.status,
            "payload": row.payload,
            "last_seen_at": row.last_seen_at.isoformat(),
        }
        for row in rows
        if str((row.payload or {}).get("utility_id")) == str(utility_id)
    ]
