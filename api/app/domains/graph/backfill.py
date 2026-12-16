import asyncio
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.graph.ids import power_id_of, public_id
from app.domains.graph.models import ConnectionEdge, GraphDevice, scope_filter

FAN_OUT = 64

FIXTURE_ATTRS = (
    "universe",
    "dmx_address",
    "fixture_type",
    "channel_mode",
    "footprint",
    "location",
    "gel",
    "purpose",
)
# The prefixes of the refs of derived edges (the ref names what the edge was derived from: the
# point id, the element and role, the plugged device). Some are historical table names; they are
# stored in edges, so they are kept.
MIRRORED_EDGE_TABLES = {
    "channel_sources",
    "channel_receiver_in",
    "channel_patch_points",
    "output_patch_points",
    "channel_list_outputs",
    "stage_plot_elements.link",
    "device.power",
}
# The derived edges of the audio patch (``audio_native.sync_edges``): the only ones a venue's
# sync draws and prunes (``backfill_venue``). A venue's power and plot edges are kept by their own
# code (venue power outlets, ``rebuild_feeds``), so its sync must not touch them.
AUDIO_EDGE_TABLES = {
    "channel_sources",
    "channel_receiver_in",
    "channel_patch_points",
    "output_patch_points",
    "channel_list_outputs",
}


def _table(ref: str) -> str:
    return ref.partition(":")[0]


@dataclass
class BackfillResult:
    devices: int = 0
    edges: int = 0
    skipped: int = 0
    updated: int = 0
    removed: int = 0
    notes: list[str] = field(default_factory=list)
    changed_devices: list[uuid.UUID] = field(default_factory=list)
    changed_edges: list[uuid.UUID] = field(default_factory=list)
    removed_edges: list[uuid.UUID] = field(default_factory=list)
    removed_devices: list[uuid.UUID] = field(default_factory=list)


def _point_attrs(point, chain_root: GraphDevice, *, bus_connector: bool = False) -> dict:
    attrs = {
        "chain": str(chain_root.id),
        "point_id": str(point.id),
        "position": point.position,
        "point_type": getattr(point, "point_type", None),
        "connector": point.connector or "",
        "patch_label": point.patch_label or "",
        "notes": point.notes or "",
        "parent_id": str(point.parent_id) if getattr(point, "parent_id", None) else None,
    }
    if bus_connector:
        attrs["bus_connector"] = getattr(point, "bus_connector", None) or ""
    return attrs


