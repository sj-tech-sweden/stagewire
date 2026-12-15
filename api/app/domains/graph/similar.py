"""Add a device like another one, wired like it (issue #332).

When a ripple patch runs out of sockets on a device (a 24-input stagebox, a 16-way split), the
engineer can add another device of the same model and let the ripple continue on it. The new
device is only useful if it is connected the way the first one is (a second snake to the console,
its own network or power cable), so its cables are copied too (Samuel's decision on #332):

- **The device**: the same model (kind, ports, specs, Stockwire product), named "<name> (2)" (the
  next free number), placed next to the original. What identifies *one* unit is not copied: the
  Stockwire unit and asset binding, an imported id, network addresses, notes.
- **Its cables**: every hand-made cable that connects the original as a whole (a multicore or
  snake, a network, AES or power link: any signal) is drawn again with the new device in its
  place, on the same port of the new device. Not copied: the cables a chain, an import or the
  power sync derives (they follow from the patch or the power plan), and per-channel cables on one
  chosen socket of a multi-socket port (a mic into In 3, Out 3 into the desk's In 3). Those belong
  to one row's patch, not to the device; the ripple patches the rows on the new device itself.
- **The far end of a copied cable** must be free, or the copy would take another cable's place:
  - a port whose sockets are not chosen (a multicore into a multi-socket port) is copied as is;
  - a single-socket port that is taken moves to the first free port of the same kind (same
    signal, direction and connector) on that device, in the device's port order;
  - with no free socket or port left, the whole add is refused (``Refused``) with the cable
    named: patching onto a device that cannot be connected would leave every chain half-finished.

Nothing is committed here; the ripple route writes the device and cables in the same transaction
as the patch, so a dry run (rolled back) previews exactly what a write would make.
"""

from __future__ import annotations

import copy
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.ripple import Refused
from app.domains.graph import patching, scope
from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.graph.patching import _port, port_label

# attributes that belong to one physical unit, not to the model
UNIT_ATTRS = re.compile(
    r"^(legacy_id|stockwire_asset_.*|stockwire_unit_.*|ip|ip_address|subnet|gateway|mac|"
    r"mac_address|hostname|dante_name|network|serial|serial_number|asset_tag)$"
)
OFFSET_CM = 60  # how far the new device is drawn from the original


def _attrs(node: Any) -> dict:
    return getattr(node, "attributes", None) or {}


def _single(port: dict) -> bool:
    """A port that is one socket (the occupancy's rule: no ``channels`` and one connection)."""
    return port.get("channels") is None and (port.get("max_connections") or 1) <= 1


def _sockets(port: dict) -> int:
    return int(port.get("channels") or 1)


def is_derived(edge: ConnectionEdge) -> bool:
    """A cable a chain, an import or the power sync made: it follows the patch or the power plan
    (``sync_power_edges`` would delete a copy), so it is never copied."""
    attrs = edge.attributes or {}
    return any(
        attrs.get(key)
        for key in ("legacy_ref", "chain", "channel_source", "power_feed", "fixture_power")
    )


def per_channel(device: GraphDevice | None, port_id: str, socket: Any) -> bool:
    """A cable on one chosen socket of a multi-socket port: one row's patch, not the device's."""
    port = _port(device, port_id)
    return port is not None and socket is not None and not _single(port)


def next_name(name: str, taken: set[str]) -> str:
    """``AR2412`` -> ``AR2412 (2)``; ``AR2412 (2)`` -> ``AR2412 (3)``; the first name not taken."""
    match = re.fullmatch(r"(.*?) \((\d+)\)", name)
    base, number = (match.group(1), int(match.group(2))) if match else (name, 1)
    while True:
        number += 1
        candidate = f"{base} ({number})"
        if candidate not in taken:
            return candidate


