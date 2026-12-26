"""What the label editor can show: the job, its devices, its channels and its cables.

The editor (``EcLabelEditor`` in @sj-tech-sweden/ui) and the printing
(@sj-tech-sweden/label-printing) run in the browser. The server only gives the data, as
plain texts that a design names in braces (``{from.device}``).
The labels of the simple dialog are still drawn in ``labels.py``.

Cables come from the graph's edges, so both ends are known whatever the signal: the derived patch
edges, the power and DMX runs, and the cables drawn by hand. An edge that isn't a cable is left out:

- a ``link`` edge (a plot element that stands for gear) and a radio path (transmitter to receiver);
- the last step of a channel, into its strip in the console, and the first step of an output, from
  the console to its bus: both are inside the desk.

An edge from something that isn't gear still starts a cable when its other end is gear: a channel
without a microphone of its own ("Ch 3 Kick"), or a bus, which starts at its console.

Several edges can be one cable. Every channel through a digital snake is an edge of its own between
the same two ports without a socket, so edges with the same two ends are one label that names them
all.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domains.audio.models import ProductionJob
from app.domains.graph import devices_native, patching
from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.reports import console_context
from app.domains.reports.labels import Box


@dataclass
class End:
    device: str
    port: str = ""
    socket: int | None = None

    @property
    def text(self) -> str:
        """ "AR2412 · Inputs 3" """
        where = " ".join(str(part) for part in (self.port, self.socket) if part)
        return " · ".join(part for part in (self.device, where) if part)


@dataclass
class Cable:
    id: str
    signal: str
    source: End
    target: End
    connector: str = ""
    phase: str = ""
    length_m: float | None = None
    notes: str = ""
    names: list[str] = field(default_factory=list)  # the cable labels typed by hand
    carries: list[str] = field(default_factory=list)  # "Ch 3 Kick"


def _add(texts: list[str], text: str | None) -> None:
    if text and text not in texts:
        texts.append(text)


def _console_of(bus: GraphDevice, nodes: dict[str, GraphDevice]) -> GraphDevice | None:
    points = sorted(
        (bus.attributes or {}).get("points") or [], key=lambda point: point.get("position") or 0
    )
    return nodes.get(str(points[0].get("device_id"))) if points else None


def _end(node: GraphDevice, port_id: str, socket, nodes: dict[str, GraphDevice]) -> End:
    if node.kind == "channel":
        return End(patching.channel_label(node))
    if node.kind == "output":
        console = _console_of(node, nodes)
        return End(console.name or "", node.name or "") if console else End(node.name or "")
    if node.kind in devices_native.NON_GEAR_KINDS:
        return End(node.name or "")
    port = patching._port(node, port_id)
    number = patching._int(socket)
    # A port with one socket needs no number.
    if port and int(port.get("channels") or 1) == 1:
        number = None
    return End(node.name or "", patching.port_label(port, port_id) if port else "", number)


def cables(occupancy: patching.Occupancy, edges: list[ConnectionEdge]) -> list[Cable]:
    """The cables of a job, by signal and then by where they start."""
    nodes = occupancy.nodes
    found: dict[tuple, Cable] = {}
    for edge in edges:
        attrs = edge.attributes or {}
        src, dst = nodes.get(str(edge.src_device_id)), nodes.get(str(edge.dst_device_id))
        if src is None or dst is None or edge.signal == "link" or attrs.get("wireless_tx"):
            continue
        if dst.kind in ("channel", "output") or not (
            patching._is_gear(src) or patching._is_gear(dst)
        ):
            continue
        sockets = (patching._int(attrs.get("src_socket")), patching._int(attrs.get("dst_socket")))
        key = (src.id, edge.src_port, sockets[0], dst.id, edge.dst_port, sockets[1])
        cable = found.get(key)
        if cable is None:
            port = patching._port(dst, edge.dst_port) or patching._port(src, edge.src_port) or {}
            cable = found[key] = Cable(
                id=str(edge.id),
                signal=edge.signal,
                source=_end(src, edge.src_port, sockets[0], nodes),
                target=_end(dst, edge.dst_port, sockets[1], nodes),
                connector=str(attrs.get("connector") or port.get("connector") or "").upper(),
                phase=edge.phase or "",
                length_m=attrs.get("length_m"),
                notes=edge.notes or "",
            )
        _add(cable.names, edge.cable_label)
        _add(cable.names, attrs.get("patch_label"))
        owner = nodes.get(str(attrs.get("channel_id") or attrs.get("output_id") or ""))
        if owner is not None:
            _add(cable.carries, patching.channel_label(owner))
        for device, port_id, socket in (
            (src, edge.src_port, sockets[0]),
            (dst, edge.dst_port, sockets[1]),
        ):
            for occupant in occupancy.at((str(device.id), str(port_id), socket or 1)):
                if occupant.owner.kind != "cable":
                    _add(cable.carries, occupant.owner.label)
    return sorted(
        found.values(), key=lambda c: (c.signal, c.source.text.lower(), c.target.text.lower(), c.id)
    )


def _end_item(end: End) -> dict:
    return {"text": end.text, "device": end.device, "port": end.port, "socket": end.socket}


def cable_item(cable: Cable) -> dict:
    return {
        "id": cable.id,
        "signal": cable.signal,
        "name": " / ".join(cable.names),
        "carries": " / ".join(cable.carries),
        "connector": cable.connector,
        "phase": cable.phase,
        "length_m": cable.length_m,
        "notes": cable.notes,
        "from": _end_item(cable.source),
        "to": _end_item(cable.target),
    }


def _first(attrs: dict, *keys: str) -> str:
    return next((str(attrs[key]) for key in keys if attrs.get(key) not in (None, "")), "")


def _size(device: GraphDevice, attrs: dict) -> str:
    """Width, depth and height in cm: "48 × 25 × 14 cm" """
    sides = [attrs.get("width_cm"), attrs.get("depth_cm"), device.size_z_cm]
    return " × ".join(f"{side:g}" for side in sides) + " cm" if all(sides) else ""


def _details(device: GraphDevice, nodes: dict[str, GraphDevice]) -> dict:
    """What a device's own settings say about it: the asset, network, light, load and power."""
    attrs = device.attributes or {}
    shure = attrs.get("shure") if isinstance(attrs.get("shure"), dict) else {}
    universe, address = (patching._int(attrs.get(key)) for key in ("universe", "dmx_address"))
    point = nodes.get(str(attrs.get("rigging_point_id")))
    power = nodes.get(str(attrs.get("power_node_id")))
    return {
        "type": _first(attrs, "device_type") or device.kind,
        "size": _size(device, attrs),
        "weight_kg": attrs.get("weight_kg"),
        "power_w": attrs.get("power_w"),
        "asset": {
            "tag": _first(attrs, "stockwire_asset_tag", "stockwire_asset_code"),
            "serial": _first(attrs, "stockwire_asset_serial", "serial"),
            "barcode": _first(attrs, "stockwire_asset_barcode"),
        },
        "network": {
            "ip": _first(attrs, "network_ip", "ip") or str(shure.get("ip") or ""),
            "subnet": _first(attrs, "network_subnet", "subnet"),
            "mac": _first(attrs, "mac"),
        },
        "light": {
            "patch": f"{universe}.{address:03d}" if universe and address else "",
            "universe": universe,
            "address": address,
            "type": _first(attrs, "fixture_type"),
            "mode": _first(attrs, "channel_mode"),
            "footprint": attrs.get("footprint"),
            "purpose": _first(attrs, "purpose"),
            "gel": _first(attrs, "gel"),
            "location": _first(attrs, "location"),
        },
        "rigging": {
            "point": (point.name or "") if point else "",
            "trim_cm": (point.attributes or {}).get("trim_height_cm") if point else None,
        },
        "power": {
            "from": (power.name or "") if power else "",
            "connector": _first(attrs, "power_connector"),
        },
    }


