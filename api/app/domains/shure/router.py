"""REST surface for the Shure wireless integration (issue #198).

Endpoints are prefixed ``/api/v1`` by ``main.py``. Every mutation publishes the existing
``graph.*`` realtime events (so other open workspaces stay live) and re-pushes
``shure.assignment`` to the Links serving that job, per AGENTS.md section 11.
"""

import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio.models import ProductionJob
from app.domains.audio.ws import publish_job_event
from app.domains.auth.deps import get_current_user
from app.domains.graph import backfill
from app.domains.graph.models import GraphDevice
from app.domains.shure import schemas, service
from app.domains.shure.models import ShureReceiverPreset

logger = logging.getLogger(__name__)

router = APIRouter(tags=["shure"], dependencies=[Depends(get_current_user)])


async def _require_job(db: AsyncSession, job_id: uuid.UUID) -> None:
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")


async def _require_list(db: AsyncSession, job_id: uuid.UUID, list_id: uuid.UUID) -> None:
    node = await db.get(GraphDevice, list_id)
    if node is None or node.job_id != job_id or node.kind != "channel_list":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")


async def _require_channel(
    db: AsyncSession, job_id: uuid.UUID, channel_id: uuid.UUID
) -> GraphDevice:
    node = await db.get(GraphDevice, channel_id)
    if node is None or node.job_id != job_id or node.kind != "channel":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel not found")
    return node


async def _republish(db: AsyncSession, job_id: uuid.UUID) -> None:
    """Re-push shure.assignment to every Link serving this job (best effort)."""
    from app.domains.sync import ws as sync_ws

    try:
        await sync_ws.broadcast_shure_assignments(db, job_id)
    except Exception:  # noqa: BLE001 - a realtime hiccup must not fail the edit
        logger.warning("could not re-push shure.assignment for job %s", job_id)


@router.get(
    "/jobs/{job_id}/graph/lists/{list_id}/shure-routing",
    response_model=schemas.ShureRoutingRead,
)
async def get_shure_routing(
    job_id: uuid.UUID, list_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> schemas.ShureRoutingRead:
    """Graph-resolved Shure receivers and receiver-output -> mixer-strip edges for a list."""
    await _require_job(db, job_id)
    await _require_list(db, job_id, list_id)
    return await service.load_routing(db, job_id, list_id)


@router.post(
    "/jobs/{job_id}/graph/lists/{list_id}/shure/receivers",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
)
async def add_shure_receiver(
    job_id: uuid.UUID,
    list_id: uuid.UUID,
    payload: schemas.ShureReceiverCreate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Add a Shure receiver (one output port per RF channel) to the job's graph."""
    await _require_job(db, job_id)
    await _require_list(db, job_id, list_id)
    device = await service.create_receiver(db, job_id, payload)
    await publish_job_event(job_id, "graph.device.upsert", service.device_payload(device))
    await _republish(db, job_id)
    return service.device_payload(device)


@router.post(
    "/jobs/{job_id}/graph/lists/{list_id}/shure/connect",
    response_model=schemas.ShureRoutingRead,
)
async def connect_shure_receiver(
    job_id: uuid.UUID,
    list_id: uuid.UUID,
    payload: schemas.ShureConnectBody,
    db: AsyncSession = Depends(get_db),
) -> schemas.ShureRoutingRead:
    """Bind a wireless channel to a receiver slot and derive its wired source edge.

    ``audio_native.sync_edges`` reads ``receiver_id``/``receiver_channel`` and draws the
    ``channel_sources`` edge from ``receiver.out{slot}`` (not from the RF transmitter), so a
    plain backfill after the attribute write is enough to materialise the graph link.
    """
    await _require_job(db, job_id)
    await _require_list(db, job_id, list_id)
    channel = await _require_channel(db, job_id, payload.channel_id)
    attrs = channel.attributes or {}
    if str(attrs.get("list_id")) != str(list_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Channel is not in this list")
    # A wired channel would be silently dropped from shure-routing / shure.assignment (the
    # resolver only lists wireless channels), so reject it here instead.
    if attrs.get("input_type") != "wireless":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Only wireless channels can be bound to a Shure receiver",
        )

    if payload.receiver_id:
        # Validate the receiver whenever one is named — even with slot 0, which used to bypass
        # validation and silently disconnect without checking the id.
        if payload.receiver_channel <= 0:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "receiver_channel must be >= 1 when a receiver is selected",
            )
        try:
            receiver_uuid = uuid.UUID(str(payload.receiver_id))
        except ValueError as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid receiver id"
            ) from exc
        receiver = await db.get(GraphDevice, receiver_uuid)
        if receiver is None or receiver.job_id != job_id or receiver.kind != schemas.SHURE_KIND:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Receiver not found")
        count = service.receiver_view(receiver).channel_count
        if payload.receiver_channel > count:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Receiver has only {count} channel(s)",
            )

    service.merge_channel_shure(channel, payload)
    await db.commit()
    await db.refresh(channel)
    await publish_job_event(job_id, "graph.device.upsert", service.device_payload(channel))
    # Derive/reconcile the receiver -> stagebox -> mixer edges and publish their deltas.
    await backfill.backfill_job(db, job_id)
    await _republish(db, job_id)
    return await service.load_routing(db, job_id, list_id)


