"""Allen & Heath dSnake: the chain from a console through its stageboxes, and what is wrong with it.

dSnake is a **point-to-point, daisy-chained** 48 kHz link over shielded Cat5e (EtherCon), not a
switched network. A console's dSNAKE/SLink port feeds one stagebox; that stagebox's EXPANDER port
can feed the next; a MONITOR port can feed a personal monitor system (ME). Because the boxes are
chained, each one's physical sockets ``1..N`` sit *after* the previous box's on the dSnake stream:
socket 3 of the second stagebox is dSnake channel ``first_box_inputs + 3``. This module resolves
that, and checks the topology against what the hardware allows.

Everything here is pure (no database): the routers pass in the job's devices and edges.

Port roles (``port["role"]``, optional, otherwise inferred by :func:`port_role`)::

    downlink  the side that offers a link downstream: a console's dSNAKE/SLink port, a stagebox's
              EXPANDER port. (The issue calls this the "expander / out" side.)
    uplink    the side that attaches a box to its parent: a stagebox's dSNAKE port, an ME's input.
              (The issue's "host / in" side.)
    monitor   a port that feeds a personal monitor system (a MONITOR port).

A cable joins an ``uplink`` (the child) to a ``downlink`` or ``monitor`` (the parent). In the graph
the existing convention is edge ``src`` = the child's uplink and ``dst`` = the parent's port (signal
flows from the stagebox to the console); :func:`orient` accepts either drawing direction.

Severities: ``error`` issues make the topology invalid (and block a new cable); ``warning`` issues
(capacity, cable length) are shown but never block, because a show can knowingly run near a limit.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

# Connectors / labels that mean "this port is a dSnake-family link".
FAMILY_CONNECTORS = frozenset({"dsnake", "slink"})
ROLES = ("uplink", "downlink", "monitor")

# Remote I/O a single dSnake link carries when the console does not say otherwise (the A&H spec: up
# to 40 remote inputs and 20 remote outputs), and the per-hop cable guideline.
DEFAULT_LIMIT_IN = 40
DEFAULT_LIMIT_OUT = 20
CABLE_WARN_METERS = 100.0
# A plausible upper bound for a typed cable length; anything above is a typo, not a long cable.
CABLE_MAX_METERS = 1000.0

# Network gear that is never a valid inline hop: dSnake is not Ethernet and must not be switched.
SWITCH_KINDS = frozenset({"network", "switch", "router", "network_switch"})
MIXER_KIND = "mixer"
STAGEBOX_KINDS = frozenset({"digital_stagebox", "analog_stagebox"})
NETWORK_CONNECTORS = frozenset({"dsnake", "dante", "aes50", "avb", "madi", "ethernet", "ethercon"})


def _get(obj: Any, key: str, default: Any = None) -> Any:
    """Read ``key`` from a mapping or an object (the routers pass both ORM rows and dicts)."""
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def device_kind(device: Any) -> str:
    """The device type, from ``kind`` or (when that is generic) ``attributes.device_type``."""
    kind = str(_get(device, "kind") or "")
    if not kind or kind == "other":
        kind = str((_get(device, "attributes") or {}).get("device_type") or kind)
    return kind


def is_mixer(device: Any) -> bool:
    return device_kind(device) == MIXER_KIND


def is_stagebox(device: Any) -> bool:
    return device_kind(device) in STAGEBOX_KINDS


def is_switch(device: Any) -> bool:
    return device_kind(device) in SWITCH_KINDS


def _ports(device: Any) -> list[Mapping[str, Any]]:
    return list(_get(device, "ports") or [])


def is_dsnake_port(port: Mapping[str, Any] | None) -> bool:
    """A dSnake-family port: connector ``dsnake``/``slink``, or one labelled that way."""
    if not port:
        return False
    connector = str(port.get("connector") or "").lower()
    label = str(port.get("label") or "").lower()
    return connector in FAMILY_CONNECTORS or "dsnake" in label or "slink" in label


def dsnake_ports(device: Any) -> list[Mapping[str, Any]]:
    return [p for p in _ports(device) if is_dsnake_port(p)]


def find_port(device: Any, port_id: str) -> Mapping[str, Any] | None:
    return next((p for p in _ports(device) if p.get("id") == port_id), None)


def port_role(device: Any, port: Mapping[str, Any]) -> str:
    """The port's role: the stored ``role`` when valid, otherwise inferred.

    Inference exists so devices created before roles did (and Stockwire imports, which carry no
    role) work without being edited. It follows the graph's existing cabling convention (signal
    flows from the box to the console, so the box's end is an ``out`` port and the parent's end an
    ``in`` port): a "monitor" label is a monitor port; a console's dSnake port is a downlink; on a
    box an ``out`` port is the uplink and an ``in`` port is the side that accepts a box behind it.
    A single ``both`` port is the uplink, and a second one the downlink, in port order. A port
    *label* such as "dSnake Expander" is deliberately not a role: on a box it names which console
    interface its uplink is cabled to.
    """
    stored = port.get("role")
    if stored in ROLES:
        return str(stored)
    if "monitor" in str(port.get("label") or port.get("id") or "").lower():
        return "monitor"
    if is_mixer(device):
        return "downlink"
    direction = port.get("direction")
    if direction == "out":
        return "uplink"
    if direction == "in":
        return "downlink"
    first = next(iter(dsnake_ports(device)), None)
    return "uplink" if first is port or first == port else "downlink"


def _is_own_socket_port(port: Mapping[str, Any]) -> bool:
    """A real socket row: not the link itself (network connector) and not a power port."""
    connector = str(port.get("connector") or "").lower()
    return connector not in NETWORK_CONNECTORS and port.get("signal") != "power"


def has_own_sockets(device: Any) -> bool:
    """True when the device has audio sockets of its own (XLR rows etc.), apart from its links."""
    return any(_is_own_socket_port(p) for p in _ports(device))


def io_counts(device: Any) -> tuple[int, int]:
    """``(inputs, outputs)``: the physical sockets a box adds to the dSnake stream.

    Counted from its non-network audio ports (a network port is the link, not a socket); a port with
    no channel count is one socket. ``both`` ports count on each side.
    """
    inputs = outputs = 0
    for port in _ports(device):
        if not _is_own_socket_port(port):
            continue
        count = int(port.get("channels") or 1)
        direction = port.get("direction")
        if direction in ("in", "both"):
            inputs += count
        if direction in ("out", "both"):
            outputs += count
    if inputs or outputs:
        return inputs, outputs
    # No sockets of its own: a box defined only by its dSnake channel counts (its uplink link says
    # how many inputs and outputs it has), so those are what it adds to the stream.
    for port in _ports(device):
        if not is_dsnake_port(port) or port.get("role") != "uplink":
            continue
        count = int(port.get("channels") or 0)
        if port.get("direction") == "in":
            inputs += count
        elif port.get("direction") == "out":
            outputs += count
    return inputs, outputs


def _channel_range(offset: int, count: int) -> dict[str, int] | None:
    """``{"from": 25, "to": 32}`` (1-based, inclusive) for a box's slice of the stream, or None."""
    if count <= 0:
        return None
    return {"from": offset + 1, "to": offset + count}


