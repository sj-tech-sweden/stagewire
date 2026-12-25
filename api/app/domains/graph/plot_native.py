"""Stage plot elements on the graph (no legacy table behind them).

A plot element is a ``plot_element`` node (domain ``other``) with no ``legacy_ref``. Its public id
(``ids.public_id``) is its legacy id for an imported element (``attributes.legacy_id``) and its
own node id for a new one; the plot, the cable routes and the load tree key on that id.

Everything the old row held is on the node:

- geometry is the node's canvas (``canvas_x_cm`` / ``canvas_y_cm`` / ``canvas_rotation`` =
  ``position_x`` / ``position_y`` / ``rotation``), the label is ``attributes.label`` and the node
  name follows it (``label`` or, empty, the element type);
- the appearance and specs are attributes under their old column names (``element_type``,
  ``width_cm``, ``image_url``, ``coverage_angle_h``, ``coverage_distance_m``, ``focal_mm``,
  ``power_connector``), except the footprint depth: ``depth_cm`` (it was ``height_cm``, still
  accepted and reported; graph/placement.py);
- the six links to channel / device / patch point / output point / video input / lens are the
  *public ids* of their targets (``linked_*_id``). They are plain ids, not foreign keys, so a
  target that is deleted leaves a dangling id until the next sync, which clears it
  (``sync_links``, the same effect the foreign keys' ``ON DELETE SET NULL`` had). A deleted
  *channel* is unlinked at once (``unlink_channels``, from ``audio_native.delete_node_tree``);
- an element can own **several channels** (a drum kit: Kick, Snare, OH L/R, ...; issue #322):
  ``linked_channel_ids`` is the ordered list and ``linked_channel_id`` mirrors its first entry,
  so every reader written for one channel (reports, the mic plan, the inspector of older clients)
  still sees the element's main channel. An element saved before the list existed has only
  ``linked_channel_id``; ``channel_links`` reads it as a list of one, so no data migration is
  needed (the attributes are JSON). A channel belongs to **at most one** element:
  ``check_channels_free`` refuses a write that would put it on a second one;
- the load links are the graph *node ids* of the rigging point and of the power host
  (``rigging_point_id`` / ``power_node_id``), the way fixtures and devices hold them; the views
  below turn them back into public ids for the power engine and the rigging summary.

The link edges the plot draws (``link`` signal, role = what is linked) are derived from those
attributes by ``sync_links``, called from the sync; a link set through the graph (a link edge, or
``PUT plot-elements/{id}/links``) writes the attribute and the sync draws the edge.
"""

import uuid
from types import SimpleNamespace

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.graph import placement, power_native
from app.domains.graph.ids import public_id
from app.domains.graph.models import ConnectionEdge, GraphDevice, scope_filter

