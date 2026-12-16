"""One patching model: who uses which physical socket, the occupancy rule, and the patch operation.

Issue #263. Every surface that patches audio or video (the soft patch grid, auto patch, the chain
editors, the device inspector / drawer and ``POST /graph/patch``) checks a socket against the same
occupancy, built here from the *sources of truth* rather than from derived edges:

- chain points (``attributes.points`` of channels, buses and video inputs/outputs) with their exact
  ``in_port``/``in_socket``/``out_port``/``out_socket`` (video: ``input_port``/``input_socket``,
  ``source_port``/``source_socket``). A point without an exact socket does not occupy one: its
  port is only a guess by connector (``Backfill.port``);
- the soft patch fields on channel and bus nodes (``dsp_source``, ``direct_out``,
  ``out_endpoints``);
- hand-made cables (edges without a ``legacy_ref`` or video ``chain``: drawn in the inspector or the
  drawer), on a side with an explicit socket or on a single-socket port.

Building it from the nodes, not from the edges the sync derives, means a write can be checked
*before* it is committed (the sync commits on its own, so it cannot be rolled back).

A socket has two slots, checked separately:

- ``cable``: the physical cable on the socket. Its occupant knows its *partner*, the socket at the
  other end (the upstream for an input, the downstream for an output). Two occupants clash when
  they belong to different owners and their partners are both known and differ. So several strips
  that read one input socket from the same upstream (a split source) are fine, while a second
  microphone on the same stagebox input is not. An unknown partner (``None``) never clashes.
- ``route``: what the console routes to or from the socket internally. ``dsp_source`` (an input
  read by a strip) may be shared, so its partner is unknown. ``direct_out`` and bus endpoints
  drive an output socket and are exclusive: their partner is the owner itself, so two owners always
  differ.

A clash is reported as a structured 409 (``socket_in_use``) with the socket and its occupant, and
every write path accepts ``move`` to free the occupant instead (``free``).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.graph import audio_native, devices_native, scope
from app.domains.graph.ids import public_id
from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.graph.scope import Ctx

# (device id, port id, socket number); a port without ``channels`` is socket 1
Key = tuple[str, str, int]
# the other end of a cable: (device id, port id or None, socket or None); None parts are unknown.
# An owner standing for itself (a strip, a bus) is ("owner:<id>", None, None).
Ref = tuple[str, str | None, int | None]

CHANNEL = audio_native.CHANNEL
OUTPUT = audio_native.OUTPUT
VIDEO_KINDS = ("video_input", "video_destination")
PATCH_SIGNALS = ("audio", "video")


@dataclass(frozen=True)
class Owner:
    """What a socket is used for: a channel, a bus, a video input/output, or a plain cable."""

    kind: str  # channel | bus | video_input | video_output | cable
    id: str  # graph node id (or edge id for a cable)
    public_id: str  # the id the API uses for it
    label: str


@dataclass(frozen=True)
class Occupant:
    key: Key
    slot: str  # cable | route
    direction: str  # in | out
    owner: Owner
    partner: Ref | None
    via: str  # point | edge | dsp_source | direct_out | endpoint
    holder: str | None  # the point id, edge id or endpoint id that holds the socket


def _attrs(node: Any) -> dict:
    return getattr(node, "attributes", None) or {}


def _port(device: GraphDevice | None, port_id: str | None) -> dict | None:
    if device is None or not port_id:
        return None
    return next((p for p in device.ports or [] if p.get("id") == port_id), None)


def port_label(port: dict | None, port_id: str) -> str:
    """A port's name for people: its label, else "XLR3 in" from connector and direction.

    The same rule as the web's ``portLabelOf``. Ports made from a preset often have no label, and
    the bare id ("in-xlr3") then read as "In in-xlr3 1" in the chain editor and the 409 text.
    """
    port = port or {}
    if port.get("label"):
        return str(port["label"])
    if port.get("connector"):
        return f"{str(port['connector']).upper()} {port.get('direction') or ''}".strip()
    return port_id


def _is_gear(node: GraphDevice | None) -> bool:
    return node is not None and node.kind not in devices_native.NON_GEAR_KINDS


def _int(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _self(owner: Owner) -> Ref:
    return (f"owner:{owner.id}", None, None)


def channel_label(node: GraphDevice) -> str:
    number = _attrs(node).get("channel_number")
    return f"Ch {number} {node.name or ''}".strip() if number is not None else node.name or ""


def owner_of(node: GraphDevice) -> Owner:
    kind = {
        CHANNEL: "channel",
        OUTPUT: "bus",
        "video_input": "video_input",
        "video_destination": "video_output",
    }[node.kind]
    label = channel_label(node) if node.kind == CHANNEL else node.name or ""
    return Owner(kind, str(node.id), str(public_id(node)), label)


def strip_width(attrs: dict) -> int:
    """Sockets a channel strip takes on every side it names: a native stereo strip (one strip,
    ``stereo`` and no partner) takes L and R, the stored socket and the next one; each leg of a
    linked pair is its own mono strip with its own sockets."""
    return 2 if attrs.get("stereo") and not attrs.get("stereo_channel") else 1


class Occupancy:
    """Every occupied socket of a job, from its nodes and hand-made cables (see the module doc)."""

    def __init__(self, nodes: list[GraphDevice], edges: list[ConnectionEdge]):
        self.nodes = {str(n.id): n for n in nodes}
        self.occupants: list[Occupant] = []
        for node in nodes:
            if node.kind == CHANNEL:
                self._channel(node)
            elif node.kind == OUTPUT:
                self._bus(node)
            elif node.kind in VIDEO_KINDS:
                self._video(node)
        for edge in edges:
            self._cable(edge)

    # --- building ---------------------------------------------------------------------------

    def key(self, device_id: Any, port_id: Any, socket: Any) -> Key | None:
        """The socket key, when the device is gear and has that port (else nothing is occupied)."""
        device = self.nodes.get(str(device_id))
        if not _is_gear(device) or _port(device, port_id) is None:
            return None
        return (str(device_id), str(port_id), _int(socket) or 1)

    def _ref(self, device_id: Any, port_id: Any, socket: Any) -> Ref | None:
        device = self.nodes.get(str(device_id))
        if not _is_gear(device):
            return None
        return (str(device_id), port_id or None, _int(socket))

    def _add(
        self,
        key: Key | None,
        slot: str,
        direction: str,
        owner: Owner,
        width: int = 1,
        **kw: Any,
    ) -> None:
        """Occupy ``key``, and for a wide strip the ``width - 1`` sockets after it.

        A point stores one socket per side, the first: a native stereo channel or a stereo / LCR
        bus also holds the next one or two (R; C and R) on every side it names. They are
        recorded here, so the R socket obeys the same rule as the L (a mono channel cannot be
        patched onto it). Each extra socket's partner is the partner's socket shifted the same
        way (L -> L, R -> R), so a split of a stereo source still shares.
        """
        if key is None:
            return
        partner = kw.pop("partner")
        for offset in range(max(width, 1)):
            shifted = partner
            if offset and partner is not None and partner[2] is not None:
                shifted = (partner[0], partner[1], partner[2] + offset)
            self.occupants.append(
                Occupant(
                    (key[0], key[1], key[2] + offset), slot, direction, owner, partner=shifted, **kw
                )
            )

    def _points(self, node: GraphDevice) -> list[dict]:
        return [
            p
            for p in sorted(_attrs(node).get("points") or [], key=lambda p: p.get("position") or 0)
            if _is_gear(self.nodes.get(str(p.get("device_id"))))
        ]

    def _channel(self, node: GraphDevice) -> None:
        owner = owner_of(node)
        attrs = _attrs(node)
        width = strip_width(attrs)
        # the cable into the first hop comes from the receiver slot (a linked wireless channel) or
        # the source device; its port is picked by the sync, so only the device is compared
        upstream: Ref | None = None
        receiver = self.nodes.get(str(attrs.get("receiver_id")))
        if receiver is not None and receiver.kind == "wireless_receiver":
            slot = attrs.get("receiver_channel")
            upstream = (str(receiver.id), f"out{slot}" if slot else None, None)
        elif attrs.get("source_device_id"):
            upstream = self._ref(attrs["source_device_id"], None, None)
        points = self._points(node)
        for index, point in enumerate(points):
            following = points[index + 1] if index + 1 < len(points) else None
            self._add(
                self.key(point["device_id"], point.get("in_port"), point.get("in_socket"))
                if point.get("in_port")
                else None,
                "cable",
                "in",
                owner,
                partner=upstream,
                via="point",
                width=width,
                holder=point.get("point_id"),
            )
            downstream = (
                (str(following["device_id"]), following.get("in_port"), following.get("in_socket"))
                if following is not None
                else _self(owner)  # the last hop feeds the strip itself
            )
            self._add(
                self.key(point["device_id"], point.get("out_port"), point.get("out_socket"))
                if point.get("out_port")
                else None,
                "cable",
                "out",
                owner,
                partner=downstream,
                via="point",
                width=width,
                holder=point.get("point_id"),
            )
            upstream = (str(point["device_id"]), point.get("out_port"), point.get("out_socket"))
        for field, direction in (("dsp_source", "in"), ("direct_out", "out")):
            ref = attrs.get(field)
            if not isinstance(ref, dict):
                continue
            self._add(
                self.key(ref.get("device_id"), ref.get("port_id"), ref.get("socket")),
                "route",
                direction,
                owner,
                # a strip reading an input shares it (split source); a direct out owns its output
                partner=None if field == "dsp_source" else _self(owner),
                via=field,
                width=width,  # a native stereo strip reads (and sends) L and R
                holder=None,
            )

    def _bus(self, node: GraphDevice) -> None:
        from app.domains.audio import console

        owner = owner_of(node)
        width = console.bus_width(_attrs(node).get("mode"))  # stereo L R, LCR L C R
        points = self._points(node)
        by_id = {p.get("point_id"): p for p in points}
        children: dict[str, list[dict]] = {}
        for index, point in enumerate(points):
            if index == 0:
                continue  # the console root: the edge from it starts at the bus node
            parent = by_id.get(point.get("parent_id")) if point.get("parent_id") else points[0]
            if parent is None:
                parent = points[index - 1]
            children.setdefault(parent.get("point_id"), []).append(point)
            upstream = (
                _self(owner)
                if parent is points[0]
                else (str(parent["device_id"]), parent.get("out_port"), parent.get("out_socket"))
            )
            self._add(
                self.key(point["device_id"], point.get("in_port"), point.get("in_socket"))
                if point.get("in_port")
                else None,
                "cable",
                "in",
                owner,
                partner=upstream,
                via="point",
                width=width,
                holder=point.get("point_id"),
            )
        for index, point in enumerate(points):
            if index == 0 or not point.get("out_port"):
                continue
            key = self.key(point["device_id"], point.get("out_port"), point.get("out_socket"))
            below = children.get(point.get("point_id")) or []
            for child in below:
                partner = (str(child["device_id"]), child.get("in_port"), child.get("in_socket"))
                self._add(
                    key,
                    "cable",
                    "out",
                    owner,
                    partner=partner,
                    via="point",
                    width=width,
                    holder=point.get("point_id"),
                )
            if not below:
                # a leaf's out socket is where the bus leaves the system: the route, like an
                # endpoint (the soft patch writes both, so the same owner holds it twice)
                self._add(
                    key,
                    "route",
                    "out",
                    owner,
                    partner=_self(owner),
                    via="point",
                    width=width,
                    holder=None,
                )
        for endpoint in _attrs(node).get("out_endpoints") or []:
            for ref in endpoint.get("refs") or []:
                self._add(
                    self.key(ref.get("device_id"), ref.get("port_id"), ref.get("socket")),
                    "route",
                    "out",
                    owner,
                    partner=_self(owner),
                    via="endpoint",
                    holder=endpoint.get("id"),
                )

    def _video(self, node: GraphDevice) -> None:
        """Video chains: each point names the port it leaves its parent by and enters by."""
        owner = owner_of(node)
        points = self._points(node)
        by_id = {p.get("point_id"): p for p in points}
        previous: dict | None = None
        for point in points:
            if node.kind == "video_input":
                parent = previous
                previous = point
            else:
                parent = by_id.get(point.get("parent_id"))
                if parent is None:
                    continue  # a root: no cable leads into it
            src = (
                self.key(parent["device_id"], point.get("source_port"), point.get("source_socket"))
                if parent is not None and point.get("source_port")
                else None
            )
            dst = (
                self.key(point["device_id"], point.get("input_port"), point.get("input_socket"))
                if point.get("input_port")
                else None
            )
            src_ref: Ref = (
                (str(parent["device_id"]), point.get("source_port"), point.get("source_socket"))
                if parent is not None
                else _self(owner)
            )
            dst_ref: Ref = (
                str(point["device_id"]),
                point.get("input_port"),
                point.get("input_socket"),
            )
            holder = point.get("point_id")
            self._add(dst, "cable", "in", owner, partner=src_ref, via="point", holder=holder)
            self._add(src, "cable", "out", owner, partner=dst_ref, via="point", holder=holder)

    def _cable(self, edge: ConnectionEdge) -> None:
        """A hand-made audio/video cable (derived chain edges are covered by their points)."""
        attrs = edge.attributes or {}
        if edge.signal not in PATCH_SIGNALS or attrs.get("legacy_ref") or attrs.get("chain"):
            return
        src = self.nodes.get(str(edge.src_device_id))
        dst = self.nodes.get(str(edge.dst_device_id))
        owner = Owner(
            "cable",
            str(edge.id),
            str(edge.id),
            f"{getattr(src, 'name', '?')} → {getattr(dst, 'name', '?')}",
        )
        sides = (
            (src, edge.src_port, attrs.get("src_socket"), "out", dst, edge.dst_port, "dst_socket"),
            (dst, edge.dst_port, attrs.get("dst_socket"), "in", src, edge.src_port, "src_socket"),
        )
        for device, port_id, socket, direction, other, other_port, other_key in sides:
            port = _port(device, port_id)
            if not _is_gear(device) or port is None:
                continue
            # a multi-socket port is occupied only where a socket was chosen; a single-socket
            # port is the socket (a fan-out port the sync invented holds many cables: skipped)
            single = port.get("channels") is None and (port.get("max_connections") or 1) <= 1
            if socket is None and not single:
                continue
            partner = (
                (str(other.id), other_port, _int(attrs.get(other_key)))
                if _is_gear(other)
                else _self(owner)
            )
            self._add(
                (str(device.id), str(port_id), _int(socket) or 1),
                "cable",
                direction,
                owner,
                partner=partner,
                via="edge",
                holder=str(edge.id),
            )

    # --- reading ----------------------------------------------------------------------------

    def at(self, key: Key) -> list[Occupant]:
        return [o for o in self.occupants if o.key == key]

    def clashes(self) -> list[tuple[Occupant, Occupant]]:
        """Every pair of occupants that may not share their socket (each pair once)."""
        by_key: dict[tuple[Key, str], list[Occupant]] = {}
        for occupant in self.occupants:
            by_key.setdefault((occupant.key, occupant.slot), []).append(occupant)
        pairs = []
        for group in by_key.values():
            for i, a in enumerate(group):
                for b in group[i + 1 :]:
                    if clash(a, b):
                        pairs.append((a, b))
        return pairs

    def socket_text(self, key: Key) -> str:
        device = self.nodes.get(key[0])
        port = _port(device, key[1]) or {}
        name = port_label(port, key[1])
        many = (port.get("channels") or 1) > 1
        return f"{getattr(device, 'name', '?')} {name}" + (f" socket {key[2]}" if many else "")


def same_partner(a: Ref, b: Ref) -> bool:
    """Same other end: the same device, and the same port and socket where both are known."""
    if a[0] != b[0]:
        return False
    if a[1] and b[1] and a[1] != b[1]:
        return False
    return not (a[2] is not None and b[2] is not None and a[2] != b[2])


def clash(a: Occupant, b: Occupant) -> bool:
    if a.key != b.key or a.slot != b.slot or a.owner.id == b.owner.id:
        return False
    if a.partner is None or b.partner is None:
        return False  # an unknown other end (a split strip, an unset upstream) shares the socket
    return not same_partner(a.partner, b.partner)


def pair_id(a: Occupant, b: Occupant) -> tuple:
    return (a.key, a.slot, frozenset((a.owner.id, b.owner.id)))


async def load(db: AsyncSession, job_id: Ctx) -> Occupancy:
    """The occupancy of a job, or a venue rig (``VenueScope``), as it stands in this session
    (pending writes included). Every function here takes that context in its ``job_id`` slot."""
    nodes = (await db.scalars(select(GraphDevice).where(scope.where(GraphDevice, job_id)))).all()
    edges = (
        await db.scalars(
            select(ConnectionEdge).where(
                scope.where(ConnectionEdge, job_id), ConnectionEdge.signal.in_(PATCH_SIGNALS)
            )
        )
    ).all()
    return Occupancy(list(nodes), list(edges))


# --- API shapes -------------------------------------------------------------------------------


def key_dict(key: Key) -> dict:
    return {"device_id": key[0], "port_id": key[1], "socket": key[2]}


def occupant_dict(occupant: Occupant) -> dict:
    partner = occupant.partner
    return {
        "kind": occupant.owner.kind,
        "id": occupant.owner.public_id,
        # the graph node id too: the web's chain editors and inspector know a channel / bus /
        # video node by it, which differs from ``id`` for an imported node (its legacy id)
        "node_id": occupant.owner.id,
        "label": occupant.owner.label,
        "slot": occupant.slot,
        "direction": occupant.direction,
        "via": occupant.via,
        "partner": (
            {"device_id": partner[0], "port_id": partner[1], "socket": partner[2]}
            if partner is not None and not partner[0].startswith("owner:")
            else None
        ),
    }


def in_use(occupancy: Occupancy, blocking: list[Occupant], message: str | None = None):
    """The 409 for sockets taken by ``blocking``: one shape for every surface.

    ``message`` overrides the generated text (the soft patch keeps its wording for the toast);
    ``sockets`` lists each blocked socket with its occupant so the UI can offer to move it.
    """
    first = blocking[0]
    text = message or (f"{occupancy.socket_text(first.key)} is already used by {first.owner.label}")
    return HTTPException(
        status.HTTP_409_CONFLICT,
        detail={
            "code": "socket_in_use",
            "message": text,
            "sockets": [
                {
                    "socket": key_dict(o.key),
                    "label": occupancy.socket_text(o.key),
                    "occupant": occupant_dict(o),
                }
                for o in blocking
            ],
        },
    )


def is_in_use(exc: HTTPException) -> bool:
    return isinstance(exc.detail, dict) and exc.detail.get("code") == "socket_in_use"


# --- checking a write -------------------------------------------------------------------------


async def snapshot(db: AsyncSession, job_id: Ctx) -> set[tuple]:
    """The clashes before a write, so the write is blamed only for the ones it adds."""
    return {pair_id(a, b) for a, b in (await load(db, job_id)).clashes()}


def new_blocking(
    occupancy: Occupancy, before: set[tuple], touched: set[str], message: str | None = None
) -> list[Occupant]:
    """The other owners a pending write in ``touched`` now clashes with (``guard``'s test).

    Clashes in ``before`` were already there and are not the write's fault. A write that clashes
    with itself (two touched owners on one socket) cannot be moved out of the way: 409 at once.
    """
    blocking: list[Occupant] = []
    for a, b in occupancy.clashes():
        if pair_id(a, b) in before:
            continue
        mine_a, mine_b = a.owner.id in touched, b.owner.id in touched
        if mine_a and mine_b:
            raise in_use(occupancy, [b], message)  # the write clashes with itself
        if mine_a or mine_b:
            blocking.append(b if mine_a else a)
    return blocking


async def guard(
    db: AsyncSession,
    job_id: Ctx,
    before: set[tuple],
    touched: set[str],
    *,
    move: bool = False,
    message: str | None = None,
) -> set[str]:
    """Refuse (409) a pending write that made an owner in ``touched`` clash with another owner.

    Run after the write is flushed and before it is committed, so a refusal rolls it back. Clashes
    that were already there (``before``) are legacy data: reported by ``/graph/validate``, never a
    reason to refuse an unrelated write. With ``move`` the other occupant is freed instead and the
    check runs again. Returns what was changed to free them, to publish: node ids, and
    ``edge:<id>`` for a deleted cable.
    """
    freed: set[str] = set()
    for _ in range(4):
        occupancy = await load(db, job_id)
        blocking = new_blocking(occupancy, before, touched, message)
        if not blocking:
            return freed
        if not move:
            raise in_use(occupancy, blocking, message)
        for occupant in blocking:
            freed |= await free(db, job_id, occupancy, occupant)
        await db.flush()
    raise in_use(await load(db, job_id), blocking, message)


# --- freeing (move) ---------------------------------------------------------------------------


async def free(
    db: AsyncSession,
    job_id: Ctx,
    occupancy: Occupancy,
    occupant: Occupant,
    *,
    moving: bool = True,
) -> set[str]:
    """Take ``occupant`` off its socket; returns what it changed (see ``guard``).

    ``moving`` (the default: ``guard`` and ``claim_outputs``) means another owner is taking the
    socket, so a strip that loses its soft patch keeps the hop the user built
    (``_release_soft_patch``). An explicit unpatch (``unpatch``) passes ``moving=False``: the
    user is removing this very patch, so the soft-patched hop goes, as clearing it in the soft
    patch grid does, and the chain falls back to the hop before it.

    - a hand-made cable is deleted;
    - a chain point loses the socket fields on that side (and an ``In N`` label naming it). When
      it is the strip's soft patch, ``dsp_source`` is cleared with it, or the label would bring it
      back;
    - a direct out or a bus endpoint is removed (the bus chain follows the endpoints).
    """
    if occupant.via == "edge":
        edge = await db.get(ConnectionEdge, uuid.UUID(occupant.holder))
        if edge is not None:
            await db.delete(edge)
        return {f"edge:{occupant.holder}"}  # told apart from node ids for the delete event
    node = occupancy.nodes.get(occupant.owner.id)
    if node is None:
        return set()
    attrs = dict(_attrs(node))
    if occupant.via == "direct_out":
        attrs.pop("direct_out", None)
        node.attributes = attrs
        return {str(node.id)}
    if occupant.via == "dsp_source":
        return await (_release_soft_patch if moving else _clear_soft_patch)(db, job_id, node)
    if occupant.via == "endpoint" or (occupant.via == "point" and occupant.slot == "route"):
        return await _drop_endpoints(db, job_id, node, occupant.key)
    return await _drop_point_socket(db, job_id, node, occupant, moving=moving)


async def _clear_soft_patch(db: AsyncSession, job_id: Ctx, node: GraphDevice) -> set[str]:
    """Clear the strip's soft patch as the soft patch grid does (an explicit unpatch)."""
    from app.domains.audio import console_service

    await console_service.assign_socket(db, job_id, public_id(node), "dsp_source", None)
    return {str(node.id)}


async def _release_soft_patch(db: AsyncSession, job_id: Ctx, node: GraphDevice) -> set[str]:
    """Take a strip off its soft-patched input *without* deleting the hop the user made.

    This is the move path: another strip takes the socket, and this one only loses it. It must
    not go through ``assign_socket(None)``. That path is the user clearing their own soft patch,
    and its ``sync_to_chain`` drops the last hop when its label names the old socket. Since every
    soft-patched hop is stamped "In N" (``stamp_soft_hop``), that would delete a hop the user
    built, with its connector and notes. So here:

    - a hop the soft patch itself appended (flagged ``soft_patch``) is removed, as it stands for
      nothing else;
    - any other hop on that socket keeps its place, connector and notes and loses only
      ``in_port``/``in_socket`` and an "In N" label naming that socket. Otherwise
      ``reconcile_soft_patch`` would read the patch straight back from it.
    """
    from app.domains.audio import console

    attrs = dict(_attrs(node))
    ref = attrs.pop("dsp_source", None)
    if not isinstance(ref, dict):
        node.attributes = attrs
        return {str(node.id)}
    socket = _int(ref.get("socket")) or 1
    points = []
    for point in attrs.get("points") or []:
        on_socket = str(point.get("device_id")) == str(ref.get("device_id")) and (
            point.get("in_port") == ref.get("port_id")
            if point.get("in_port")
            else console.parse_socket(point.get("patch_label")) == socket
        )
        if on_socket and (_int(point.get("in_socket")) or socket) == socket:
            if point.get("soft_patch"):
                continue
            point = _without(point, ("in_port", "in_socket"))
            if console.parse_socket(point.get("patch_label")) == socket:
                point["patch_label"] = ""
            point["revision"] = (point.get("revision") or 1) + 1
        points.append(point)
    attrs["points"] = [
        {**p, "position": i}
        for i, p in enumerate(sorted(points, key=lambda p: p.get("position") or 0))
    ]
    node.attributes = attrs
    await db.flush()
    return {str(node.id)}


async def _drop_endpoints(db: AsyncSession, job_id: Ctx, node: GraphDevice, key: Key) -> set[str]:
    from app.domains.audio import console, console_service

    attrs = dict(_attrs(node))
    wanted = f"{key[0]}:{key[1]}:{key[2]}"
    kept = [e for e in attrs.get("out_endpoints") or [] if wanted not in console.endpoint_keys(e)]
    if kept:
        attrs["out_endpoints"] = kept
    else:
        attrs.pop("out_endpoints", None)
    # a hop the user made with that out socket lets go of it too
    attrs["points"] = [
        _without(p, ("out_port", "out_socket"))
        if str(p.get("device_id")) == key[0]
        and p.get("out_port") == key[1]
        and (_int(p.get("out_socket")) or 1) == key[2]
        else p
        for p in attrs.get("points") or []
    ]
    node.attributes = attrs
    await db.flush()
    list_id = uuid.UUID(str(attrs["channel_list_id"]))
    row = await audio_native.get_list(db, list_id, job_id)
    if row is not None:
        await console_service.sync_output_to_chain(db, node, row, list_id)
    return {str(node.id)}


def _without(point: dict, keys: tuple[str, ...]) -> dict:
    return {k: v for k, v in point.items() if k not in keys}


async def _drop_point_socket(
    db: AsyncSession,
    job_id: Ctx,
    node: GraphDevice,
    occupant: Occupant,
    *,
    moving: bool = True,
) -> set[str]:
    from app.domains.audio import console
    from app.domains.graph import video_native

    video = node.kind in VIDEO_KINDS
    attrs = dict(_attrs(node))
    dsp = attrs.get("dsp_source") if node.kind == CHANNEL else None
    if (
        isinstance(dsp, dict)
        and occupant.direction == "in"
        and console.socket_key(dsp) == f"{occupant.key[0]}:{occupant.key[1]}:{occupant.key[2]}"
    ):
        # the strip reads this very socket: losing it loses the soft patch too (or the label /
        # socket on the hop would bring it straight back)
        return await (_release_soft_patch if moving else _clear_soft_patch)(db, job_id, node)
    if video:
        keys = (
            ("input_port", "input_socket")
            if occupant.direction == "in"
            else ("source_port", "source_socket")
        )
    else:
        keys = (
            ("in_port", "in_socket") if occupant.direction == "in" else ("out_port", "out_socket")
        )
    points = []
    for point in attrs.get("points") or []:
        if point.get("point_id") == occupant.holder:
            point = _without(point, keys)
            if video:
                point[keys[0]] = ""  # video points always carry their port keys ("" = unset)
            if (
                node.kind == CHANNEL
                and occupant.direction == "in"
                and console.parse_socket(point.get("patch_label")) == occupant.key[2]
            ):
                # "In 3" would name the socket it no longer uses. Only a channel hop's label names
                # its input: a bus hop's "Out 3" names the out socket and stays.
                point["patch_label"] = ""
            point["revision"] = (point.get("revision") or 1) + 1
        points.append(point)
    if video:
        await video_native.rebuild(db, node, points)
    else:
        await audio_native._store_points(db, node, points)
    return {str(node.id)}


# --- the patch operation ----------------------------------------------------------------------


@dataclass
class End:
    """One side of a patch: a device's port and (for a multi-socket port) the socket."""

    device_id: str
    port_id: str
    socket: int | None = None


def check_end(occupancy: Occupancy, end: End, direction: str) -> GraphDevice:
    """The device of ``end`` after checking the port and socket exist on the right side (422)."""
    device = occupancy.nodes.get(end.device_id)
    if not _is_gear(device):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Device not found for this job")
    port = _port(device, end.port_id)
    if port is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{device.name} has no port {end.port_id!r}"
        )
    if port.get("direction") not in (direction, "both"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{device.name} {port.get('label') or end.port_id} is not an {direction}put",
        )
    count = int(port.get("channels") or 1)
    if end.socket is not None and not 1 <= end.socket <= count:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{device.name} {port.get('label') or end.port_id} has no socket {end.socket}",
        )
    return device


