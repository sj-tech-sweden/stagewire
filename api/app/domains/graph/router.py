import json
import logging
import xml.etree.ElementTree as ET
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.versioning import run_versioned_delete, run_versioned_write
from app.domains.audio import base_file_store, dsnake, wwb_store
from app.domains.audio import service as audio_service
from app.domains.audio.console import (
    is_mixer_device,
    is_stagebox,
    network_ports,
)
from app.domains.audio.exports import get_exporter, list_exporters
from app.domains.audio.models import ProductionJob, StockwireRequirementLink
from app.domains.audio.ws import publish_job_event, publish_venue_event
from app.domains.audio.wwb import match_wireless_rows, parse_wwb_show_file
from app.domains.auth.deps import get_current_user, require_admin, viewer_allowed
from app.domains.auth.models import User
from app.domains.connectors.service import refresh_power_connectors
from app.domains.graph import (
    audio_native,
    backfill,
    devices_native,
    dmx_native,
    fixtures_native,
    patching,
    plot_native,
    power_native,
    readers,
    rigging_native,
    schemas,
    scope,
    stockwire_specs,
    topology,
    video_native,
    write_rules,
)
from app.domains.graph.ids import power_id_of
from app.domains.graph.models import ConnectionEdge, GraphDevice, belongs_to, scope_filter
from app.domains.graph.scope import VenueScope
from app.domains.stockwire.client import StockwireClient
from app.domains.stockwire.config import load_integration_config

logger = logging.getLogger(__name__)

# Shure (issue #198): a generic channel PATCH can set these free-form attributes too. When it
# does, the Link's shure.assignment must be re-pushed just like the dedicated /shure endpoints
# do, or a utility keeps writing stale receiver names (AGENTS.md section 11).
_SHURE_PATCH_KEYS = (
    "receiver_id",
    "receiver_channel",
    "shure_name_mode",
    "shure_static_label",
    # Editing a list's default must refresh Link's shure.assignment too (§11).
    "shure_default_name_mode",
)

router = APIRouter(
    prefix="/jobs/{job_id}/graph",
    tags=["graph"],
    dependencies=[Depends(get_current_user), Depends(refresh_power_connectors)],
)

MAX_BATCH = 200
STOCKWIRE_ASSET_ATTRIBUTES = frozenset(
    {
        "stockwire_asset_id",
        "stockwire_asset_code",
        "stockwire_asset_tag",
        "stockwire_asset_serial",
        "stockwire_asset_barcode",
        "stockwire_asset_qr_code",
        "stockwire_asset_rfid",
        "stockwire_asset_description",
    }
)


async def get_stockwire_client(db: AsyncSession = Depends(get_db)) -> StockwireClient:
    cfg = await load_integration_config(db)
    return StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])


def _as_dict(row: GraphDevice | ConnectionEdge) -> dict:
    data = {column.key: getattr(row, column.key) for column in row.__mapper__.column_attrs}
    # Channels are fixed-shape nodes: guarantee the `in`/`out` ports exist even on nodes stored
    # before the `in` port was introduced, so edge validation and traces never reject a channel as
    # a valid endpoint. Purely a read-time view — the ORM row is left untouched.
    if getattr(row, "kind", None) == "channel" and isinstance(data.get("ports"), list):
        data["ports"] = audio_native.normalize_channel_ports(data["ports"])
    return data


async def _require_job(db: AsyncSession, job_id: scope.Ctx) -> None:
    """404 unless the job exists; a ``VenueScope`` checks the venue instead (#267)."""
    if isinstance(job_id, VenueScope):
        await scope.require(db, job_id)
    elif await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")


async def _device(db: AsyncSession, job_id: scope.Ctx, device_id: UUID) -> GraphDevice:
    """A device of the job (or, for a ``VenueScope``, of the venue rig), else 404."""
    device = await db.get(GraphDevice, device_id)
    if device is None or not belongs_to(device, *scope.split(job_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    return device


def _require_physical_asset_target(device: GraphDevice) -> None:
    if not devices_native.is_physical_gear(device):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Stockwire assets can only be linked to physical gear",
        )


async def _edge(db: AsyncSession, job_id: UUID, edge_id: UUID) -> ConnectionEdge:
    edge = await db.get(ConnectionEdge, edge_id)
    if edge is None or edge.job_id != job_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Edge not found")
    return edge


async def _all_edges(db: AsyncSession, job_id: scope.Ctx) -> list[ConnectionEdge]:
    return list(
        (await db.scalars(select(ConnectionEdge).where(scope.where(ConnectionEdge, job_id)))).all()
    )


async def _all_devices(db: AsyncSession, job_id: scope.Ctx) -> list[GraphDevice]:
    return list(
        (
            await db.scalars(
                select(GraphDevice)
                .where(scope.where(GraphDevice, job_id))
                .order_by(GraphDevice.position, GraphDevice.created_at)
            )
        ).all()
    )


async def read_job_graph(db: AsyncSession, job_id: UUID) -> schemas.GraphRead:
    """Read-only projection of a job's device/edge graph.

    Public entry point used by other domains (e.g. the share view) so they don't have to reach
    into this router's private ``_all_devices``/``_all_edges`` helpers.
    """
    return schemas.GraphRead(
        devices=[_device_payload(d) for d in await _all_devices(db, job_id)],
        edges=[schemas.ConnectionEdgeRead.model_validate(e) for e in await _all_edges(db, job_id)],
    )


def _device_payload(device: GraphDevice) -> dict:
    payload = schemas.GraphDeviceRead.model_validate(device).model_dump(mode="json")
    # ``sound_list_id`` / ``video_list_id`` live in the node's ``attributes`` dict, so the ORM
    # object has no top-level column to read them from; copy them across for the frontend.
    payload["sound_list_id"] = device.attributes.get("sound_list_id")
    payload["video_list_id"] = device.attributes.get("video_list_id")
    # Channels are fixed-shape nodes: guarantee the `in`/`out` ports exist even on nodes stored
    # before the `in` port was introduced, so the frontend shows channels as valid endpoints.
    if device.kind == "channel" and isinstance(payload.get("ports"), list):
        payload["ports"] = audio_native.normalize_channel_ports(payload["ports"])
    # Read the same defaults the write path stores, so the client's row matches the server's.
    if device.kind == "channel":
        payload["attributes"] = audio_native.with_channel_defaults(payload.get("attributes"))
    return payload


@router.get("", response_model=schemas.GraphRead)
async def get_graph(job_id: UUID, db: AsyncSession = Depends(get_db)) -> schemas.GraphRead:
    await _require_job(db, job_id)
    return schemas.GraphRead(
        devices=[_device_payload(d) for d in await _all_devices(db, job_id)],
        edges=[schemas.ConnectionEdgeRead.model_validate(e) for e in await _all_edges(db, job_id)],
    )


@router.post("/devices", response_model=schemas.GraphDeviceRead, status_code=201)
async def create_device(
    job_id: UUID, payload: schemas.GraphDeviceCreate, db: AsyncSession = Depends(get_db)
) -> dict:
    await _require_job(db, job_id)
    fields = payload.model_dump()
    if fields["kind"] == "plot_element":
        fields = plot_native.normalize_new(fields)
    device = GraphDevice(job_id=job_id, **fields)
    db.add(device)
    await db.commit()
    await db.refresh(device)
    await publish_job_event(job_id, "graph.device.upsert", _device_payload(device))
    # Return the same projection the realtime event carries. The ORM object has no column for
    # attributes-derived fields (sound_list_id, video_list_id), so validating it directly would
    # hand the client a device whose list ids read as null.
    return _device_payload(device)


@router.post("/devices/batch", response_model=list[schemas.GraphDeviceRead], status_code=201)
async def create_devices_batch(
    job_id: UUID, payload: list[schemas.GraphDeviceCreate], db: AsyncSession = Depends(get_db)
) -> list[dict]:
    await _require_job(db, job_id)
    if len(payload) > MAX_BATCH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"At most {MAX_BATCH} devices")
    devices = []
    for item in payload:
        fields = item.model_dump()
        if fields["kind"] == "plot_element":
            fields = plot_native.normalize_new(fields)
        devices.append(GraphDevice(job_id=job_id, **fields))
    db.add_all(devices)
    await db.commit()
    payloads = []
    for device in devices:
        await db.refresh(device)
        payload = _device_payload(device)
        await publish_job_event(job_id, "graph.device.upsert", payload)
        payloads.append(payload)
    # Same attributes-derived projection as create_device / update_device (see its comment).
    return payloads


@router.patch("/devices/{device_id}", response_model=schemas.GraphDeviceRead)
async def update_device(
    job_id: UUID,
    device_id: UUID,
    payload: schemas.GraphDeviceUpdate,
    db: AsyncSession = Depends(get_db),
) -> GraphDevice:
    device = await _device(db, job_id, device_id)
    data = dmx_native.translate_patch(
        device,
        video_native.translate_patch(
            device, payload.model_dump(exclude={"expected_revision"}, exclude_unset=True)
        ),
    )
    if "stockwire_device_id" in data or STOCKWIRE_ASSET_ATTRIBUTES.intersection(
        (data.get("attributes") or {}).keys()
    ):
        _require_physical_asset_target(device)

    # a channel made native stereo (or back) takes the socket after each of its sockets too (its
    # R, ``patching.strip_width``): that socket may be another strip's, so the write is checked
    # like any patch (409 ``socket_in_use``) rather than double-booking it
    widens = device.kind == audio_native.CHANNEL and bool(
        {"stereo", "stereo_channel"} & set((data.get("attributes") or {}).keys())
    )

    async def apply() -> GraphDevice:
        before = await patching.snapshot(db, job_id) if widens else set()
        for key, value in write_rules.merged_attributes(device, data).items():
            setattr(device, key, value)
        await db.flush()  # the version check fails here, before the legacy row is touched
        if widens:
            await patching.guard(db, job_id, before, {str(device.id)})
        await dmx_native.after_patch(db, device, data)
        await power_native.after_patch(db, job_id, device, data)
        await fixtures_native.after_patch(db, job_id, device, data)
        await plot_native.after_patch(db, job_id, device, data)
        await audio_native.after_patch(db, device, data)
        await devices_native.after_patch(device, data)
        needs_sync = await write_rules.announce_device_patch(db, job_id, device, data) or (
            # a channel's number and an output's order are on its edges: redraw them
            device.kind in audio_native.KINDS and not device.legacy_ref
        )
        await db.commit()
        if needs_sync:
            await backfill.backfill_job(db, job_id)
        # A generic PATCH can carry the Shure channel attributes; re-push the assignment so a
        # Link serving this job does not keep the old receiver binding / CHAN_NAME mode.
        if any(key in (data.get("attributes") or {}) for key in _SHURE_PATCH_KEYS):
            from app.domains.sync import ws as sync_ws

            try:
                await sync_ws.broadcast_shure_assignments(db, job_id)
            except Exception:  # noqa: BLE001 - realtime is best-effort, never fail the edit
                logger.warning("could not re-push shure.assignment for job %s", job_id)
        await db.refresh(device)
        return device

    device = await run_versioned_write(
        db,
        device,
        payload.expected_revision,
        schemas.GraphDeviceRead,
        apply,
        lambda: db.get(GraphDevice, device_id),
    )
    await publish_job_event(job_id, "graph.device.upsert", _device_payload(device))
    return _device_payload(device)