@dataclass(frozen=True)
class Link:
    """One cable, oriented parent -> child."""

    edge_id: str
    parent_id: str
    parent_port: str
    child_id: str
    child_port: str
    length_m: float | None
    label: str


@dataclass
class Hop:
    """One box in a chain with its slice of the dSnake stream."""

    device_id: str
    name: str
    kind: str
    uplink_port: str
    parent_id: str
    parent_port: str
    edge_id: str
    depth: int
    inputs: int
    outputs: int
    in_offset: int
    out_offset: int
    length_m: float | None = None
    cable_label: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "name": self.name,
            "kind": self.kind,
            "uplink_port": self.uplink_port,
            "parent_id": self.parent_id,
            "parent_port": self.parent_port,
            "edge_id": self.edge_id,
            "depth": self.depth,
            "inputs": self.inputs,
            "outputs": self.outputs,
            "in_offset": self.in_offset,
            "out_offset": self.out_offset,
            "in_range": _channel_range(self.in_offset, self.inputs),
            "out_range": _channel_range(self.out_offset, self.outputs),
            "length_m": self.length_m,
            "cable_label": self.cable_label,
        }


@dataclass
class Monitor:
    """A personal monitor system (ME) on a MONITOR port: an endpoint that adds no sockets."""

    device_id: str
    name: str
    parent_id: str
    parent_port: str
    edge_id: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "name": self.name,
            "parent_id": self.parent_id,
            "parent_port": self.parent_port,
            "edge_id": self.edge_id,
        }


