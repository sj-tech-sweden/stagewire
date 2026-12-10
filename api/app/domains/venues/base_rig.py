"""Venue Standard Base Rig: a graph owned by a venue, cloned onto jobs.

A venue's Standard Base Rig is the set of graph devices and connection edges that belong to the
venue itself rather than to a specific production job. It lives in the same unified ``graph_*``
tables the jobs use (rows carry ``venue_id`` and a NULL ``job_id``), so the rig reuses the whole
graph editing UX. When a venue is assigned to a job, :func:`clone_base_rig_to_job` copies the rig
into that job, giving each device/edge a fresh id and clearing ``venue_id``.
"""

from dataclasses import dataclass, field
from uuid import UUID, uuid4

from sqlalchemy import Update, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.graph.schemas import (
    ConnectionEdgeRead,
    GraphDeviceRead,
    GraphRead,
)
from app.domains.venues.schemas import VenueBaseRigWrite


async def get_base_rig(db: AsyncSession, venue_id: UUID) -> GraphRead:
    devices = (
        await db.scalars(
            select(GraphDevice).where(
                GraphDevice.venue_id == venue_id, GraphDevice.job_id.is_(None)
            )
        )
    ).all()
    edges = (
        await db.scalars(
            select(ConnectionEdge).where(
                ConnectionEdge.venue_id == venue_id, ConnectionEdge.job_id.is_(None)
            )
        )
    ).all()
    return GraphRead(
        devices=[GraphDeviceRead.model_validate(d) for d in devices],
        edges=[ConnectionEdgeRead.model_validate(e) for e in edges],
    )


async def replace_base_rig(
    db: AsyncSession, venue_id: UUID, payload: VenueBaseRigWrite
) -> GraphRead:
    # Drop the existing rig first; edges reference devices, so remove them before the devices.
    # Row by row through the ORM (not a bulk ``delete()``) so the history recorder sees the old rig
    # and "undo" can bring it back.
    old_edges = await db.scalars(
        select(ConnectionEdge).where(
            ConnectionEdge.venue_id == venue_id, ConnectionEdge.job_id.is_(None)
        )
    )
    for edge in old_edges.all():
        await db.delete(edge)
    await db.flush()
    old_devices = await db.scalars(
        select(GraphDevice).where(GraphDevice.venue_id == venue_id, GraphDevice.job_id.is_(None))
    )
    for device in old_devices.all():
        await db.delete(device)
    await db.flush()

    for device in payload.devices:
        db.add(
            GraphDevice(
                id=device.id,
                venue_id=venue_id,
                job_id=None,
                domain=device.domain,
                kind=device.kind,
                name=device.name,
                notes=device.notes,
                position=device.position,
                attributes=device.attributes,
                ports=[p.model_dump() for p in device.ports],
                canvas_x_cm=device.canvas_x_cm,
                canvas_y_cm=device.canvas_y_cm,
                canvas_rotation=device.canvas_rotation,
                canvas_level=device.canvas_level,
                canvas_elevation_cm=device.canvas_elevation_cm,
                size_z_cm=device.size_z_cm,
                canvas_pitch=device.canvas_pitch,
                canvas_roll=device.canvas_roll,
                case_parent_id=device.case_parent_id,
                stockwire_product_id=device.stockwire_product_id,
                stockwire_product_name=device.stockwire_product_name,
                stockwire_device_id=device.stockwire_device_id,
                stockwire_booked=device.stockwire_booked,
                legacy_ref=_ref_for(device.kind, device.id),
                revision=1,
            )
        )
    for edge in payload.edges:
        db.add(
            ConnectionEdge(
                id=edge.id,
                venue_id=venue_id,
                job_id=None,
                signal=edge.signal,
                src_device_id=edge.src_device_id,
                src_port=edge.src_port,
                dst_device_id=edge.dst_device_id,
                dst_port=edge.dst_port,
                channels=edge.channels,
                phase=edge.phase,
                cable_label=edge.cable_label,
                notes=edge.notes,
                attributes=edge.attributes,
                graph_edited=False,
                revision=1,
            )
        )
    await db.commit()
    return await get_base_rig(db, venue_id)


# Audio list nodes are graph-native: the list reader takes channels and buses only when they have no
# ``legacy_ref`` (``audio_native.load_lists``), and a list's public id is its own id. A
# ``device:`` ref on them (as every copied row used to get) hid them from the job's lists.
_NATIVE_KINDS = {"channel_list", "channel", "output", "video_list", "video_input", "video_output"}
# Nodes the job's sync derives itself: copying them would leave duplicates.
_DERIVED_KINDS = {"wireless_transmitter"}
# Derived edges (the ref names the chain point or link they follow from): the job's sync draws
# them from the copied nodes, so they are not copied.
_DERIVED_EDGE_REFS = (
    "channel_sources:",
    "channel_receiver_in:",
    "channel_patch_points:",
    "output_patch_points:",
    "channel_list_outputs:",
    "stage_plot_elements.link:",
    "device.power:",
)