@router.post("/devices/{device_id}/bind-asset", response_model=schemas.GraphDeviceRead)
async def bind_stockwire_asset(
    job_id: UUID,
    device_id: UUID,
    payload: schemas.AssetBind,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await bind_asset_for_job(db, job_id, device_id, payload, payload.expected_revision)


@router.delete("/devices/{device_id}/asset-binding", response_model=schemas.GraphDeviceRead)
async def unbind_stockwire_asset(
    job_id: UUID,
    device_id: UUID,
    expected_revision: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await unbind_asset_for_job(db, job_id, device_id, expected_revision)


async def bind_asset_for_job(
    db: AsyncSession,
    job_id: UUID,
    device_id: UUID,
    payload: schemas.AssetBind,
    expected_revision: int,
) -> dict:
    """Bind a physical Stockwire asset and publish the updated device to job subscribers."""
    device = await _device(db, job_id, device_id)
    _require_physical_asset_target(device)
    resolved = None
    cfg = await load_integration_config(db)
    if cfg.get("enabled"):
        client = StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])
        resolved = await client.resolve_asset(payload.asset_id or payload.code)
    if (
        payload.asset_id
        and device.stockwire_product_id
        and resolved
        and resolved.get("product_id") is not None
        and str(resolved["product_id"]) != str(device.stockwire_product_id)
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Selected Stockwire asset does not belong to the linked product",
        )

    attrs = dict(device.attributes or {})
    # Older bindings stored the canonical ID (or an unresolved scan code) in attributes.
    # Remove that duplicate when rewriting so the top-level field is the only current ID.
    attrs.pop("stockwire_asset_id", None)
    attrs["stockwire_asset_code"] = payload.code
    attrs["stockwire_asset_tag"] = (resolved or {}).get("asset_tag") or payload.tag
    attrs["stockwire_asset_serial"] = (resolved or {}).get("serial_number") or payload.serial
    attrs["stockwire_asset_barcode"] = (resolved or {}).get("barcode") or payload.barcode
    attrs["stockwire_asset_qr_code"] = (resolved or {}).get("qr_code") or payload.qr_code
    attrs["stockwire_asset_rfid"] = (resolved or {}).get("rfid") or payload.rfid
    attrs["stockwire_asset_description"] = (resolved or {}).get(
        "description"
    ) or payload.description

    async def apply() -> GraphDevice:
        device.attributes = attrs
        # This is the single canonical inventory ID used by catalog/case integrations. Keep raw
        # scans in stockwire_asset_code instead of putting an unverified code in this field.
        device.stockwire_device_id = (
            str(resolved["asset_id"]) if resolved and resolved.get("asset_id") else payload.asset_id
        )
        await db.commit()
        await db.refresh(device)
        return device

    device = await run_versioned_write(
        db,
        device,
        expected_revision,
        schemas.GraphDeviceRead,
        apply,
        lambda: db.get(GraphDevice, device_id),
    )
    await publish_job_event(job_id, "graph.device.upsert", _device_payload(device))
    return _device_payload(device)


async def unbind_asset_for_job(
    db: AsyncSession, job_id: UUID, device_id: UUID, expected_revision: int
) -> dict:
    """Clear a device's local Stockwire asset link and publish the updated device."""
    device = await _device(db, job_id, device_id)
    _require_physical_asset_target(device)
    attrs = dict(device.attributes or {})
    for key in (
        "stockwire_asset_id",
        "stockwire_asset_code",
        "stockwire_asset_tag",
        "stockwire_asset_serial",
        "stockwire_asset_barcode",
        "stockwire_asset_qr_code",
        "stockwire_asset_rfid",
        "stockwire_asset_description",
    ):
        attrs[key] = None

    async def apply() -> GraphDevice:
        device.attributes = attrs
        device.stockwire_device_id = None
        await db.commit()
        await db.refresh(device)
        return device

    device = await run_versioned_write(
        db,
        device,
        expected_revision,
        schemas.GraphDeviceRead,
        apply,
        lambda: db.get(GraphDevice, device_id),
    )
    await publish_job_event(job_id, "graph.device.upsert", _device_payload(device))
    return _device_payload(device)


# What happens to a plot item's channels when the item is deleted (issue #323): the dialog asks,
# and the answer comes as ``?channels=``. ``keep`` (the default, and what every older client
# gets) unlinks them: they stay in the list with their names and patch. ``delete`` removes them in
# the same request, so the whole delete is one undo step.
ChannelsOnDelete = Literal["keep", "delete"]


async def _delete_element_channels(
    db: AsyncSession, element: GraphDevice, job_id: UUID | None, venue_id: UUID | None
) -> tuple[list[str], list[str], list[dict]]:
    """Delete the channels a plot element owns: (node ids, edges, other nodes changed).

    A channel whose stereo partner the element does not own (Phase 1 lets a user link one leg of
    a pair) first releases that partner, like the channel list's own delete does
    (``console_service.release_partner``): the leg that stays becomes a plain mono channel instead
    of pointing at a deleted one. The partner's new state is in the returned payloads.
    """
    from app.domains.audio import console_service

    nodes: list[str] = []
    edges: list[str] = []
    touched: list[dict] = []
    owned = set(plot_native.channel_links(element.attributes))
    for channel_id in owned:
        try:
            ident = UUID(channel_id)
        except ValueError:
            continue
        node = await audio_native.find_node(db, audio_native.CHANNEL, ident, job_id, venue_id)
        if node is None:
            continue
        partner_id = str((node.attributes or {}).get("stereo_partner_id") or "")
        if partner_id and partner_id not in owned:
            partner = await console_service.release_partner(db, ident)
            if partner is not None:
                touched.extend(audio_native.element_payloads([partner]))
        removed = await audio_native.delete_node_tree(db, node)
        nodes.extend(removed[0])
        edges.extend(removed[1])
        # the element itself is going too: only *other* elements need an update
        touched.extend(p for p in removed.elements if p["id"] != str(element.id))
    return nodes, edges, touched


@router.delete("/devices/{device_id}", status_code=204)
async def delete_device(
    job_id: UUID,
    device_id: UUID,
    expected_revision: int = Query(ge=1),
    channels: ChannelsOnDelete = Query(default="keep"),
    db: AsyncSession = Depends(get_db),
) -> None:
    device = await _device(db, job_id, device_id)
    touching = [
        e for e in await _all_edges(db, job_id) if device_id in (e.src_device_id, e.dst_device_id)
    ]
    removed_edges = [str(e.id) for e in touching]
    removed_nodes: list[str] = []
    # plot elements that lose a channel link because the channel (or its list) goes away
    unlinked: list[dict] = []

    async def remove() -> None:
        for edge in touching:
            await db.delete(edge)
        if power_id_of(device) is not None:
            # the engine's rules (nothing fed from it, nothing plugged in); a device keeps living
            await power_native.check_deletable(db, job_id, power_id_of(device))
        if audio_native.is_native(device) and device.kind == audio_native.LIST:
            # a list takes its channels and outputs with it
            children = await audio_native.delete_children(db, device)
            child_nodes, child_edges = children
            removed_nodes.extend(child_nodes)
            removed_edges.extend(child_edges)
            unlinked.extend(children.elements)
        if audio_native.is_native(device) and device.kind == audio_native.CHANNEL:
            elements = await plot_native.unlink_channels(
                db, job_id, [audio_native.public_id(device)]
            )
            await db.flush()
            unlinked.extend(audio_native.element_payloads(elements))
        if device.kind == "plot_element" and channels == "delete":
            gone_nodes, gone_edges, touched = await _delete_element_channels(
                db, device, job_id, None
            )
            removed_nodes.extend(gone_nodes)
            removed_edges.extend(gone_edges)
            unlinked.extend(touched)
        if device.kind == "rigging_point":
            await rigging_native.clear_references(db, device)
        if device.kind in video_native.VIDEO_KINDS:
            child_nodes, child_edges = await video_native.clear_references(db, device)
            removed_nodes.extend(child_nodes)
            removed_edges.extend(child_edges)
        await db.delete(device)
        await db.flush()
        await dmx_native.drop_node(db, job_id, device_id)
        if power_id_of(device) is not None:
            await power_native.rebuild_feeds(db, job_id)
        try:
            await write_rules.check_device_delete(db, job_id, device)
        except HTTPException:
            await db.rollback()
            raise
        await db.commit()

    await run_versioned_delete(
        db,
        device,
        expected_revision,
        schemas.GraphDeviceRead,
        remove,
        lambda: db.get(GraphDevice, device_id),
    )
    for child_id in removed_nodes:
        await publish_job_event(job_id, "graph.device.delete", {"id": child_id, "edge_ids": []})
    await publish_job_event(
        job_id, "graph.device.delete", {"id": str(device_id), "edge_ids": removed_edges}
    )
    for payload in unlinked:
        await publish_job_event(job_id, "graph.device.upsert", payload)