def _step(device: GraphDevice, position: int, *, output: bool, parent: str | None = None) -> dict:
    point = audio_native.new_point(
        position,
        device.id,
        _attrs(device).get("device_type") or device.kind,
        None,
        parent,
        output=output,
    )
    if output:
        point["parallel"] = parent is not None
    return point


def _not_adjacent(node: GraphDevice, src: GraphDevice, dst: GraphDevice) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        f"In {owner_of(node).label}'s chain {src.name} does not feed {dst.name} directly",
    )


def patch_channel_points(
    node: GraphDevice, points: list[dict], src: GraphDevice, dst: GraphDevice
) -> tuple[dict | None, dict]:
    """Make ``src`` feed ``dst`` in a channel's input chain; returns (src point, dst point).

    The chain runs source -> hops -> strip. The channel's own source (its mic, or the receiver of
    a linked wireless channel) is not a point: patching from it lands on the first hop. A device
    missing from the chain is inserted next to the one it is patched with (both missing: appended
    in order). Two hops that are both there but not next to each other are refused rather than
    silently reordered.
    """
    attrs = _attrs(node)
    sources = {str(attrs.get("source_device_id") or ""), str(attrs.get("receiver_id") or "")}
    index = {str(p.get("device_id")): i for i, p in reversed(list(enumerate(points)))}
    from_source = str(src.id) in sources - {""}
    si = -1 if from_source else index.get(str(src.id))
    di = index.get(str(dst.id))
    if si is not None and di is not None:
        if di != si + 1:
            raise _not_adjacent(node, src, dst)
    elif di is None and si is not None:
        di = si + 1
        points.insert(di, _step(dst, di, output=False))
    elif di is not None:  # the source device is new: it goes right before its destination
        points.insert(di, _step(src, di, output=False))
        si, di = di, di + 1
    elif from_source:
        si, di = -1, 0
        points.insert(0, _step(dst, 0, output=False))
    else:
        points.append(_step(src, len(points), output=False))
        points.append(_step(dst, len(points), output=False))
        si, di = len(points) - 2, len(points) - 1
    for position, point in enumerate(points):
        point["position"] = position
    return (points[si] if si >= 0 else None), points[di]