def stale_native_refs() -> Update:
    """The fix-up for rigs saved before #267: clear the ``device:`` ref old whole-rig saves stamped
    on a venue's list nodes, which hid them from the console tab and the copy into jobs.

    Run once by the ``v1e2n3u4e5r6`` migration; safe to run again (it only matches what is still
    wrong). Venue rows only: a job that inherited such a list keeps it as it is, since showing it
    now could surface a copy next to lists made since.
    """
    return (
        update(GraphDevice)
        .where(
            GraphDevice.venue_id.is_not(None),
            GraphDevice.kind.in_(sorted(_NATIVE_KINDS)),
            GraphDevice.legacy_ref.like("device:%"),
        )
        .values(legacy_ref=None)
        .execution_options(synchronize_session=False)
    )


def _ref_for(kind: str, node_id: UUID) -> str | None:
    """The ``legacy_ref`` a rig row gets: a device's identity ref, none for a native list node."""
    return None if kind in _NATIVE_KINDS else f"device:{node_id}"


def _remap_id(value: object, id_map: dict[UUID, UUID]) -> object:
    """Replace every old id in ``value`` (nested dicts and lists too) by its new id.

    A copied channel's chain points, soft patch (``dsp_source``) and bus outputs
    (``out_endpoints``) hold device ids inside nested lists and dicts; remapping only the top level
    left them pointing at the venue's devices.
    """
    if isinstance(value, dict):
        return {k: _remap_id(v, id_map) for k, v in value.items()}
    if isinstance(value, list):
        return [_remap_id(v, id_map) for v in value]
    if isinstance(value, str):
        try:
            as_uuid = UUID(value)
        except ValueError:
            return value
        if as_uuid in id_map:
            return str(id_map[as_uuid])
    elif isinstance(value, UUID) and value in id_map:
        return id_map[value]
    return value


@dataclass
class CloneResult:
    """What a copy of the rig into one job did."""

    added: int = 0
    # the job ids of the copied nodes and cables, for ``after_clone`` to announce
    node_ids: list[UUID] = field(default_factory=list)
    edge_ids: list[UUID] = field(default_factory=list)
    # sockets the venue rig wanted that the job had already patched to something else: the job
    # keeps its patch and the venue's hop was added without that socket (#267)
    conflicts: list[dict] = field(default_factory=list)


def _member_key(node: GraphDevice, list_key: object) -> tuple:
    """How a channel / bus is "the same" in the job: its list, and its number or name."""
    attrs = node.attributes or {}
    if node.kind == "channel":
        return (node.kind, list_key, attrs.get("channel_number"))
    return (node.kind, list_key, node.name)


