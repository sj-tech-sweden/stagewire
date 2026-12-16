"""Channel lists, channels, outputs and their patch points on the graph (no legacy tables).

Nodes (no ``legacy_ref``; the public id, ``ids.public_id``, is the legacy id of an imported row and
the node id of a new one, so plot links, cable routes and a device's ``sound_list_id`` keep
working):

- ``channel_list`` (domain ``audio``): name, position and the mixer attributes
  (``mixer_product_id`` / ``mixer_product_name`` / ``mixer_inputs`` / ``mixer_buses``; the product
  is also the node's Stockwire product);
- ``channel``: ``attributes.list_id`` (node id of the list), ``channel_list_id`` (its public id),
  ``source_label`` (as typed; the node name falls back to "Ch N"), ``channel_number`` (also the
  node position), the other channel fields under their old names, ``points`` = its patch chain;
- ``output``: the same for a bus, with ``mode`` / ``connector`` / ``color_code`` and ``points``.

A patch point is a dict in the node's ``points``: ``point_id`` (legacy id or a new uuid),
``position``, ``point_type``, ``connector``, ``patch_label``, ``notes``, ``device_id`` (the
*node id* of the device), ``revision`` (the point's own, for the legacy API's optimistic writes)
and, for an output, ``parent_id`` (a point id), ``parallel`` and ``bus_connector``.

The edges the web app draws (devices -> channel, console -> bus -> devices) are derived from the
points by ``sync_edges``, run by every sync through the sync's ``edge()`` so they keep their ids and
are pruned like every mirrored edge; the legacy ids in the edge refs are the point ids. A channel's
selected source is also a derived edge, so source and patch-chain edits share one graph path.

The ``*_row`` functions return objects shaped like the old ORM rows (with ``patch_points`` /
``points`` / ``channels`` / ``outputs`` nested), so the audio service, router, exports and reports
are unchanged. ``device_id`` in a row is the device's
public id, in a point the device's node id.
"""

import uuid
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.wwb import normalize_wireless_attributes
from app.domains.graph import devices_native, plot_native
from app.domains.graph.backfill import FAN_OUT, _point_attrs
from app.domains.graph.ids import public_id
from app.domains.graph.models import ConnectionEdge, GraphDevice, scope_filter

LIST, CHANNEL, OUTPUT = "channel_list", "channel", "output"
KINDS = (LIST, CHANNEL, OUTPUT)
LIST_ATTRS = (
    "mixer_product_id",
    "mixer_product_name",
    "mixer_inputs",
    "mixer_buses",
    # digital-console profile (see audio/console.py) and the accessories bundled onto the console
    "mixer_profile",
    "bundled_accessories",
    # custom surface layout: {"layer:bank:fader": strip id | "empty"}; absent = default fill
    "fader_layout",
    # DCA names/members ({"1": {"name", "members": [strip ids]}}) and built-in FX engines
    # ([{"id", "name", "type", "stereo_return", "sends": [channel ids]}]); see console.py
    "dca_config",
    "fx_config",
    # which channels feed which bus / which buses feed a matrix: {bus_id: [source id]};
    # each send's tap point is the channel's own bus_tap_points entry, not stored here
    "bus_sends",
    # Multi-preset talkback routing: [{"name": str, "destinations": [output_id, ...]}].
    # Destinations may reference any bus/output except FX buses.
    "talkback_presets",
    # expansion cards installed in the console ([{id, protocol, channels_in, channels_out}]); they
    # are also real port groups on the console's mixer device (tagged ``expansion``)
    "expansion_installed",
    # Default Shure CHAN_NAME mode for the list's wireless channels (issue #198, phase 7).
    # Individual channels may inherit it or override it with an explicit mode.
    "shure_default_name_mode",
)
CHANNEL_ATTRS = (
    "channel_number",
    "input_type",
    "mixer_input",
    "device",
    "stand_type",
    "instrument_group",
    "performer_name",
    "wireless_pack",
    "wireless_frequency_mhz",
    "wireless_group",
    "wireless_channel",
    # Shure wireless integration (issue #198): the receiver binding and the independent
    # per-channel CHAN_NAME policy. Mixing Station name sync stays a separate per-list switch.
    "receiver_id",
    "receiver_channel",
    "shure_name_mode",
    "shure_static_label",
    "phantom_power",
    "stereo",
    "stereo_channel",
    "color_code",
    "tap_point",
    "bus_tap_points",
    "stockwire_asset_id",
    "stand_product_id",
    "stand_product_name",
    # Stereo linking + soft patch. Written only by the console endpoints (the create/update
    # schemas do not accept them), so the pairing invariants cannot be bypassed by a plain edit.
    "is_stereo_linked",
    "stereo_link_role",
    "stereo_partner_id",
    "dsp_source",
    "direct_out",
)
# ``out_endpoints`` (where a bus physically leaves from: one or more endpoints of 1 / 2 / 3
# sockets for mono / stereo / LCR) is written only by the console endpoints, like the channel soft
# patch; the create/update schemas do not accept it.
OUTPUT_ATTRS = (
    "mode",
    "connector",
    "color_code",
    "role",
    "out_endpoints",
    "tap_point",
)
# A channel is the logical endpoint of a source signal: a mic or a digital stagebox feeds *into*
# the channel (`in`), and the channel then feeds *out* to a bus / PA (`out`). These two ports are
# fixed for every channel, so they are derived rather than trusted from the stored `ports` column:
# older channels created before the `in` port existed only stored `out`, and would otherwise fail
# edge validation ("no port 'in'") even though the channel is a valid endpoint.
CHANNEL_PORTS = (
    {"id": "in", "direction": "in", "signal": "audio"},
    {"id": "out", "direction": "out", "signal": "audio"},
)


def normalize_channel_ports(ports: list | None) -> list:
    """Return the channel's ports with `in` and `out` guaranteed present (idempotent)."""
    have = {p.get("id") for p in (ports or [])}
    merged = list(ports or [])
    for canon in CHANNEL_PORTS:
        if canon["id"] not in have:
            merged.append(dict(canon))
    return merged


CHANNEL_DEFAULTS = {
    "stand_type": "",
    "instrument_group": "other",
    "phantom_power": False,
    "stereo": False,
    "is_stereo_linked": False,
    "tap_point": "post_fade",
    "bus_tap_points": None,
    # Shure CHAN_NAME is left untouched by default: most receivers have no ShowLink/IR sync,
    # so writing it would drift the transmitter screen out of step (see issue #198).
    "shure_name_mode": "inherit",
    "shure_static_label": "",
    "receiver_id": None,
    "receiver_channel": None,
}


def with_channel_defaults(attributes: dict | None) -> dict:
    """Return the channel attributes with CHANNEL_DEFAULTS filled in for every unset key.

    Writes store these defaults, so reads must return them too. Otherwise a client's copy of a
    channel lacks keys the server already holds, and a concurrent edit to such a key looks like a
    conflict with someone else's change (see the web store's threeWayMerge).
    """
    filled = dict(attributes or {})
    for key, default in CHANNEL_DEFAULTS.items():
        if filled.get(key) is None:
            filled[key] = default
    return filled


OUTPUT_DEFAULTS = {
    "mode": "mono",
    "role": "aux",
    "out_endpoints": None,
    "tap_point": "post_fade",
}
# a null in an edit clears only these (the rest of the old columns were NOT NULL: null = not sent)
CLEARABLE = {
    "stockwire_product_id",
    "stockwire_product_name",
    "stand_product_id",
    "stand_product_name",
    "mixer_product_id",
    "mixer_product_name",
    "mixer_inputs",
    "mixer_buses",
    "mixer_profile",
    "bundled_accessories",
    "fader_layout",
    "dca_config",
    "fx_config",
    "bus_sends",
    "expansion_installed",
    "device",
    "dsp_source",
    "direct_out",
    "out_endpoints",
    "tap_point",
    "bus_tap_points",
    "talkback_presets",
}
POINT_KEYS = ("connector", "patch_label", "notes")
POINT_TEXT = ("point_type", "connector", "patch_label", "notes")
# The exact sockets a chain step is patched on (issue #263). ``in_port``/``in_socket`` is where the
# signal enters the step's device, ``out_port``/``out_socket`` where it leaves it. All optional: a
# step without them keeps the port the sync guesses from its connector (``Backfill.port``), so
# plots saved before these fields existed render exactly as before. A socket is a 1-based number
# within a multi-channel port (a stagebox's "XLR in" with ``channels: 24``); ``None`` on a port
# without ``channels`` means the port itself is the one socket.
SOCKET_KEYS = ("in_port", "in_socket", "out_port", "out_socket")


