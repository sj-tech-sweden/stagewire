"""Services for the video integration: device config, secrets, validation, discovery."""

import base64
import hashlib
from datetime import datetime
from uuid import UUID

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.domains.audio.ws import publish_job_event
from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.video.formats import (
    formats_match,
    is_converter,
    port_formats,
    standards_of,
)
from app.domains.video.models import VideoDiscoveredDevice, VideoStreamSecret
from app.domains.video.schemas import (
    DeviceVideoConfig,
    DeviceVideoConfigUpdate,
    DiscoveryIngest,
    FormatIssue,
    FormatValidation,
    StreamingProfile,
    StreamingProfileUpdate,
)

REDACTED = "********"


def _fernet() -> Fernet:
    secret = get_settings().jwt_secret_key.encode("utf-8")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret).digest()))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode("utf-8")).decode("utf-8")
    except Exception:
        return ""


async def get_device(db: AsyncSession, job_id: UUID, device_id: UUID) -> GraphDevice:
    device = await db.get(GraphDevice, device_id)
    if device is None or device.job_id != job_id:
        raise LookupError("Video device not found")
    return device


def config_of(device: GraphDevice) -> DeviceVideoConfig:
    raw = (device.attributes or {}).get("video") or {}
    try:
        return DeviceVideoConfig.model_validate(raw)
    except Exception:
        # Partial/manual rows must remain usable rather than 500 on read.
        return DeviceVideoConfig()


async def save_config(
    db: AsyncSession, device: GraphDevice, update: DeviceVideoConfigUpdate
) -> DeviceVideoConfig:
    current = config_of(device).model_dump()
    for key, value in update.model_dump(exclude_unset=True).items():
        if value is not None:
            current[key] = value
    config = DeviceVideoConfig.model_validate(current)
    attributes = dict(device.attributes or {})
    attributes["video"] = config.model_dump(mode="json")
    device.attributes = attributes
    # Keep the graph's physical port list in step with the video config.
    device.ports = [port.model_dump(mode="json") for port in config.ports]
    await db.commit()
    await db.refresh(device)
    await publish_job_event(
        device.job_id, "device.upsert", {"id": str(device.id), "name": device.name}
    )
    return config


def _scope(device: GraphDevice) -> tuple[str, UUID]:
    if device.job_id is not None:
        return "job", device.job_id
    return "venue", device.venue_id


async def _secret_row(db: AsyncSession, device: GraphDevice, slot: str) -> VideoStreamSecret | None:
    scope, owner_id = _scope(device)
    return (
        await db.scalars(
            select(VideoStreamSecret).where(
                VideoStreamSecret.scope == scope,
                VideoStreamSecret.owner_id == owner_id,
                VideoStreamSecret.slot == slot,
            )
        )
    ).first()


async def streaming_profiles(db: AsyncSession, device: GraphDevice) -> list[StreamingProfile]:
    profiles = config_of(device).streaming
    result: list[StreamingProfile] = []
    for profile in profiles:
        row = await _secret_row(db, device, profile.slot)
        result.append(profile.model_copy(update={"has_secret": bool(row and row.secret_enc)}))
    return result


async def save_streaming_profile(
    db: AsyncSession, device: GraphDevice, slot: str, payload: StreamingProfileUpdate
) -> StreamingProfile:
    config = config_of(device)
    profiles = [p.model_dump() for p in config.streaming]
    existing = next((p for p in profiles if p.get("slot") == slot), None)
    if existing is None:
        existing = StreamingProfile(slot=slot).model_dump()
        profiles.append(existing)
    for key, value in payload.model_dump(exclude_unset=True, exclude={"secret"}).items():
        if value is not None:
            existing[key] = value
    existing["has_secret"] = False
    config.streaming = [StreamingProfile.model_validate(p) for p in profiles]
    attributes = dict(device.attributes or {})
    attributes["video"] = config.model_dump(mode="json")
    device.attributes = attributes

    row = await _secret_row(db, device, slot)
    if payload.secret:
        if row is None:
            scope, owner_id = _scope(device)
            row = VideoStreamSecret(
                scope=scope, owner_id=owner_id, slot=slot, secret_enc=encrypt_secret(payload.secret)
            )
            db.add(row)
        else:
            row.secret_enc = encrypt_secret(payload.secret)
            row.updated_at = datetime.now()
    await db.commit()
    profiles_out = await streaming_profiles(db, device)
    return next(profile for profile in profiles_out if profile.slot == slot)


async def delete_streaming_profile(db: AsyncSession, device: GraphDevice, slot: str) -> None:
    """Remove one streaming profile and its stored stream key.

    Written straight to ``attributes["video"]``, like ``save_streaming_profile``: going through
    ``save_config`` (as the route used to) dropped the change, because ``DeviceVideoConfigUpdate``
    has no ``streaming`` field, so the profile came back on the next read with only its key gone."""
    config = config_of(device)
    config.streaming = [p for p in config.streaming if p.slot != slot]
    attributes = dict(device.attributes or {})
    attributes["video"] = config.model_dump(mode="json")
    device.attributes = attributes
    row = await _secret_row(db, device, slot)
    if row is not None:
        await db.delete(row)
    await db.commit()


async def streaming_secret(db: AsyncSession, device: GraphDevice, slot: str) -> str:
    """For authorised sync push only; never exposed through a read endpoint."""
    row = await _secret_row(db, device, slot)
    return decrypt_secret(row.secret_enc) if row else ""