def patch_bus_points(
    node: GraphDevice, points: list[dict], src: GraphDevice, dst: GraphDevice
) -> tuple[dict | None, dict]:
    """Make ``src`` feed ``dst`` in a bus's output chain (console -> branches).

    The source must already be in the chain (it starts at the console). The destination is the
    source's child on that device, added as a new branch when there is none.
    """
    parent = next((p for p in points if str(p.get("device_id")) == str(src.id)), None)
    if parent is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{src.name} is not in {owner_of(node).label}'s chain: patch from a device it reaches",
        )
    root = points[0] if points else None
    child = next(
        (
            p
            for p in points
            if str(p.get("device_id")) == str(dst.id)
            and (p.get("parent_id") or (root or {}).get("point_id")) == parent["point_id"]
        ),
        None,
    )
    if child is None:
        child = _step(dst, len(points), output=True, parent=parent["point_id"])
        points.append(child)
    return (None if parent is root else parent), child


async def patch(
    db: AsyncSession,
    job_id: Ctx,
    src: End,
    dst: End,
    *,
    signal: str = "audio",
    owner: tuple[str, uuid.UUID] | None = None,
    move: bool = False,
    connector: str | None = None,
    patch_label: str | None = None,
) -> tuple[GraphDevice | None, ConnectionEdge | None, set[str]]:
    """Patch ``src`` (an output socket) to ``dst`` (an input socket): the one write path.

    With an ``owner`` (``("channel" | "output", id)``) the patch is written into that chain's
    points, the source of truth; the sync then draws the edge and the soft patch follows.
    Without one it is a plain cable (amp -> speaker, a multicore), stored as a hand-made edge.
    Either way the sockets are checked against the job's occupancy (409, or freed with ``move``).
    Returns the owner node, the new cable, and the ids of the other nodes the move changed.
    Nothing is committed.
    """
    occupancy = await load(db, job_id)
    src_dev = check_end(occupancy, src, "out")
    dst_dev = check_end(occupancy, dst, "in")
    before = {pair_id(a, b) for a, b in occupancy.clashes()}
    if owner is None:
        edge = ConnectionEdge(
            **scope.row_scope(job_id),
            signal=signal,
            src_device_id=src_dev.id,
            src_port=src.port_id,
            dst_device_id=dst_dev.id,
            dst_port=dst.port_id,
            channels=1,
            attributes={
                **({"src_socket": src.socket} if src.socket else {}),
                **({"dst_socket": dst.socket} if dst.socket else {}),
            },
            cable_label=patch_label or "",
        )
        db.add(edge)
        await db.flush()
        freed = await guard(db, job_id, before, {str(edge.id)}, move=move)
        return None, edge, freed
    kind, owner_id = owner
    node = await audio_native.find_node(
        db, CHANNEL if kind == "channel" else OUTPUT, owner_id, *scope.split(job_id)
    )
    if node is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Channel not found" if kind == "channel" else "Bus not found"
        )
    points = [
        dict(p)
        for p in sorted(_attrs(node).get("points") or [], key=lambda p: p.get("position") or 0)
    ]
    if kind == "channel":
        src_point, dst_point = patch_channel_points(node, points, src_dev, dst_dev)
    else:
        src_point, dst_point = patch_bus_points(node, points, src_dev, dst_dev)
    if src_point is not None:
        src_point.update(out_port=src.port_id, out_socket=src.socket or 1)
    dst_point.update(in_port=dst.port_id, in_socket=dst.socket or 1)
    if connector is not None:
        dst_point["connector"] = connector
    if patch_label is not None:
        dst_point["patch_label"] = patch_label
    elif kind == "channel" and console_label_stale(dst_point, dst.socket or 1):
        dst_point["patch_label"] = f"In {dst.socket or 1}"
    for point in (src_point, dst_point):
        if point is not None:
            point["revision"] = (point.get("revision") or 1) + 1
    await audio_native._store_points(db, node, points)
    if kind == "channel" and dst_point is points[-1]:
        # the last hop feeds the strip: it is the soft patch. The sync keeps the hop of the
        # *current* dsp_source device last, so without this it would move the new hop back
        # in front of the old one.
        node.attributes = {
            **_attrs(node),
            "dsp_source": {
                "device_id": dst.device_id,
                "port_id": dst.port_id,
                "socket": dst.socket or 1,
            },
        }
        await db.flush()
    freed = await guard(db, job_id, before, {str(node.id)}, move=move)
    return node, None, freed - {str(node.id)}