@dataclass
class Chain:
    """Everything reachable from one console dSnake/SLink port, in chain order."""

    root_id: str
    root_name: str
    root_port: str
    root_label: str
    hops: list[Hop] = field(default_factory=list)
    monitors: list[Monitor] = field(default_factory=list)

    @property
    def total_in(self) -> int:
        return sum(h.inputs for h in self.hops)

    @property
    def total_out(self) -> int:
        return sum(h.outputs for h in self.hops)

    def as_dict(self) -> dict[str, Any]:
        return {
            "root_id": self.root_id,
            "root_name": self.root_name,
            "root_port": self.root_port,
            "root_label": self.root_label,
            "total_in": self.total_in,
            "total_out": self.total_out,
            "hops": [h.as_dict() for h in self.hops],
            "monitors": [m.as_dict() for m in self.monitors],
        }


@dataclass(frozen=True)
class DsnakeIssue:
    code: str
    severity: str  # "error" | "warning"
    message: str
    edge_id: str | None = None
    device_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "edge_id": self.edge_id,
            "device_id": self.device_id,
        }


def _length(edge: Any) -> float | None:
    """Cable length in metres from ``attributes.length_m``; ``None`` if unset or not a number."""
    raw = (_get(edge, "attributes") or {}).get("length_m")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return float(raw)


def orient(edge: Any, devices: Mapping[str, Any]) -> tuple[Link | None, DsnakeIssue | None]:
    """Turn a cable between two dSnake ports into a parent -> child :class:`Link`.

    The child is the box being attached (its ``uplink``); the parent offers the link (a console
    port, a box's expander port, a monitor port). Which end is which comes from, in order:

    1. both ports carry an explicit ``role``: they must pair as uplink -> downlink/monitor, either
       drawing direction (otherwise ``dsnake_role_mismatch``);
    2. otherwise the existing convention: a console is always the parent, else the edge's ``src`` is
       the child and ``dst`` the parent.

    Returns ``(None, issue)`` for an impossible pairing and ``(None, None)`` when the edge is not a
    dSnake cable at all.
    """
    src_id, dst_id = str(_get(edge, "src_device_id")), str(_get(edge, "dst_device_id"))
    src, dst = devices.get(src_id), devices.get(dst_id)
    if src is None or dst is None:
        return None, None
    sport = find_port(src, _get(edge, "src_port"))
    dport = find_port(dst, _get(edge, "dst_port"))
    if sport is None or dport is None:
        return None, None  # a missing port is the generic validator's error, not ours
    if not (is_dsnake_port(sport) or is_dsnake_port(dport)):
        return None, None
    edge_id = str(_get(edge, "id")) if _get(edge, "id") else None

    def mismatch(why: str) -> tuple[None, DsnakeIssue]:
        return None, DsnakeIssue(
            "dsnake_role_mismatch",
            "error",
            f"{_get(src, 'name')}:{sport.get('id')} cannot be cabled to "
            f"{_get(dst, 'name')}:{dport.get('id')}: {why}",
            edge_id,
        )

    if sport.get("role") in ROLES and dport.get("role") in ROLES:
        srole, drole = sport["role"], dport["role"]
        if srole == "uplink" and drole in ("downlink", "monitor"):
            src_is_child = True
        elif drole == "uplink" and srole in ("downlink", "monitor"):
            src_is_child = False
        else:
            return mismatch(
                f"a dSnake cable joins a box's uplink to a parent's expander or monitor port, "
                f"not {srole} to {drole}"
            )
    elif is_mixer(src) and is_mixer(dst):
        return mismatch("two consoles cannot be chained over dSnake")
    else:
        src_is_child = not is_mixer(src)
    child, cport, parent, pport = (
        (src_id, sport, dst_id, dport) if src_is_child else (dst_id, dport, src_id, sport)
    )
    return (
        Link(
            edge_id=edge_id or "",
            parent_id=parent,
            parent_port=str(pport.get("id")),
            child_id=child,
            child_port=str(cport.get("id")),
            length_m=_length(edge),
            label=str(_get(edge, "cable_label") or ""),
        ),
        None,
    )