ELEMENT_FIELDS = (
    "element_type",
    "width_cm",
    "depth_cm",
    # the old name of depth_cm (a screen's picture height): written as sent and moved on flush
    "height_cm",
    "image_url",
    # built-in stageplot preset instance: which preset plus the per-item overrides. Free-form JSON,
    # so no migration; the defaults keep every plot saved before presets rendering as it always did.
    "preset_id",
    "directional",
    "color",
    "scale",
    "stack_order",
    "coverage_angle_h",
    "coverage_distance_m",
    # acoustic model (audio/acoustics.py); 0 = not filled in, a documented default is assumed.
    # mount_height_cm / tilt_deg are written here for the old API shape and moved into the
    # placement columns on flush (graph/placement.py lift_legacy); reads come from the columns.
    "mount_height_cm",
    "tilt_deg",
    "coverage_angle_v",
    "sensitivity_db",
    "rated_power_w",
    "focal_mm",
    "power_connector",
    # whether the item's channels are listed under it on the plot (issue #325): True / False as
    # set in the inspector, absent = the default (on from two channels; graph/channel_badge.py)
    "channel_list",
)
# attribute (= old column) -> role of the ``link`` edge from the element to its target
LINKS = {
    "linked_channel_id": "channel",
    "linked_device_id": "device",
    "linked_patch_point_id": "patch_point",
    "linked_output_point_id": "output_point",
    "linked_video_input_id": "video_input",
    "linked_lens_device_id": "lens",
}
ROLE_COLUMN = {role: column for column, role in LINKS.items()}
# Values the old row's NOT NULL columns defaulted to; a null in an edit keeps the default.
DEFAULTS = {
    "element_type": "custom",
    "width_cm": 60.0,
    "depth_cm": placement.DEFAULT_DEPTH_CM,
    "image_url": "",
    "preset_id": "",
    "directional": False,
    "color": "",
    "scale": 1.0,
    "stack_order": 0.0,
    "coverage_angle_h": 0.0,
    "coverage_distance_m": 0.0,
    "coverage_angle_v": 0.0,
    "sensitivity_db": 0.0,
    "rated_power_w": 0.0,
    "power_connector": "",
}
CANVAS = {"position_x": "canvas_x_cm", "position_y": "canvas_y_cm", "rotation": "canvas_rotation"}
# the order the source link of an element is chosen in (what its cable starts at)
SOURCE_ORDER = ("channel", "video_input", "output_point", "patch_point")
# The ordered channel list of an element (issue #322); ``linked_channel_id`` mirrors its first id.
CHANNELS = "linked_channel_ids"


def channel_links(attributes: dict | None) -> list[str]:
    """The element's channel ids, in order (public ids as strings, no repeats).

    The list wins when it is there; an element saved before it existed has only the single
    ``linked_channel_id``, which is read as a list of one.
    """
    a = attributes or {}
    raw = a.get(CHANNELS)
    if isinstance(raw, list):
        values = [str(v) for v in raw if v]
    else:
        values = [str(a["linked_channel_id"])] if a.get("linked_channel_id") else []
    return list(dict.fromkeys(values))


def with_channels(attributes: dict, ids: list) -> dict:
    """``attributes`` holding exactly ``ids`` as its channels (the list and its first-id mirror)."""
    ids = list(dict.fromkeys(str(i) for i in ids if i))
    out = {k: v for k, v in attributes.items() if k not in (CHANNELS, "linked_channel_id")}
    if ids:
        out[CHANNELS] = ids
        out["linked_channel_id"] = ids[0]
    return out


def channels_after(attributes: dict | None, data: dict) -> list[str] | None:
    """The channel list a write leaves on an element, or None when it does not touch channels.

    ``linked_channel_ids`` replaces the whole list. The single ``linked_channel_id`` (the old API,
    and older clients) sets the element's *main* channel: a new id goes first and the others stay
    behind it; None drops the main channel and the next one becomes main. Both sent: the list wins.
    """
    if CHANNELS in data:
        return [str(v) for v in data[CHANNELS] or [] if v]
    if "linked_channel_id" not in data:
        return None
    current = channel_links(attributes)
    value = data["linked_channel_id"]
    if value is None:
        return current[1:]
    return [str(value), *(c for c in current if c != str(value))]


async def check_channels_free(
    db: AsyncSession,
    job_id: uuid.UUID | None,
    node: GraphDevice | None,
    ids: list,
    venue_id: uuid.UUID | None = None,
) -> None:
    """Refuse (409) channels that are already on another element of the job / venue.

    One channel is one source on stage, so it can only be drawn by one plot item; two items
    claiming it would both start its cable and both rename it. ``node`` is the element being
    written (None while it is being created); its own channels are of course allowed.
    """
    wanted = {str(i) for i in ids if i}
    if not wanted:
        return
    for other in await element_nodes(db, job_id, venue_id):
        if node is not None and other.id == node.id:
            continue
        taken = wanted & set(channel_links(other.attributes))
        if taken:
            name = (other.attributes or {}).get("label") or other.name
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"That channel is already on \u201c{name}\u201d. Unlink it there first.",
            )