def console_label_stale(point: dict, socket: int) -> bool:
    """An empty label, or one naming another socket (``In 4`` for In 3), is rewritten."""
    from app.domains.audio import console

    label = point.get("patch_label") or ""
    return not label or console.parse_socket(label) not in (None, socket)


async def unpatch(db: AsyncSession, job_id: Ctx, key: Key, owner: str | None = None) -> set[str]:
    """Free a socket: every occupant on it lets go. Returns what changed (see ``guard``).

    With ``owner`` (a graph node id or public id, e.g. the ``chain`` of the connection the user
    removed) only that owner lets go. On a split input, removing one strip's connection must not
    clear every other strip that reads the same socket.

    Freeing one occupant can rewrite others (a cleared soft patch re-syncs the chain, and one
    node may hold the socket twice), so one occupant is freed per pass and the occupancy is
    reloaded after each. There is no fixed cap: a split input may feed any number of strips. An
    occupant that is still there after ``free`` ran on it cannot be freed here; it is skipped, so
    the loop always ends (each pass either removes occupants or marks one as tried).
    """
    changed: set[str] = set()
    tried: set[tuple] = set()
    while True:
        occupancy = await load(db, job_id)
        pending = [
            o
            for o in occupancy.at(key)
            if (o.owner.id, o.via, o.slot, o.direction, o.holder) not in tried
            and (owner is None or owner in (o.owner.id, o.owner.public_id))
        ]
        if not pending:
            return changed
        occupant = pending[0]
        tried.add(
            (occupant.owner.id, occupant.via, occupant.slot, occupant.direction, occupant.holder)
        )
        changed |= await free(db, job_id, occupancy, occupant, moving=False)
        await db.flush()