async def clone_base_rig_to_job(db: AsyncSession, venue_id: UUID, job_id: UUID) -> CloneResult:
    """Additively copy the venue's rig into ``job_id``.

    Each device/edge gets a fresh id; ``venue_id`` is cleared so the clone reads as a normal job
    graph. Every id inside the copied attributes (nested too: chain points, the soft patch, bus
    outputs, a rigging point or power node) is remapped to its job counterpart, so the job's
    channel lists, chains and exact sockets are the venue's, on the job's copies of its gear.

    The copy is **additive** so it can be re-run (e.g. on every "Update jobs" propagate) without
    clobbering a job's hand-edited graph:

    * a venue device already in the job (matched by ``(domain, kind, name)``) is left untouched
      and its id is reused, so connecting edges and chains land on it. A channel matches by its
      list and number, a bus by its list and name, so two lists' "Ch 1" stay apart;
    * only venue rows that are not already there are cloned in;
    * a hand-made edge is added only when both ends exist in the job and an equivalent edge
      (signal + endpoints + ports) is not already present. Derived edges (a chain hop's cable)
      are drawn by the job's sync from the copied chains instead.
    * **the job wins a socket:** a copied hop, soft patch or cable that lands on a socket the job
      already uses for something else lets go of that socket (the hop stays, without it), and the
      clash is reported in ``conflicts``.

    Matching by name (not a stored provenance id) keeps this schema-free; the only consequence is
    that renaming a job device after a first push makes it no longer "the same", so a later push
    would re-add the original-named venue device as a duplicate rather than skip it. That is a
    benign extra device, never an overwrite of the user's edited one.
    """
    from app.domains.graph import patching

    result = CloneResult()
    venue_devices = [
        d
        for d in (
            await db.scalars(
                select(GraphDevice).where(
                    GraphDevice.venue_id == venue_id, GraphDevice.job_id.is_(None)
                )
            )
        ).all()
        if d.kind not in _DERIVED_KINDS
    ]
    if not venue_devices:
        return result

    job_devices = (
        await db.scalars(
            select(GraphDevice).where(GraphDevice.job_id == job_id, GraphDevice.venue_id.is_(None))
        )
    ).all()
    job_by_id = {d.id: d for d in job_devices}

    def match_key(d: GraphDevice) -> tuple:
        return (d.domain, d.kind, d.name)

    # Pass 1: every venue row gets its job id (a match's, or a fresh one) before anything is
    # copied, so a row may refer to any other row, whatever their order. Lists come first: a
    # channel / bus matches inside its (mapped) list.
    def list_of(d: GraphDevice) -> UUID | None:
        raw = (d.attributes or {}).get("list_id")
        try:
            return UUID(str(raw)) if raw else None
        except ValueError:
            return None

    members = {"channel", "output", "video_input", "video_output"}
    job_by_key: dict[tuple, UUID] = {}
    for jd in job_devices:
        if jd.kind not in members:
            job_by_key.setdefault(match_key(jd), jd.id)
    for jd in job_devices:
        if jd.kind in members:
            job_by_key.setdefault(_member_key(jd, list_of(jd)), jd.id)

    id_map: dict[UUID, UUID] = {}
    fresh: set[UUID] = set()
    ordered = sorted(venue_devices, key=lambda d: d.kind in members)
    for device in ordered:
        if device.kind in members:
            parent = list_of(device)
            key = _member_key(device, id_map.get(parent, parent) if parent else None)
        else:
            key = match_key(device)
        if key in job_by_key:
            # Already present in the job: reuse its id so edges and chains connect to it.
            id_map[device.id] = job_by_key[key]
            continue
        new_id = uuid4()
        id_map[device.id] = new_id
        fresh.add(new_id)

    before = await patching.snapshot(db, job_id)
    # Pass 2: copy what is new, every reference remapped.
    for device in ordered:
        new_id = id_map[device.id]
        if new_id not in fresh:
            continue
        db.add(
            GraphDevice(
                id=new_id,
                venue_id=None,
                job_id=job_id,
                domain=device.domain,
                kind=device.kind,
                name=device.name,
                notes=device.notes,
                position=device.position,
                attributes=_remap_id(dict(device.attributes or {}), id_map),
                ports=list(device.ports or []),
                canvas_x_cm=device.canvas_x_cm,
                canvas_y_cm=device.canvas_y_cm,
                canvas_rotation=device.canvas_rotation,
                canvas_level=device.canvas_level,
                canvas_elevation_cm=device.canvas_elevation_cm,
                size_z_cm=device.size_z_cm,
                canvas_pitch=device.canvas_pitch,
                canvas_roll=device.canvas_roll,
                case_parent_id=(
                    id_map[device.case_parent_id]
                    if device.case_parent_id in id_map
                    else device.case_parent_id
                ),
                stockwire_product_id=device.stockwire_product_id,
                stockwire_product_name=device.stockwire_product_name,
                stockwire_device_id=device.stockwire_device_id,
                stockwire_booked=device.stockwire_booked,
                legacy_ref=_ref_for(device.kind, new_id),
                revision=1,
            )
        )
    result.added = len(fresh)
    result.node_ids = [id_map[d.id] for d in ordered if id_map[d.id] in fresh]

    # Only add edges whose endpoints exist in the job (pre-existing or just added) and that are not
    # already present, so we never duplicate an edge or dangle one onto a skipped device.
    valid_ids = set(job_by_id) | fresh
    venue_edges = (
        await db.scalars(
            select(ConnectionEdge).where(
                ConnectionEdge.venue_id == venue_id, ConnectionEdge.job_id.is_(None)
            )
        )
    ).all()
    job_edges = (
        await db.scalars(
            select(ConnectionEdge).where(
                ConnectionEdge.job_id == job_id, ConnectionEdge.venue_id.is_(None)
            )
        )
    ).all()
    existing_edge_keys = {
        (e.signal, e.src_device_id, e.src_port, e.dst_device_id, e.dst_port) for e in job_edges
    }
    added_edges: set[str] = set()
    for edge in venue_edges:
        if str((edge.attributes or {}).get("legacy_ref") or "").startswith(_DERIVED_EDGE_REFS):
            continue
        new_src = id_map.get(edge.src_device_id)
        new_dst = id_map.get(edge.dst_device_id)
        if new_src is None or new_dst is None:
            continue
        if new_src not in valid_ids or new_dst not in valid_ids:
            continue
        ekey = (edge.signal, new_src, edge.src_port, new_dst, edge.dst_port)
        if ekey in existing_edge_keys:
            continue
        new_edge = ConnectionEdge(
            id=uuid4(),
            venue_id=None,
            job_id=job_id,
            signal=edge.signal,
            src_device_id=new_src,
            src_port=edge.src_port,
            dst_device_id=new_dst,
            dst_port=edge.dst_port,
            channels=edge.channels,
            phase=edge.phase,
            cable_label=edge.cable_label,
            notes=edge.notes,
            attributes=_remap_id(dict(edge.attributes or {}), id_map),
            graph_edited=edge.graph_edited,
            revision=1,
        )
        db.add(new_edge)
        added_edges.add(str(new_edge.id))
        result.edge_ids.append(new_edge.id)
    await db.flush()
    result.conflicts = await _job_keeps_its_sockets(db, job_id, before, fresh, added_edges)
    await db.commit()
    return result