def socket_fields(source: Any) -> dict:
    """The socket fields set on ``source`` (a step model, a dict or a point), unset ones left out.

    Left out rather than stored as ``None`` so an old point and a point written without sockets
    look the same, and ``point.get("in_port")`` is the one test for "was a socket chosen".
    """
    get = source.get if isinstance(source, dict) else (lambda k: getattr(source, k, None))
    out: dict = {}
    for key in SOCKET_KEYS:
        value = get(key)
        if value is None or value == "":
            continue
        out[key] = int(value) if key.endswith("_socket") else str(value)
    return out


def _first_out_ref(endpoints: list | None) -> dict | None:
    for endpoint in endpoints or []:
        if endpoint.get("refs"):
            return endpoint["refs"][0]
    return None


def _uuid(value) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


def _age(node: GraphDevice) -> tuple[float, str]:
    return (node.created_at.timestamp() if node.created_at else 0.0, str(node.id))


async def job_nodes(
    db: AsyncSession, job_id: uuid.UUID | None, venue_id: uuid.UUID | None = None
) -> list[GraphDevice]:
    """Every node of one scope: a job, or (``venue_id``) a venue rig.

    Never ``job_id=None`` alone: that used to read ``job_id IS NULL``, i.e. every venue's nodes.
    ``job_id`` may also be a ``scope.VenueScope`` (the patching / console context).
    """
    from app.domains.graph.scope import VenueScope

    if isinstance(job_id, VenueScope):
        job_id, venue_id = None, job_id.venue_id
    query = select(GraphDevice).where(scope_filter(GraphDevice, job_id, venue_id))
    return list((await db.scalars(query)).all())


async def scope_nodes(db: AsyncSession, node: GraphDevice) -> list[GraphDevice]:
    """Every node in ``node``'s own scope (its job, or its venue rig)."""
    return await job_nodes(db, node.job_id, None if node.job_id else node.venue_id)


def edges_scope(node: GraphDevice):
    """The edge filter for ``node``'s own scope."""
    return scope_filter(ConnectionEdge, node.job_id, None if node.job_id else node.venue_id)


def _of_kind(nodes: list[GraphDevice], kind: str) -> list[GraphDevice]:
    return [n for n in nodes if n.kind == kind and not n.legacy_ref]


def is_native(node: GraphDevice | None) -> bool:
    return node is not None and node.kind in KINDS and not node.legacy_ref


def _native(node: GraphDevice | None, kind: str) -> bool:
    return node is not None and node.kind == kind and not node.legacy_ref


def _device_public(nodes: list[GraphDevice]) -> dict[uuid.UUID, uuid.UUID]:
    """Device node id -> the device's public id (the id in its ``device:`` ref)."""
    return {
        n.id: public_id(n) for n in nodes if n.legacy_ref and n.legacy_ref.startswith("device:")
    }


async def find_node(
    db: AsyncSession,
    kind: str,
    ident: uuid.UUID,
    job_id: uuid.UUID | None = None,
    venue_id: uuid.UUID | None = None,
) -> GraphDevice | None:
    """The native node of ``kind`` whose public id is ``ident`` (a node id or an imported id).

    Scoped by ``job_id`` (a job graph) or ``venue_id`` (a venue Standard Base Rig). When neither
    is given the job_id on the resolved node is not checked (legacy cross-job lookup). ``job_id``
    may also be a ``scope.VenueScope`` (the patching / console context), read as its venue.
    """
    from app.domains.graph.scope import VenueScope

    if isinstance(job_id, VenueScope):
        job_id, venue_id = None, job_id.venue_id
    node = await db.get(GraphDevice, ident)
    scoped = node is not None and (
        (job_id is None and venue_id is None)
        or (job_id is not None and node.job_id == job_id)
        or (venue_id is not None and node.venue_id == venue_id)
    )
    if _native(node, kind) and scoped:
        return node
    query = select(GraphDevice).where(GraphDevice.kind == kind, GraphDevice.legacy_ref.is_(None))
    if job_id is not None:
        query = query.where(GraphDevice.job_id == job_id)
    if venue_id is not None:
        query = query.where(GraphDevice.venue_id == venue_id)
    query = query.where(GraphDevice.attributes["legacy_id"].as_string() == str(ident))
    return (await db.scalars(query)).first()


async def device_node(
    db: AsyncSession, job_id: uuid.UUID, device_id: uuid.UUID
) -> GraphDevice | None:
    """The graph node of a device row (made by a sync, which every legacy write triggers)."""
    query = select(GraphDevice).where(
        GraphDevice.job_id == job_id, GraphDevice.legacy_ref == f"device:{device_id}"
    )
    return (await db.scalars(query)).first()


# --- row shapes --------------------------------------------------------------------------------


def point_row(point: dict, owner: GraphDevice, devices: dict) -> SimpleNamespace:
    """A patch point shaped like ``ChannelPatchPoint`` / ``OutputPatchPoint``."""
    row = SimpleNamespace(
        id=_uuid(point["point_id"]),
        position=point.get("position") or 0,
        point_type=point.get("point_type") or "mixer",
        connector=point.get("connector") or "",
        patch_label=point.get("patch_label") or "",
        notes=point.get("notes") or "",
        device_id=devices.get(_uuid(point.get("device_id"))),
        revision=point.get("revision") or 1,
        **{key: point.get(key) for key in SOCKET_KEYS},
    )
    if owner.kind == CHANNEL:
        row.channel_id = public_id(owner)
    else:
        row.output_id = public_id(owner)
        row.parallel = bool(point.get("parallel"))
        row.parent_id = _uuid(point.get("parent_id"))
        row.bus_connector = point.get("bus_connector")
    return row


def _points(node: GraphDevice, devices: dict) -> list[SimpleNamespace]:
    # a stable sort: points that share a position keep the order they were added in
    ordered = sorted(
        (node.attributes or {}).get("points", []), key=lambda p: p.get("position") or 0
    )
    return [point_row(p, node, devices) for p in ordered]


def channel_row(node: GraphDevice, devices: dict) -> SimpleNamespace:
    a = {**CHANNEL_DEFAULTS, **(node.attributes or {})}
    # fold the structured MHz (or a legacy free-text ``wireless_frequency`` string) into
    # the read model so unmigrated rows still expose ``wireless_frequency_mhz``
    a = {**a, **normalize_wireless_attributes(a)}
    return SimpleNamespace(
        id=public_id(node),
        job_id=node.job_id,
        channel_list_id=_uuid(a.get("channel_list_id")),
        source_label=a.get("source_label") or "",
        notes=node.notes or "",
        stockwire_product_id=node.stockwire_product_id,
        stockwire_product_name=node.stockwire_product_name,
        revision=node.revision,
        created_at=node.created_at,
        patch_points=_points(node, devices),
        **{key: a.get(key, CHANNEL_DEFAULTS.get(key)) for key in CHANNEL_ATTRS},
    )


def output_row(node: GraphDevice, devices: dict) -> SimpleNamespace:
    a = node.attributes or {}
    return SimpleNamespace(
        id=public_id(node),
        job_id=node.job_id,
        channel_list_id=_uuid(a.get("channel_list_id")),
        name=node.name,
        position=node.position,
        notes=node.notes or "",
        revision=node.revision,
        points=_points(node, devices),
        **{key: a.get(key, OUTPUT_DEFAULTS.get(key)) for key in OUTPUT_ATTRS},
        # the single socket older clients read: first socket of the first endpoint
        out_socket=_first_out_ref(a.get("out_endpoints")),
    )


def list_row(node: GraphDevice, members: list[GraphDevice], devices: dict) -> SimpleNamespace:
    a = node.attributes or {}
    mine = str(node.id)
    channels = sorted(
        (channel_row(m, devices) for m in members if m.kind == CHANNEL and _list_of(m) == mine),
        key=lambda c: c.channel_number or 0,
    )
    outputs = sorted(
        (
            (m.position, _age(m), output_row(m, devices))
            for m in members
            if m.kind == OUTPUT and _list_of(m) == mine
        ),
        key=lambda t: t[:2],
    )
    return SimpleNamespace(
        id=public_id(node),
        job_id=node.job_id,
        name=node.name,
        position=node.position,
        created_at=node.created_at,
        channels=channels,
        outputs=[o for _, _, o in outputs],
        **{key: a.get(key) for key in LIST_ATTRS},
    )


def _list_of(node: GraphDevice) -> str | None:
    return (node.attributes or {}).get("list_id")