def socket_rows(occupancy: Occupancy, device: GraphDevice) -> list[dict]:
    """Every socket of a device's audio/video ports with who uses it (the picker's data)."""
    rows = []
    for port in device.ports or []:
        if port.get("signal") not in (None, *PATCH_SIGNALS) or port.get("direction") is None:
            continue
        for number in range(1, int(port.get("channels") or 1) + 1):
            key = (str(device.id), str(port["id"]), number)
            here = occupancy.at(key)
            owners = {o.owner.id for o in here}
            rows.append(
                {
                    "device_id": str(device.id),
                    "device_name": device.name,
                    "port_id": port["id"],
                    "label": port_label(port, port["id"]),
                    "connector": port.get("connector"),
                    "direction": port.get("direction"),
                    "signal": port.get("signal"),
                    "socket": number,
                    "sockets": int(port.get("channels") or 1),
                    "occupants": [occupant_dict(o) for o in here],
                    # several owners on one socket without a clash: a split source
                    "shared": len(owners) > 1,
                }
            )
    return rows


async def publish(db: AsyncSession, job_id: Ctx, changed: set[str]) -> None:
    """Tell open workspaces about the nodes a patch changed and the cables it deleted.

    Channels and buses also get their legacy event (``channel.upsert`` / ``list.upsert``), as a
    chain edit does, so the channel list and the soft patch grid update live. Run after commit.
    """
    from app.domains.graph import write_rules

    nodes = []
    for item in sorted(changed):
        if item.startswith("edge:"):
            await scope.publish(job_id, "graph.edge.delete", {"id": item[5:]})
            continue
        node = await db.get(GraphDevice, uuid.UUID(item))
        if node is not None:
            nodes.append(node)
    await audio_native.publish_nodes(db, job_id, [n.id for n in nodes])
    if scope.is_venue(job_id):
        return  # a venue page reads its lists from the graph store: the node events are enough
    for node in nodes:
        if node.kind in (CHANNEL, OUTPUT):
            await write_rules._publish_owner(db, job_id, node)