class Backfill:
    """One sync of a scope's derived edges: a job (``job_id``) or a venue rig (``venue_id``).

    ``tables`` limits which derived edges the run owns (loads, keeps and prunes); ``None`` is all
    of them (a job). A venue passes ``AUDIO_EDGE_TABLES``.
    """

    def __init__(
        self,
        db: AsyncSession,
        job_id: uuid.UUID | None,
        venue_id: uuid.UUID | None = None,
        tables: set[str] | None = None,
    ) -> None:
        self.db = db
        self.job_id = job_id
        self.venue_id = venue_id
        self.tables = tables
        self.devices: dict[str, GraphDevice] = {}
        self.edge_refs: set[str] = set()
        self.edge_rows: dict[str, ConnectionEdge] = {}
        self.loaded_edges: set[str] = set()
        self.loaded_revisions: dict[uuid.UUID, int] = {}
        self.new_edges: list[ConnectionEdge] = []
        self.edge_updates: list[tuple[ConnectionEdge, dict]] = []
        self.seen_edges: set[str] = set()
        # Channel ids that still have a Shure receiver bound; used to prune the
        # auto-created wireless_transmitter nodes (issue #198, phase 5).
        self.tx_channel_ids: set[str] = set()
        self.video_inputs: dict[uuid.UUID, GraphDevice] = {}
        self.rigging_points: dict[uuid.UUID, GraphDevice] = {}
        self.power_nodes: dict[uuid.UUID, GraphDevice] = {}
        # Every node of the scope, read once by ``load_existing`` and shared by the domain syncs
        # (they used to read the same rows again, ~6 times a run). Nodes the run adds (a derived
        # transmitter) are not in it, as they were not in those reads (no autoflush).
        self.nodes: list[GraphDevice] = []
        self.result = BackfillResult()

    async def load_existing(self) -> None:
        self.nodes = list(
            (
                await self.db.scalars(
                    select(GraphDevice).where(scope_filter(GraphDevice, self.job_id, self.venue_id))
                )
            ).all()
        )
        for device in self.nodes:
            if device.legacy_ref:
                self.devices[device.legacy_ref] = device  # a device's ref is its identity
                self.loaded_revisions[device.id] = device.revision
            power_id = power_id_of(device)
            if power_id is not None:
                # power nodes live only in the graph; loads hold the power node's public id
                self.power_nodes[power_id] = device
            if device.kind == "rigging_point":
                # rigging points live only in the graph; loads hold the node's public id
                self.rigging_points[public_id(device)] = device
            if device.kind == "video_input":
                # video inputs live only in the graph; plot elements link them by public id
                self.video_inputs[public_id(device)] = device
        for edge in (
            await self.db.scalars(
                select(ConnectionEdge).where(
                    scope_filter(ConnectionEdge, self.job_id, self.venue_id)
                )
            )
        ).all():
            ref = (edge.attributes or {}).get("legacy_ref")
            if ref and (self.tables is None or _table(ref) in self.tables):
                self.edge_refs.add(ref)
                self.edge_rows[ref] = edge
                self.loaded_edges.add(ref)
                self.loaded_revisions[edge.id] = edge.revision

    @staticmethod
    def port(device: GraphDevice, direction: str, signal: str, connector: str = "") -> str:
        wanted = connector.lower()
        candidates = [
            p
            for p in device.ports
            if p["direction"] == direction and p.get("signal") in (None, signal)
        ]
        for p in candidates:
            if wanted and p.get("connector") == wanted:
                return p["id"]
        if candidates:
            return candidates[0]["id"]
        new = {
            "id": f"{direction}-{signal}",
            "direction": direction,
            "signal": signal,
            "connector": None,
        }
        # A port made up by the sync stands for "the inputs/outputs of this signal" on a device
        # whose real connectors are unknown, so it takes many cables (a switcher's video inputs
        # all end up on the same generic port). Ports a user defines keep their own capacity.
        new["max_connections"] = FAN_OUT
        device.ports = [*device.ports, new]
        return new["id"]

    @classmethod
    def named_port(
        cls, device: GraphDevice, direction: str, signal: str, name: str, connector: str = ""
    ) -> str:
        if not name:
            return cls.port(device, direction, signal, connector)
        for p in device.ports:
            if p["id"] == name and p["direction"] == direction:
                return name
        pid = name if all(p["id"] != name for p in device.ports) else f"{name}-{direction}"
        new = {
            "id": pid,
            "direction": direction,
            "signal": signal,
            "connector": connector.lower() or None,
        }
        if direction == "out":
            new["max_connections"] = FAN_OUT
        device.ports = [*device.ports, new]
        return pid

    def edge(
        self,
        ref: str,
        signal: str,
        src: GraphDevice,
        sport: str,
        dst: GraphDevice,
        dport: str,
        *,
        phase: str | None = None,
        attributes: dict | None = None,
    ) -> None:
        self.seen_edges.add(ref)
        if ref in self.edge_refs:
            existing = self.edge_rows.get(ref)
            if existing is not None and (
                not existing.graph_edited or _table(ref) in MIRRORED_EDGE_TABLES
            ):
                values = {
                    "signal": signal,
                    "src_device_id": src.id,
                    "src_port": sport,
                    "dst_device_id": dst.id,
                    "dst_port": dport,
                    "attributes": {"legacy_ref": ref, **(attributes or {})},
                }
                if not existing.graph_edited:
                    values["phase"] = phase if phase in ("L1", "L2", "L3") else None
                self.edge_updates.append((existing, values))
            self.result.skipped += 1
            return
        self.edge_refs.add(ref)
        self.new_edges.append(
            ConnectionEdge(
                id=uuid.uuid4(),
                job_id=self.job_id,
                venue_id=self.venue_id,
                signal=signal,
                src_device_id=src.id,
                src_port=sport,
                dst_device_id=dst.id,
                dst_port=dport,
                channels=1,
                phase=phase if phase in ("L1", "L2", "L3") else None,
                attributes={"legacy_ref": ref, **(attributes or {})},
            )
        )
        self.result.edges += 1

    async def audio_lists(self) -> None:
        """Channel lists, channels and outputs are graph nodes (audio_native.py); the sync draws
        the patch edges from their points."""
        from app.domains.graph import audio_native

        await audio_native.sync_edges(self)

    async def write_edges(self) -> None:
        """Insert devices first; nothing in the ORM orders edge inserts after them."""
        await self.db.flush()
        for edge, values in self.edge_updates:
            for key, value in values.items():
                if key == "attributes" and edge.graph_edited:
                    value = {**edge.attributes, **value}
                if getattr(edge, key) != value:  # untouched edges cost the flush nothing
                    setattr(edge, key, value)
        self.db.add_all(self.new_edges)
        await self.db.flush()
        for edge in self.new_edges:
            self.edge_rows[edge.attributes["legacy_ref"]] = edge

    async def prune(self) -> None:
        """Remove the derived edges whose source is gone (a deleted point, a cleared link).

        Nodes are never pruned: every node is the data (``audio_native``, ``devices_native``, ...),
        so only edges, which are derived from nodes, follow what they were derived from.
        """
        gone = [self.edge_rows[ref] for ref in self.loaded_edges - self.seen_edges]
        for edge in gone:
            await self.db.delete(edge)
        await self.db.flush()
        self.result.removed_edges.extend(e.id for e in gone)
        self.result.removed += len(gone)

        # The one node kind the sync derives: a wireless transmitter exists only while its
        # channel is bound to a receiver slot (issue #198, phase 5). Drop the orphans after
        # their edges are gone, so the FK cascade has nothing left to fight.
        tx_rows = (
            await self.db.scalars(
                select(GraphDevice).where(
                    scope_filter(GraphDevice, self.job_id, self.venue_id),
                    GraphDevice.kind == "wireless_transmitter",
                )
            )
        ).all()
        for device in tx_rows:
            channel_id = str((device.attributes or {}).get("channel_id") or "")
            if channel_id in self.tx_channel_ids:
                continue
            self.result.removed_devices.append(device.id)
            await self.db.delete(device)
        await self.db.flush()

    async def plot_elements(self) -> None:
        """Plot elements are graph nodes (plot_native.py); the sync draws their link edges."""
        from app.domains.graph import plot_native

        await plot_native.sync_links(self)

    async def power(self) -> None:
        """Power nodes live on the graph (power_native.py); the sync only draws what plugs in."""
        await self._device_power()

    async def _device_power(self) -> None:
        """Devices plugged into a power node get a power edge from it.

        A device holds its feeder as the graph node id of the power host (``power_node_id``) and
        ``power_connector``. A device that hosts a fixture has the fixture's load there instead; its
        edge is the fixture's (``fixtures_native.sync_power_edges``).
        """
        hosts = {str(h.id): h for h in self.power_nodes.values()}
        for ref, node in list(self.devices.items()):
            if not ref.startswith("device:"):
                continue
            attributes = node.attributes or {}
            if attributes.get("fixture_id") or not attributes.get("power_node_id"):
                continue
            feeder = hosts.get(attributes["power_node_id"])
            if feeder is None or feeder.id == node.id:
                # the feeder is gone: the device is not plugged in any more
                node.attributes = {
                    k: v
                    for k, v in attributes.items()
                    if k not in ("power_node_id", "power_connector")
                }
                continue
            connector = attributes.get("power_connector") or ""
            self.edge(
                f"device.power:{ref.partition(':')[2]}",
                "power",
                feeder,
                self.port(feeder, "out", "power", connector),
                node,
                self.port(node, "in", "power", connector),
                attributes={"connector": connector},
            )