async def unlink_channels(
    db: AsyncSession,
    job_id: uuid.UUID | None,
    channel_ids: list,
    venue_id: uuid.UUID | None = None,
) -> list[GraphDevice]:
    """Take deleted channels off every element at once; returns the elements that changed.

    Without this an element kept the id of a deleted channel until the next sync cleared it, so a
    client reading the element in between saw a link to nothing.
    """
    gone = {str(i) for i in channel_ids if i}
    touched = []
    if not gone:
        return touched
    for node in await element_nodes(db, job_id, venue_id):
        current = channel_links(node.attributes)
        kept = [c for c in current if c not in gone]
        if kept != current:
            node.attributes = with_channels(dict(node.attributes or {}), kept)
            touched.append(node)
    return touched


def is_element(node: GraphDevice | None) -> bool:
    return node is not None and node.kind == "plot_element"


def _age(node: GraphDevice) -> tuple[float, str]:
    """Oldest first; ``timestamp`` so a naive and an aware datetime (sqlite, postgres) compare."""
    return (node.created_at.timestamp() if node.created_at else 0.0, str(node.id))


async def element_nodes(
    db: AsyncSession, job_id: uuid.UUID | None = None, venue_id: uuid.UUID | None = None
) -> list[GraphDevice]:
    rows = await db.scalars(
        select(GraphDevice).where(
            scope_filter(GraphDevice, job_id, venue_id), GraphDevice.kind == "plot_element"
        )
    )
    return sorted(rows.all(), key=_age)


async def host_of(
    db: AsyncSession,
    job_id: uuid.UUID | None,
    element_id: uuid.UUID,
    venue_id: uuid.UUID | None = None,
) -> GraphDevice | None:
    return next(
        (n for n in await element_nodes(db, job_id, venue_id) if public_id(n) == element_id), None
    )


def _uuid(value) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


async def _id_maps(
    db: AsyncSession, job_id: uuid.UUID | None = None, venue_id: uuid.UUID | None = None
) -> tuple[dict, dict]:
    """Graph node id (as the attributes hold it) -> public id, for rigging points and power."""
    points = {
        str(n.id): public_id(n)
        for n in (
            await db.scalars(
                select(GraphDevice).where(
                    scope_filter(GraphDevice, job_id, venue_id),
                    GraphDevice.kind == "rigging_point",
                )
            )
        ).all()
    }
    power = {
        str(h.id): pid for pid, h in (await power_native.host_nodes(db, job_id, venue_id)).items()
    }
    return points, power


def view(node: GraphDevice, points: dict, power: dict, link_edges: dict) -> SimpleNamespace:
    """An element shaped like the old ``StagePlotElement`` row.

    ``graph_device_id`` and the source pair are derived from the element's link edges (the node of
    its device, and the first of channel / video input / output point / patch point linked).
    """
    a = node.attributes or {}
    channels = channel_links(a)
    targets = dict(link_edges.get(node.id, {}))
    # an element with several channels has one channel edge each (keyed "channel:<id>"); its
    # cable starts at its main (first) channel
    targets.pop("channel", None)
    main = targets.get(f"channel:{channels[0]}") if channels else None
    targets = {k: v for k, v in targets.items() if not k.startswith("channel:")}
    if main is not None:
        targets["channel"] = main
    source_role = next((r for r in SOURCE_ORDER if r in targets), None)
    return SimpleNamespace(
        id=public_id(node),
        node_id=node.id,
        job_id=node.job_id,
        label=a.get("label") or "",
        position_x=node.canvas_x_cm or 0.0,
        position_y=node.canvas_y_cm or 0.0,
        rotation=node.canvas_rotation or 0.0,
        # the floor it stands on (#269); the acoustics lift a speaker onto it
        canvas_level=node.canvas_level,
        canvas_elevation_cm=node.canvas_elevation_cm,
        size_z_cm=node.size_z_cm,
        canvas_pitch=node.canvas_pitch or 0.0,
        canvas_roll=node.canvas_roll or 0.0,
        **{
            key: a.get(key, DEFAULTS.get(key))
            for key in ELEMENT_FIELDS
            if key not in placement.LEGACY_KEYS
        },
        # tilt and mount height live in the placement columns now, and the old height_cm is
        # depth_cm (graph/placement.py)
        **placement.legacy_view(node),
        **{column: _uuid(a.get(column)) for column in LINKS if column != "linked_channel_id"},
        linked_channel_id=_uuid(channels[0]) if channels else None,
        linked_channel_ids=[u for u in (_uuid(c) for c in channels) if u is not None],
        rigging_point_id=points.get(a.get("rigging_point_id")),
        power_node_id=power.get(a.get("power_node_id")),
        graph_device_id=targets.get("device"),
        graph_link_role=None,
        graph_source_id=targets.get(source_role) if source_role else None,
        graph_source_role=source_role,
    )