@router.patch(
    "/jobs/{job_id}/graph/channels/{channel_id}/shure-name",
    response_model=dict,
)
async def set_shure_name_config(
    job_id: uuid.UUID,
    channel_id: uuid.UUID,
    payload: schemas.ShureNameConfigBody,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Set the independent per-channel Shure CHAN_NAME policy (Mixing Station is separate)."""
    await _require_job(db, job_id)
    channel = await _require_channel(db, job_id, channel_id)
    await service.set_name_config(db, channel, payload)
    await publish_job_event(job_id, "graph.device.upsert", service.device_payload(channel))
    await _republish(db, job_id)
    return service.device_payload(channel)


@router.post("/sync/shure/discover")
async def request_shure_discovery(
    payload: schemas.ShureDiscoverBody, db: AsyncSession = Depends(get_db)
) -> dict:
    """Ask ONE registered Link to run LAN discovery for Shure receivers.

    The utility is validated from the DB (not the in-process socket registry) so the Valkey
    envelope reaches a Link connected to any worker, and so a revoked/unknown id is rejected.
    """
    from app.domains.sync import service as sync_service
    from app.domains.sync import ws as sync_ws

    utility = await sync_service.get_utility(db, payload.utility_id)
    if utility is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Utility not found")
    request_id = uuid.uuid4().hex
    await sync_ws.broadcast_shure_discover(request_id, utility.id)
    return {
        "request_id": request_id,
        "kind": "shure",
        "utility_id": str(utility.id),
    }


# --- Global receiver model / RF-band presets (issue #198, phase 2) ---------------------------
# Built-ins ship in the web app; only operator-added rows live here. There is no global
# realtime room in this repo (§11), so a create/delete is published into the job room that
# triggered it: two people editing the SAME job stay live, while other jobs pick the change
# up when they open the Add-receiver dialog (the store re-fetches on open).


def _preset_payload(row: ShureReceiverPreset) -> dict:
    return {
        "id": str(row.id),
        "model": row.model,
        "rf_band": row.rf_band,
        "channel_count": row.channel_count,
        "dante": bool(row.dante),
        "encryption": bool(row.encryption),
    }


async def _publish_preset_event(job_id: uuid.UUID | None, event_type: str, payload: dict) -> None:
    """Best effort: a realtime hiccup must never fail a catalog edit."""
    if job_id is None:
        return
    try:
        await publish_job_event(job_id, event_type, payload)
    except Exception:  # noqa: BLE001
        logger.warning("could not publish %s for job %s", event_type, job_id)


@router.get("/shure/receiver-presets", response_model=list[schemas.ShureReceiverPresetRead])
async def list_shure_receiver_presets(
    db: AsyncSession = Depends(get_db),
) -> list[ShureReceiverPreset]:
    """User-added presets, ordered. The web app merges these with its built-in list."""
    rows = await db.scalars(
        select(ShureReceiverPreset).order_by(ShureReceiverPreset.model, ShureReceiverPreset.rf_band)
    )
    return list(rows.all())


@router.post(
    "/shure/receiver-presets",
    response_model=schemas.ShureReceiverPresetRead,
    status_code=status.HTTP_201_CREATED,
)
async def add_shure_receiver_preset(
    payload: schemas.ShureReceiverPresetCreate,
    job_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
) -> ShureReceiverPreset:
    """Add a missing model/band preset. Idempotent like connector-kinds.

    ``job_id`` is optional and only selects the room that receives the realtime event; the
    catalog itself is global, so a preset added in one job is offered in every job.
    """
    model = payload.model.strip()
    band = payload.rf_band.strip()
    if not model:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Model is required")
    existing = (
        await db.scalars(
            select(ShureReceiverPreset).where(
                func.lower(ShureReceiverPreset.model) == model.lower(),
                func.lower(ShureReceiverPreset.rf_band) == band.lower(),
            )
        )
    ).first()
    if existing is not None:
        return existing
    row = ShureReceiverPreset(
        model=model,
        rf_band=band,
        channel_count=payload.channel_count,
        dante=payload.dante,
        encryption=payload.encryption,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    await _publish_preset_event(job_id, "shure.preset.upsert", _preset_payload(row))
    return row


@router.delete("/shure/receiver-presets/{preset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_shure_receiver_preset(
    preset_id: uuid.UUID,
    job_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
) -> None:
    row = await db.get(ShureReceiverPreset, preset_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Preset not found")
    payload = {"id": str(row.id)}
    await db.delete(row)
    await db.commit()
    await _publish_preset_event(job_id, "shure.preset.delete", payload)


# --- Persisted LAN reading (issue #198, phase 4) ------------------------------------------------
# `shure.status` is transient over the wire. An operator can snapshot the reading they are
# looking at into attributes.shure.observed, so it survives a reload / Link disconnect. The
# manually entered wireless_* planning fields on channels are deliberately NOT touched.
@router.post("/jobs/{job_id}/graph/devices/{device_id}/shure-observed", response_model=dict)
async def save_shure_observed(
    job_id: uuid.UUID,
    device_id: uuid.UUID,
    payload: schemas.ShureObservedSnapshot,
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_job(db, job_id)
    device = await db.get(GraphDevice, device_id)
    if device is None or device.job_id != job_id or device.kind != schemas.SHURE_KIND:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Shure receiver not found")

    # Merge into the existing `shure` bag rather than replacing it: a shallow attributes
    # PATCH would clobber model / ip / port / rf_band / channel_count.
    attrs = dict(device.attributes or {})
    shure = dict(attrs.get("shure") or {})
    shure["observed"] = {
        **payload.model_dump(mode="json"),
        "observed_at": datetime.now(UTC).isoformat(),
    }
    attrs["shure"] = shure
    device.attributes = attrs
    await db.commit()
    await db.refresh(device)
    await publish_job_event(job_id, "graph.device.upsert", service.device_payload(device))
    return service.device_payload(device)