class _JobLock(asyncio.Lock):
    """An asyncio lock that remembers which task holds it, so that task can sync inside it.

    A handler that holds the job lock (a bulk create) and then needs the graph synced (a fixture on
    a device it just made) must not wait for itself: ``backfill_job`` runs the sync directly when
    the caller already owns the lock.
    """

    owner: asyncio.Task | None = None
    depth: int = 0

    async def acquire(self) -> bool:
        # Re-entrant for the owning task: a job write holds the lock for the whole request
        # (graph/derive.py), and handlers inside it take it again for check-then-insert.
        if self.owner is not None and self.owner is asyncio.current_task():
            self.depth += 1
            return True
        await super().acquire()
        self.owner = asyncio.current_task()
        self.depth = 1
        return True

    def release(self) -> None:
        if self.depth > 1:
            self.depth -= 1
            return
        self.owner = None
        self.depth = 0
        super().release()


_JOB_LOCKS: dict[uuid.UUID, _JobLock] = {}


def job_lock(job_id: uuid.UUID) -> asyncio.Lock:
    """The per-job lock syncs queue on; also used to make check-then-insert writes atomic."""
    return _JOB_LOCKS.setdefault(job_id, _JobLock())


async def backfill_job(db: AsyncSession, job_id: uuid.UUID) -> BackfillResult:
    """Sync one job into the graph, one sync at a time per job.

    Two overlapping syncs would both miss the rows the other is about to insert and create
    duplicates, so syncs queue on a per-job lock (in this process) and on a Postgres advisory
    lock (across workers, held until the sync commits).
    """
    lock = job_lock(job_id)
    if getattr(lock, "owner", None) is asyncio.current_task():
        return await _backfill_job_locked(db, job_id)  # this task already holds the lock
    async with lock:
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            key = job_id.int & 0x7FFFFFFFFFFFFFFF
            await db.execute(text("select pg_advisory_xact_lock(:key)"), {"key": key})
        return await _backfill_job_locked(db, job_id)