class _Uses:
    """Which (device, port, socket) ends are taken: by the job's cables (any signal), and for
    audio and video by anything the patching occupancy knows (a chain hop, a soft patch).

    A single-socket port has one key, ``(device, port, None)``, whether a cable names socket 1 or
    no socket (as ``Occupancy._cable`` reads both as socket 1)."""

    def __init__(
        self,
        nodes: dict[str, GraphDevice],
        edges: list[ConnectionEdge],
        occupancy: patching.Occupancy | None = None,
    ):
        self.nodes = nodes
        self.occupancy = occupancy
        self.taken: set[tuple[str, str, int | None]] = set()
        for edge in edges:
            attrs = edge.attributes or {}
            self.take(str(edge.src_device_id), edge.src_port, attrs.get("src_socket"))
            self.take(str(edge.dst_device_id), edge.dst_port, attrs.get("dst_socket"))

    def _key(self, device_id: str, port_id: str, socket: Any) -> tuple | None:
        port = _port(self.nodes.get(device_id), port_id)
        if port is None:
            return None
        if _single(port):
            return (device_id, port_id, None)
        return (device_id, port_id, None if socket is None else int(socket))

    def take(self, device_id: str, port_id: str, socket: Any) -> None:
        key = self._key(device_id, port_id, socket)
        if key is None:
            return
        if key[2] is None and not _single(_port(self.nodes[device_id], port_id)):
            return  # a multicore into a multi-socket port takes no one socket
        self.taken.add(key)

    def free(self, device_id: str, port_id: str, socket: Any) -> bool:
        if self._key(device_id, port_id, socket) in self.taken:
            return False
        if self.occupancy is not None:
            here = self.occupancy.at((device_id, port_id, int(socket or 1)))
            if any(o.slot == "cable" for o in here):
                return False
        return True


def _far_end(
    uses: _Uses, peer: GraphDevice, port_id: str, socket: Any
) -> tuple[str, int | None] | None:
    """Where the copied cable lands on ``peer``: the same end if free, else (a single-socket
    port) the first free port of the same kind; None: nowhere (the add is refused)."""
    port = _port(peer, port_id)
    peer_id = str(peer.id)
    if port is None:
        return None
    if not _single(port):
        # a multicore into a multi-socket port (no socket chosen); per-channel cables never get
        # here (``per_channel``), so a chosen socket is only kept when it is free
        if socket is None or uses.free(peer_id, port_id, socket):
            return port_id, socket
        return None
    if uses.free(peer_id, port_id, None):
        return port_id, socket
    kind = (port.get("signal"), port.get("direction"), str(port.get("connector") or "").lower())
    for other in peer.ports or []:
        same = (
            other.get("signal"),
            other.get("direction"),
            str(other.get("connector") or "").lower(),
        )
        if other.get("id") != port_id and same == kind and _single(other):
            if uses.free(peer_id, str(other["id"]), None):
                return str(other["id"]), None
    return None


def _device_copy(original: GraphDevice, name: str) -> GraphDevice:
    attrs = {k: copy.deepcopy(v) for k, v in _attrs(original).items() if not UNIT_ATTRS.match(k)}
    return GraphDevice(
        id=uuid.uuid4(),
        job_id=original.job_id,
        venue_id=original.venue_id,
        domain=original.domain,
        kind=original.kind,
        name=name,
        notes="",
        position=original.position,
        attributes=attrs,
        ports=copy.deepcopy(original.ports or []),
        canvas_x_cm=(original.canvas_x_cm + OFFSET_CM)
        if original.canvas_x_cm is not None
        else None,
        canvas_y_cm=original.canvas_y_cm,
        canvas_rotation=original.canvas_rotation,
        canvas_level=original.canvas_level,
        canvas_elevation_cm=original.canvas_elevation_cm,
        size_z_cm=original.size_z_cm,
        canvas_pitch=original.canvas_pitch,
        canvas_roll=original.canvas_roll,
        stockwire_product_id=original.stockwire_product_id,
        stockwire_product_name=original.stockwire_product_name,
    )