async def _dsnake_limits(
    db: AsyncSession, job_id: scope.Ctx, devices: list[GraphDevice]
) -> dict[str, tuple[int, int, str]]:
    """Each console's dSnake input/output limit: its own profile's, else the A&H default 40/20.

    A console is tied to its channel list by ``attributes.sound_list_id``; that list's stored mixer
    profile carries ``expansion_ports`` (see ``audio/console.py``).
    """
    from app.domains.audio import console_service

    mixers = [d for d in devices if dsnake.is_mixer(d)]
    if not mixers:
        return {}
    rows = {str(r.id): r for r in await audio_service.list_channel_lists(db, job_id)}
    limits: dict[str, tuple[int, int, str]] = {}
    for mixer in mixers:
        row = rows.get(str((mixer.attributes or {}).get("sound_list_id") or ""))
        profile = console_service.profile_of(row) if row is not None else None
        limits[str(mixer.id)] = dsnake.limits_for(profile.expansion_ports if profile else None)
    return limits


@router.get("/dsnake")
async def get_dsnake(job_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """The job's dSnake chains with each box's slice of the stream, and every problem found.

    ``chains``: per console dSnake port, the boxes in chain order with ``in_range`` / ``out_range``
    (1-based dSnake channels) and the personal monitors on it. ``issues``: ``error`` (invalid
    topology) and ``warning`` (capacity, cable length) entries. ``limits`` says which limit each
    console was checked against and where it came from. Read-only; the UI re-reads it on graph
    events.
    """
    await _require_job(db, job_id)
    devices = await _all_devices(db, job_id)
    edges = await _all_edges(db, job_id)
    limits = await _dsnake_limits(db, job_id, devices)
    chains = dsnake.resolve_chains(devices, edges)
    return {
        "chains": [c.as_dict() for c in chains],
        "issues": [i.as_dict() for i in dsnake.validate(devices, edges, limits)],
        "limits": {
            device_id: {"max_in": lim[0], "max_out": lim[1], "source": lim[2]}
            for device_id, lim in limits.items()
        },
        "cable_warn_m": dsnake.CABLE_WARN_METERS,
    }


@router.post("/dsnake/refresh-from-stockwire")
async def refresh_dsnake_from_stockwire(
    job_id: UUID,
    db: AsyncSession = Depends(get_db),
    client: StockwireClient = Depends(get_stockwire_client),
) -> dict:
    """Fill dSnake capabilities (port role, longest cable) from each device's Stockwire product.

    For every device on the job that came from a catalog product, re-read the product's digital
    links and set ``role`` / ``max_cable_m`` on the matching ports (same direction, connector and
    interface name). **Only blanks are filled**: a role or limit someone set by hand is never
    overwritten, and no port is added, removed or renamed. Devices whose product cannot be read are
    skipped and reported, so one unreachable product does not fail the rest.
    """
    from app.domains.audio.device_specs import product_io_specs

    await _require_job(db, job_id)
    devices = [d for d in await _all_devices(db, job_id) if d.stockwire_product_id]
    if not devices:
        return {"updated": [], "skipped": [], "unchanged": 0}
    updated: list[str] = []
    skipped: list[dict] = []
    unchanged = 0
    for device in devices:
        try:
            product = await client.get_product(device.stockwire_product_id)
        except Exception as exc:  # noqa: BLE001 - one unreachable product must not stop the rest
            skipped.append({"device_id": str(device.id), "reason": type(exc).__name__})
            continue
        groups = product_io_specs(product)["connector_groups"]
        ports = [dict(p) for p in (device.ports or [])]
        changed = False
        for group in groups:
            for port in ports:
                if (
                    port.get("direction") == group["direction"]
                    and (port.get("connector") or "") == str(group["connector"]).lower()
                    and (port.get("label") or "") == (group.get("name") or "")
                ):
                    for key in ("role", "max_cable_m"):
                        if group.get(key) is not None and port.get(key) is None:
                            port[key] = group[key]
                            changed = True
        if changed:
            device.ports = ports
            await db.flush()
            updated.append(str(device.id))
        else:
            unchanged += 1
    await db.commit()
    for device_id in updated:
        row = next(d for d in devices if str(d.id) == device_id)
        await db.refresh(row)
        await scope.publish(
            job_id,
            "graph.device.upsert",
            schemas.GraphDeviceRead.model_validate(row).model_dump(mode="json"),
        )
    return {"updated": updated, "skipped": skipped, "unchanged": unchanged}


def _check_cable_length(attributes: dict | None) -> None:
    """A typed cable length must be a number of metres (or null to clear it): 422 otherwise."""
    if not attributes or attributes.get("length_m") is None:
        return
    raw = attributes["length_m"]
    if (
        isinstance(raw, bool)
        or not isinstance(raw, (int, float))
        or not 0 <= raw <= dsnake.CABLE_MAX_METERS
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"length_m must be a number of metres between 0 and {dsnake.CABLE_MAX_METERS:g}",
        )


def _block_on_dsnake_errors(
    devices: list[GraphDevice],
    existing: list[ConnectionEdge],
    candidate: dict,
    limits: dict[str, tuple[int, int, str]],
) -> None:
    """Refuse a cable that would break the dSnake topology (warnings never block).

    "Connect anyway" does not override these: a loop, a second cable on a point-to-point port, a
    switch in the path or an impossible role pairing is not a judgement call.
    """
    errors = [
        i
        for i in dsnake.new_edge_issues(devices, [_as_dict(e) for e in existing], candidate, limits)
        if i.severity == "error"
    ]
    if errors:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "invalid_connection",
                "issues": [
                    {
                        "code": i.code,
                        "message": i.message,
                        "edge_id": i.edge_id,
                        "device_id": i.device_id,
                    }
                    for i in errors
                ],
            },
        )


@router.post("/edges", response_model=schemas.ConnectionEdgeRead, status_code=201)
async def create_edge(
    job_id: UUID,
    payload: schemas.ConnectionEdgeCreate,
    force: bool = Query(default=False),
    move: bool = Query(default=False, description="Free an occupied socket instead of a 409"),
    db: AsyncSession = Depends(get_db),
) -> ConnectionEdge:
    src = await _device(db, job_id, payload.src_device_id)
    dst = await _device(db, job_id, payload.dst_device_id)
    existing = await _all_edges(db, job_id)
    patched = payload.signal in patching.PATCH_SIGNALS
    before = await patching.snapshot(db, job_id) if patched else set()
    link_attrs: dict | None = None
    if payload.signal == "link":
        link_attrs = await write_rules.apply_link_edge(db, src, dst, payload.dst_port)
        for old in existing:
            if (old.attributes or {}).get("legacy_ref") == link_attrs["legacy_ref"]:
                await db.delete(old)
        existing = [
            e
            for e in existing
            if (e.attributes or {}).get("legacy_ref") != link_attrs["legacy_ref"]
        ]
    if topology.would_create_cycle(
        [_as_dict(e) for e in existing if e.signal == payload.signal],
        str(src.id),
        str(dst.id),
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Connection would form a loop")
    issues = topology.validate_edge(
        payload.model_dump(mode="json"),
        _as_dict(src),
        _as_dict(dst),
        [_as_dict(e) for e in existing],
    )
    issues = await _socket_issues_to_guard(
        db, job_id, issues, payload, before, patched=patched, move=move
    )
    if issues and (not force or topology.blocks_forced(issues)):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "invalid_connection",
                "issues": [schemas.IssueRead(**vars(i)).model_dump() for i in issues],
            },
        )
    if payload.signal in ("data", "audio"):
        devices = await _all_devices(db, job_id)
        _block_on_dsnake_errors(
            devices,
            existing,
            {**payload.model_dump(mode="json"), "attributes": payload.attributes},
            await _dsnake_limits(db, job_id, devices),
        )
    edge = ConnectionEdge(job_id=job_id, **payload.model_dump())
    if link_attrs:
        edge.attributes = {**(edge.attributes or {}), **link_attrs}
    db.add(edge)
    freed: set[str] = set()
    if patched:
        # the same socket rule as every other patch (#263): a chain hop or a soft patch on the
        # socket counts too, not only other hand-made cables (``validate_edge`` sees only those)
        await db.flush()
        freed = await patching.guard(db, job_id, before, {str(edge.id)}, move=move)
    await db.commit()
    await db.refresh(edge)
    await publish_job_event(
        job_id,
        "graph.edge.upsert",
        schemas.ConnectionEdgeRead.model_validate(edge).model_dump(mode="json"),
    )
    if freed:
        await backfill.backfill_job(db, job_id)
        await patching.publish(db, job_id, freed)
    return edge


@router.post("/patch", response_model=schemas.PatchResult)
async def create_patch(
    job_id: UUID, payload: schemas.PatchRequest, db: AsyncSession = Depends(get_db)
) -> schemas.PatchResult:
    """Patch an output socket to an input socket: the one write path for every surface (#263).

    With an ``owner`` the hop is written into that channel's or bus's chain (the sync draws the
    edge; a hop into the console's domain becomes the strip's soft patch). Without one it is a
    plain cable. An occupied socket answers 409 ``{code: "socket_in_use", message, sockets}``;
    the same request with ``move: true`` frees it and patches.
    """
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    owner = (payload.owner.kind, payload.owner.id) if payload.owner else None
    if owner is not None and payload.signal != "audio":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Video chains are patched in the video editor; without an owner this is a cable",
        )
    node, edge, freed = await patching.patch(
        db,
        job_id,
        patching.End(str(payload.src.device_id), payload.src.port_id, payload.src.socket),
        patching.End(str(payload.dst.device_id), payload.dst.port_id, payload.dst.socket),
        signal=payload.signal,
        owner=owner,
        move=payload.move,
        connector=payload.connector,
        patch_label=payload.patch_label,
    )
    if edge is not None:
        await db.flush()
        await _block_on_hard_issues(db, job_id, edge)
    await db.commit()
    await backfill.backfill_job(db, job_id)
    if edge is not None:
        await db.refresh(edge)
        await publish_job_event(
            job_id,
            "graph.edge.upsert",
            schemas.ConnectionEdgeRead.model_validate(edge).model_dump(mode="json"),
        )
    await patching.publish(db, job_id, freed | ({str(node.id)} if node is not None else set()))
    return schemas.PatchResult(
        owner=payload.owner,
        edge_id=edge.id if edge is not None else None,
        moved=sorted(i for i in freed if not i.startswith("edge:")),
    )