async def _backfill_job_locked(db: AsyncSession, job_id: uuid.UUID) -> BackfillResult:
    result = await derive_job_edges(db, job_id)
    # A plain commit: this already is the derive, so a deriving session must not run another.
    db.info["in_derive"] = True
    try:
        await db.commit()
    finally:
        db.info["in_derive"] = False
    await publish_changes(db, job_id, result)
    return result


async def derive_job_edges(db: AsyncSession, job_id: uuid.UUID) -> BackfillResult:
    """Draw a job's derived edges from its graph nodes (every domain is graph-native).

    Nodes hold the data; this adds, refreshes and prunes the edges that are derived from it: the
    patch edges from the points of channels and outputs (``audio_native.sync_edges``), the plot
    element links (``plot_native.sync_links``) and the power edge of a plugged device. An edge
    carries a ``legacy_ref`` that names what it was derived from (the point id, the element and
    role), so a run keeps ids stable, updates what changed and removes what no longer follows
    from a node. An edge whose ``phase`` was set in the graph (``graph_edited``) keeps it.
    """
    builder = Backfill(db, job_id)
    await builder.load_existing()
    with db.no_autoflush:
        await builder.power()
        await builder.audio_lists()
        await builder.plot_elements()
    with db.no_autoflush:
        await builder.write_edges()
        await builder.prune()
    await db.flush()
    # a sync resets a device node's ports from its connector groups: put the power ports back
    from app.domains.graph import power_native

    await power_native.rebuild_feeds(db, job_id)
    result = builder.result
    for row in [*builder.devices.values(), *builder.edge_rows.values()]:
        is_new = row.id not in builder.loaded_revisions
        changed = not is_new and row.revision != builder.loaded_revisions[row.id]
        if is_new or changed:
            target = (
                result.changed_devices if isinstance(row, GraphDevice) else result.changed_edges
            )
            target.append(row.id)
        if changed:
            result.updated += 1
    # Flushed, not committed: the caller commits (``_backfill_job_locked``, or the request's own
    # commit through ``derive.commit_with_derive``) and publishes ``result`` after it.
    return result