def _links(
    edges: Iterable[Any], devices: Mapping[str, Any]
) -> tuple[list[Link], list[DsnakeIssue]]:
    links: list[Link] = []
    issues: list[DsnakeIssue] = []
    for edge in edges:
        link, issue = orient(edge, devices)
        if link is not None:
            links.append(link)
        if issue is not None:
            issues.append(issue)
    return links, issues


def resolve_chains(devices: Iterable[Any], edges: Iterable[Any]) -> list[Chain]:
    """Every chain, one per console dSnake downlink port that has a box cabled to it.

    Walks parent -> child in order, depth first: a box takes the next free slice of the stream
    (``in_offset`` / ``out_offset`` are the channels used by everything before it), then the boxes
    on *its* expander port continue from there. A box reached twice (a loop) is only entered once,
    so this always terminates; :func:`validate` reports the loop.
    """
    by_id = {str(_get(d, "id")): d for d in devices}
    links, _issues = _links(edges, by_id)
    by_parent_port: dict[tuple[str, str], list[Link]] = {}
    for link in links:
        by_parent_port.setdefault((link.parent_id, link.parent_port), []).append(link)
    # stable order: the order the cables were made (edge ids are uuids; keep input order instead)
    chains: list[Chain] = []
    for device in by_id.values():
        if not is_mixer(device):
            continue
        for port in dsnake_ports(device):
            attached = by_parent_port.get((str(_get(device, "id")), str(port.get("id"))))
            if not attached:
                continue
            chain = Chain(
                root_id=str(_get(device, "id")),
                root_name=str(_get(device, "name") or ""),
                root_port=str(port.get("id")),
                root_label=str(port.get("label") or ""),
            )
            cursor = {"in": 0, "out": 0}
            visited: set[str] = {chain.root_id}
            _walk(chain, attached, by_id, by_parent_port, cursor, visited, depth=1)
            chains.append(chain)
    return chains


def _walk(
    chain: Chain,
    attached: list[Link],
    by_id: Mapping[str, Any],
    by_parent_port: Mapping[tuple[str, str], list[Link]],
    cursor: dict[str, int],
    visited: set[str],
    depth: int,
) -> None:
    for link in attached:
        child = by_id.get(link.child_id)
        if child is None or link.child_id in visited:
            continue
        visited.add(link.child_id)
        parent_port = find_port(by_id.get(link.parent_id), link.parent_port)
        if parent_port is not None and port_role(by_id[link.parent_id], parent_port) == "monitor":
            # an ME: fed by a monitor port, adds no sockets to the stream
            chain.monitors.append(
                Monitor(
                    device_id=link.child_id,
                    name=str(_get(child, "name") or ""),
                    parent_id=link.parent_id,
                    parent_port=link.parent_port,
                    edge_id=link.edge_id,
                )
            )
            continue
        inputs, outputs = io_counts(child)
        chain.hops.append(
            Hop(
                device_id=link.child_id,
                name=str(_get(child, "name") or ""),
                kind=device_kind(child),
                uplink_port=link.child_port,
                parent_id=link.parent_id,
                parent_port=link.parent_port,
                edge_id=link.edge_id,
                depth=depth,
                inputs=inputs,
                outputs=outputs,
                in_offset=cursor["in"],
                out_offset=cursor["out"],
                length_m=link.length_m,
                cable_label=link.label,
            )
        )
        cursor["in"] += inputs
        cursor["out"] += outputs
        # then whatever hangs off this box's other dSnake ports (its expander), in port order; the
        # port this box is attached by is never its own downlink
        for port in _ports(child):
            if not is_dsnake_port(port) or str(port.get("id")) == link.child_port:
                continue
            nested = by_parent_port.get((link.child_id, str(port.get("id"))))
            if nested:
                _walk(chain, nested, by_id, by_parent_port, cursor, visited, depth + 1)