def device_items(devices: list[GraphDevice], boxes: list[Box]) -> list[dict]:
    """Every piece of gear, by name, with its audio sockets and what is on them."""
    by_id = {box.id: box for box in boxes}
    nodes = {str(device.id): device for device in devices}
    items = []
    for device in devices:
        if not patching._is_gear(device):
            continue
        box = by_id.get(str(device.id))
        case = next((d for d in devices if d.id == device.case_parent_id), None)
        items.append(
            {
                "id": str(device.id),
                "name": device.name or "",
                **_details(device, nodes),
                "product": device.stockwire_product_name or "",
                "case": (case.name or "") if case else "",
                "notes": device.notes or "",
                "inside": [
                    {"name": d.name or "", "product": d.stockwire_product_name or ""}
                    for d in sorted(devices, key=lambda d: (d.name or "").lower())
                    if d.case_parent_id == device.id
                ],
                "sockets": [
                    {"number": cell.socket, "port": strip.label, "channel": cell.text}
                    for strip in (box.strips if box else [])
                    for cell in strip.cells
                ],
            }
        )
    return sorted(items, key=lambda item: (item["name"].lower(), item["id"]))


def _strip(node: GraphDevice, console_name: str) -> dict:
    attrs = node.attributes or {}
    own = {"id": str(node.id), "name": node.name or "", "notes": node.notes or ""}
    return (
        own
        | {"list": console_name}
        | {
            key: _first(attrs, key)
            for key in (
                "instrument_group",
                "input_type",
                "performer_name",
                "wireless_pack",
                "wireless_frequency_mhz",
                "wireless_group",
                "wireless_channel",
                "mode",
                "role",
            )
        }
    )