async def backfill_venue(db: AsyncSession, venue_id: uuid.UUID) -> BackfillResult:
    """Draw a venue rig's audio patch edges from its channels' and buses' points (#267).

    The venue counterpart of ``backfill_job`` for the patch only: chain hops become cables, the
    soft patch and bus endpoints are reconciled with the hops, as in a job. Power and plot edges
    are left to the venue's own code (see ``AUDIO_EDGE_TABLES``).

    Syncs of one venue queue like a job's (``backfill_job``): every console write, chain save,
    patch and move runs one, and two overlapping syncs would both insert the same cable. The
    in-process lock shares the job table (venue and job ids are distinct UUIDs); the advisory lock
    covers other workers.
    """
    lock = job_lock(venue_id)
    if getattr(lock, "owner", None) is asyncio.current_task():
        return await _backfill_venue_locked(db, venue_id)
    async with lock:
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            key = venue_id.int & 0x7FFFFFFFFFFFFFFF
            await db.execute(text("select pg_advisory_xact_lock(:key)"), {"key": key})
        return await _backfill_venue_locked(db, venue_id)


async def _backfill_venue_locked(db: AsyncSession, venue_id: uuid.UUID) -> BackfillResult:
    builder = Backfill(db, None, venue_id, AUDIO_EDGE_TABLES)
    await builder.load_existing()
    with db.no_autoflush:
        await builder.audio_lists()
    with db.no_autoflush:
        await builder.write_edges()
        await builder.prune()
    await db.flush()
    result = builder.result
    for row in [*builder.devices.values(), *builder.edge_rows.values()]:
        is_new = row.id not in builder.loaded_revisions
        if is_new or row.revision != builder.loaded_revisions[row.id]:
            target = (
                result.changed_devices if isinstance(row, GraphDevice) else result.changed_edges
            )
            target.append(row.id)
    await db.commit()
    await publish_changes(db, None, result, venue_id=venue_id)
    return result


async def publish_changes(
    db: AsyncSession,
    job_id: uuid.UUID | None,
    result: BackfillResult,
    *,
    venue_id: uuid.UUID | None = None,
) -> None:
    """Tell open workspaces what a sync changed (nothing is sent when nothing changed)."""
    if not (
        result.changed_devices
        or result.changed_edges
        or result.removed_edges
        or result.removed_devices
    ):
        return
    from app.domains.audio.ws import publish_job_event, publish_venue_event
    from app.domains.graph import schemas

    async def send(kind: str, payload: dict) -> None:
        # the room of the scope that was synced: a venue rig's, else the job's
        if venue_id is not None:
            await publish_venue_event(venue_id, kind, payload)
        else:
            await publish_job_event(job_id, kind, payload)

    for device_id in dict.fromkeys(result.changed_devices):
        device = await db.get(GraphDevice, device_id)
        if device is not None:
            payload = schemas.GraphDeviceRead.model_validate(device).model_dump(mode="json")
            await send("graph.device.upsert", payload)
    for edge_id in dict.fromkeys(result.changed_edges):
        edge = await db.get(ConnectionEdge, edge_id)
        if edge is not None:
            payload = schemas.ConnectionEdgeRead.model_validate(edge).model_dump(mode="json")
            await send("graph.edge.upsert", payload)
    for edge_id in result.removed_edges:
        await send("graph.edge.delete", {"id": str(edge_id)})
    for device_id in dict.fromkeys(result.removed_devices):
        await send("graph.device.delete", {"id": str(device_id)})