async def _socket_issues_to_guard(
    db: AsyncSession,
    ctx: Any,
    issues: list,
    payload: schemas.ConnectionEdgeCreate,
    before: set[tuple],
    *,
    patched: bool,
    move: bool,
) -> list:
    """Let the socket rule answer a cable onto a taken socket (job and venue alike).

    ``validate_edge`` sees the edge already on a socket (a hand-made cable, or the cable derived
    from a chain hop) and calls it a hard ``socket_in_use`` 422, which the web cannot turn into
    "move it here?". ``patching.guard`` checks the same socket against every holder:

    - with ``move`` it frees the holder after this check, so the socket / port findings go to it;
    - without, a real conflict becomes the guard's structured 409 here (the cable is tried and
      taken back). What the guard allows, an exact duplicate of a cable from the same source,
      keeps the cable check's 422.
    """
    if not patched:
        return issues
    if move:
        return [i for i in issues if i.code not in ("socket_in_use", "port_in_use")]
    if any(i.code == "socket_in_use" for i in issues):
        trial = ConnectionEdge(**scope.row_scope(ctx), **payload.model_dump())
        db.add(trial)
        await db.flush()
        try:
            await patching.guard(db, ctx, before, {str(trial.id)})
        finally:
            await db.delete(trial)
            await db.flush()
    return issues


async def _block_on_hard_issues(db: AsyncSession, job_id: UUID, edge: ConnectionEdge) -> None:
    """A plain cable still obeys the cable rules (direction, connector, a loop): 422 as before.

    The socket rule is already checked by ``patching``; ``validate_edge``'s own socket check
    would also refuse the duplicates a ``move`` just freed, so it is left out here.
    """
    src = await _device(db, job_id, edge.src_device_id)
    dst = await _device(db, job_id, edge.dst_device_id)
    others = [e for e in await _all_edges(db, job_id) if e.id != edge.id]
    if topology.would_create_cycle(
        [_as_dict(e) for e in others if e.signal == edge.signal], str(src.id), str(dst.id)
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Connection would form a loop")
    issues = [
        i
        for i in topology.validate_edge(
            _as_dict(edge), _as_dict(src), _as_dict(dst), [_as_dict(e) for e in others]
        )
        if i.code not in ("socket_in_use", "port_in_use")
    ]
    if issues:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "invalid_connection",
                "issues": [schemas.IssueRead(**vars(i)).model_dump() for i in issues],
            },
        )


@router.delete("/patch")
async def delete_patch(
    job_id: UUID,
    device_id: UUID,
    port_id: str,
    socket: int | None = Query(default=None, ge=1),
    owner_id: UUID | None = Query(
        default=None, description="Only this channel / bus / video node lets go (a split input)"
    ),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Free one socket: whatever holds it (a chain hop, a soft patch, a cable) lets go.

    With ``owner_id`` only that owner's hold is freed, so removing one strip's connection from a
    split input leaves the other strips patched.
    """
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    changed = await patching.unpatch(
        db,
        job_id,
        (str(device_id), port_id, socket or 1),
        str(owner_id) if owner_id is not None else None,
    )
    await db.commit()
    if changed:
        await backfill.backfill_job(db, job_id)
        await patching.publish(db, job_id, changed)
    return {"freed": sorted(i for i in changed if not i.startswith("edge:"))}


@router.get("/sockets")
async def list_sockets(
    job_id: UUID,
    device_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Each audio/video socket of the job's gear (or of one device) and who uses it.

    The occupants are the same the patch check uses, so a picker built on this never offers a
    socket the write would then refuse without saying who holds it.
    """
    occupancy = await patching.load(db, job_id)
    rows: list[dict] = []
    for node in occupancy.nodes.values():
        if device_id is not None and node.id != device_id:
            continue
        if node.kind not in devices_native.NON_GEAR_KINDS:
            rows.extend(patching.socket_rows(occupancy, node))
    return rows


class NetworkJoinBody(BaseModel):
    """Put two Dante / network devices on a shared Dante network (Phase D convenience).

    If ``network_device_id`` is given (an existing switch), both endpoints are wired to it with
    ``data`` edges. Otherwise a ``network`` switch node with in/out Dante ports is auto-inserted
    and both endpoints are linked through it.
    """

    a_device_id: UUID
    b_device_id: UUID
    network_device_id: UUID | None = None
    name: str | None = None


def _pick_network_port(
    device: Any, side: str | None, prefer: str | None = None, role: str | None = None
) -> str | None:
    """First network-connector port on ``device`` usable as ``side`` ('in'/'out').

    When ``prefer`` names a connector (e.g. ``dsnake``) we pick a matching port of that side
    first, so a dSnake stagebox links to the console's dSnake interface rather than a Dante one
    it also happens to carry. Falls back to the first side port, then the first network port.
    """
    ports = network_ports(device)
    if not ports:
        return None
    side_ports = [p for p in ports if not side or p.get("direction") == side]
    if role:
        # an explicit dSnake role wins over order: a stagebox links by its uplink and a box is
        # chained behind a parent's downlink, whichever way the ports happen to be listed
        with_role = [p for p in side_ports if p.get("role") == role]
        if with_role:
            side_ports = with_role
    if prefer:
        pref = prefer.lower()
        hit = next(
            (p.get("id") for p in side_ports if (p.get("connector") or "").lower() == pref),
            None,
        )
        if hit:
            return hit
    return side_ports[0].get("id") if side_ports else ports[0].get("id")


def _port_connector(device: Any, port_id: str | None) -> str | None:
    """The connector of ``port_id`` on ``device``, lower-cased, or None when unknown."""
    if not port_id:
        return None
    port = next((p for p in network_ports(device) if p.get("id") == port_id), None)
    return (port.get("connector") or "").lower() if port else None


@router.post("/network-join", status_code=201)
async def join_network(
    job_id: UUID,
    body: NetworkJoinBody,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Phase D convenience: link two Dante/network devices through a (new or existing) switch."""
    a = await _device(db, job_id, body.a_device_id)
    b = await _device(db, job_id, body.b_device_id)
    if not network_ports(a) or not network_ports(b):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Both devices must carry a Dante / network connector",
        )
    created_device = None
    if body.network_device_id is not None:
        net = await _device(db, job_id, body.network_device_id)
    else:
        connector = (network_ports(a)[0].get("connector") or "dante").lower()
        net = GraphDevice(
            job_id=job_id,
            domain="audio",
            kind="network",
            name=body.name or "Dante switch",
            attributes={"device_type": "network"},
            ports=[
                {"id": "net-in", "direction": "in", "signal": "data", "connector": connector},
                {"id": "net-out", "direction": "out", "signal": "data", "connector": connector},
            ],
        )
        db.add(net)
        await db.flush()
        created_device = _device_payload(net)
    existing = list(await _all_edges(db, job_id))
    new_edges: list[dict] = []
    for src, dst in ((a, net), (net, b)):
        src_port = _pick_network_port(src, "out") or _pick_network_port(src, None)
        dst_port = _pick_network_port(dst, "in") or _pick_network_port(dst, None)
        if not src_port or not dst_port:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "A device has no usable Dante / network port",
            )
        edge_dict = {
            "signal": "data",
            "src_device_id": src.id,
            "src_port": src_port,
            "dst_device_id": dst.id,
            "dst_port": dst_port,
            "channels": 1,
        }
        if topology.would_create_cycle(
            [_as_dict(e) for e in existing if getattr(e, "signal", None) == "data"],
            str(src.id),
            str(dst.id),
        ):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Connection would form a loop"
            )
        issues = topology.validate_edge(
            edge_dict,
            _as_dict(src),
            _as_dict(dst),
            [_as_dict(e) for e in existing],
        )
        # A `signal_mismatch` here only means the endpoint's network port was stored with the legacy
        # `audio` signal (pre-normalisation) — the join explicitly builds a `data` edge over a
        # network connector, so that stale signal is exactly what this endpoint migrates away from.
        # Real shape errors (missing/unknown port, wrong direction, incompatible connector)
        # still block.
        blocking = [i for i in issues if i.code != "signal_mismatch"]
        if blocking:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "code": "invalid_connection",
                    "issues": [schemas.IssueRead(**vars(i)).model_dump() for i in blocking],
                },
            )
        edge = ConnectionEdge(job_id=job_id, **edge_dict)
        db.add(edge)
        await db.flush()
        new_edges.append(schemas.ConnectionEdgeRead.model_validate(edge).model_dump(mode="json"))
        existing.append(edge)
    await db.commit()
    for edge_d in new_edges:
        await publish_job_event(job_id, "graph.edge.upsert", edge_d)
    if created_device is not None:
        await publish_job_event(job_id, "graph.device.upsert", created_device)
    return {"device": created_device, "edges": new_edges}


class ConnectStageboxBody(BaseModel):
    """Link a stagebox into the console, or into another stagebox, over a Dante / network connector.

    The default target is the job's mixer/console (the original quick-connect). Pass ``target_id``
    to link the stagebox into a different stagebox instead — e.g. an AR84 into an AR2412's dSnake
    expansion port (a digital-transport cascade). ``stagebox_port`` is an output network port on the
    stagebox; ``target_port`` (or the deprecated alias ``console_port``) is an input network port on
    the destination. Omit the ports to let the server auto-pick a compatible pair.
    """

    stagebox_id: UUID
    stagebox_port: str | None = None
    target_id: UUID | None = None
    target_port: str | None = None
    console_port: str | None = None  # deprecated alias for target_port

    @model_validator(mode="after")
    def _fold_console_port(self) -> "ConnectStageboxBody":
        # Keep ``console_port`` working for older clients: it only applies when the console is the
        # target, so fold it into target_port unless an explicit target_port was given.
        if self.target_port is None and self.console_port is not None:
            self.target_port = self.console_port
        return self


@router.post("/connect-stagebox", status_code=201)
async def connect_stagebox(
    job_id: UUID,
    body: ConnectStageboxBody,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Phase D/E follow-up: one click to wire a stagebox into the console, or into another
    stagebox, over dSnake/Dante (a digital-transport cascade)."""
    stagebox = await _device(db, job_id, body.stagebox_id)
    if not is_stagebox(stagebox):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The source must be a stagebox")
    if not network_ports(stagebox):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The stagebox must carry a Dante / network connector",
        )
    devices = await _all_devices(db, job_id)
    # Destination: another stagebox when target_id is given, otherwise the console/mixer (default).
    if body.target_id is not None:
        target = next((d for d in devices if str(d.id) == str(body.target_id)), None)
        if target is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Target device not found")
        if not (is_stagebox(target) or is_mixer_device(target)):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The target must be a stagebox or the console/mixer",
            )
        if not network_ports(target):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The target must carry a Dante / network connector",
            )
    else:
        target = next((d for d in devices if is_mixer_device(d)), None)
        if target is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "No console/mixer device to connect to"
            )
        if not network_ports(target):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The console has no Dante / network connector — add one (e.g. dSnake) first",
            )
    # An explicit stagebox port (a network output) wins; otherwise auto-pick a network out.
    if body.stagebox_port:
        sport = next(
            (p for p in network_ports(stagebox) if p.get("id") == body.stagebox_port), None
        )
        if sport is None or sport.get("direction") not in ("out", "both"):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "stagebox_port must name an output network port on the stagebox",
            )
        src_port = sport.get("id")
    else:
        src_port = _pick_network_port(stagebox, "out", role="uplink") or _pick_network_port(
            stagebox, None
        )
    # Destination: an explicit target port (a network input) wins, else prefer a target port whose
    # connector matches the stagebox's (dSnake stagebox -> dSnake target port, not a Dante one it
    # also carries), so a compatible link is chosen automatically.
    target_net = network_ports(target)
    if body.target_port:
        dport = next((p for p in target_net if p.get("id") == body.target_port), None)
        if dport is None or dport.get("direction") not in ("in", "both"):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "target_port must name an input network port on the target",
            )
        dst_port = dport.get("id")
    else:
        dst_port = _pick_network_port(
            target, "in", prefer=_port_connector(stagebox, src_port), role="downlink"
        ) or (_pick_network_port(target, None))
    edge_dict = {
        "signal": "data",
        "src_device_id": stagebox.id,
        "src_port": src_port,
        "dst_device_id": target.id,
        "dst_port": dst_port,
        "channels": 1,
    }
    existing = list(await _all_edges(db, job_id))
    if topology.would_create_cycle(
        [_as_dict(e) for e in existing if getattr(e, "signal", None) == "data"],
        str(stagebox.id),
        str(target.id),
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Connection would form a loop")
    issues = topology.validate_edge(
        edge_dict, _as_dict(stagebox), _as_dict(target), [_as_dict(e) for e in existing]
    )
    blocking = [i for i in issues if i.code != "signal_mismatch"]
    if blocking:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "invalid_connection",
                "issues": [schemas.IssueRead(**vars(i)).model_dump() for i in blocking],
            },
        )
    _block_on_dsnake_errors(
        devices,
        existing,
        {**edge_dict, "src_device_id": str(stagebox.id), "dst_device_id": str(target.id)},
        await _dsnake_limits(db, job_id, devices),
    )
    edge = ConnectionEdge(**scope.row_scope(job_id), **edge_dict)
    db.add(edge)
    await db.commit()
    await db.refresh(edge)
    payload = schemas.ConnectionEdgeRead.model_validate(edge).model_dump(mode="json")
    await scope.publish(job_id, "graph.edge.upsert", payload)
    return {"edge": payload}