def dsnake_index(
    chains: Iterable[Chain], device_id: str, socket: int, direction: str
) -> dict[str, Any] | None:
    """Where ``socket`` of ``device_id`` lands on the dSnake stream.

    ``direction`` is ``"in"`` (a mic input of the box, heard by the console) or ``"out"`` (a return
    from the console). ``{"index": 29, "chain": "<console port>"}``, or ``None`` when the box is not
    in a resolved chain or the socket is past the box's own count.
    """
    for chain in chains:
        for hop in chain.hops:
            if hop.device_id != str(device_id):
                continue
            count, offset = (
                (hop.inputs, hop.in_offset) if direction == "in" else (hop.outputs, hop.out_offset)
            )
            if not 1 <= int(socket) <= count:
                return None
            return {"index": offset + int(socket), "chain_port": chain.root_port}
    return None


def limits_for(profile_expansion: Iterable[Any] | None) -> tuple[int, int, str]:
    """``(max_in, max_out, source)`` for a console's dSnake link.

    ``profile_expansion`` is the console profile's ``expansion_ports`` (objects or dicts with
    ``protocol`` / ``max_channels_in`` / ``max_channels_out``). A console that names a dSnake port
    keeps its own numbers (``"console"``); otherwise the A&H default of 40 in / 20 out applies
    (``"default"``), so the UI can say which limit it compared against.
    """
    for port in profile_expansion or []:
        if str(_get(port, "protocol") or "").lower() != "dsnake":
            continue
        max_in = int(_get(port, "max_channels_in") or 0)
        max_out = int(_get(port, "max_channels_out") or 0)
        if max_in or max_out:
            return (max_in or DEFAULT_LIMIT_IN, max_out or DEFAULT_LIMIT_OUT, "console")
    return DEFAULT_LIMIT_IN, DEFAULT_LIMIT_OUT, "default"


def _hop_limit(edge: Any, by_id: Mapping[str, Any]) -> float:
    """The longest cable allowed on this hop in metres.

    The stricter of the two ports' own ``max_cable_m`` (set from the catalog or typed), else the
    ~100 m dSnake-over-Cat5e guideline.
    """
    limits: list[float] = []
    for dev_key, port_key in (("src_device_id", "src_port"), ("dst_device_id", "dst_port")):
        device = by_id.get(str(_get(edge, dev_key)))
        port = find_port(device, _get(edge, port_key)) if device is not None else None
        cable = (port or {}).get("max_cable_m")
        if isinstance(cable, (int, float)) and not isinstance(cable, bool) and cable > 0:
            limits.append(float(cable))
    return min(limits) if limits else CABLE_WARN_METERS