def channel_items(devices: list[GraphDevice]) -> list[dict]:
    """The channels of every list by number, with their microphone, stand and way to the console,
    and then its outputs with the sockets that they leave from."""
    nodes = {str(device.id): device for device in devices}
    items = []
    for list_node in console_context._lists(devices):
        name = list_node.name or ""
        channels = console_context._members(devices, "channel", list_node)
        for node in sorted(channels, key=lambda n: (console_context._number(n), str(n.id))):
            attrs = node.attributes or {}
            number = console_context._number(node)
            source = nodes.get(str(attrs.get("source_device_id") or ""))
            receiver = nodes.get(str(attrs.get("receiver_id") or ""))
            leg = {"primary": "L", "secondary": "R"}.get(attrs.get("stereo_link_role") or "", "")
            items.append(
                _strip(node, name)
                | {
                    "kind": "channel",
                    "number": number,
                    "text": patching.channel_label(node),
                    "mic": _first(attrs, "device") or (source.name if source else "") or "",
                    "stand": _first(attrs, "stand_product_name", "stand_type"),
                    "phantom": "48V" if attrs.get("phantom_power") else "",
                    "side": leg,
                    "receiver": (receiver.name if receiver else "") or "",
                    "socket": console_context._socket_label(attrs.get("dsp_source"), nodes, "In"),
                    "path": console_context._signal_path(node, nodes, number, str(number)),
                }
            )
        outputs = console_context._members(devices, "output", list_node)
        for index, node in enumerate(sorted(outputs, key=lambda n: (n.position, str(n.id))), 1):
            ends = (node.attributes or {}).get("out_endpoints") or []
            items.append(
                _strip(node, name)
                | {
                    "kind": "output",
                    "number": index,
                    "text": node.name or "",
                    "socket": ", ".join(console_context._endpoint_text(e, nodes) for e in ends),
                }
            )
    return items


def job_item(job: ProductionJob) -> dict:
    """The job's details. The dates are for the browser to write in the user's language."""

    def day(value) -> str | None:
        return value.isoformat() if value else None

    return {
        "title": job.title or "",
        "venue": job.venue_name or "",
        "place": job.location_in_venue or "",
        "customer": job.company_name or "",
        "contact": job.contact_name or "",
        "notes": job.notes or "",
        "status": job.stockwire_status or "",
        "event_date": day(job.event_date),
        "start_date": day(job.start_date),
        "end_date": day(job.end_date),
    }
