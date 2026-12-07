"""Graph resolver + persistence helpers for the Shure wireless integration.

Everything here reads the existing ``GraphDevice`` / ``ConnectionEdge`` graph. There is no
Shure table: a receiver is a device with ``out{n}`` ports, and a wireless channel is linked
to it by ``attributes.receiver_id`` + ``attributes.receiver_channel``. The wired source edge
is derived by ``audio_native.sync_edges`` (see its receiver branch), so the "graph-resolved
edges" returned here are real ``ConnectionEdge`` ids, not a parallel mapping.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.shure import schemas


# Only these edge tags can belong to one channel's patch path. Derived source edges carry
# ``channel_id``; patch-chain hops carry ``chain`` = the channel node id (from
# backfill._point_attrs). Prefer those exact ids so two lists that both use channel 1 cannot
# bleed each other's hops into the resolved path; ``channel_number`` is only a fallback for
# older edges that carry neither tag.
def _edge_owned_by(edge: ConnectionEdge, channel: GraphDevice) -> bool:
    attrs = edge.attributes or {}
    channel_id = str(channel.id)
    if "channel_id" in attrs:
        return attrs.get("channel_id") == channel_id
    if "chain" in attrs:
        return attrs.get("chain") == channel_id
    number = (channel.attributes or {}).get("channel_number")
    return number is not None and attrs.get("channel_number") == number


def _resolve_path(
    edges: Sequence[ConnectionEdge], channel: GraphDevice, receiver_id: str, out_port: str
) -> tuple[list[str], bool]:
    """Walk the graph from a receiver output port to the channel (= mixer strip).

    Returns ``(edge_ids, resolved)``. Only edges tagged for this channel are followed, so a
    shared stagebox or a multi-channel receiver never bleeds another channel's hops into the
    path. ``resolved`` is True only when the walk actually reaches the channel node, which is
    how the UI can tell a fully patched channel from one still missing its receiver edge.
    """
    owned = [e for e in edges if _edge_owned_by(e, channel)]
    by_src: dict[str, list[ConnectionEdge]] = {}
    for edge in owned:
        by_src.setdefault(str(edge.src_device_id), []).append(edge)
    # The first hop must leave the chosen receiver output, not any port of that receiver.
    frontier = [e for e in by_src.get(receiver_id, []) if e.src_port == out_port]
    path: list[str] = []
    seen: set[uuid.UUID] = set()
    while frontier:
        edge = frontier.pop(0)
        if edge.id in seen:
            continue
        seen.add(edge.id)
        path.append(str(edge.id))
        if str(edge.dst_device_id) == str(channel.id):
            return path, True
        frontier = by_src.get(str(edge.dst_device_id), []) + frontier
    # A failed walk must not report dead-end branches as if they were the receiver -> mixer
    # path; the UI highlights path_edge_ids, so partial branches would be misleading.
    return [], False


def _shure_attrs(device: GraphDevice) -> dict:
    raw = (device.attributes or {}).get("shure")
    return raw if isinstance(raw, dict) else {}


def receiver_view(device: GraphDevice) -> schemas.ShureReceiverRead:
    shure = _shure_attrs(device)
    return schemas.ShureReceiverRead(
        device_id=device.id,
        name=device.name or "",
        model=str(shure.get("model") or ""),
        ip=str(shure.get("ip") or ""),
        port=int(shure.get("port") or schemas.SHURE_DEFAULT_PORT),
        rf_band=str(shure.get("rf_band") or ""),
        channel_count=int(shure.get("channel_count") or 1),
        dante=bool(shure.get("dante")),
        encryption=bool(shure.get("encryption")),
        stockwire_product_id=str((device.attributes or {}).get("stockwire_product_id") or ""),
        stockwire_product_name=str((device.attributes or {}).get("stockwire_product_name") or ""),
        observed=dict(shure.get("observed") or {})
        if isinstance(shure.get("observed"), dict)
        else {},
    )


def device_payload(device: GraphDevice) -> dict:
    """The canonical ``graph.device.upsert`` projection, reused verbatim.

    ``graph.router._device_payload`` fills channel defaults and normalises the fixed in/out
    ports. A hand-rolled copy here would drop those keys, and the web store replaces a whole
    device row on upsert, so a Shure edit would silently strip ``phantom_power`` / ``stereo`` /
    the default ``shure_name_mode`` from every open workspace (and provoke three-way-merge
    conflicts). Lazy import keeps the shure/sync/graph import graph acyclic.
    """
    from app.domains.graph.router import _device_payload

    return _device_payload(device)


def _channel_mappings(
    devices: Sequence[GraphDevice],
    edges: Sequence[ConnectionEdge],
    *,
    list_id: uuid.UUID | None = None,
    only_linked: bool = False,
) -> list[schemas.ShureChannelMapping]:
    mappings: list[schemas.ShureChannelMapping] = []
    # Per-list default CHAN_NAME mode (issue #198, phase 7). A channel with no explicit mode
    # inherits its list's default; an explicit mode wins. Resolve once for all devices so
    # build_assignment (no list filter) also gets the effective mode for Link.
    list_defaults: dict[str, str] = {}
    for device in devices:
        if device.kind == "channel_list":
            candidate = str((device.attributes or {}).get(schemas.LIST_DEFAULT_NAME_MODE_KEY) or "")
            if candidate in schemas.SHURE_NAME_MODES:
                list_defaults[str(device.id)] = candidate
    for device in devices:
        attrs = device.attributes or {}
        if device.kind != "channel" or attrs.get("input_type") != "wireless":
            continue
        if list_id is not None and str(attrs.get("list_id")) != str(list_id):
            continue
        receiver_id = str(attrs.get("receiver_id") or "")
        if only_linked and not receiver_id:
            continue
        number = int(attrs.get("channel_number") or 0)
        slot = int(attrs.get("receiver_channel") or 0)
        # The derived source edge always leaves ``receiver.out{slot}`` (see sync_edges); there is
        # deliberately no per-channel port override to keep the graph and resolver in step.
        out_port = f"out{slot}" if slot else ""
        path, resolved = (
            _resolve_path(edges, device, receiver_id, out_port)
            if receiver_id and out_port
            else ([], False)
        )
        raw_mode = str(attrs.get("shure_name_mode") or schemas.SHURE_INHERIT_MODE)
        inherited = raw_mode == schemas.SHURE_INHERIT_MODE
        if inherited:
            mode = list_defaults.get(
                str(attrs.get("list_id") or ""), schemas.DEFAULT_SHURE_NAME_MODE
            )
        elif raw_mode in schemas.SHURE_NAME_MODES:
            mode = raw_mode
        else:
            mode = schemas.DEFAULT_SHURE_NAME_MODE
            inherited = False
        mappings.append(
            schemas.ShureChannelMapping(
                channel_id=device.id,
                channel_number=number,
                mixer_strip=max(0, number - 1),
                source_label=str(attrs.get("source_label") or device.name or ""),
                input_type="wireless",
                receiver_id=receiver_id,
                receiver_channel=slot,
                name_mode=mode,
                name_mode_inherited=inherited,
                static_label=str(attrs.get("shure_static_label") or ""),
                path_edge_ids=path,
                resolved=resolved,
            )
        )
    return sorted(mappings, key=lambda m: m.channel_number)


async def _load_graph(
    db: AsyncSession, job_id: uuid.UUID
) -> tuple[list[GraphDevice], list[ConnectionEdge]]:
    devices = list(
        (await db.scalars(select(GraphDevice).where(GraphDevice.job_id == job_id))).all()
    )
    edges = list(
        (await db.scalars(select(ConnectionEdge).where(ConnectionEdge.job_id == job_id))).all()
    )
    return devices, edges


def resolve_routing(
    devices: Sequence[GraphDevice],
    edges: Sequence[ConnectionEdge],
    job_id: uuid.UUID,
    list_id: uuid.UUID,
) -> schemas.ShureRoutingRead:
    """Pure resolver: project one channel list's Shure receivers and resolved wireless paths."""
    receivers = [receiver_view(d) for d in devices if d.kind == schemas.SHURE_KIND]
    # Job-wide slot occupancy: receivers are shared across every list in the job, so the
    # "next empty slot" picker must see channels bound from other lists too.
    slots: list[schemas.ShureReceiverSlot] = []
    for device in devices:
        if device.kind != "channel":
            continue
        attrs = device.attributes or {}
        if attrs.get("input_type") != "wireless":
            continue
        receiver_id = str(attrs.get("receiver_id") or "")
        slot = int(attrs.get("receiver_channel") or 0)
        if not receiver_id or slot <= 0:
            continue
        slots.append(
            schemas.ShureReceiverSlot(
                receiver_id=receiver_id,
                channel=slot,
                channel_id=str(device.id),
                channel_number=int(attrs.get("channel_number") or 0),
                source_label=str(attrs.get("source_label") or device.name or ""),
                static_label=str(attrs.get("shure_static_label") or ""),
            )
        )
    return schemas.ShureRoutingRead(
        job_id=job_id,
        list_id=list_id,
        receivers=receivers,
        channels=_channel_mappings(devices, edges, list_id=list_id),
        receiver_slots=slots,
    )