# --- existing data (section 4) ----------------------------------------------------------------


def hop_in(point: dict | None) -> str:
    """Where the signal arrives at a hop: its ``patch_label`` ("In 5", "In 5 (kick)") when set,
    else the exact ``in_socket`` ("In 5"), else nothing."""
    if not point:
        return ""
    label = (point.get("patch_label") or "").strip()
    return label or (f"In {point['in_socket']}" if point.get("in_socket") else "")


def hop_out(point: dict | None) -> str:
    """Where the signal leaves a hop: its exact ``out_socket`` ("Out 2"), else nothing."""
    return f"Out {point['out_socket']}" if point and point.get("out_socket") else ""


def hop_label(point: dict) -> str:
    """How a report prints one hop's sockets, in signal order: ``"In 7 → Out 2"``.

    The point's ``patch_label`` stays first when it is set (it already names the input, e.g. the
    soft patch's ``"In 5"`` or a typed ``"In 5 (kick)"``); otherwise the exact ``in_socket`` is
    used. The exact ``out_socket`` is added after it unless the label already says it. A hop with
    neither a label nor sockets prints nothing, so older chains read exactly as before.
    """
    label = (point.get("patch_label") or "").strip()
    out = hop_out(point)
    # whole-number match: "Out 1" is not already said by a label "Out 12"
    said = bool(out) and re.search(rf"\bout\s*0*{point['out_socket']}\b", label, re.I)
    parts = [hop_in(point), "" if said else out]
    return " → ".join(p for p in parts if p)