async def validate_formats(db: AsyncSession, job_id: UUID) -> FormatValidation:
    """Check direct video edges against the switcher's active standard."""
    devices = {
        device.id: device
        for device in (
            await db.scalars(
                select(GraphDevice).where(
                    GraphDevice.job_id == job_id, GraphDevice.domain == "video"
                )
            )
        ).all()
    }
    edges = (
        await db.scalars(
            select(ConnectionEdge).where(
                ConnectionEdge.job_id == job_id, ConnectionEdge.signal == "video"
            )
        )
    ).all()
    switchers = [
        device
        for device in devices.values()
        if config_of(device).role == "switcher" or device.kind == "switcher"
    ]
    standards = next(
        (standards_of((device.attributes or {}).get("video")) for device in switchers), []
    )
    standard = standards[0] if standards else None
    per_input = any(config_of(device).per_input_scalers for device in switchers)
    issues: list[FormatIssue] = []
    for edge in edges:
        src, dst = devices.get(edge.src_device_id), devices.get(edge.dst_device_id)
        if src is None or dst is None:
            continue
        src_attrs = (src.attributes or {}).get("video") or {}
        dst_attrs = (dst.attributes or {}).get("video") or {}
        if is_converter(src.name, src.kind, src_attrs) or is_converter(
            dst.name, dst.kind, dst_attrs
        ):
            continue
        source_formats = port_formats(src.ports, edge.src_port)
        target_formats = port_formats(dst.ports, edge.dst_port)
        if not source_formats:
            continue
        if target_formats and any(
            formats_match(source, target) is True
            for source in source_formats
            for target in target_formats
        ):
            continue
        if standard and any(formats_match(source, standard) is True for source in source_formats):
            continue
        if not target_formats and not standard:
            # Nothing to compare against on either side.
            continue
        issues.append(
            FormatIssue(
                severity="info" if per_input else "warning",
                message=(
                    "Mixed incoming formats (per-input scalers enabled)"
                    if per_input
                    else "Source format differs from the switcher standard; add a scaler/converter"
                ),
                source_device_id=src.id,
                source_port=edge.src_port,
                target_device_id=dst.id,
                target_port=edge.dst_port,
                expected=standard or "/".join(target_formats),
                actual="/".join(source_formats),
            )
        )
    return FormatValidation(standard=standard, per_input_scalers=per_input, issues=issues)


async def ingest_discovery(db: AsyncSession, job_id: UUID, item: DiscoveryIngest) -> dict:
    """Stage a discovered device; match known identifiers instead of mutating a job."""
    identity = item.identifier.strip()
    if not identity:
        raise ValueError("identifier is required")
    existing = (
        await db.scalars(
            select(VideoDiscoveredDevice).where(
                VideoDiscoveredDevice.job_id == job_id,
                VideoDiscoveredDevice.identifier == identity,
            )
        )
    ).first()
    candidates = [value.casefold() for value in (item.ip, item.mac, item.serial, identity) if value]
    matched = None
    for device in (
        await db.scalars(
            select(GraphDevice).where(GraphDevice.job_id == job_id, GraphDevice.domain == "video")
        )
    ).all():
        attrs = device.attributes or {}
        marker = str(device.stockwire_device_id or "")
        values = [marker, attrs.get("ip") or "", attrs.get("mac") or "", attrs.get("serial") or ""]
        if any(str(value).casefold() in candidates for value in values if value):
            matched = device
            break

    payload = item.model_dump(mode="json")
    if existing is None:
        existing = VideoDiscoveredDevice(
            job_id=job_id, identifier=identity, kind=item.kind, name=item.name, payload=payload
        )
        db.add(existing)
    else:
        existing.kind = item.kind
        existing.name = item.name
        existing.payload = payload
        existing.last_seen_at = datetime.now()
    if matched is not None:
        existing.device_id = matched.id
        existing.status = "matched"
    await db.commit()
    await db.refresh(existing)
    return {
        "id": str(existing.id),
        "identifier": existing.identifier,
        "kind": existing.kind,
        "name": existing.name,
        "status": existing.status,
        "device_id": str(existing.device_id) if existing.device_id else None,
        "payload": existing.payload,
        "last_seen_at": existing.last_seen_at.isoformat(),
    }


async def discovered_devices(db: AsyncSession, job_id: UUID) -> list[dict]:
    rows = (
        await db.scalars(
            select(VideoDiscoveredDevice)
            .where(VideoDiscoveredDevice.job_id == job_id)
            .order_by(VideoDiscoveredDevice.last_seen_at.desc())
        )
    ).all()
    return [
        {
            "id": str(row.id),
            "identifier": row.identifier,
            "kind": row.kind,
            "name": row.name,
            "status": row.status,
            "device_id": str(row.device_id) if row.device_id else None,
            "payload": row.payload,
            "last_seen_at": row.last_seen_at.isoformat(),
        }
        for row in rows
    ]


async def assign_discovered(
    db: AsyncSession, job_id: UUID, discovery_id: UUID, device_id: UUID
) -> dict:
    row = await db.get(VideoDiscoveredDevice, discovery_id)
    if row is None or row.job_id != job_id:
        raise LookupError("Discovered device not found")
    device = await db.get(GraphDevice, device_id)
    if device is None or device.job_id != job_id:
        raise LookupError("Graph device not found")
    row.device_id = device.id
    row.status = "assigned"
    await db.commit()
    return {
        "id": str(row.id),
        "identifier": row.identifier,
        "kind": row.kind,
        "name": row.name,
        "status": row.status,
        "device_id": str(row.device_id),
        "payload": row.payload,
        "last_seen_at": row.last_seen_at.isoformat(),
    }