async def load_routing(
    db: AsyncSession, job_id: uuid.UUID, list_id: uuid.UUID
) -> schemas.ShureRoutingRead:
    devices, edges = await _load_graph(db, job_id)
    return resolve_routing(devices, edges, job_id, list_id)


async def build_assignment(db: AsyncSession, job_id: uuid.UUID) -> dict | None:
    """Build one ``shure.assignment`` payload per served job, or None if nothing to sync.

    Link only needs receivers that are actually referenced by a linked wireless channel, and
    only those channels. ``live_names`` is informational (Mixing Station's per-list switch);
    Shure naming is independent and is never gated on it.
    """
    devices, edges = await _load_graph(db, job_id)
    mappings = _channel_mappings(devices, edges, only_linked=True)
    if not mappings:
        return None
    used_receivers = {m.receiver_id for m in mappings}
    receivers = [
        schemas.ShureAssignmentReceiver(
            device_id=str(view.device_id),
            name=view.name,
            model=view.model,
            ip=view.ip,
            port=view.port,
            rf_band=view.rf_band,
            channel_count=view.channel_count,
            dante=view.dante,
        )
        for view in (receiver_view(d) for d in devices if d.kind == schemas.SHURE_KIND)
        if str(view.device_id) in used_receivers
    ]
    channels = [
        schemas.ShureAssignmentChannel(
            channel_number=m.channel_number,
            mixer_strip=m.mixer_strip,
            receiver_id=m.receiver_id,
            receiver_channel=m.receiver_channel,
            name_mode=m.name_mode,
            static_label=m.static_label,
            source_label=m.source_label,
            path_edge_ids=m.path_edge_ids,
        )
        for m in mappings
    ]
    # Read the per-list Mixing Station live-names switches for the informational flag only.
    from app.domains.micplan.models import MicPlan

    plans = list((await db.scalars(select(MicPlan).where(MicPlan.job_id == job_id))).all())
    live_names = all(bool((p.config or {}).get("live_names", True)) for p in plans)
    return schemas.ShureAssignment(
        job_id=str(job_id),
        receivers=receivers,
        channels=channels,
        live_names=live_names,
    ).model_dump(mode="json")