async def load_lists(db: AsyncSession, job_id: uuid.UUID) -> list[SimpleNamespace]:
    """The job's channel lists, each with its channels and outputs and their points."""
    nodes = await job_nodes(db, job_id)
    devices = _device_public(nodes)
    members = [n for n in nodes if n.kind in (CHANNEL, OUTPUT) and not n.legacy_ref]
    lists = sorted(_of_kind(nodes, LIST), key=lambda n: (n.position, _age(n)))
    return [list_row(n, members, devices) for n in lists]


async def get_list(
    db: AsyncSession, list_id: uuid.UUID, job_id: Any = None
) -> SimpleNamespace | None:
    """A channel list read model. ``job_id`` is a job id, a ``scope.VenueScope`` or None (any)."""
    from app.domains.graph import scope

    node = await find_node(db, LIST, list_id, *(scope.split(job_id) if job_id else (None, None)))
    if node is None:
        return None
    nodes = await scope_nodes(db, node)
    return list_row(node, [n for n in nodes if n.kind in (CHANNEL, OUTPUT)], _device_public(nodes))


async def _row(db: AsyncSession, kind: str, node: GraphDevice | None):
    if node is None:
        return None
    devices = _device_public(await scope_nodes(db, node))
    return (channel_row if kind == CHANNEL else output_row)(node, devices)


async def get_channel(
    db: AsyncSession, channel_id: uuid.UUID, job_id: uuid.UUID | None = None
) -> SimpleNamespace | None:
    return await _row(db, CHANNEL, await find_node(db, CHANNEL, channel_id, job_id))


async def get_output(
    db: AsyncSession, output_id: uuid.UUID, job_id: uuid.UUID | None = None
) -> SimpleNamespace | None:
    return await _row(db, OUTPUT, await find_node(db, OUTPUT, output_id, job_id))


async def list_channels(db: AsyncSession, list_id: uuid.UUID) -> list[SimpleNamespace]:
    found = await get_list(db, list_id)
    return found.channels if found else []


async def job_channels(db: AsyncSession, job_id: uuid.UUID) -> list[SimpleNamespace]:
    lists = await load_lists(db, job_id)
    return sorted((c for lst in lists for c in lst.channels), key=lambda c: c.channel_number or 0)


async def find_point(
    db: AsyncSession, kind: str, owner_id: uuid.UUID, point_id: uuid.UUID
) -> tuple[GraphDevice, dict] | None:
    node = await find_node(db, kind, owner_id)
    point = (
        next(
            (
                p
                for p in (node.attributes or {}).get("points", [])
                if p["point_id"] == str(point_id)
            ),
            None,
        )
        if node
        else None
    )
    return (node, point) if point else None


async def get_point(
    db: AsyncSession, kind: str, owner_id: uuid.UUID, point_id: uuid.UUID
) -> SimpleNamespace | None:
    found = await find_point(db, kind, owner_id, point_id)
    if found is None:
        return None
    node, point = found
    return point_row(point, node, _device_public(await scope_nodes(db, node)))


async def totals(db: AsyncSession, job_id: uuid.UUID) -> tuple[int, int]:
    nodes = await job_nodes(db, job_id)
    return len(_of_kind(nodes, CHANNEL)), len(_of_kind(nodes, OUTPUT))


async def list_totals(db: AsyncSession, list_id: uuid.UUID) -> tuple[int, int]:
    found = await get_list(db, list_id)
    return (len(found.channels), len(found.outputs)) if found else (0, 0)