async def add_similar(
    db: AsyncSession,
    job_id: Any,
    originals: list[GraphDevice],
    occupancy: patching.Occupancy | None = None,
) -> tuple[dict[str, GraphDevice], list[ConnectionEdge], list[dict]]:
    """Add one device like each of ``originals``, with its cables (see the module doc), flushed
    but not committed. Returns ``({original id: new device}, new cables, cables as text for the
    preview)``, or raises ``Refused`` naming every cable that has nowhere to go."""
    nodes = {
        str(n.id): n
        for n in (await db.scalars(select(GraphDevice).where(scope.where(GraphDevice, job_id))))
    }
    edges = list(
        await db.scalars(select(ConnectionEdge).where(scope.where(ConnectionEdge, job_id)))
    )
    uses = _Uses(nodes, edges, occupancy)
    names = {n.name for n in nodes.values()}
    twins: dict[str, GraphDevice] = {}
    for original in originals:
        twin = _device_copy(original, next_name(original.name or "Device", names))
        names.add(twin.name)
        twins[str(original.id)] = twin
    # the new devices are known to the far-end checks (two copies may cable to each other)
    nodes.update({str(t.id): t for t in twins.values()})

    reasons: list[str] = []
    made: list[ConnectionEdge] = []
    shown: list[dict] = []
    for edge in edges:
        ends = (str(edge.src_device_id), str(edge.dst_device_id))
        if is_derived(edge) or not (set(ends) & set(twins)):
            continue
        attrs = dict(edge.attributes or {})
        if any(
            device_id in twins and per_channel(nodes[device_id], port_id, attrs.get(key))
            for device_id, port_id, key in (
                (ends[0], edge.src_port, "src_socket"),
                (ends[1], edge.dst_port, "dst_socket"),
            )
        ):
            continue
        src_id, dst_id = ends
        src_port, dst_port = edge.src_port, edge.dst_port
        src_socket, dst_socket = attrs.get("src_socket"), attrs.get("dst_socket")
        # one end is the original (its copy takes the same port and socket on the new device);
        # the other end is a peer, unless both ends are copied (a link between two of them)
        for which in ("src", "dst"):
            device_id = src_id if which == "src" else dst_id
            if device_id in twins:
                continue
            peer = nodes.get(device_id)
            port_id = src_port if which == "src" else dst_port
            socket = src_socket if which == "src" else dst_socket
            landed = _far_end(uses, peer, port_id, socket) if peer is not None else None
            if landed is None:
                original = nodes[dst_id if which == "src" else src_id]
                reasons.append(
                    f"{getattr(peer, 'name', 'A device')} "
                    f"{port_label(_port(peer, port_id), port_id)} has no free socket for "
                    f"{original.name}'s copy: connect it by hand, or free one first"
                )
                continue
            if which == "src":
                src_port, src_socket = landed
            else:
                dst_port, dst_socket = landed
        new_src = twins[src_id].id if src_id in twins else edge.src_device_id
        new_dst = twins[dst_id].id if dst_id in twins else edge.dst_device_id
        for key, value in (("src_socket", src_socket), ("dst_socket", dst_socket)):
            if value is None:
                attrs.pop(key, None)
            else:
                attrs[key] = value
        cable = ConnectionEdge(
            id=uuid.uuid4(),
            job_id=edge.job_id,
            venue_id=edge.venue_id,
            signal=edge.signal,
            src_device_id=new_src,
            src_port=src_port,
            dst_device_id=new_dst,
            dst_port=dst_port,
            channels=edge.channels,
            phase=edge.phase,
            cable_label="",
            notes="",
            attributes=attrs,
            graph_edited=edge.graph_edited,
        )
        uses.take(str(new_src), src_port, src_socket)
        uses.take(str(new_dst), dst_port, dst_socket)
        made.append(cable)
        src_node, dst_node = nodes[str(new_src)], nodes[str(new_dst)]
        shown.append(
            {
                "signal": edge.signal,
                "from": _end_text(src_node, src_port, src_socket),
                "to": _end_text(dst_node, dst_port, dst_socket),
            }
        )
    if reasons:
        raise Refused(reasons)
    for twin in twins.values():
        db.add(twin)
    await db.flush()
    for cable in made:
        db.add(cable)
    await db.flush()
    return twins, made, shown


def _end_text(node: GraphDevice, port_id: str, socket: Any) -> str:
    label = port_label(_port(node, port_id), port_id)
    return f"{node.name} {label}" + (f" {socket}" if socket is not None else "")