@router.patch("/edges/{edge_id}", response_model=schemas.ConnectionEdgeRead)
async def update_edge(
    job_id: UUID,
    edge_id: UUID,
    payload: schemas.ConnectionEdgeUpdate,
    db: AsyncSession = Depends(get_db),
) -> ConnectionEdge:
    edge = await _edge(db, job_id, edge_id)
    data = payload.model_dump(exclude={"expected_revision"}, exclude_unset=True)
    _check_cable_length(data.get("attributes"))

    async def apply() -> ConnectionEdge:
        protect = write_rules.edge_needs_protection(edge, data)
        for key, value in write_rules.merged_attributes(edge, data).items():
            setattr(edge, key, value)
        if protect:
            edge.graph_edited = True
        await db.flush()
        needs_sync = await write_rules.apply_edge_patch(db, job_id, edge, data)
        await db.commit()
        if needs_sync:
            await backfill.backfill_job(db, job_id)
        await db.refresh(edge)
        return edge

    edge = await run_versioned_write(
        db,
        edge,
        payload.expected_revision,
        schemas.ConnectionEdgeRead,
        apply,
        lambda: db.get(ConnectionEdge, edge_id),
    )
    await publish_job_event(
        job_id,
        "graph.edge.upsert",
        schemas.ConnectionEdgeRead.model_validate(edge).model_dump(mode="json"),
    )
    return edge


@router.delete("/edges/{edge_id}", status_code=204)
async def delete_edge(
    job_id: UUID,
    edge_id: UUID,
    expected_revision: int = Query(ge=1),
    db: AsyncSession = Depends(get_db),
) -> None:
    edge = await _edge(db, job_id, edge_id)

    async def remove() -> None:
        await db.delete(edge)
        await db.flush()
        needs_sync = await write_rules.apply_edge_delete(db, job_id, edge)
        await db.commit()
        if needs_sync:
            await backfill.backfill_job(db, job_id)

    await run_versioned_delete(
        db,
        edge,
        expected_revision,
        schemas.ConnectionEdgeRead,
        remove,
        lambda: db.get(ConnectionEdge, edge_id),
    )
    await publish_job_event(job_id, "graph.edge.delete", {"id": str(edge_id)})