def validate(
    devices: Iterable[Any],
    edges: Iterable[Any],
    limits: Mapping[str, tuple[int, int, str]] | None = None,
) -> list[DsnakeIssue]:
    """Check the whole dSnake topology.

    Errors: a cable between incompatible roles, a port with more than one cable (dSnake is
    point-to-point), a loop, a switch/router in the path, a box attached to a device that has no
    expander port to offer, and an unusable cable length. Warnings: a chain over the console's
    input/output limit, and a hop longer than 100 m. ``limits`` maps a console id to
    ``(max_in, max_out, source)`` (see :func:`limits_for`); missing ones use the default.
    """
    by_id = {str(_get(d, "id")): d for d in devices}
    edge_list = list(edges)
    issues: list[DsnakeIssue] = []
    links, role_issues = _links(edge_list, by_id)
    issues.extend(role_issues)

    # A dSnake cable never goes through a switch or router, and a stagebox with a dSnake port must
    # not be cabled to Ethernet gear: it is a direct link, not a network.
    for edge in edge_list:
        src = by_id.get(str(_get(edge, "src_device_id")))
        dst = by_id.get(str(_get(edge, "dst_device_id")))
        if src is None or dst is None:
            continue
        sport = find_port(src, _get(edge, "src_port"))
        dport = find_port(dst, _get(edge, "dst_port"))
        if (is_dsnake_port(sport) or is_dsnake_port(dport)) and (is_switch(src) or is_switch(dst)):
            switch = src if is_switch(src) else dst
            issues.append(
                DsnakeIssue(
                    "dsnake_inline_switch",
                    "error",
                    f"{_get(switch, 'name')} is a network switch/router: dSnake is a direct "
                    "point-to-point link and cannot go through one",
                    str(_get(edge, "id")) if _get(edge, "id") else None,
                    str(_get(switch, "id")),
                )
            )

    # point-to-point: one cable per dSnake port (both ends count)
    used: dict[tuple[str, str], list[str]] = {}
    for edge in edge_list:
        for dev_key, port_key in (("src_device_id", "src_port"), ("dst_device_id", "dst_port")):
            device = by_id.get(str(_get(edge, dev_key)))
            port = find_port(device, _get(edge, port_key)) if device is not None else None
            if is_dsnake_port(port):
                used.setdefault((str(_get(edge, dev_key)), str(_get(edge, port_key))), []).append(
                    str(_get(edge, "id") or "")
                )
    for (device_id, port_id), edge_ids in used.items():
        if len(edge_ids) > 1:
            device = by_id[device_id]
            issues.extend(
                DsnakeIssue(
                    "dsnake_port_in_use",
                    "error",
                    f"{_get(device, 'name')}:{port_id} has {len(edge_ids)} cables: a dSnake port "
                    "is point-to-point and takes exactly one",
                    edge_id or None,
                    device_id,
                )
                for edge_id in edge_ids
            )

    # a box can only hang off a port that offers a link: a port declared an uplink is the box's own
    # way up, not an expander, so nothing can be chained behind it
    for link in links:
        parent = by_id[link.parent_id]
        port = find_port(parent, link.parent_port)
        if port is not None and port.get("role") == "uplink":
            issues.append(
                DsnakeIssue(
                    "dsnake_no_expander",
                    "error",
                    f"{_get(parent, 'name')}:{link.parent_port} is an uplink, not an expander "
                    f"port, so {_get(by_id[link.child_id], 'name')} cannot be chained behind it",
                    link.edge_id or None,
                    link.parent_id,
                )
            )

    # loops: a cycle anywhere in the parent -> child graph (a box with two cables upward counts)
    children: dict[str, list[str]] = {}
    for link in links:
        children.setdefault(link.parent_id, []).append(link.child_id)
    state: dict[str, int] = {}  # 1 = on the current path, 2 = finished
    in_loop: list[str] = []

    def visit(node: str) -> None:
        state[node] = 1
        for nxt in children.get(node, []):
            if state.get(nxt) == 1:
                if nxt not in in_loop:
                    in_loop.append(nxt)
            elif nxt not in state:
                visit(nxt)
        state[node] = 2

    for node in list(children):
        if node not in state:
            visit(node)
    for node in in_loop:
        issues.append(
            DsnakeIssue(
                "dsnake_loop",
                "error",
                f"{_get(by_id[node], 'name')} is part of a dSnake loop",
                None,
                node,
            )
        )

    # cable lengths: typed values must be sane (error), long hops are only a warning
    for edge in edge_list:
        raw = (_get(edge, "attributes") or {}).get("length_m")
        if raw is None:
            continue
        edge_id = str(_get(edge, "id")) if _get(edge, "id") else None
        if (
            isinstance(raw, bool)
            or not isinstance(raw, (int, float))
            or not 0 <= raw <= CABLE_MAX_METERS
        ):
            issues.append(
                DsnakeIssue(
                    "dsnake_bad_length",
                    "error",
                    f"A cable length must be a number of metres between 0 and {CABLE_MAX_METERS:g}",
                    edge_id,
                )
            )
        elif raw > _hop_limit(edge, by_id):
            link = next((lk for lk in links if lk.edge_id == edge_id), None)
            whose = f"The cable to {_get(by_id[link.child_id], 'name')}" if link else "This cable"
            issues.append(
                DsnakeIssue(
                    "dsnake_cable_length",
                    "warning",
                    f"{whose} is {raw:g} m; the limit for this hop is "
                    f"{_hop_limit(edge, by_id):g} m",
                    edge_id,
                    link.child_id if link else None,
                )
            )

    # capacity per chain, against the console's own limit or the default
    for chain in resolve_chains(by_id.values(), edge_list):
        max_in, max_out, source = (limits or {}).get(
            chain.root_id, (DEFAULT_LIMIT_IN, DEFAULT_LIMIT_OUT, "default")
        )
        origin = "the console's limit" if source == "console" else "the default dSnake limit"
        if chain.total_in > max_in:
            issues.append(
                DsnakeIssue(
                    "dsnake_capacity_in",
                    "warning",
                    f"{chain.root_name}:{chain.root_port} chain carries {chain.total_in} inputs; "
                    f"{origin} is {max_in}",
                    None,
                    chain.root_id,
                )
            )
        if chain.total_out > max_out:
            issues.append(
                DsnakeIssue(
                    "dsnake_capacity_out",
                    "warning",
                    f"{chain.root_name}:{chain.root_port} chain carries {chain.total_out} outputs; "
                    f"{origin} is {max_out}",
                    None,
                    chain.root_id,
                )
            )
    return issues