def receiver_ports(channel_count: int) -> list[dict]:
    """One XLR output port per receiver channel, keyed ``out{n}`` for the resolver."""
    return [
        {
            "id": f"out{n}",
            "direction": "out",
            "signal": "audio",
            "connector": "xlr3",
            "channels": 1,
            "label": f"Ch {n}",
        }
        for n in range(1, channel_count + 1)
    ]


async def create_receiver(
    db: AsyncSession, job_id: uuid.UUID, payload: schemas.ShureReceiverCreate
) -> GraphDevice:
    shure = {
        "model": payload.model,
        "ip": payload.ip,
        "port": payload.port,
        "rf_band": payload.rf_band,
        "channel_count": payload.channel_count,
        "dante": payload.dante,
        "encryption": payload.encryption,
    }
    attributes: dict = {"shure": shure, "device_type": schemas.SHURE_KIND}
    # Provenance lives next to the other graph attributes (like a channel's
    # stockwire_product_id), not inside the Shure protocol bag.
    if payload.stockwire_product_id:
        attributes["stockwire_product_id"] = str(payload.stockwire_product_id)
        attributes["stockwire_product_name"] = str(payload.stockwire_product_name or "")
    device = GraphDevice(
        job_id=job_id,
        domain="audio",
        kind=schemas.SHURE_KIND,
        name=payload.name,
        attributes=attributes,
        ports=receiver_ports(payload.channel_count),
    )
    db.add(device)
    await db.commit()
    await db.refresh(device)
    return device


def merge_channel_shure(channel: GraphDevice, body: schemas.ShureConnectBody) -> None:
    """Apply the receiver binding/name policy to the channel's free-form attributes.

    An empty ``receiver_id`` (or slot 0) disconnects: the receiver keys are removed so a stale
    edge/name mode cannot survive a re-patch. ``name_mode``/``static_label`` are preserved on
    disconnect so the operator's chosen policy is not lost.
    """
    attrs = dict(channel.attributes or {})
    if body.receiver_id and body.receiver_channel > 0:
        attrs["receiver_id"] = str(body.receiver_id)
        attrs["receiver_channel"] = int(body.receiver_channel)
    else:
        attrs.pop("receiver_id", None)
        attrs.pop("receiver_channel", None)
    if body.name_mode is not None:
        attrs["shure_name_mode"] = body.name_mode
    if body.static_label is not None:
        attrs["shure_static_label"] = str(body.static_label)
    attrs.setdefault("shure_name_mode", schemas.SHURE_INHERIT_MODE)
    channel.attributes = attrs


async def set_name_config(
    db: AsyncSession, channel: GraphDevice, body: schemas.ShureNameConfigBody
) -> GraphDevice:
    attrs = dict(channel.attributes or {})
    attrs["shure_name_mode"] = body.name_mode
    attrs["shure_static_label"] = str(body.static_label)
    channel.attributes = attrs
    await db.commit()
    await db.refresh(channel)
    return channel