@router.get("/devices/{device_id}/trace", response_model=schemas.TraceRead)
async def trace_device(
    job_id: UUID,
    device_id: UUID,
    direction: str = Query(pattern="^(upstream|downstream)$"),
    signal: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> schemas.TraceRead:
    await _device(db, job_id, device_id)
    edges = await _all_edges(db, job_id)
    devices = {str(d.id): _as_dict(d) for d in await _all_devices(db, job_id)}
    result = topology.trace([_as_dict(e) for e in edges], str(device_id), direction, signal=signal)
    by_id = {str(e.id): e for e in edges}
    issues = [
        i
        for hop in result.hops
        for i in topology.validate_edge(
            _as_dict(by_id[str(hop.edge["id"])]),
            devices.get(str(hop.edge["src_device_id"])),
            devices.get(str(hop.edge["dst_device_id"])),
            [_as_dict(e) for e in edges],
        )
    ]
    return schemas.TraceRead(
        root=result.root,
        direction=direction,
        truncated=result.truncated,
        hops=[
            schemas.HopRead(
                depth=h.depth,
                device_id=h.device_id,
                edge=schemas.ConnectionEdgeRead.model_validate(by_id[str(h.edge["id"])]),
            )
            for h in result.hops
        ],
        issues=[schemas.IssueRead(**vars(i)) for i in issues],
    )


@router.get("/validate", response_model=list[schemas.IssueRead])
async def validate_graph(
    job_id: UUID, db: AsyncSession = Depends(get_db)
) -> list[schemas.IssueRead]:
    await _require_job(db, job_id)
    edges = await _all_edges(db, job_id)
    devices = {str(d.id): _as_dict(d) for d in await _all_devices(db, job_id)}
    rows = [_as_dict(e) for e in edges]
    issues = [
        schemas.IssueRead(**vars(issue))
        for row in rows
        for issue in topology.validate_edge(
            row,
            devices.get(str(row["src_device_id"])),
            devices.get(str(row["dst_device_id"])),
            rows,
        )
    ]
    # sockets used twice by chains, soft patches or cables (#263): data saved before the one
    # socket rule, reported here rather than dropped
    occupancy = await patching.load(db, job_id)
    return issues + [schemas.IssueRead(**i) for i in patching.conflict_issues(occupancy, edges)]


@router.get("/power-load", response_model=schemas.PhaseLoadRead)
async def power_load(job_id: UUID, db: AsyncSession = Depends(get_db)) -> schemas.PhaseLoadRead:
    await _require_job(db, job_id)
    devices = {str(d.id): _as_dict(d) for d in await _all_devices(db, job_id)}
    loads = topology.phase_loads(devices, [_as_dict(e) for e in await _all_edges(db, job_id)])
    from app.domains.rigging import router as rigging_router

    # With a power tree the load is what the tree evaluates (everything plugged in, spread over the
    # phases as the outputs say), summed over the sources; the per-edge figure above only knows
    # edges that carry a phase and so reads 0 for gear plugged into a node.
    tree = await rigging_router.rigging_summary(job_id=job_id, venue_id=None, db=db)
    sources = [n for n in tree["nodes"] if n["kind"] == "source"]
    if sources:
        loads = {p: round(sum(n["watts"].get(p, 0.0) for n in sources), 1) for p in topology.PHASES}
    # Imbalance is measured across all three phases on purpose: a job that loads one phase and
    # leaves the others empty should be told so, to look for outlets on another phase.
    peak, low = max(loads.values()), min(loads.values())
    return schemas.PhaseLoadRead(
        **loads,
        imbalance_pct=round((peak - low) / peak * 100, 1) if peak else 0.0,
        limit_w=topology.phase_limit_w(devices),
    )


@router.post("/devices/{device_id}/request-stockwire", response_model=schemas.GraphDeviceRead)
async def request_stockwire_booking(
    job_id: UUID,
    device_id: UUID,
    db: AsyncSession = Depends(get_db),
    sw: StockwireClient = Depends(get_stockwire_client),
) -> GraphDevice:
    job = await db.get(ProductionJob, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    device = await _device(db, job_id, device_id)
    if not job.stockwire_job_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Job is not linked to a Stockwire job")
    if not device.stockwire_product_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Device is not bound to a Stockwire product"
        )
    if device.stockwire_booked:
        return device
    device.stockwire_request_status = "pending"
    await db.commit()
    await db.refresh(device)
    await publish_job_event(job_id, "graph.device.upsert", _device_payload(device))
    try:
        created = await sw.add_requirement(
            job.stockwire_job_id,
            {
                "product_id": device.stockwire_product_id,
                "quantity_required": 1,
                "label": device.stockwire_product_name or device.name,
                "notes": f"Requested from Stagewire: {device.name}",
            },
        )
        device.stockwire_request_status = "requested"
        device.stockwire_booked = True
        # Record where this rental requirement came from. The product-level sync must not
        # reconcile it: this is a one-off request to the rental company, not a mirror of a
        # patch slot, so deleting the gear in Stagewire does not cancel the request.
        link_key = f"request:{device_id}"
        existing_link = (
            (
                await db.execute(
                    select(StockwireRequirementLink).where(
                        StockwireRequirementLink.job_id == job_id,
                        StockwireRequirementLink.item_key == link_key,
                    )
                )
            )
            .scalars()
            .first()
        )
        if existing_link is None:
            db.add(
                StockwireRequirementLink(
                    job_id=job_id,
                    item_key=link_key,
                    product_id=str(device.stockwire_product_id),
                    product_name=device.stockwire_product_name or device.name,
                    rental_requirement_id=int(created["id"]),
                    quantity=1,
                    source="request",
                )
            )
    except Exception:  # noqa: BLE001
        device.stockwire_request_status = "failed"
    await db.commit()
    await db.refresh(device)
    await publish_job_event(job_id, "graph.device.upsert", _device_payload(device))
    if device.stockwire_request_status == "failed":
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Stockwire rejected the request")
    return device


@router.post("/stockwire-specs", response_model=schemas.StockwireSpecsFillRead)
async def fill_stockwire_specs(
    job_id: UUID,
    db: AsyncSession = Depends(get_db),
    sw: StockwireClient = Depends(get_stockwire_client),
) -> schemas.StockwireSpecsFillRead:
    """Fill empty size / weight / power on this job's Stockwire devices from their product."""
    await _require_job(db, job_id)
    result = await stockwire_specs.fill_missing_specs(await _all_devices(db, job_id), sw)
    await db.commit()
    for device in result.changed:
        await db.refresh(device)
        await publish_job_event(job_id, "graph.device.upsert", _device_payload(device))
    return schemas.StockwireSpecsFillRead(
        checked=result.checked,
        updated=len(result.changed),
        failed_products=result.failed_products,
    )


@router.post("/backfill", response_model=schemas.BackfillRead)
async def backfill_graph(
    job_id: UUID,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> schemas.BackfillRead:
    """Rebuild every derived edge of a job: a repair tool for admins (#377).

    The app never calls it: each write derives its job's edges in its own save (``derive.py``).
    It stays for repairing old data, under the same locks as a save.
    """
    await _require_job(db, job_id)
    result = await backfill.backfill_job(db, job_id)
    return schemas.BackfillRead(
        devices=result.devices,
        edges=result.edges,
        skipped=result.skipped,
        updated=result.updated,
        removed=result.removed,
        notes=result.notes,
    )


@router.get("/export-plugins")
async def export_plugins(job_id: UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _require_job(db, job_id)
    return [
        {
            "key": e.key,
            "label": e.label,
            "description": e.description,
            "extension": e.file_extension,
        }
        for e in list_exporters()
    ]


@router.get("/lists/{list_id}/export")
async def export_list(
    job_id: UUID, list_id: UUID, plugin: str, db: AsyncSession = Depends(get_db)
) -> Response:
    """Console export of a channel list read from the graph (same plugins as the legacy export)."""
    await _require_job(db, job_id)
    exporter = get_exporter(plugin)
    if exporter is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown export plugin")
    view = await readers.load_channel_list(db, job_id, list_id)
    if view is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    # If this list has imported a .shw before, let the exporter round-trip it.
    stored = await wwb_store.get_show_file(db, list_id)
    if stored is not None:
        view[0].wwb_show_file_content = stored
    # Base scenes are imported per channel list from the UI (see /base-files below).
    await base_file_store.attach_to_view(db, list_id, view)
    result = exporter.export(*view)
    return Response(
        content=result.content,
        media_type=result.media_type,
        headers={"Content-Disposition": f'attachment; filename="{result.filename}"'},
    )


@router.get("/lists/{list_id}/base-files")
async def list_base_files(
    job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)
) -> list[dict]:
    await _require_job(db, job_id)
    if await readers.load_channel_list(db, job_id, list_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    rows = await base_file_store.list_base_files(db, list_id)
    return [
        {
            "kind": row.kind,
            "filename": row.filename,
            "size": len(row.content),
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


@router.post("/lists/{list_id}/base-files/{kind}")
async def upload_base_file(
    job_id: UUID,
    list_id: UUID,
    kind: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Import a user-supplied Qu .DAT or Mixing Station .msz base for this channel list.

    The file is stored verbatim; the exporter patches only the fields it understands.
    """
    await _require_job(db, job_id)
    if not base_file_store.is_known_kind(kind):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown base file kind")
    if await readers.load_channel_list(db, job_id, list_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    content = await file.read()
    if not content:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File is too large")
    row = await base_file_store.upsert_base_file(
        db,
        list_id,
        kind,
        content,
        file.filename or "base.bin",
        job_id=job_id,
    )
    await db.commit()
    await publish_job_event(job_id, "list.upsert", {"id": str(list_id)})
    return {"kind": row.kind, "filename": row.filename, "size": len(row.content)}


@router.delete("/lists/{list_id}/base-files/{kind}")
async def delete_base_file(
    job_id: UUID, list_id: UUID, kind: str, db: AsyncSession = Depends(get_db)
) -> dict:
    await _require_job(db, job_id)
    if not base_file_store.is_known_kind(kind):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown base file kind")
    if await readers.load_channel_list(db, job_id, list_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    removed = await base_file_store.delete_base_file(db, list_id, kind)
    if not removed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Base file not found")
    await db.commit()
    await publish_job_event(job_id, "list.upsert", {"id": str(list_id)})
    return {"kind": kind, "deleted": True}


_WWB_WIRELESS_FIELDS = ("wireless_frequency_mhz", "wireless_group", "wireless_channel")


@router.post("/lists/{list_id}/wireless-workbench/parse")
@viewer_allowed
async def parse_wireless_workbench(
    job_id: UUID,
    list_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Preview a Shure Wireless Workbench ``.shw`` before importing.

    Parses the file and returns the coordinated channels (``rows``), the list's existing
    wireless channels (``channels``) and a suggested mapping (``suggested_channel_id`` per
    row). The client edits the mapping and posts it back to the import endpoint.
    """
    await _require_job(db, job_id)
    raw = (await file.read()).decode("utf-8-sig")
    try:
        rows = parse_wwb_show_file(raw)
    except ET.ParseError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Invalid Wireless Workbench file: {exc}"
        ) from exc
    view = await readers.load_channel_list(db, job_id, list_id)
    if view is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    _, channels, _ = view
    wireless = [c for c in channels if getattr(c, "input_type", None) == "wireless"]
    matched, _unmatched, method = match_wireless_rows(wireless, rows)
    row_to_channel = {id(row): c.id for c, row in matched}

    preview_rows = [
        {
            "index": index,
            "name": row.get("name"),
            "wireless_frequency_mhz": row.get("wireless_frequency_mhz"),
            "wireless_group": row.get("wireless_group"),
            "wireless_channel": row.get("wireless_channel"),
            "suggested_channel_id": row_to_channel.get(id(row)),
        }
        for index, row in enumerate(rows)
    ]
    preview_channels = [
        {
            "id": c.id,
            "channel_number": c.channel_number,
            "source_label": getattr(c, "source_label", None),
            "wireless_pack": getattr(c, "wireless_pack", None),
            "wireless_frequency_mhz": getattr(c, "wireless_frequency_mhz", None),
            "wireless_group": getattr(c, "wireless_group", None),
            "wireless_channel": getattr(c, "wireless_channel", None),
        }
        for c in wireless
    ]
    return {
        "rows": preview_rows,
        "channels": preview_channels,
        "matched_by": method,
        "filename": file.filename,
    }


@router.post("/lists/{list_id}/wireless-workbench/import")
async def import_wireless_workbench(
    job_id: UUID,
    list_id: UUID,
    file: UploadFile = File(...),
    mapping: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Import a Shure Wireless Workbench ``.shw`` show file onto the list's wireless channels.

    If ``mapping`` (a JSON list of ``{"row": <index>, "channel_id": <uuid>}``) is given,
    only those rows are applied; otherwise channels are matched automatically by name
    (channel name, pack or source label), falling back to order. The imported file is
    stored so it can later be re-exported with Stagewire's frequencies written back.
    """
    await _require_job(db, job_id)
    raw = (await file.read()).decode("utf-8-sig")
    try:
        rows = parse_wwb_show_file(raw)
    except ET.ParseError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Invalid Wireless Workbench file: {exc}"
        ) from exc
    view = await readers.load_channel_list(db, job_id, list_id)
    if view is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    _, channels, _ = view
    wireless_by_id = {c.id: c for c in channels if getattr(c, "input_type", None) == "wireless"}

    if mapping:
        try:
            mapping_list = json.loads(mapping)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, f"Invalid mapping JSON: {exc}"
            ) from exc
        pairs: list[tuple] = []
        for entry in mapping_list:
            row_index = entry.get("row")
            channel_id = entry.get("channel_id")
            if channel_id is None or row_index is None:
                continue
            try:
                channel_id = UUID(str(channel_id))
            except (ValueError, TypeError):
                continue
            if channel_id in wireless_by_id and 0 <= int(row_index) < len(rows):
                pairs.append((wireless_by_id[channel_id], rows[int(row_index)]))
    else:
        pairs, _unmatched, _method = match_wireless_rows(list(wireless_by_id.values()), rows)

    updated_ids: list[UUID] = []
    for channel, row in pairs:
        data = {key: row[key] for key in _WWB_WIRELESS_FIELDS if key in row}
        await audio_native.update_channel(db, channel.id, data, job_id)
        updated_ids.append(channel.id)
    await wwb_store.upsert_show_file(db, list_id, raw, file.filename or "show.shw", job_id=job_id)
    await db.commit()
    await audio_native.publish_nodes(db, job_id, updated_ids)
    if updated_ids:
        await publish_job_event(job_id, "list.upsert", {"id": str(list_id)})
    matched_rows = {id(row) for _channel, row in pairs}
    return {
        "matched": len(pairs),
        "updated": len(updated_ids),
        "rows": len(rows),
        "unmatched": [
            row.get("name") or row.get("wireless_pack") or f"row {index + 1}"
            for index, row in enumerate(rows)
            if id(row) not in matched_rows
        ],
    }


# --- venue variant --------------------------------------------------------------------------------
# A venue's Standard Base Rig reuses the job graph editing UX (WorkspaceCanvas + RiggingEditor +
# PowerPanel + patch drawer) so it gets the identical rigging/power treatment. The whole-graph GET
# that the store reads lives on the venues router (`GET /venues/{venue_id}/graph`, which 404s for an
# unknown venue); these routes provide the incremental device/edge edits (the same ones a job makes)
# and skip the job-only machinery (write_rules, the job derive, job lock).
# Device and edge writes DO publish to the venue room (`publish_venue_event`, the event types a job
# uses), so a second person editing the same base rig follows live. Every write is scoped by
# `venue_id` (job_id is always None), so a venue and a job never share rows, and the job path above
# is untouched.
venue_router = APIRouter(
    prefix="/venues/{venue_id}/graph",
    tags=["graph:venue"],
    dependencies=[Depends(get_current_user)],
)


async def _venue_device(db: AsyncSession, venue_id: UUID, device_id: UUID) -> GraphDevice:
    device = await db.get(GraphDevice, device_id)
    if device is None or not belongs_to(device, None, venue_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    return device


async def _venue_edge(db: AsyncSession, venue_id: UUID, edge_id: UUID) -> ConnectionEdge:
    edge = await db.get(ConnectionEdge, edge_id)
    if edge is None or not belongs_to(edge, None, venue_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Edge not found")
    return edge


async def _venue_all_edges(db: AsyncSession, venue_id: UUID) -> list[ConnectionEdge]:
    return list(
        (
            await db.scalars(
                select(ConnectionEdge).where(scope_filter(ConnectionEdge, None, venue_id))
            )
        ).all()
    )


@venue_router.post("/devices", response_model=schemas.GraphDeviceRead, status_code=201)
async def create_device_venue(
    venue_id: UUID, payload: schemas.GraphDeviceCreate, db: AsyncSession = Depends(get_db)
) -> GraphDevice:
    fields = payload.model_dump()
    if fields["kind"] == "plot_element":
        fields = plot_native.normalize_new(fields)
    device = GraphDevice(job_id=None, venue_id=venue_id, **fields)
    db.add(device)
    await db.commit()
    await db.refresh(device)
    await publish_venue_event(venue_id, "graph.device.upsert", _device_payload(device))
    return device


@venue_router.post("/devices/batch", response_model=list[schemas.GraphDeviceRead], status_code=201)
async def create_devices_batch_venue(
    venue_id: UUID, payload: list[schemas.GraphDeviceCreate], db: AsyncSession = Depends(get_db)
) -> list[GraphDevice]:
    if len(payload) > MAX_BATCH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"At most {MAX_BATCH} devices")
    devices = []
    for item in payload:
        fields = item.model_dump()
        if fields["kind"] == "plot_element":
            fields = plot_native.normalize_new(fields)
        devices.append(GraphDevice(job_id=None, venue_id=venue_id, **fields))
    db.add_all(devices)
    await db.commit()
    for device in devices:
        await db.refresh(device)
        await publish_venue_event(venue_id, "graph.device.upsert", _device_payload(device))
    return devices


@venue_router.patch("/devices/{device_id}", response_model=schemas.GraphDeviceRead)
async def update_device_venue(
    venue_id: UUID,
    device_id: UUID,
    payload: schemas.GraphDeviceUpdate,
    db: AsyncSession = Depends(get_db),
) -> GraphDevice:
    device = await _venue_device(db, venue_id, device_id)
    data = dmx_native.translate_patch(
        device,
        video_native.translate_patch(
            device, payload.model_dump(exclude={"expected_revision"}, exclude_unset=True)
        ),
    )

    async def apply() -> GraphDevice:
        for key, value in write_rules.merged_attributes(device, data).items():
            setattr(device, key, value)
        await db.flush()
        await dmx_native.after_patch(db, device, data, venue_id=venue_id)
        await power_native.after_patch(db, None, device, data, venue_id=venue_id)
        await fixtures_native.after_patch(db, None, device, data, venue_id=venue_id)
        await plot_native.after_patch(db, None, device, data, venue_id=venue_id)
        await audio_native.after_patch(db, device, data)
        await devices_native.after_patch(device, data)
        await db.commit()
        await db.refresh(device)
        return device

    device = await run_versioned_write(
        db,
        device,
        payload.expected_revision,
        schemas.GraphDeviceRead,
        apply,
        lambda: db.get(GraphDevice, device_id),
    )
    await publish_venue_event(venue_id, "graph.device.upsert", _device_payload(device))
    return device


@venue_router.delete("/devices/{device_id}", status_code=204)
async def delete_device_venue(
    venue_id: UUID,
    device_id: UUID,
    expected_revision: int = Query(ge=1),
    channels: ChannelsOnDelete = Query(default="keep"),
    db: AsyncSession = Depends(get_db),
) -> None:
    device = await _venue_device(db, venue_id, device_id)
    touching = [
        e
        for e in await _venue_all_edges(db, venue_id)
        if device_id in (e.src_device_id, e.dst_device_id)
    ]
    # base rig plot items that lose a channel link because the channel goes away
    unlinked: list[dict] = []
    # the item's own channels, when the item is deleted with them
    removed_children: list[str] = []
    removed_edges = [str(e.id) for e in touching]

    async def remove() -> None:
        for edge in touching:
            await db.delete(edge)
        # The venue's power rules still apply, so a node cannot be removed while something hangs
        # from it or is plugged into it (a device keeps living when its power side is cleared).
        if power_id_of(device) is not None:
            await power_native.check_deletable(db, None, power_id_of(device), venue_id=venue_id)
        # A rigging point's references (a device/element hanging on it) are cleared with it.
        if device.kind == "rigging_point":
            await rigging_native.clear_references(db, device, venue_id=venue_id)
        if audio_native.is_native(device) and device.kind == audio_native.CHANNEL:
            # a deleted channel leaves the base rig's plot items at once, as on a job (#322)
            elements = await plot_native.unlink_channels(
                db, None, [audio_native.public_id(device)], venue_id
            )
            await db.flush()
            unlinked.extend(audio_native.element_payloads(elements))
        if device.kind == "plot_element" and channels == "delete":
            gone_nodes, gone_edges, touched = await _delete_element_channels(
                db, device, None, venue_id
            )
            removed_children.extend(gone_nodes)
            removed_edges.extend(gone_edges)
            unlinked.extend(touched)
        # Video/audio list children are job-coupled (legacy); the venue scope deletes the node and
        # its incident edges (below) — child lists are an extreme edge case on a base rig.
        await db.delete(device)
        await db.flush()
        await dmx_native.drop_node(db, None, device_id, venue_id=venue_id)
        if power_id_of(device) is not None:
            await power_native.rebuild_feeds(db, None, venue_id)
        await db.commit()

    await run_versioned_delete(
        db,
        device,
        expected_revision,
        schemas.GraphDeviceRead,
        remove,
        lambda: db.get(GraphDevice, device_id),
    )
    for child_id in removed_children:
        await publish_venue_event(venue_id, "graph.device.delete", {"id": child_id, "edge_ids": []})
    await publish_venue_event(
        venue_id,
        "graph.device.delete",
        {"id": str(device_id), "edge_ids": removed_edges},
    )
    for payload in unlinked:
        await publish_venue_event(venue_id, "graph.device.upsert", payload)


@venue_router.post("/edges", response_model=schemas.ConnectionEdgeRead, status_code=201)
async def create_edge_venue(
    venue_id: UUID,
    payload: schemas.ConnectionEdgeCreate,
    force: bool = Query(default=False),
    move: bool = Query(default=False, description="Free an occupied socket instead of a 409"),
    db: AsyncSession = Depends(get_db),
) -> ConnectionEdge:
    ctx = VenueScope(venue_id)
    src = await _venue_device(db, venue_id, payload.src_device_id)
    dst = await _venue_device(db, venue_id, payload.dst_device_id)
    existing = await _venue_all_edges(db, venue_id)
    patched = payload.signal in patching.PATCH_SIGNALS
    before = await patching.snapshot(db, ctx) if patched else set()
    if topology.would_create_cycle(
        [_as_dict(e) for e in existing if e.signal == payload.signal],
        str(src.id),
        str(dst.id),
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Connection would form a loop")
    issues = topology.validate_edge(
        payload.model_dump(mode="json"),
        _as_dict(src),
        _as_dict(dst),
        [_as_dict(e) for e in existing],
    )
    issues = await _socket_issues_to_guard(
        db, ctx, issues, payload, before, patched=patched, move=move
    )
    if issues and (not force or topology.blocks_forced(issues)):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "invalid_connection",
                "issues": [schemas.IssueRead(**vars(i)).model_dump() for i in issues],
            },
        )
    edge = ConnectionEdge(job_id=None, venue_id=venue_id, **payload.model_dump())
    db.add(edge)
    freed: set[str] = set()
    if patched:
        # the job's socket rule (#263, #267): chain hops and soft patches on the socket count too
        await db.flush()
        freed = await patching.guard(db, ctx, before, {str(edge.id)}, move=move)
    await db.commit()
    await db.refresh(edge)
    await publish_venue_event(
        venue_id,
        "graph.edge.upsert",
        schemas.ConnectionEdgeRead.model_validate(edge).model_dump(mode="json"),
    )
    if freed:
        await backfill.backfill_venue(db, venue_id)
        await patching.publish(db, ctx, freed)
    return edge


# --- venue patching (#267): the job's socket list and patch operation, on the venue rig ---------


@venue_router.post("/patch", response_model=schemas.PatchResult)
async def create_patch_venue(
    venue_id: UUID, payload: schemas.PatchRequest, db: AsyncSession = Depends(get_db)
) -> schemas.PatchResult:
    """``POST /jobs/{id}/graph/patch`` for a venue rig: the same 409 / ``move`` contract."""
    from app.domains.venues import service as venue_service

    if await venue_service.get_venue(db, venue_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venue not found")
    owner = (payload.owner.kind, payload.owner.id) if payload.owner else None
    if owner is not None and payload.signal != "audio":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Video chains are patched in the video editor; without an owner this is a cable",
        )
    ctx = VenueScope(venue_id)
    node, edge, freed = await patching.patch(
        db,
        ctx,
        patching.End(str(payload.src.device_id), payload.src.port_id, payload.src.socket),
        patching.End(str(payload.dst.device_id), payload.dst.port_id, payload.dst.socket),
        signal=payload.signal,
        owner=owner,
        move=payload.move,
        connector=payload.connector,
        patch_label=payload.patch_label,
    )
    if edge is not None:
        await db.flush()
        others = [e for e in await _venue_all_edges(db, venue_id) if e.id != edge.id]
        if topology.would_create_cycle(
            [_as_dict(e) for e in others if e.signal == edge.signal],
            str(edge.src_device_id),
            str(edge.dst_device_id),
        ):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Connection would form a loop"
            )
    await db.commit()
    await backfill.backfill_venue(db, venue_id)
    if edge is not None:
        await db.refresh(edge)
        await publish_venue_event(
            venue_id,
            "graph.edge.upsert",
            schemas.ConnectionEdgeRead.model_validate(edge).model_dump(mode="json"),
        )
    await patching.publish(db, ctx, freed | ({str(node.id)} if node is not None else set()))
    return schemas.PatchResult(
        owner=payload.owner,
        edge_id=edge.id if edge is not None else None,
        moved=sorted(i for i in freed if not i.startswith("edge:")),
    )


@venue_router.delete("/patch")
async def delete_patch_venue(
    venue_id: UUID,
    device_id: UUID,
    port_id: str,
    socket: int | None = Query(default=None, ge=1),
    owner_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """``DELETE /jobs/{id}/graph/patch`` for a venue rig."""
    ctx = VenueScope(venue_id)
    await scope.require(db, ctx)
    changed = await patching.unpatch(
        db,
        ctx,
        (str(device_id), port_id, socket or 1),
        str(owner_id) if owner_id is not None else None,
    )
    await db.commit()
    if changed:
        await backfill.backfill_venue(db, venue_id)
        await patching.publish(db, ctx, changed)
    return {"freed": sorted(i for i in changed if not i.startswith("edge:"))}


@venue_router.get("/dsnake")
async def get_dsnake_venue(venue_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """The venue rig's dSnake chains (the console tab's chain view): the job read, venue scope."""
    return await get_dsnake(VenueScope(venue_id), db)


@venue_router.post("/dsnake/refresh-from-stockwire")
async def refresh_dsnake_from_stockwire_venue(
    venue_id: UUID,
    db: AsyncSession = Depends(get_db),
    client: StockwireClient = Depends(get_stockwire_client),
) -> dict:
    """Fill the venue rig's dSnake port roles / cable limits from Stockwire, as on a job."""
    return await refresh_dsnake_from_stockwire(VenueScope(venue_id), db, client)


@venue_router.post("/connect-stagebox", status_code=201)
async def connect_stagebox_venue(
    venue_id: UUID, body: ConnectStageboxBody, db: AsyncSession = Depends(get_db)
) -> dict:
    """The console tab's "connect stagebox" for a venue rig: the job handler on the venue."""
    return await connect_stagebox(VenueScope(venue_id), body, db)


@venue_router.get("/sockets")
async def list_sockets_venue(
    venue_id: UUID, device_id: UUID | None = None, db: AsyncSession = Depends(get_db)
) -> list[dict]:
    """Each audio/video socket of the venue rig's gear and who uses it (the job's socket list)."""
    await scope.require(db, VenueScope(venue_id))
    occupancy = await patching.load(db, VenueScope(venue_id))
    rows: list[dict] = []
    for node in occupancy.nodes.values():
        if device_id is not None and node.id != device_id:
            continue
        if node.kind not in devices_native.NON_GEAR_KINDS:
            rows.extend(patching.socket_rows(occupancy, node))
    return rows


@venue_router.patch("/edges/{edge_id}", response_model=schemas.ConnectionEdgeRead)
async def update_edge_venue(
    venue_id: UUID,
    edge_id: UUID,
    payload: schemas.ConnectionEdgeUpdate,
    db: AsyncSession = Depends(get_db),
) -> ConnectionEdge:
    edge = await _venue_edge(db, venue_id, edge_id)
    data = payload.model_dump(exclude={"expected_revision"}, exclude_unset=True)

    async def apply() -> ConnectionEdge:
        for key, value in write_rules.merged_attributes(edge, data).items():
            setattr(edge, key, value)
        await db.flush()
        # Venue edges skip the job write rules: only the power/fixture patches run.
        await power_native.edge_patch(db, None, edge, data, venue_id=venue_id)
        await fixtures_native.edge_patch(db, None, edge, data, venue_id=venue_id)
        await db.commit()
        await db.refresh(edge)
        return edge

    edge = await run_versioned_write(
        db,
        edge,
        payload.expected_revision,
        schemas.ConnectionEdgeRead,
        apply,
        lambda: db.get(ConnectionEdge, edge_id),
    )
    await publish_venue_event(
        venue_id,
        "graph.edge.upsert",
        schemas.ConnectionEdgeRead.model_validate(edge).model_dump(mode="json"),
    )
    return edge


@venue_router.delete("/edges/{edge_id}", status_code=204)
async def delete_edge_venue(
    venue_id: UUID,
    edge_id: UUID,
    expected_revision: int = Query(ge=1),
    db: AsyncSession = Depends(get_db),
) -> None:
    edge = await _venue_edge(db, venue_id, edge_id)

    async def remove() -> None:
        await db.delete(edge)
        await db.flush()
        # A node's own feed cannot be cut here; an extra feed is removed. Fixture power edges
        # unplug.
        await power_native.edge_delete(db, None, edge, venue_id=venue_id)
        await fixtures_native.edge_delete(db, None, edge, venue_id=venue_id)
        await db.commit()

    await run_versioned_delete(
        db,
        edge,
        expected_revision,
        schemas.ConnectionEdgeRead,
        remove,
        lambda: db.get(ConnectionEdge, edge_id),
    )
    await publish_venue_event(venue_id, "graph.edge.delete", {"id": str(edge_id)})


async def _require_venue(db: AsyncSession, venue_id: UUID) -> None:
    """404 if the venue the editor targets does not exist (a venue graph edit is meaningless then).

    Model import path: ``app.domains.venues.models.Venue``.
    """
    from app.domains.venues.models import Venue

    if await db.get(Venue, venue_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venue not found")


async def _venue_all_devices(db: AsyncSession, venue_id: UUID) -> list[GraphDevice]:
    return list(
        (
            await db.scalars(
                select(GraphDevice)
                .where(scope_filter(GraphDevice, None, venue_id))
                .order_by(GraphDevice.position, GraphDevice.created_at)
            )
        ).all()
    )


@venue_router.post("/stockwire-specs", response_model=schemas.StockwireSpecsFillRead)
async def fill_stockwire_specs_venue(
    venue_id: UUID,
    db: AsyncSession = Depends(get_db),
    sw: StockwireClient = Depends(get_stockwire_client),
) -> schemas.StockwireSpecsFillRead:
    """Venue twin of the job route: fill empty size / weight / power from the Stockwire product."""
    await _require_venue(db, venue_id)
    result = await stockwire_specs.fill_missing_specs(await _venue_all_devices(db, venue_id), sw)
    await db.commit()
    for device in result.changed:
        await db.refresh(device)
        await publish_venue_event(venue_id, "graph.device.upsert", _device_payload(device))
    return schemas.StockwireSpecsFillRead(
        checked=result.checked,
        updated=len(result.changed),
        failed_products=result.failed_products,
    )


@venue_router.get("/validate", response_model=list[schemas.IssueRead])
async def validate_graph_venue(
    venue_id: UUID, db: AsyncSession = Depends(get_db)
) -> list[schemas.IssueRead]:
    """Validate every edge in a venue's base-rig graph (same checks as the job graph)."""
    await _require_venue(db, venue_id)
    edges = await _venue_all_edges(db, venue_id)
    devices = {str(d.id): _as_dict(d) for d in await _venue_all_devices(db, venue_id)}
    rows = [_as_dict(e) for e in edges]
    return [
        schemas.IssueRead(**vars(issue))
        for row in rows
        for issue in topology.validate_edge(
            row,
            devices.get(str(row["src_device_id"])),
            devices.get(str(row["dst_device_id"])),
            rows,
        )
    ]


@venue_router.get("/power-load", response_model=schemas.PhaseLoadRead)
async def power_load_venue(
    venue_id: UUID, db: AsyncSession = Depends(get_db)
) -> schemas.PhaseLoadRead:
    """Phase loads for a venue's base rig (same as the job route, scoped by venue)."""
    await _require_venue(db, venue_id)
    devices = {str(d.id): _as_dict(d) for d in await _venue_all_devices(db, venue_id)}
    edges = [_as_dict(e) for e in await _venue_all_edges(db, venue_id)]
    loads = topology.phase_loads(devices, edges)
    # With a power tree the load is what the tree evaluates (everything plugged in, spread over the
    # phases as the outputs say), summed over the sources; the per-edge figure above only knows
    # edges that carry a phase and so reads 0 for gear plugged into a node.
    from app.domains.rigging import router as rigging_router

    tree = await rigging_router.rigging_summary(job_id=None, venue_id=venue_id, db=db)
    sources = [n for n in tree["nodes"] if n["kind"] == "source"]
    if sources:
        loads = {p: round(sum(n["watts"].get(p, 0.0) for n in sources), 1) for p in topology.PHASES}
    peak, low = max(loads.values()), min(loads.values())
    return schemas.PhaseLoadRead(
        **loads,
        imbalance_pct=round((peak - low) / peak * 100, 1) if peak else 0.0,
        limit_w=topology.phase_limit_w(devices),
    )


@venue_router.get("/devices/{device_id}/trace", response_model=schemas.TraceRead)
async def trace_device_venue(
    venue_id: UUID,
    device_id: UUID,
    direction: str = Query(pattern="^(upstream|downstream)$"),
    signal: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> schemas.TraceRead:
    """Trace a device in a venue's base rig (same as the job route, scoped by venue)."""
    await _venue_device(db, venue_id, device_id)
    edges = await _venue_all_edges(db, venue_id)
    devices = {str(d.id): _as_dict(d) for d in await _venue_all_devices(db, venue_id)}
    result = topology.trace([_as_dict(e) for e in edges], str(device_id), direction, signal=signal)
    by_id = {str(e.id): e for e in edges}
    issues = [
        i
        for hop in result.hops
        for i in topology.validate_edge(
            _as_dict(by_id[str(hop.edge["id"])]),
            devices.get(str(hop.edge["src_device_id"])),
            devices.get(str(hop.edge["dst_device_id"])),
            [_as_dict(e) for e in edges],
        )
    ]
    return schemas.TraceRead(
        root=result.root,
        direction=direction,
        truncated=result.truncated,
        hops=[
            schemas.HopRead(
                depth=h.depth,
                device_id=h.device_id,
                edge=schemas.ConnectionEdgeRead.model_validate(by_id[str(h.edge["id"])]),
            )
            for h in result.hops
        ],
        issues=[schemas.IssueRead(**vars(i)) for i in issues],
    )