def new_edge_issues(
    devices: Iterable[Any],
    existing_edges: Iterable[Any],
    candidate: Mapping[str, Any],
    limits: Mapping[str, tuple[int, int, str]] | None = None,
) -> list[DsnakeIssue]:
    """What adding ``candidate`` would newly break (errors and warnings) for a cable to be saved.

    Compares the topology with and without the cable, so a problem that already existed is not
    blamed on the new cable. Issues about the candidate are returned with ``edge_id`` ``"new"``.
    """
    devices = list(devices)
    existing = list(existing_edges)
    before = {
        (i.code, i.edge_id, i.device_id, i.message) for i in validate(devices, existing, limits)
    }
    marked = {**candidate, "id": "new"}
    after = validate(devices, [*existing, marked], limits)
    return [i for i in after if (i.code, i.edge_id, i.device_id, i.message) not in before]


def annotate_sockets(sockets: Iterable[dict[str, Any]], chains: Iterable[Chain]) -> None:
    """Add ``dsnake_index`` / ``dsnake_chain`` to each soft-patch socket of a box in a chain.

    ``sockets`` are the dicts from ``console.audio_sockets``: ``direction`` ``in`` is a mic input of
    the box, ``out`` a return. A network port is never a socket, so only real sockets get a number.
    The soft patch shows it ("In 5 = dSnake 29") so the engineer can match it to the console's own
    dSnake numbering.
    """
    chain_list = list(chains)
    for socket in sockets:
        found = dsnake_index(
            chain_list,
            str(socket.get("device_id")),
            int(socket.get("socket") or 0),
            "out" if socket.get("direction") == "out" else "in",
        )
        if found is not None:
            socket["dsnake_index"] = found["index"]
            socket["dsnake_chain"] = found["chain_port"]