async def load_elements(
    db: AsyncSession, job_id: uuid.UUID | None = None, venue_id: uuid.UUID | None = None
) -> list[SimpleNamespace]:
    nodes = await element_nodes(db, job_id, venue_id)
    if not nodes:
        return []
    points, power = await _id_maps(db, job_id, venue_id)
    ids = {n.id for n in nodes}
    link_edges: dict[uuid.UUID, dict[str, uuid.UUID]] = {}
    for edge in (
        await db.scalars(
            select(ConnectionEdge).where(
                scope_filter(ConnectionEdge, job_id, venue_id), ConnectionEdge.signal == "link"
            )
        )
    ).all():
        if edge.src_device_id in ids:
            role = edge.dst_port
            if role == "channel":
                role = f"channel:{(edge.attributes or {}).get('legacy_target')}"
            link_edges.setdefault(edge.src_device_id, {})[role] = edge.dst_device_id
    return [view(n, points, power, link_edges) for n in nodes]


async def get_element(
    db: AsyncSession, job_id: uuid.UUID, element_id: uuid.UUID, venue_id: uuid.UUID | None = None
) -> SimpleNamespace | None:
    return next((e for e in await load_elements(db, job_id, venue_id) if e.id == element_id), None)


async def _graph_ids(
    db: AsyncSession, job_id: uuid.UUID | None, data: dict, venue_id: uuid.UUID | None = None
) -> dict:
    """The point and power node a caller names by public id, as graph node ids (or None)."""
    out: dict = {}
    if "rigging_point_id" in data:
        wanted = data["rigging_point_id"]
        node = next(
            (
                n
                for n in (
                    await db.scalars(
                        select(GraphDevice).where(
                            scope_filter(GraphDevice, job_id, venue_id),
                            GraphDevice.kind == "rigging_point",
                        )
                    )
                ).all()
                if public_id(n) == wanted
            ),
            None,
        )
        out["rigging_point_id"] = str(node.id) if node and wanted else None
    if "power_node_id" in data:
        host = (
            await power_native.host_of(db, job_id, data["power_node_id"], venue_id)
            if data["power_node_id"]
            else None
        )
        out["power_node_id"] = str(host.id) if host else None
    return out


def _name(attributes: dict) -> str:
    return attributes.get("label") or attributes.get("element_type") or "element"


def _apply(node: GraphDevice, data: dict, graph_ids: dict) -> None:
    """Write column-named ``data`` (what the old update took) onto the node."""
    if "depth_cm" in data:
        # a client sending both names means the new one; the old one would win on flush
        data = {k: v for k, v in data.items() if k != "height_cm"}
    attributes = dict(node.attributes or {})
    for key in ELEMENT_FIELDS:
        if key in data:
            value = data[key]
            if value is None and key in DEFAULTS:
                value = DEFAULTS[key]
            if value is None:
                attributes.pop(key, None)
            else:
                attributes[key] = value
    if "label" in data:
        attributes["label"] = data["label"] or ""
    channels = channels_after(attributes, data)
    if channels is not None:
        attributes = with_channels(attributes, channels)
    for column in LINKS:
        if column == "linked_channel_id":
            continue  # written above, with the channel list
        if column in data:
            if data[column] is None:
                attributes.pop(column, None)
            else:
                attributes[column] = str(data[column])
    for key, value in graph_ids.items():
        if value is None:
            attributes.pop(key, None)
        else:
            attributes[key] = value
    if not attributes.get("power_node_id"):
        attributes["power_connector"] = ""
    for column, canvas in CANVAS.items():
        if data.get(column) is not None:
            setattr(node, canvas, data[column])
    node.attributes = attributes
    node.name = _name(attributes)