async def after_clone(db: AsyncSession, job_id: UUID, result: CloneResult) -> None:
    """Draw the copied chains' cables in the job and tell its open pages (AGENTS.md section 11).

    Run after ``clone_base_rig_to_job`` committed. The job's sync derives the cables of the
    copied chains and reconciles their soft patch, and publishes what it changed; the copied nodes,
    cables and channel lists themselves are announced here.
    """
    from app.domains.audio import service as audio_service
    from app.domains.audio.schemas import ChannelListRead
    from app.domains.audio.ws import publish_job_event
    from app.domains.graph import audio_native
    from app.domains.graph.backfill import backfill_job

    if not (result.node_ids or result.edge_ids):
        return
    await backfill_job(db, job_id)
    await audio_native.publish_nodes(db, job_id, result.node_ids)
    for edge_id in result.edge_ids:
        edge = await db.get(ConnectionEdge, edge_id)
        if edge is not None:
            payload = ConnectionEdgeRead.model_validate(edge).model_dump(mode="json")
            await publish_job_event(job_id, "graph.edge.upsert", payload)
    for node_id in result.node_ids:
        node = await db.get(GraphDevice, node_id)
        if node is not None and node.kind == "channel_list":
            lst = await audio_service.get_channel_list(db, node.id)
            if lst is not None:
                await publish_job_event(job_id, "list.upsert", ChannelListRead.model_validate(lst))


async def _job_keeps_its_sockets(
    db: AsyncSession, job_id: UUID, before: set[tuple], fresh: set[UUID], cables: set[str]
) -> list[dict]:
    """Free every socket a copied row took from the job, and say which (the job wins, #267).

    A clash the copy made pairs a copied owner (a new channel / bus, or a copied cable) with one
    the job had. The copied side lets go: ``patching.free`` with ``moving`` keeps a copied hop and
    only drops its socket (or its soft patch), and deletes a copied cable.
    """
    from app.domains.graph import patching

    copied = {str(i) for i in fresh} | {f"edge:{i}" for i in cables}
    conflicts: list[dict] = []
    # One clash per pass: a free changes the sockets, so the occupancy is read again after each.
    # Freeing never adds a clash, so the passes needed are at most the clashes there were at the
    # start (+1 for the pass that finds none); that bound only guards against a free that fails to
    # release its socket, it never cuts a real clash short.
    passes = len((await patching.load(db, job_id)).clashes()) + 1
    for _ in range(passes):
        occupancy = await patching.load(db, job_id)
        found = False
        for a, b in occupancy.clashes():
            if patching.pair_id(a, b) in before:
                continue
            mine = [o for o in (a, b) if _owner_ref(o) in copied]
            theirs = [o for o in (a, b) if _owner_ref(o) not in copied]
            if not mine or not theirs:
                continue
            venue, job = mine[0], theirs[0]
            device = occupancy.nodes.get(venue.key[0])
            port = patching._port(device, venue.key[1]) if device is not None else None
            conflicts.append(
                {
                    "device": device.name if device is not None else "",
                    "socket": patching.port_label(port, venue.key[1])
                    + (f" {venue.key[2]}" if venue.key[2] else ""),
                    "venue": venue.owner.label,
                    "job": job.owner.label,
                }
            )
            await patching.free(db, job_id, occupancy, venue)
            await db.flush()
            found = True
            break
        if not found:
            break
    return conflicts


def _owner_ref(occupant) -> str:
    """The id a copied owner is known by in ``copied``: its node id, or ``edge:<id>``."""
    if occupant.via == "edge":
        return f"edge:{occupant.holder}"
    return occupant.owner.id