def move_endpoints_to_hops(node: GraphDevice, steps: list, points: list[dict]) -> list[dict] | None:
    """The bus's ``out_endpoints`` after a chain save moved soft-patched steps, or ``None``.

    The chain editor shows a soft-patched bus step as its endpoint: a stereo pair is one choice
    ("Out 9-10 · L 9, R 10"), and the step sends the endpoint's id (``endpoint_id``).

    - Without ``endpoint_side`` (the default) the whole endpoint moves: when the step's out socket
      is no longer the endpoint's first socket, the endpoint starts there, on the step's device and
      port, and keeps its width (a pair stays a pair, a one-sided endpoint stays one socket).
    - With ``endpoint_side`` ("L" / "C" / "R") only that side moves: a full stereo / LCR endpoint is
      split into one-sided endpoints (``side``), the moved side keeping the endpoint's id, the
      others staying where they were. This is the soft patch tab's Left / Right, from the editor.

    Sockets past the end of the port are the caller's 422; whether the new sockets are free is the
    caller's ``guard``, as for every patch.
    """
    endpoints = [dict(e) for e in _attrs(node).get("out_endpoints") or []]
    replace: dict[str, list[dict]] = {}
    for step, point in zip(steps, points, strict=False):
        eid = str(getattr(step, "endpoint_id", None) or "")
        endpoint = next((e for e in endpoints if str(e.get("id")) == eid), None)
        if endpoint is None or not point.get("out_port") or not endpoint.get("refs"):
            continue
        socket = _int(point.get("out_socket")) or 1
        here = {
            "device_id": str(point["device_id"]),
            "port_id": point["out_port"],
            "socket": socket,
        }
        refs = endpoint["refs"]
        side = getattr(step, "endpoint_side", None)
        names = ("L", "R") if len(refs) == 2 else ("L", "C", "R")
        if side and not endpoint.get("side") and len(refs) > 1 and side in names:
            at = names.index(side)
            if _same_ref(refs[at], here):
                continue
            replace[eid] = [
                {
                    "id": eid if i == at else str(uuid.uuid4()),
                    "side": name,
                    "refs": [here if i == at else ref],
                }
                for i, (name, ref) in enumerate(zip(names, refs, strict=False))
            ]
            continue
        if _same_ref(refs[0], here):
            continue
        moved = {**endpoint, "refs": [{**here, "socket": socket + i} for i in range(len(refs))]}
        replace[eid] = [moved]
    if not replace:
        return None
    return [r for e in endpoints for r in replace.get(str(e.get("id")), [e])]