def normalize_new(fields: dict) -> dict:
    """The fields of a ``plot_element`` node made through the graph API, with the element
    defaults the old row gave (type, size, empty label) and the label the plot always derived
    from the name."""
    attributes = dict(fields.get("attributes") or {})
    attributes["label"] = attributes["label"] if "label" in attributes else fields.get("name") or ""
    for key, default in DEFAULTS.items():
        if attributes.get(key) is None:
            attributes[key] = default
    return {
        **fields,
        "attributes": attributes,
        "name": _name(attributes),
        "canvas_x_cm": fields.get("canvas_x_cm") or 0.0,
        "canvas_y_cm": fields.get("canvas_y_cm") or 0.0,
        "canvas_rotation": fields.get("canvas_rotation") or 0.0,
    }


async def create_element(
    db: AsyncSession, job_id: uuid.UUID | None, data: dict, venue_id: uuid.UUID | None = None
) -> SimpleNamespace:
    """Make an element from column-named data (the body of ``POST plot-elements``)."""
    node = GraphDevice(
        id=uuid.uuid4(),
        job_id=job_id,
        venue_id=venue_id,
        domain="other",
        kind="plot_element",
        name="element",
        position=0,
        attributes={**DEFAULTS, "label": ""},
        ports=[],
        canvas_x_cm=0.0,
        canvas_y_cm=0.0,
        canvas_rotation=0.0,
    )
    channels = channels_after({}, data)
    if channels:
        await check_channels_free(db, job_id, None, channels, venue_id)
    _apply(node, data, await _graph_ids(db, job_id, data, venue_id))
    db.add(node)
    await db.flush()
    await performer_to_channel(db, job_id, node, venue_id)
    points, power = await _id_maps(db, job_id, venue_id)
    return view(node, points, power, {})


async def update_element(
    db: AsyncSession,
    job_id: uuid.UUID | None,
    element_id: uuid.UUID,
    data: dict,
    venue_id: uuid.UUID | None = None,
) -> SimpleNamespace | None:
    node = await host_of(db, job_id, element_id, venue_id)
    if node is None:
        return None
    channels = channels_after(node.attributes, data)
    if channels:
        await check_channels_free(db, job_id, node, channels, venue_id)
    _apply(node, data, await _graph_ids(db, job_id, data, venue_id))
    await db.flush()
    await performer_to_channel(db, job_id, node, venue_id)
    return await get_element(db, job_id, element_id, venue_id)


async def delete_element(
    db: AsyncSession,
    job_id: uuid.UUID | None,
    element_id: uuid.UUID,
    venue_id: uuid.UUID | None = None,
) -> tuple[uuid.UUID, list[uuid.UUID]] | None:
    """Delete an element and its edges; returns its node id and the edge ids (None: no such)."""
    node = await host_of(db, job_id, element_id, venue_id)
    if node is None:
        return None
    edge_ids = []
    for edge in (
        await db.scalars(
            select(ConnectionEdge).where(scope_filter(ConnectionEdge, job_id, venue_id))
        )
    ).all():
        if node.id in (edge.src_device_id, edge.dst_device_id):
            edge_ids.append(edge.id)
            await db.delete(edge)
    await db.delete(node)
    await db.flush()
    return node.id, edge_ids


async def publish_upsert(db: AsyncSession, job_id: uuid.UUID, node_id: uuid.UUID) -> None:
    """Tell open workspaces about a node a plot-element write created or changed."""
    from app.domains.audio.ws import publish_job_event
    from app.domains.graph import schemas

    node = await db.get(GraphDevice, node_id)
    if node is not None:
        await db.refresh(node)
        payload = schemas.GraphDeviceRead.model_validate(node).model_dump(mode="json")
        await publish_job_event(job_id, "graph.device.upsert", payload)


