"""Report contexts built from the unified graph.

Same rows as the legacy ``_channel_list_context`` / ``_patch_sheet_context`` in
``registry.py`` (which read the audio tables), so a report can switch data source.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.wwb import wireless_frequency_summary
from app.domains.graph import plot_native
from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.graph.patching import hop_in, hop_label, hop_out
from app.domains.graph.readers import channel_view


def _performer_names(devices: list[Any], edges: list[Any]) -> dict[str, str]:
    """Channel node id -> label of the performer element linked to it."""
    labels = {
        str(d.id): (d.attributes or {}).get("label")
        for d in devices
        if d.kind == "plot_element" and (d.attributes or {}).get("element_type") == "performer"
    }
    names: dict[str, str] = {}
    for edge in sorted(edges, key=lambda e: str(e.id)):
        label = labels.get(str(edge.src_device_id))
        if edge.signal == "link" and (edge.attributes or {}).get("role") == "channel" and label:
            names[str(edge.dst_device_id)] = label
    return names


def _lists(devices: list[Any]) -> list[Any]:
    return sorted((d for d in devices if d.kind == "channel_list"), key=lambda d: d.position)


def _in_list(devices: list[Any], kind: str, list_id: Any) -> list[Any]:
    return [
        d for d in devices if d.kind == kind and (d.attributes or {}).get("list_id") == str(list_id)
    ]


def channel_rows(devices: list[Any], edges: list[Any]) -> list[dict]:
    performers = _performer_names(devices, edges)
    rows = []
    for channel_list in _lists(devices):
        nodes = sorted(
            _in_list(devices, "channel", channel_list.id),
            key=lambda d: channel_view(d).channel_number,
        )
        for node in nodes:
            channel = channel_view(node)
            performer = performers.get(str(node.id)) or channel.performer_name or ""
            rows.append(
                {
                    "channel_number": channel.channel_number,
                    "source_label": channel.source_label,
                    "device": channel.device or "",
                    "input_details": " · ".join(
                        v
                        for v in (
                            channel.input_type or "",
                            channel.instrument_group or "",
                            channel.stand_type or "",
                        )
                        if v
                    ),
                    "performer_name": performer,
                    "wireless_pack": channel.wireless_pack or "",
                    "wireless_frequency_mhz": channel.wireless_frequency_mhz,
                    "wireless_group": channel.wireless_group or "",
                    "wireless_channel": channel.wireless_channel or "",
                    "wireless_details": " · ".join(
                        v
                        for v in (
                            performer,
                            channel.wireless_pack or "",
                            wireless_frequency_summary(
                                channel.wireless_frequency_mhz,
                                channel.wireless_group,
                                channel.wireless_channel,
                            ),
                        )
                        if v
                    ),
                    "phantom_power": channel.phantom_power,
                    "notes": channel.notes,
                    "list_name": channel_list.name,
                }
            )
    return rows


def _chain_points(node: Any, edges: list[Any], by_id: dict[str, Any] | None = None) -> list[dict]:
    """Patch points of one chain (an input channel or an output bus), in order.

    The node's own ``points`` are the source of truth (#263) and carry the exact hop sockets
    (``in_socket`` / ``out_socket``), which the derived edges' attributes do not. Points on a
    device that is not in the job are skipped, as the edges never drew them. A node without
    ``points`` (older data) falls back to reading its chain edges.
    """
    stored = (node.attributes or {}).get("points")
    if isinstance(stored, list) and by_id is not None:
        return sorted(
            (
                {**p, "device_id": str(p.get("device_id"))}
                for p in stored
                if str(p.get("device_id")) in by_id
            ),
            key=lambda p: p.get("position") or 0,
        )
    points = []
    for edge in edges:
        attrs = edge.attributes or {}
        if attrs.get("chain") != str(node.id):
            continue
        if "first_point" in attrs:
            points.append({**attrs["first_point"], "device_id": str(edge.src_device_id)})
        elif node.kind == "channel" and edge.src_device_id != node.id:
            points.append({**attrs, "device_id": str(edge.src_device_id)})
        elif edge.dst_device_id != node.id:
            points.append({**attrs, "device_id": str(edge.dst_device_id)})
    return sorted(points, key=lambda p: p.get("position") or 0)


def patch_sheets(devices: list[Any], edges: list[Any]) -> list[dict]:
    performers = _performer_names(devices, edges)
    by_id = {str(d.id): d for d in devices}
    names = {key: d.name for key, d in by_id.items()}
    sheets: dict[str, dict] = {}

    # The "From → to" column is the cable into each hop, in signal order (#263, section 8): a cable
    # runs from an Out to an In. The soft patch is a separate step (the stage patch / soft patch
    # lists show it), so the soft-patched socket is where an input's path ends: it counts as the
    # console, even when the stagebox then reaches the desk over dSnake, Dante or another
    # protocol. An output's path starts at its soft-patched output socket in the same way.
    def at(point: dict | None, socket_text: str) -> str:
        if point is None:
            return ""
        return " ".join(v for v in (names.get(point["device_id"], ""), socket_text) if v)

    def input_path(points: list[dict], index: int, source: str) -> str:
        """``"SM58 → AR2412 In 4"``; a later hop starts at the previous one's Out."""
        point = points[index]
        prev = points[index - 1] if index else None
        start = at(prev, hop_out(prev)) if prev else source
        return " → ".join(v for v in (start, at(point, hop_in(point))) if v)

    def output_path(points: list[dict], index: int, bus_name: str) -> str:
        """``"Mix 1 → AR2412 Out 3"`` at the soft-patched start, then ``"AR2412 Out 3 → Amp In A"``.

        A step follows its ``parent_id`` (a branching bus), else the step before it, as the graph
        sync does. The first step is where the bus leaves the console: with no exact out socket
        (older data) its label ("Desk Aux 1") names that end.
        """
        point = points[index]
        by_point = {p.get("point_id"): p for p in points}
        prev = by_point.get(point.get("parent_id")) or (points[index - 1] if index else None)
        if prev is None:
            return " → ".join(
                v for v in (bus_name, at(point, hop_out(point) or hop_in(point))) if v
            )
        root = prev is points[0]
        start = at(prev, hop_out(prev) or (hop_in(prev) if root else ""))
        return " → ".join(v for v in (start, at(point, hop_in(point))) if v)

    def source_name(node: Any, channel: Any) -> str:
        """The microphone / source the input path starts at: the linked gear, else the typed one."""
        source = by_id.get(str((node.attributes or {}).get("source_device_id") or ""))
        return source.name if source is not None else (channel.device or "")

    def up_to_soft_patch(node: Any, points: list[dict]) -> list[dict]:
        """An input chain up to its soft-patched hop: anything after it is the console link."""
        ref = (node.attributes or {}).get("dsp_source") or {}
        soft = [i for i, p in enumerate(points) if p["device_id"] == str(ref.get("device_id"))]
        return points[: soft[-1] + 1] if soft else points

    def public_id(graph_id: str) -> str:
        """Sheets are selected by the legacy device id, so keep it when there is one."""
        ref = getattr(by_id.get(graph_id), "legacy_ref", None) or ""
        table, _, legacy_id = ref.partition(":")
        return legacy_id if table == "device" and legacy_id else graph_id

    def add_row(point: dict, row: dict) -> None:
        key = point["device_id"]
        sheet = sheets.setdefault(
            key,
            {
                "id": public_id(key),
                "name": names.get(key) or key,
                "type": point.get("point_type") or "mixer",
                "rows": [],
            },
        )
        sheet["rows"].append(row)

    for channel_list in _lists(devices):
        for node in sorted(
            _in_list(devices, "channel", channel_list.id),
            key=lambda d: channel_view(d).channel_number,
        ):
            channel = channel_view(node)
            points = up_to_soft_patch(node, _chain_points(node, edges, by_id))
            source = source_name(node, channel)
            for index, point in enumerate(points):
                add_row(
                    point,
                    {
                        "direction": "In",
                        "channel_number": channel.channel_number,
                        "source_label": channel.source_label,
                        "instrument_group": channel.instrument_group,
                        "device": channel.device or "",
                        "stand_type": channel.stand_type,
                        "performer_name": performers.get(str(node.id))
                        or channel.performer_name
                        or "",
                        "wireless_pack": channel.wireless_pack or "",
                        "wireless_frequency_mhz": channel.wireless_frequency_mhz,
                        "wireless_group": channel.wireless_group or "",
                        "wireless_channel": channel.wireless_channel or "",
                        "phantom_power": channel.phantom_power,
                        "patch_assignment": input_path(points, index, source),
                        "patch_label": hop_label(point),
                        "connector": point.get("connector") or "",
                        "notes": " · ".join(
                            v for v in (channel.notes, point.get("notes") or "") if v
                        ),
                    },
                )
        for bus in sorted(_in_list(devices, "output", channel_list.id), key=lambda d: d.position):
            points = _chain_points(bus, edges, by_id)
            for index, point in enumerate(points):
                add_row(
                    point,
                    {
                        "direction": "Out",
                        "channel_number": "OUT",
                        "source_label": bus.name,
                        "instrument_group": "",
                        "device": "",
                        "stand_type": "",
                        "performer_name": "",
                        "wireless_pack": "",
                        "wireless_frequency_mhz": None,
                        "wireless_group": "",
                        "wireless_channel": "",
                        "phantom_power": False,
                        "bus_connector": point.get("bus_connector") or "",
                        "patch_assignment": output_path(points, index, bus.name),
                        "patch_label": hop_label(point),
                        "connector": point.get("connector") or "",
                        "notes": " · ".join(
                            v for v in (bus.notes or "", point.get("notes") or "") if v
                        ),
                    },
                )
    return [
        {**sheet, "rows": sorted(sheet["rows"], key=lambda row: row["direction"] != "In")}
        for sheet in sorted(sheets.values(), key=lambda value: value["name"].lower())
    ]


async def load_graph(
    db: AsyncSession, context
) -> tuple[list[GraphDevice], list[ConnectionEdge], list]:
    """The graph rows a report reads, scoped to a job or a venue (see ``reports.context``)."""
    devices = (await db.scalars(select(GraphDevice).where(context.filter(GraphDevice)))).all()
    edges = (await db.scalars(select(ConnectionEdge).where(context.filter(ConnectionEdge)))).all()
    elements = await plot_native.load_elements(
        db,
        job_id=context.id if context.is_job else None,
        venue_id=context.id if context.is_venue else None,
    )
    return list(devices), list(edges), elements