def _same_ref(ref: dict, other: dict) -> bool:
    return (str(ref.get("device_id")), ref.get("port_id"), _int(ref.get("socket")) or 1) == (
        str(other.get("device_id")),
        other.get("port_id"),
        _int(other.get("socket")) or 1,
    )


def sockets_from_soft_patch(kind: str, attrs: dict) -> dict | None:
    """The node's attributes with its soft patch copied onto its chain hops, or ``None``.

    Jobs saved before #263 keep the soft patch only in ``dsp_source`` / ``out_endpoints`` and the
    hop's "In 5" / "Out 3" label. This writes the exact sockets onto the hop where they are
    missing, so the chain is the source of truth without waiting for a sync (the migration runs it
    once; the sync's ``stamp_soft_hop`` does the same for a channel). Only *missing* fields are
    filled: a hop that already names a socket is left alone, so running it twice changes nothing.

    - a channel: the strip-side hop (the last point on the ``dsp_source`` device) gets
      ``in_port``/``in_socket``;
    - a bus: each endpoint's hop (a point on the endpoint's device without an out socket,
      preferably the one whose label names the endpoint's first socket, as
      ``sync_output_to_chain`` wrote it) gets ``out_port``/``out_socket`` of that socket.

    Direct outs have no chain hop (the chain is input-side), so there is nothing to copy.
    """
    points = [dict(p) for p in attrs.get("points") or []]
    if not points:
        return None
    changed = False
    if kind == CHANNEL:
        ref = attrs.get("dsp_source")
        if isinstance(ref, dict) and ref.get("port_id"):
            hop = next(
                (
                    p
                    for p in sorted(points, key=lambda p: p.get("position") or 0, reverse=True)
                    if str(p.get("device_id")) == str(ref.get("device_id"))
                ),
                None,
            )
            if hop is not None and not hop.get("in_port"):
                hop.update(in_port=ref["port_id"], in_socket=_int(ref.get("socket")) or 1)
                changed = True
    elif kind == OUTPUT:
        from app.domains.audio import console

        ordered = sorted(points, key=lambda p: p.get("position") or 0)
        for endpoint in attrs.get("out_endpoints") or []:
            refs = endpoint.get("refs") or []
            if not refs:
                continue
            ref = refs[0]  # the endpoint's first socket names the hop (stereo: the L socket)
            socket = _int(ref.get("socket")) or 1
            free = [
                p
                for p in ordered
                if str(p.get("device_id")) == str(ref.get("device_id")) and not p.get("out_port")
            ]
            # The hop this endpoint made is the one whose label names it ("Out 9-10" for the
            # endpoint on 9): with two endpoints on one device, taking the first free hop gave
            # Out 11 to the "Out 9-10" hop. Then a hop the soft patch flagged, then any free one.
            # The root counts too: a chain that starts at the stagebox has its output there.
            hop = (
                next(
                    (p for p in free if console.parse_socket(p.get("patch_label")) == socket), None
                )
                or next((p for p in free if p.get("soft_patch")), None)
                or next(iter(free), None)
            )
            if hop is not None:
                hop.update(out_port=ref["port_id"], out_socket=socket)
                changed = True
    return {**attrs, "points": points} if changed else None


def conflict_issues(occupancy: Occupancy, edges: list[ConnectionEdge]) -> list[dict]:
    """Clashes already in the data (``/graph/validate`` reports them; nothing is dropped).

    A write never adds one (``guard``), so these come from data saved before #263 or by an older
    client: two sources on one input socket, or two drivers / cables on one output. The issues UI
    lists issues per edge, so each clash is reported on every edge that lands on that side of the
    socket (the derived chain edges and hand-made cables); one with no such edge (a direct out
    against a bus endpoint) is reported once, on the device.
    """
    issues: list[dict] = []
    seen: set[tuple] = set()
    for a, b in occupancy.clashes():
        message = (
            f"{occupancy.socket_text(a.key)} is used by both {a.owner.label} and {b.owner.label}"
        )
        device, port, socket = a.key
        side = "dst" if a.direction == "in" else "src"
        on_socket = [
            str(e.id)
            for e in edges
            if str(getattr(e, f"{side}_device_id")) == device
            and getattr(e, f"{side}_port") == port
            and (_int((e.attributes or {}).get(f"{side}_socket")) or 1) == socket
        ]
        for edge_id in on_socket or [None]:
            if (edge_id, message) in seen:
                continue
            seen.add((edge_id, message))
            issues.append(
                {
                    "code": "socket_conflict",
                    "message": message,
                    "edge_id": edge_id,
                    "device_id": device,
                }
            )
    return issues