async def device_point_counts(db: AsyncSession, job_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """Channel patch points per device (public id), for the device list's patch-point count."""
    nodes = await job_nodes(db, job_id)
    devices = _device_public(nodes)
    counts: dict[uuid.UUID, int] = {}
    for node in _of_kind(nodes, CHANNEL):
        for point in (node.attributes or {}).get("points", []):
            device = devices.get(_uuid(point.get("device_id")))
            if device is not None:
                counts[device] = counts.get(device, 0) + 1
    return counts


async def node_has_points(db: AsyncSession, job_id: uuid.UUID, node_id: uuid.UUID) -> bool:
    """Whether any channel or output patch point is on the device node."""
    for member in await job_nodes(db, job_id):
        if member.kind in (CHANNEL, OUTPUT) and not member.legacy_ref:
            if any(
                p.get("device_id") == str(node_id)
                for p in (member.attributes or {}).get("points", [])
            ):
                return True
    return False


async def device_has_points(db: AsyncSession, job_id: uuid.UUID, device_id: uuid.UUID) -> bool:
    """Whether the device (by its public id) has patch points, so it cannot be removed."""
    node = await device_node(db, job_id, device_id)
    return node is not None and await node_has_points(db, job_id, node.id)


# --- writes ---------------------------------------------------------------------------------


def _text(data: dict) -> dict:
    return {k: ("" if (k in POINT_TEXT and v is None) else v) for k, v in data.items()}


def _channel_name(attributes: dict) -> str:
    return attributes.get("source_label") or f"Ch {attributes.get('channel_number') or 0}"


def channel_node(job_id: uuid.UUID | None, list_node: GraphDevice, data: dict) -> GraphDevice:
    # A channel inherits the scope (job or venue) of the list it belongs to, so the same
    # helper builds both job and venue channel-list members.
    venue_id = list_node.venue_id
    attributes: dict[str, Any] = {
        "list_id": str(list_node.id),
        "channel_list_id": str(public_id(list_node)),
        "source_label": data.get("source_label") or "",
        "points": [],
        **{key: data[key] for key in CHANNEL_ATTRS if data.get(key) is not None},
    }
    return GraphDevice(
        id=uuid.uuid4(),
        job_id=job_id if venue_id is None else None,
        venue_id=venue_id,
        domain="audio",
        kind=CHANNEL,
        name=_channel_name(attributes),
        position=attributes.get("channel_number") or 0,
        notes=data.get("notes") or "",
        attributes=attributes,
        # A channel is the logical endpoint of a source signal: a mic or a digital stagebox
        # feeds *into* the channel, and the channel then feeds *out* to a bus / PA. So it needs
        # both an `in` (where the source terminates — the true end of the chain) and the existing
        # `out` (toward the mix). Edges terminating on a channel node are valid without force.
        ports=normalize_channel_ports(
            [
                {"id": "in", "direction": "in", "signal": "audio"},
                {"id": "out", "direction": "out", "signal": "audio"},
            ]
        ),
        stockwire_product_id=data.get("stockwire_product_id"),
        stockwire_product_name=data.get("stockwire_product_name"),
    )


def output_node(
    job_id: uuid.UUID | None, list_node: GraphDevice, data: dict, position: int
) -> GraphDevice:
    venue_id = list_node.venue_id
    attributes: dict[str, Any] = {
        "list_id": str(list_node.id),
        "channel_list_id": str(public_id(list_node)),
        "points": [],
        **{key: data[key] for key in OUTPUT_ATTRS if data.get(key) is not None},
    }
    return GraphDevice(
        id=uuid.uuid4(),
        job_id=job_id if venue_id is None else None,
        venue_id=venue_id,
        domain="audio",
        kind=OUTPUT,
        name=data.get("name") or "Output",
        position=data.get("position", position),
        notes=data.get("notes") or "",
        attributes=attributes,
        ports=[
            {"id": "in", "direction": "in", "signal": "audio"},
            {"id": "out", "direction": "out", "signal": "audio", "max_connections": FAN_OUT},
        ],
    )


async def create_list(
    db: AsyncSession,
    job_id: uuid.UUID | None = None,
    data: dict | None = None,
    *,
    venue_id: uuid.UUID | None = None,
) -> SimpleNamespace:
    data = data or {}
    node = GraphDevice(
        id=uuid.uuid4(),
        job_id=job_id,
        venue_id=venue_id,
        domain="audio",
        kind=LIST,
        name=data.get("name") or "Input List",
        position=data.get("position") or 0,
        attributes={k: data[k] for k in LIST_ATTRS if data.get(k) is not None},
        ports=[],
        stockwire_product_id=data.get("mixer_product_id"),
        stockwire_product_name=data.get("mixer_product_name"),
    )
    db.add(node)
    await db.flush()
    return list_row(node, [], {})


async def update_list(
    db: AsyncSession, list_id: uuid.UUID, data: dict, job_id: uuid.UUID | None = None
) -> SimpleNamespace | None:
    node = await find_node(db, LIST, list_id, job_id)
    if node is None:
        return None
    attributes = dict(node.attributes or {})
    for key, value in data.items():
        if value is None and key not in CLEARABLE:
            continue
        if key in LIST_ATTRS:
            if value is None:
                attributes.pop(key, None)
            else:
                attributes[key] = value
        elif key in ("name", "position"):
            setattr(node, key, value)
    node.attributes = attributes
    node.stockwire_product_id = attributes.get("mixer_product_id")
    node.stockwire_product_name = attributes.get("mixer_product_name")
    await db.flush()
    return await get_list(db, list_id, job_id)


class Removed(tuple):
    """``(node ids, edge ids)`` a delete removed, as before, plus ``elements``: the payloads of the
    plot elements whose channel links it took away (``plot_native.unlink_channels``), for
    ``publish_removed`` to send as upserts. A tuple, so ``nodes, edges = removed`` still works."""

    elements: list[dict]

    def __new__(cls, nodes: list[str], edges: list[str], elements: list[dict] | None = None):
        obj = super().__new__(cls, (nodes, edges))
        obj.elements = list(elements or [])
        return obj


def element_payloads(nodes: list[GraphDevice]) -> list[dict]:
    """The realtime payloads of plot elements, taken now (after a flush, before the commit)."""
    from app.domains.graph import schemas

    return [schemas.GraphDeviceRead.model_validate(n).model_dump(mode="json") for n in nodes]


async def delete_children(db: AsyncSession, list_node: GraphDevice) -> Removed:
    """Delete the channels and outputs of a list (and their edges) before the list itself goes."""
    return await delete_node_tree(db, list_node, keep_root=True)


async def delete_node_tree(db: AsyncSession, node: GraphDevice, keep_root: bool = False) -> Removed:
    """Delete a node with its edges (and, for a list, its channels and outputs).

    Returns the ids of the nodes and of the edges removed, for the caller to publish, and the plot
    elements that lost a channel link because one of the deleted nodes was their channel.
    """
    nodes = [node]
    if node.kind == LIST:
        nodes += [
            n
            for n in await scope_nodes(db, node)
            if n.kind in (CHANNEL, OUTPUT) and _list_of(n) == str(node.id)
        ]
    ids = {n.id for n in nodes}
    removed_edges = []
    for edge in (await db.scalars(select(ConnectionEdge).where(edges_scope(node)))).all():
        if edge.src_device_id in ids or edge.dst_device_id in ids:
            removed_edges.append(str(edge.id))
            await db.delete(edge)
    if node.kind == LIST:
        # a device's sound list was a foreign key with ON DELETE SET NULL
        await devices_native.clear_attribute(db, node.job_id, "sound_list_id", public_id(node))
    gone = nodes[1:] if keep_root else nodes
    touched = await plot_native.unlink_channels(
        db, node.job_id, [public_id(n) for n in gone if n.kind == CHANNEL], node.venue_id
    )
    for member in gone:
        await db.delete(member)
    await db.flush()
    return Removed([str(n.id) for n in gone], removed_edges, element_payloads(touched))


async def delete_list(db: AsyncSession, list_id: uuid.UUID, job_id: uuid.UUID | None = None):
    node = await find_node(db, LIST, list_id, job_id)
    if node is None:
        return None
    return await delete_node_tree(db, node)


async def create_channel(db: AsyncSession, list_id: uuid.UUID, data: dict) -> SimpleNamespace:
    list_node = await find_node(db, LIST, list_id)
    if list_node is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    node = channel_node(list_node.job_id, list_node, data)
    db.add(node)
    await db.flush()
    await plot_native_performer(db, node)
    return channel_row(node, {})


async def plot_native_performer(db: AsyncSession, node: GraphDevice) -> None:
    """A channel made or renamed with a performer: the performer elements follow its name."""
    name = (node.attributes or {}).get("performer_name")
    if name is not None:
        # a venue rig's channel has no job: its performers are the venue's (#267)
        await plot_native.performer_from_channel(
            db, node.job_id, public_id(node), name, venue_id=node.venue_id
        )


def apply_channel(node: GraphDevice, data: dict) -> None:
    """Write column-named channel data (what the old update took) onto the node."""
    attributes = dict(node.attributes or {})
    for key, value in data.items():
        if value is None and key not in CLEARABLE:
            continue
        if key == "source_label":
            attributes[key] = value or ""
        elif key == "notes":
            node.notes = value
        elif key in ("stockwire_product_id", "stockwire_product_name"):
            setattr(node, key, value)
        elif key in CHANNEL_ATTRS:
            if value is None:
                attributes.pop(key, None)
            else:
                attributes[key] = value
    node.attributes = attributes
    node.name = _channel_name(attributes)
    node.position = attributes.get("channel_number") or node.position


async def update_channel(
    db: AsyncSession,
    channel_id: uuid.UUID,
    data: dict,
    job_id: uuid.UUID | None = None,
    venue_id: uuid.UUID | None = None,
) -> SimpleNamespace | None:
    node = await find_node(db, CHANNEL, channel_id, job_id, venue_id)
    if node is None:
        return None
    apply_channel(node, data)
    await db.flush()
    if "performer_name" in data:
        await plot_native_performer(db, node)
    return await get_channel(db, channel_id, node.job_id)


async def delete_channel(
    db: AsyncSession, channel_id: uuid.UUID, job_id: uuid.UUID | None = None
) -> tuple[list[str], list[str]] | None:
    node = await find_node(db, CHANNEL, channel_id, job_id)
    return await delete_node_tree(db, node) if node else None


async def create_output(db: AsyncSession, list_id: uuid.UUID, data: dict) -> SimpleNamespace:
    list_node = await find_node(db, LIST, list_id)
    if list_node is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    node = output_node(list_node.job_id, list_node, data, data.get("position") or 0)
    db.add(node)
    await db.flush()
    return output_row(node, {})


async def update_output(
    db: AsyncSession, output_id: uuid.UUID, data: dict, job_id: uuid.UUID | None = None
) -> SimpleNamespace | None:
    node = await find_node(db, OUTPUT, output_id, job_id)
    if node is None:
        return None
    attributes = dict(node.attributes or {})
    for key, value in data.items():
        if value is None and key not in CLEARABLE:
            continue
        if key in ("name", "position"):
            setattr(node, key, value)
        elif key == "notes":
            node.notes = value
        elif key in OUTPUT_ATTRS:
            if value is None:
                attributes.pop(key, None)
            else:
                attributes[key] = value
    node.attributes = attributes
    await db.flush()
    return await get_output(db, output_id, node.job_id)


async def delete_output(
    db: AsyncSession, output_id: uuid.UUID, job_id: uuid.UUID | None = None
) -> tuple[list[str], list[str]] | None:
    node = await find_node(db, OUTPUT, output_id, job_id)
    return await delete_node_tree(db, node) if node else None


async def _device_node_id(db: AsyncSession, job_id: uuid.UUID, device_id: Any) -> str | None:
    if device_id is None:
        return None
    node = await device_node(db, job_id, device_id)
    if node is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Device not found for this job")
    return str(node.id)


async def _store_points(db: AsyncSession, node: GraphDevice, points: list[dict]) -> None:
    node.attributes = {**(node.attributes or {}), "points": points}
    await db.flush()


async def create_point(
    db: AsyncSession, kind: str, owner_id: uuid.UUID, data: dict
) -> SimpleNamespace | None:
    node = await find_node(db, kind, owner_id)
    if node is None:
        return None
    data = _text(data)
    point = {
        "point_id": str(uuid.uuid4()),
        "position": data.get("position") or 0,
        "point_type": data.get("point_type") or "mixer",
        "connector": data.get("connector") or "",
        "patch_label": data.get("patch_label") or "",
        "notes": data.get("notes") or "",
        "device_id": await _device_node_id(db, node.job_id, data.get("device_id")),
        "revision": 1,
        **socket_fields(data),
    }
    if kind == OUTPUT:
        point.update(
            parallel=bool(data.get("parallel")),
            parent_id=str(data["parent_id"]) if data.get("parent_id") else None,
            bus_connector=data.get("bus_connector"),
        )
    await _store_points(db, node, [*(node.attributes or {}).get("points", []), point])
    return await get_point(db, kind, owner_id, uuid.UUID(point["point_id"]))


async def update_point(
    db: AsyncSession, kind: str, owner_id: uuid.UUID, point_id: uuid.UUID, data: dict
) -> SimpleNamespace | None:
    found = await find_point(db, kind, owner_id, point_id)
    if found is None:
        return None
    node, _ = found
    data = _text(data)
    changes: dict[str, Any] = {}
    cleared: set[str] = set()
    for key, value in data.items():
        if key in SOCKET_KEYS:
            # an explicit null (or "") clears a chosen socket; the sync then guesses again
            if value is None or value == "":
                cleared.add(key)
            else:
                changes.update(socket_fields({key: value}))
            continue
        if value is None and key not in CLEARABLE:
            continue
        if key == "device_id":
            changes[key] = await _device_node_id(db, node.job_id, value)
        elif key == "parent_id":
            changes[key] = str(value) if value else None
        elif key in ("position", "point_type", *POINT_KEYS, "parallel", "bus_connector"):
            changes[key] = value
    if kind == CHANNEL:
        # only a channel hop's label names its *input* ("In 7"); a bus hop's label names the out
        # socket it leaves by ("Out 3", written by ``sync_output_to_chain``), so it must not move
        # the in socket
        _label_moves_socket(found[1], changes, cleared)
    points = [
        {
            **{k: v for k, v in p.items() if k not in cleared},
            **changes,
            "revision": (p.get("revision") or 1) + 1,
        }
        if p["point_id"] == str(point_id)
        else p
        for p in (node.attributes or {}).get("points", [])
    ]
    await _store_points(db, node, points)
    return await get_point(db, kind, owner_id, point_id)


def _label_moves_socket(point: dict, changes: dict, cleared: set[str]) -> None:
    """A new ``patch_label`` with a different number moves a channel point's chosen input socket.

    Surfaces that do not send sockets yet (a label typed in the patch drawer, an older client)
    still say "In 7" by editing the label. Without this, the stored ``in_socket`` would win and the
    next sync would silently rewrite the label back (``console.stamp_soft_hop``). The port stays;
    only the number follows the label. An edit that sends ``in_socket`` itself is left alone.
    """
    from app.domains.audio.console import parse_socket

    if "patch_label" not in changes or {"in_socket", "in_port"} & (set(changes) | cleared):
        return
    if not point.get("in_port"):
        return
    number = parse_socket(changes["patch_label"])
    if number and number != (point.get("in_socket") or 1):
        changes["in_socket"] = number


async def delete_point(
    db: AsyncSession, kind: str, owner_id: uuid.UUID, point_id: uuid.UUID
) -> bool:
    found = await find_point(db, kind, owner_id, point_id)
    if found is None:
        return False
    node, gone = found
    # an output point's children are handed to its parent (nothing is left without a source)
    points = [
        {**p, "parent_id": gone.get("parent_id")} if p.get("parent_id") == gone["point_id"] else p
        for p in (node.attributes or {}).get("points", [])
        if p["point_id"] != gone["point_id"]
    ]
    await _store_points(db, node, points)
    return True


async def replace_points(db: AsyncSession, node: GraphDevice, points: list[dict]) -> None:
    await _store_points(db, node, points)


def new_point(
    position: int,
    device_node_id: uuid.UUID,
    point_type: str,
    step: Any = None,
    parent_id: str | None = None,
    *,
    output: bool = False,
) -> dict:
    """A point for a chain replace (the graph's ``PUT .../chain``)."""
    point = {
        "point_id": str(uuid.uuid4()),
        "position": position,
        "point_type": point_type,
        "connector": getattr(step, "connector", "") or "",
        "patch_label": getattr(step, "patch_label", "") or "",
        "notes": getattr(step, "notes", "") or "",
        "device_id": str(device_node_id),
        "revision": 1,
        **socket_fields(step),
    }
    if output:
        point.update(
            parent_id=parent_id,
            parallel=bool(getattr(step, "parallel", False)),
            bus_connector=getattr(step, "bus_connector", None),
        )
    return point


# --- the graph PATCH of a node -------------------------------------------------------------


async def after_patch(db: AsyncSession, node: GraphDevice, data: dict) -> None:
    """A PATCH of a list, channel or output node: keep its name, number and label in step.

    The PATCH is already on the node. For a channel a new ``name`` is the source label and a
    ``position`` is the channel number (and the reverse: the node keeps one meaning whichever field
    the caller sends); a list or an output keeps ``name`` and ``position`` as they are. Fields the
    old row kept NOT NULL fall back to their default when a client sends null.
    """
    if node.legacy_ref or node.kind not in KINDS:
        return
    attributes = dict(node.attributes or {})
    sent = data.get("attributes") or {}
    if node.kind == CHANNEL:
        if data.get("name") is not None:  # a rename is the new source label, as it always was
            attributes["source_label"] = data["name"]
        if data.get("position") is not None and "channel_number" not in sent:
            attributes["channel_number"] = data["position"]
        attributes = with_channel_defaults(attributes)
        if attributes.get("channel_number") is None:
            attributes["channel_number"] = node.position
        node.attributes = attributes
        node.name = _channel_name(attributes)
        node.position = attributes["channel_number"]
        if "performer_name" in sent:
            await plot_native_performer(db, node)
    elif node.kind == OUTPUT:
        if attributes.get("mode") is None:
            attributes["mode"] = "mono"
        node.attributes = attributes
    else:
        if "stockwire_product_id" in data and "mixer_product_id" not in sent:
            attributes["mixer_product_id"] = data["stockwire_product_id"]
        if "stockwire_product_name" in data and "mixer_product_name" not in sent:
            attributes["mixer_product_name"] = data["stockwire_product_name"]
        attributes = {k: v for k, v in attributes.items() if k not in LIST_ATTRS or v is not None}
        node.attributes = attributes
        node.stockwire_product_id = attributes.get("mixer_product_id")
        node.stockwire_product_name = attributes.get("mixer_product_name")
    await db.flush()


# --- edges ----------------------------------------------------------------------------------


def _owner_of_edge(edge: ConnectionEdge) -> uuid.UUID | None:
    return _uuid((edge.attributes or {}).get("chain"))


async def edge_patch(db: AsyncSession, edge: ConnectionEdge, data: dict) -> GraphDevice | None:
    """A PATCH of an edge's connector / label / notes is a change to the point it stands for.

    The edge already carries the new values. Returns the node that owns the point when it
    changed, so the caller syncs (the other edge attributes are derived from the point).
    """
    attrs = (edge.attributes or {}).get("legacy_ref", "")
    table = attrs.partition(":")[0]
    if table not in ("channel_patch_points", "output_patch_points", "channel_list_outputs"):
        return None
    sent = data.get("attributes") or {}
    if table == "channel_list_outputs":  # the console -> bus edge carries the first point
        first = (edge.attributes or {}).get("first_point") or {}
        sent = sent.get("first_point") or {}
        point_id = first.get("point_id")
    else:
        point_id = (edge.attributes or {}).get("point_id")
    changes = {k: sent[k] for k in POINT_KEYS if k in sent}
    owner = _owner_of_edge(edge)
    if not changes or not point_id or owner is None:
        return None
    node = await db.get(GraphDevice, owner)
    if node is None or node.legacy_ref:
        return None
    await update_point(
        db,
        node.kind,
        public_id(node),
        uuid.UUID(point_id),
        {k: v or "" for k, v in changes.items()},
    )
    return node


async def edge_delete(db: AsyncSession, edge: ConnectionEdge) -> GraphDevice | None:
    """Deleting an edge removes the point it stands for."""
    ref = (edge.attributes or {}).get("legacy_ref", "")
    table = ref.partition(":")[0]
    if table not in ("channel_patch_points", "output_patch_points", "channel_list_outputs"):
        return None
    if table == "channel_list_outputs":
        point_id = ((edge.attributes or {}).get("first_point") or {}).get("point_id")
    else:
        point_id = (edge.attributes or {}).get("point_id")
    owner = _owner_of_edge(edge)
    node = await db.get(GraphDevice, owner) if owner else None
    if not point_id or node is None or node.legacy_ref:
        return None
    return node if await delete_point(db, node.kind, public_id(node), uuid.UUID(point_id)) else None


# --- the sync -------------------------------------------------------------------------------


async def sync_edges(builder) -> None:
    """Draw channel input paths and output chains from their native nodes.

    ``builder`` is the running ``Backfill``: the edges go through its ``edge()`` (refs = the point
    ids, as the old rows' ids were), so they are diffed, keep their ids and are pruned when their
    point is gone. Channel patch points run toward the channel endpoint; output chains retain their
    console-outward direction. A point whose device has no node is skipped (as a missing device
    always was).
    """
    nodes = builder.nodes
    by_id = {n.id: n for n in (*nodes, *builder.devices.values())}
    channels = _of_kind(nodes, CHANNEL)
    before = {n.id: n.attributes for n in channels}
    out_before = {n.id: n.attributes for n in _of_kind(nodes, OUTPUT)}
    reconcile_soft_patch(channels, by_id)
    reconcile_out_endpoints(_of_kind(nodes, OUTPUT), channels, by_id)
    reconcile_stereo_links(channels, _of_kind(nodes, LIST))
    source_ports = assign_source_ports(channels, by_id)
    # Channel nodes are not in the sync's device set, so a change made here (a mirrored +48V, a
    # derived socket, a link) would never reach open workspaces: report those nodes as changed.
    for node in channels:
        if node.attributes is not before[node.id]:
            builder.result.changed_devices.append(node.id)
    for node in _of_kind(nodes, OUTPUT):
        if node.attributes is not out_before.get(node.id, node.attributes):
            builder.result.changed_devices.append(node.id)
    for node in _of_kind(nodes, CHANNEL):
        number = (node.attributes or {}).get("channel_number")
        points = []
        for point in _sorted(node):
            target = by_id.get(_uuid(point.get("device_id")))
            # Gear is defined by kind (as job_hardware and _gear_by_id do), not by a legacy ref:
            # stageboxes from /graph/devices or Stockwire import have no `device:` ref. Filtering
            # on the ref dropped their patch hop from the graph — the soft patch and editor
            # still agreed, but the flow, reports and every edge-based read lost it.
            if target is None or target.kind in devices_native.NON_GEAR_KINDS:
                builder.result.notes.append(f"patch point {point['point_id']}: device missing")
                continue
            points.append((point, target))

        # Older workspaces stored this as an unreferenced mic->channel edge. Replace that edge
        # with the derived relation below when the linked source is still selected.
        attrs = node.attributes or {}
        source_id = _uuid(attrs.get("source_device_id"))
        source = by_id.get(source_id)
        original_source = source
        # A Shure-linked wireless channel (issue #198) is fed by the RECEIVER's wired output,
        # not by the RF-linked transmitter: the actual cable starts at ``receiver.out{slot}``.
        # Keep that as the channel_sources edge (Receiver -> Stagebox -> Mixer) but ALSO draw a
        # real transmitter -> receiver.rf{slot} edge below, so the receiver sits BETWEEN the
        # wireless source and the rest of the flow instead of replacing it.
        receiver_id = _uuid(attrs.get("receiver_id"))
        receiver = by_id.get(receiver_id) if receiver_id is not None else None
        receiver_out = ""
        if receiver is not None and receiver.kind == "wireless_receiver":
            slot = attrs.get("receiver_channel")
            receiver_out = f"out{slot}" if slot else ""
            source = receiver
        if receiver_out and receiver is not None:
            builder.tx_channel_ids.add(str(node.id))
            transmitter = (
                original_source
                if original_source is not None and original_source.id != node.id
                else None
            )
            tx_ref = f"channel_transmitter:{node.id}"
            if transmitter is None:
                transmitter = builder.devices.get(tx_ref) or next(
                    (
                        d
                        for d in by_id.values()
                        if d.kind == "wireless_transmitter"
                        and str((d.attributes or {}).get("channel_id") or "") == str(node.id)
                    ),
                    None,
                )
            if transmitter is None:
                # No gear node is linked (the usual case: only a typed source_label). Derive a
                # stable transmitter node owned by this channel; prune() removes it on unbind.
                label = str(attrs.get("source_label") or node.name or "")
                transmitter = GraphDevice(
                    id=uuid.uuid4(),
                    job_id=builder.job_id,
                    venue_id=builder.venue_id,
                    domain="audio",
                    kind="wireless_transmitter",
                    name=f"{label} (TX)" if label else "Wireless TX",
                    attributes={
                        "legacy_ref": tx_ref,
                        "channel_id": str(node.id),
                        "device_type": "wireless_transmitter",
                        "source_label": label,
                    },
                    ports=[
                        {
                            "id": "out1",
                            "direction": "out",
                            "signal": "audio",
                            "connector": None,
                            "channels": 1,
                            "label": "RF out",
                        }
                    ],
                    legacy_ref=tx_ref,
                )
                builder.db.add(transmitter)
                builder.devices[tx_ref] = transmitter
                by_id[transmitter.id] = transmitter
            tx_out = builder.named_port(transmitter, "out", "audio", "out1")
            rx_in = builder.named_port(receiver, "in", "audio", f"rf{slot}")
            builder.edge(
                f"channel_receiver_in:{node.id}",
                "audio",
                transmitter,
                tx_out,
                receiver,
                rx_in,
                attributes={
                    "channel_id": str(node.id),
                    "wireless_tx": True,
                    "receiver_channel": slot,
                },
            )
        if source is not None and source.id != node.id:
            old_edges = (
                await builder.db.scalars(
                    select(ConnectionEdge).where(
                        scope_filter(ConnectionEdge, builder.job_id, builder.venue_id),
                        ConnectionEdge.signal == "audio",
                        ConnectionEdge.src_device_id == source.id,
                        ConnectionEdge.dst_device_id == node.id,
                    )
                )
            ).all()
            for edge in old_edges:
                if not (edge.attributes or {}).get("legacy_ref"):
                    await builder.db.delete(edge)
                    builder.result.removed_edges.append(edge.id)
                    builder.result.removed += 1

            # the output this channel has of a shared source (assign_source_ports), else the first
            outs = source_outputs(source)
            out_slot = next(
                (p for p in outs if p["id"] == source_ports.get(node.id)),
                outs[0] if outs else None,
            )
            out_port_id = out_slot["port"] if out_slot else None
            # a multi-output port is shared: the socket says which of its outputs this cable uses
            out_socket = out_slot["socket"] if out_slot else None
            if receiver_out:
                receiver_port = next(
                    (p for p in (receiver.ports or []) if p.get("id") == receiver_out), None
                )
                if receiver_port is not None:
                    out_port_id, out_socket = receiver_port["id"], None
            if out_port_id is not None:
                first = points[0] if points else None
                first_connector = first[0].get("connector") if first else ""
                destination = first[1] if first else node
                dport, socket_attrs = _arrival(
                    builder, first[0] if first else None, destination, first_connector
                )
                edge_attrs = {
                    "channel_id": str(node.id),
                    "channel_source": True,
                    **socket_attrs,
                }
                if out_socket:
                    edge_attrs["src_socket"] = out_socket
                if receiver_out:
                    edge_attrs["channel_receiver"] = True
                    edge_attrs["receiver_channel"] = attrs.get("receiver_channel")
                builder.edge(
                    f"channel_sources:{node.id}",
                    "audio",
                    source,
                    out_port_id,
                    destination,
                    dport,
                    attributes=edge_attrs,
                )

        for index, (point, source_step) in enumerate(points):
            destination = points[index + 1][1] if index + 1 < len(points) else node
            destination_connector = (
                points[index + 1][0].get("connector")
                if index + 1 < len(points)
                else (node.attributes or {}).get("input_type")
            )
            row = _ns(point)
            following = points[index + 1][0] if index + 1 < len(points) else None
            dport, socket_attrs = _arrival(builder, following, destination, destination_connector)
            sport, out_attrs = _departure(builder, point, source_step, destination_connector)
            builder.edge(
                f"channel_patch_points:{point['point_id']}",
                "audio",
                source_step,
                sport,
                destination,
                dport,
                attributes={
                    **socket_attrs,
                    **out_attrs,
                    "channel_number": number,
                    "cable_point_id": (
                        str(points[index + 1][0]["point_id"]) if index + 1 < len(points) else None
                    ),
                    **_point_attrs(row, node),
                },
            )
    for bus in _of_kind(nodes, OUTPUT):
        chain = [_ns(p) for p in _sorted(bus) if by_id.get(_uuid(p.get("device_id"))) is not None]
        by_point = {p.id: p for p in chain}
        attributes = bus.attributes or {}
        console = by_id.get(_uuid(chain[0].device)) if chain else None
        if console is not None:
            builder.edge(
                f"channel_list_outputs:{public_id(bus)}",
                "audio",
                console,
                builder.port(console, "out", "audio", attributes.get("connector") or ""),
                bus,
                "in",
                attributes={
                    "connector": attributes.get("connector"),
                    "first_point": _point_attrs(chain[0], bus, bus_connector=True),
                    "chain": str(bus.id),
                    "position": chain[0].position,
                },
            )
        for index, point in enumerate(chain):
            if index == 0:
                continue
            parent = by_point.get(point.parent_id) if point.parent_id else chain[index - 1]
            target = by_id.get(_uuid(point.device))
            if parent is None or target is None:
                continue
            src = bus if parent is chain[0] else by_id.get(_uuid(parent.device))
            if src is None:
                continue
            if src is bus:
                sport, out_attrs = "out", {}
            else:
                sport, out_attrs = _departure(builder, vars(parent), src, point.connector)
            dport, in_attrs = _arrival(builder, vars(point), target, point.connector)
            builder.edge(
                f"output_patch_points:{point.id}",
                "audio",
                src,
                sport,
                target,
                dport,
                attributes={
                    **in_attrs,
                    **out_attrs,
                    "output_id": str(public_id(bus)),
                    "parallel": point.parallel,
                    **_point_attrs(point, bus, bus_connector=True),
                },
            )


def source_outputs(device: GraphDevice) -> list[dict]:
    """The outputs of a channel's source device a channel can be wired from, one entry per socket.

    A connector group is stored as ONE port with a ``channels`` count (a DI with two XLR outs is
    ``out-xlr`` x 2, a stereo mic likewise), so a port with N channels yields N slots
    ``{id, port, socket, label}``; ``id`` is ``<port>:<n>`` (a single-socket port keeps its bare
    port id and has no socket). Counting ports instead of sockets was why such a device could only
    feed one channel. Every audio out counts, not only XLR (playback devices, jack outs), but XLR
    ports come first so a device with both keeps the output its source cable always started from.
    The web mirrors this in ``sourceOutputs`` (web/src/utils/workspace.js)."""
    ports = [
        port
        for port in (device.ports or [])
        if port.get("direction") == "out" and port.get("signal") in (None, "audio")
    ]
    # stable sort: XLR ports first, the rest in port order
    ports.sort(key=lambda port: "xlr" not in (port.get("connector") or "").lower())
    slots: list[dict] = []
    for port in ports:
        count = int(port.get("channels") or 1)
        label = port.get("label") or port["id"]
        if count <= 1:
            slots.append({"id": port["id"], "port": port["id"], "socket": None, "label": label})
            continue
        slots.extend(
            {
                "id": f"{port['id']}:{socket}",
                "port": port["id"],
                "socket": socket,
                "label": f"{label} {socket}",
            }
            for socket in range(1, count + 1)
        )
    return slots


def assign_source_ports(
    channels: list[GraphDevice], by_id: dict[uuid.UUID, GraphDevice]
) -> dict[uuid.UUID, str]:
    """Which output of its source device each channel is wired from.

    Several channels of one list may share a source (a stereo DI or linebox: L and R are two
    channels of the same device), and each must then leave from its own output. A channel's
    ``source_port`` attribute (set with the output picker in the channel list) wins when it names
    one of the device's outputs; the others take the next output no channel of the group has, in
    channel-number order, so a stereo pair (L = lower number) gets out 1 / out 2 by itself. When the
    outputs run out the rest fall back to the first output, as before (a split).

    The groups are per list on purpose: the FOH and monitor lists fed from the same mic through a
    split both use its one output. Channels fed by a wireless receiver slot are left out (their
    cable starts at the receiver's own ``out{slot}``). The web mirrors this in ``sourcePorts``.
    """
    groups: dict[tuple[str, uuid.UUID], list[GraphDevice]] = {}
    for node in channels:
        attrs = node.attributes or {}
        receiver = by_id.get(_uuid(attrs.get("receiver_id")))
        if (
            receiver is not None
            and receiver.kind == "wireless_receiver"
            and attrs.get("receiver_channel")
        ):
            continue
        source_id = _uuid(attrs.get("source_device_id"))
        if source_id is None or source_id not in by_id or source_id == node.id:
            continue
        groups.setdefault((str(attrs.get("list_id")), source_id), []).append(node)
    assigned: dict[uuid.UUID, str] = {}
    for (_, source_id), members in groups.items():
        # slot ids (``<port>:<socket>`` or a bare port id): what ``source_port`` stores
        outs = [p["id"] for p in source_outputs(by_id[source_id])]
        if not outs:
            continue
        members.sort(
            key=lambda n: (int((n.attributes or {}).get("channel_number") or 0), str(n.id))
        )
        taken: set[str] = set()
        for node in members:
            chosen = (node.attributes or {}).get("source_port")
            if chosen in outs:
                assigned[node.id] = chosen
                taken.add(chosen)
        for node in members:
            if node.id in assigned:
                continue
            free = next((port for port in outs if port not in taken), outs[0])
            assigned[node.id] = free
            taken.add(free)
    return assigned


def reconcile_stereo_links(channels: list[GraphDevice], lists: list[GraphDevice]) -> None:
    """Make the new link keys agree with the pair fields the Inputs page toggle writes.

    ``stereo`` + ``stereo_channel`` (the old pairing) and ``is_stereo_linked`` + primary/secondary
    (the console link) describe the same pair, and the graph PATCH the Inputs page uses can change
    only the old fields. So after every sync a *reciprocal* old-style pair that obeys the console's
    pairing rules becomes a link (lower number = primary), and link keys with no such pair behind
    them (the toggle was switched off, or the partner is gone) are removed. An *existing* link is
    kept while its reciprocal pair stands even if the console's rules changed since (a new profile,
    a smaller input count): silently dissolving it would leave the two sources of truth disagreeing.
    A brand-new pair that breaks a rule is simply not linked.
    """
    from app.domains.audio import console

    profiles = {
        str(lst.id): console.profile_from_stored((lst.attributes or {}).get("mixer_profile"))
        for lst in lists
    }
    limits = {str(lst.id): (lst.attributes or {}).get("mixer_inputs") for lst in lists}
    by_key = {
        (str((n.attributes or {}).get("list_id")), (n.attributes or {}).get("channel_number")): n
        for n in channels
    }
    for node in channels:
        attrs = node.attributes or {}
        list_id = str(attrs.get("list_id"))
        number = attrs.get("channel_number")
        partner_number = attrs.get("stereo_channel") if attrs.get("stereo") else None
        partner = by_key.get((list_id, partner_number)) if partner_number else None
        pattrs = (partner.attributes or {}) if partner is not None else {}
        wanted = None
        if (
            partner is not None
            and partner is not node
            and pattrs.get("stereo")
            and pattrs.get("stereo_channel") == number
        ):
            low, high = sorted((int(number), int(partner_number)))
            try:
                console.check_link(
                    low, high, profiles.get(list_id), mixer_inputs=limits.get(list_id)
                )
                wanted = {
                    "is_stereo_linked": True,
                    "stereo_link_role": "primary" if number == low else "secondary",
                    "stereo_partner_id": str(public_id(partner)),
                }
            except console.LinkError:
                wanted = None
                if attrs.get("is_stereo_linked") and attrs.get("stereo_partner_id") == str(
                    public_id(partner)
                ):
                    continue  # already linked and still paired: leave it as it is
        current = {
            k: attrs.get(k) for k in ("is_stereo_linked", "stereo_link_role", "stereo_partner_id")
        }
        if wanted is None:
            if any(v for v in current.values()):
                node.attributes = {
                    k: v
                    for k, v in attrs.items()
                    if k not in ("is_stereo_linked", "stereo_link_role", "stereo_partner_id")
                }
        elif any(current.get(k) != v for k, v in wanted.items()):
            node.attributes = {**attrs, **wanted}
    # A secondary follows its primary's shared fields (name, colour, group, +48V). Doing it here, on
    # every sync, covers edits that arrive through the graph PATCH the Inputs page uses, which never
    # passes through the audio route that mirrors them.
    by_id = {str(public_id(n)): n for n in channels}
    for node in channels:
        attrs = node.attributes or {}
        if attrs.get("stereo_link_role") != "secondary":
            continue
        primary = by_id.get(str(attrs.get("stereo_partner_id")))
        if primary is None:
            continue
        shared = console.mirrored_fields(primary.attributes or {})
        merged = {k: v for k, v in attrs.items() if k not in shared}
        merged.update({k: v for k, v in shared.items() if v is not None})
        if merged != attrs:
            node.attributes = merged
            if "source_label" in shared and shared["source_label"]:
                node.name = _channel_name(merged)


def _has_port(device: GraphDevice, port_id: str | None, direction: str) -> bool:
    return bool(port_id) and any(
        p.get("id") == port_id and p.get("direction") in (direction, "both")
        for p in device.ports or []
    )


def _arrival(
    builder: Any, point: dict | None, destination: GraphDevice, connector: str
) -> tuple[str, dict]:
    """Port and socket attributes for an edge arriving at ``destination`` (a step's device).

    The step's own ``in_port``/``in_socket`` win; otherwise the sync guesses a port from the
    connector. The soft patch needs no special case: ``reconcile_soft_patch`` has already stamped
    its socket onto the strip-side hop (``console.stamp_soft_hop``) before any edge is drawn. The
    guess runs only when needed because ``Backfill.port`` invents a port on a device without one.
    A chosen port the device no longer has (its connectors were edited) is ignored rather than
    drawn as an edge to a port that does not exist.
    """
    if point is not None and _has_port(destination, point.get("in_port"), "in"):
        socket = point.get("in_socket")
        return point["in_port"], ({"dst_socket": socket} if socket else {})
    return builder.port(destination, "in", "audio", connector or ""), {}


def _departure(
    builder: Any, point: dict | None, source: GraphDevice, connector: str
) -> tuple[str, dict]:
    """Port and socket attributes for an edge leaving a step's device: the step's chosen
    ``out_port``/``out_socket`` when the device has that port, else the sync's guess."""
    if point is not None and _has_port(source, point.get("out_port"), "out"):
        socket = point.get("out_socket")
        return point["out_port"], ({"src_socket": socket} if socket else {})
    return builder.port(source, "out", "audio", connector or ""), {}


def reconcile_out_endpoints(
    outputs: list[GraphDevice], channels: list[GraphDevice], by_id: dict
) -> None:
    """Chain -> bus output endpoints: keep each bus's ``out_endpoints`` in step with its chain.

    Endpoints survive while one of their devices is still on the bus's chain; with none stored, the
    first hop naming an output socket (``Out 5`` / ``Out 5-6``) yields one. Sockets used by a
    channel's direct out or another bus's endpoints are never derived.
    """
    from app.domains.audio import console

    devices = _gear_by_id(by_id)
    taken: set[str] = set()
    for channel in channels:
        key = console.socket_key((channel.attributes or {}).get("direct_out"))
        if key:
            taken.add(key)
    ordered = sorted(outputs, key=lambda n: (n.position or 0, str(n.id)))
    for node in ordered:  # stored endpoints claim their sockets first
        for endpoint in (node.attributes or {}).get("out_endpoints") or []:
            taken.update(console.endpoint_keys(endpoint))
    for node in ordered:
        attrs = node.attributes or {}
        own = {k for e in attrs.get("out_endpoints") or [] for k in console.endpoint_keys(e)}
        endpoints = console.derive_out_endpoints(
            attrs, attrs.get("points") or [], devices, taken - own, attrs.get("mode")
        )
        if endpoints != (attrs.get("out_endpoints") or []):
            changed = dict(attrs)
            if endpoints:
                changed["out_endpoints"] = endpoints
                taken.update(k for e in endpoints for k in console.endpoint_keys(e))
            else:
                changed.pop("out_endpoints", None)
            node.attributes = changed


def _gear_by_id(by_id: dict) -> dict[str, GraphDevice]:
    """The physical devices a chain or bus endpoint can point at, by node id.

    "Gear" is decided by kind (as ``console_service.job_hardware`` does), not by a ``device:``
    legacy ref: gear added through the generic ``/graph/devices`` endpoint or the Stockwire import
    has no such ref. Filtering on the ref here made the sync drop every soft patch to that gear
    right after the write that created it (the API answered 200, the link was gone), because the
    write validates against ``job_hardware`` and this sync is what undoes anything it cannot
    resolve. Both lookups must agree on what counts as a device.
    """
    return {
        str(n.id): n
        for n in by_id.values()
        if n.kind not in devices_native.NON_GEAR_KINDS
        and not n.legacy_ref
        or (n.legacy_ref or "").startswith("device:")
    }


def reconcile_soft_patch(channels: list[GraphDevice], by_id: dict) -> None:
    """Chain -> soft patch: set each channel's ``dsp_source`` from its patch chain (see console.py).

    Runs inside every graph sync, so every way of editing a chain (point CRUD, chain replace, edge
    edit, device swap or removal) keeps the structured socket in step. The chain wins on a
    disagreement; a soft patch whose chain no longer ends at its device is dropped. A socket may
    feed several strips (a split source), so nothing is stolen or refused here.
    """
    from app.domains.audio import console

    devices = _gear_by_id(by_id)
    socket_cache: dict[str, list[dict]] = {}  # each device's sockets, expanded once per sync
    for node in channels:
        attrs = node.attributes or {}
        # every strip, secondary legs included: each leg of a pair has its own patch
        ref, _ = console.derive_from_chain(attrs, attrs.get("points") or [], devices, socket_cache)
        changed = dict(attrs)
        if ref != attrs.get("dsp_source"):
            if ref is None:
                changed.pop("dsp_source", None)
            else:
                changed["dsp_source"] = ref
        # keep the soft-patched hop at the strip end of the chain (see pin_soft_patch_last)
        pinned = console.pin_soft_patch_last(
            changed.get("points") or [], ref["device_id"] if ref else None
        )
        if pinned is not None:
            changed["points"] = pinned
        # ... and carrying the exact socket, so the edge into it is drawn on that socket
        stamped = console.stamp_soft_hop(changed.get("points") or [], ref)
        if stamped is not None:
            changed["points"] = stamped
        if changed != attrs:
            node.attributes = changed


def _sorted(node: GraphDevice) -> list[dict]:
    return sorted((node.attributes or {}).get("points", []), key=lambda p: p.get("position") or 0)


def _ns(point: dict) -> SimpleNamespace:
    """A point as ``backfill._point_attrs`` and the edge builder read it."""
    return SimpleNamespace(
        id=_uuid(point["point_id"]),
        position=point.get("position") or 0,
        point_type=point.get("point_type") or "mixer",
        connector=point.get("connector") or "",
        patch_label=point.get("patch_label") or "",
        notes=point.get("notes") or "",
        parent_id=_uuid(point.get("parent_id")),
        parallel=bool(point.get("parallel")),
        bus_connector=point.get("bus_connector"),
        device=point.get("device_id"),
        **{key: point.get(key) for key in SOCKET_KEYS},
    )


async def plot_targets(
    db: AsyncSession, job_id: uuid.UUID, nodes: list[GraphDevice] | None = None
) -> dict[str, Any]:
    """What a plot element can link to: the public ids of the channels and the patch points
    (with the public id of the device each is on), for ``plot_native`` to resolve and validate.

    ``nodes``: the job's nodes when the caller already read them (the sync)."""
    if nodes is None:
        nodes = await job_nodes(db, job_id)
    devices = _device_public(nodes)
    channels: dict[uuid.UUID, GraphDevice] = {}
    inputs: dict[uuid.UUID, uuid.UUID | None] = {}
    outputs: dict[uuid.UUID, uuid.UUID | None] = {}
    for node in _of_kind(nodes, CHANNEL):
        channels[public_id(node)] = node
        for p in (node.attributes or {}).get("points", []):
            inputs[uuid.UUID(p["point_id"])] = devices.get(_uuid(p.get("device_id")))
    for node in _of_kind(nodes, OUTPUT):
        for p in (node.attributes or {}).get("points", []):
            outputs[uuid.UUID(p["point_id"])] = devices.get(_uuid(p.get("device_id")))
    return {
        "channels": channels,
        "patch_point_device": inputs,
        "output_point_device": outputs,
        "now": datetime.now(),
    }


# --- events ---------------------------------------------------------------------------------


async def publish_nodes(db: AsyncSession, job_id: Any, node_ids: list[uuid.UUID]) -> None:
    """Tell open workspaces about nodes a legacy-API write created or changed.

    The sync that follows every legacy write publishes only what *it* changed; these nodes were
    written before it, so they are announced here (the edges follow from the sync). ``job_id`` is
    a job id or a ``scope.VenueScope`` (the venue room).
    """
    from app.domains.graph import schemas, scope

    publish_job_event = scope.publish

    for node_id in dict.fromkeys(node_ids):
        node = await db.get(GraphDevice, node_id)
        if node is not None:
            await db.refresh(node)
            payload = schemas.GraphDeviceRead.model_validate(node).model_dump(mode="json")
            await publish_job_event(job_id, "graph.device.upsert", payload)


async def publish_removed(job_id: Any, removed: tuple[list[str], list[str]] | None) -> None:
    """Tell open workspaces that nodes (and their edges) were deleted (job id or venue scope)."""
    from app.domains.graph.scope import publish as publish_job_event

    if removed is None:
        return
    nodes, edges = removed
    for index, node_id in enumerate(nodes):
        await publish_job_event(
            job_id, "graph.device.delete", {"id": node_id, "edge_ids": edges if index == 0 else []}
        )
    for payload in getattr(removed, "elements", []):
        await publish_job_event(job_id, "graph.device.upsert", payload)


async def node_id_of(db: AsyncSession, kind: str, ident: uuid.UUID) -> uuid.UUID | None:
    node = await find_node(db, kind, ident)
    return node.id if node else None