async def publish_delete(job_id: uuid.UUID, node_id: uuid.UUID, edge_ids: list) -> None:
    from app.domains.audio.ws import publish_job_event

    await publish_job_event(
        job_id,
        "graph.device.delete",
        {"id": str(node_id), "edge_ids": [str(e) for e in edge_ids]},
    )


async def clear_links(db: AsyncSession, job_id: uuid.UUID, column: str, value: uuid.UUID) -> None:
    """Clear ``column`` on every element of the job that holds ``value`` (a target went away)."""
    for node in await element_nodes(db, job_id):
        if (node.attributes or {}).get(column) == str(value):
            node.attributes = {k: v for k, v in node.attributes.items() if k != column}


async def performer_to_channel(
    db: AsyncSession, job_id: uuid.UUID | None, node: GraphDevice, venue_id: uuid.UUID | None = None
) -> None:
    """A performer element's label is the performer name of the channels it is linked to.

    Every one of them: a singer with a vocal mic and a guitar DI is one performer on both.
    """
    a = node.attributes or {}
    if a.get("element_type") != "performer":
        return
    from app.domains.graph import audio_native

    for channel_id in (_uuid(c) for c in channel_links(a)):
        if channel_id is None:
            continue
        channel = await audio_native.find_node(
            db, audio_native.CHANNEL, channel_id, job_id, venue_id
        )
        if channel is not None:
            channel.attributes = {**channel.attributes, "performer_name": a.get("label") or ""}


async def performer_from_channel(
    db: AsyncSession,
    job_id: uuid.UUID | None,
    channel_id: uuid.UUID,
    name: str,
    venue_id: uuid.UUID | None = None,
    *,
    keep_people: bool = False,
) -> None:
    """The reverse: a channel's performer name becomes the label of its performer elements.

    ``keep_people`` (a mic plan accept): a performer tied to a person in the mic plan
    (``attributes.micplan_person``) keeps its own name. The plan writes every name on a shared
    mic ("Anna, Bo"), which is not who that performer is (Samuel, 2026-12-25).
    """
    for node in await element_nodes(db, job_id, venue_id):
        a = node.attributes or {}
        if keep_people and a.get("micplan_person"):
            continue
        if a.get("element_type") == "performer" and str(channel_id) in channel_links(a):
            node.attributes = {**a, "label": name}
            node.name = _name(node.attributes)


async def after_patch(
    db: AsyncSession,
    job_id: uuid.UUID | None,
    node: GraphDevice,
    data: dict,
    venue_id: uuid.UUID | None = None,
) -> None:
    """A PATCH of a ``plot_element`` node: keep the label and the node name in step.

    The PATCH is already on the node. A new ``name`` is the new label (as the plot always
    treated a rename); a ``label`` attribute without a name is the label; either way the node name
    is the label, or the element type when it is empty. Attributes the old row kept NOT NULL fall
    back to their default when a client sends null.
    """
    if not is_element(node):
        return
    attributes = dict(node.attributes or {})
    sent = data.get("attributes") or {}
    if CHANNELS in sent or "linked_channel_id" in sent:
        # The PATCH merged the raw keys onto the node, so the list and its mirror may disagree.
        # Rebuild both the way the element API does (``channels_after``); the list still on the
        # node is the one from before this PATCH unless the client sent a new one.
        before = {CHANNELS: attributes.get(CHANNELS)} if CHANNELS not in sent else {}
        ids = channels_after(before, sent) or []
        await check_channels_free(db, job_id, node, ids, venue_id)
        attributes = with_channels(attributes, ids)
    if data.get("name") is not None:
        attributes["label"] = data["name"]
    elif "label" in sent:
        attributes["label"] = sent["label"] or ""
    for key, default in DEFAULTS.items():
        if attributes.get(key) is None:
            attributes[key] = default
    node.attributes = attributes
    node.name = _name(attributes)
    for column in CANVAS.values():
        if getattr(node, column) is None:
            setattr(node, column, 0.0)
    await db.flush()
    await performer_to_channel(db, job_id, node, venue_id)


# --- the sync -------------------------------------------------------------------------------


def _existing_devices(nodes: list[GraphDevice]) -> dict[str, GraphDevice]:
    """The job's real gear keyed by public id, to resolve and validate device links.

    Gear imported from the Stockwire catalog has no ``device:`` legacy ref, so the old
    ``device_nodes`` filter (legacy ref only) dropped its links as dangling. A device is real gear
    by its kind, not by its provenance; ``public_id`` is the legacy id for an imported device and
    the node id for a graph-made one, which is what a plot link stores.
    """
    from app.domains.graph import devices_native

    # is_physical_gear also excludes standalone power nodes (source/distro/...), which have no
    # legacy ref and are not real gear a plot element may link to.
    return {str(public_id(n)): n for n in nodes if devices_native.is_physical_gear(n)}


async def sync_links(builder) -> None:
    """Draw each element's link edges from its attributes and clear links whose target is gone.

    ``builder`` is the running ``Backfill``: the edges go through its ``edge()`` so they are
    diffed, kept stable (same legacy_ref, same edge id) and pruned like every mirrored edge.
    """
    nodes = sorted((n for n in builder.nodes if n.kind == "plot_element"), key=_age)
    if not nodes:
        return
    from app.domains.graph import audio_native

    devices = _existing_devices(builder.nodes)
    targets = await audio_native.plot_targets(builder.db, builder.job_id, builder.nodes)
    power_hosts = {str(h.id): (pid, h) for pid, h in builder.power_nodes.items()}
    point_nodes = {str(n.id) for n in builder.rigging_points.values()}

    for node in nodes:
        attributes = dict(node.attributes or {})
        pid = public_id(node)
        channels = channel_links(attributes)
        kept = [c for c in channels if _uuid(c) in targets["channels"]]
        if kept != channels:  # a channel it pointed at was deleted: the link goes with it
            attributes = with_channels(attributes, kept)
        elif channels and attributes.get(CHANNELS) != channels:
            attributes = with_channels(attributes, channels)  # an old single link: store the list
        for channel_id in kept:
            builder.edge(
                f"stage_plot_elements.link:{pid}:channel:{channel_id}",
                "link",
                node,
                "link",
                targets["channels"][_uuid(channel_id)],
                "channel",
                attributes={"role": "channel", "legacy_target": channel_id},
            )
        for column, role in LINKS.items():
            if role == "channel":
                continue  # drawn above, one edge per channel
            raw = attributes.get(column)
            if not raw:
                continue
            value = _uuid(raw)
            if role == "video_input":
                target = builder.video_inputs.get(value)
                gone = target is None
            elif role in ("patch_point", "output_point"):
                owners = targets[f"{role}_device"]
                gone = value not in owners
                target = None if gone else builder.devices.get(f"device:{owners[value]}")
            else:  # device, lens
                target = devices.get(str(value))
                gone = target is None
            if gone:  # what it pointed at was deleted: the link goes with it
                attributes.pop(column)
                continue
            if target is None:
                continue
            builder.edge(
                f"stage_plot_elements.link:{pid}:{role}",
                "link",
                node,
                "link",
                target,
                role,
                attributes={"role": role, "legacy_target": str(value)},
            )
        feeder = attributes.get("power_node_id")
        if feeder:
            hit = power_hosts.get(feeder)
            if hit is None:
                attributes.pop("power_node_id")
                attributes["power_connector"] = ""
            else:
                builder.edge(
                    f"stage_plot_elements.link:{pid}:power_node",
                    "link",
                    node,
                    "link",
                    hit[1],
                    "power_node",
                    attributes={"role": "power_node", "legacy_target": str(hit[0])},
                )
        if attributes.get("rigging_point_id") and attributes["rigging_point_id"] not in point_nodes:
            attributes.pop("rigging_point_id")
        if attributes != (node.attributes or {}):
            node.attributes = attributes
