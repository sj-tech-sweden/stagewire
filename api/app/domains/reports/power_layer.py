"""The stage plot report's power layer (#382): the power tree drawn over the printed plot.

The same rules as the web plot's layer (``web/src/utils/plotPower.js``), so paper and screen agree:

- every power node placed on the plot (a host graph node with ``attributes.power_id`` and a canvas
  position) is drawn as its box, outlined in its power-tree status colour, with its name and its
  load against its rating ("112 %"), or the status when it has no power or no rating;
- a feed between two placed power nodes (a ``power`` edge with ``attributes.power_feed``) is a line
  in the fed node's status colour, labelled with its connector and phase ("32A 3P · L1");
- a load plugged into a placed node (any other ``power`` edge) is a thin line to the load, in the
  node's colour: a load on an overloaded node is part of what overloads it.

Statuses are the power tree's evaluation (``rigging/power_tree.py``), read the way the Rigging &
power tab reads them (``rigging.router.rigging_summary``). Positions are stage-relative cm, like
plot elements; a gear box is its ``width_cm`` x ``depth_cm`` attributes, or 60 x 30 cm (the web's
``DEVICE_BOX_CM``).
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.rigging import power_tree, service
from app.domains.rigging.connectors import CONNECTORS

STATUS_COLOR = {
    "ok": "#43A047",
    "warn": "#FB8C00",
    "over": "#E53935",
    "unpowered": "#757575",
    "unrated": "#90A4AE",
}
STATUS_TEXT = {"unpowered": "Unpowered", "unrated": "Not rated"}
DEFAULT_BOX_CM = (60.0, 30.0)


def connector_short(key: str | None) -> str:
    """A connector as a run label: "32A 3P" for anything rated, else its name or key."""
    if not key:
        return ""
    spec = CONNECTORS.get(key)
    if spec is None:
        return key
    if spec.amps:
        return f"{spec.amps:g}A {spec.phases}P"
    return spec.label


def _box(node: Any) -> tuple[float, float, float, float]:
    attrs = node.attributes or {}
    width = float(attrs.get("width_cm") or DEFAULT_BOX_CM[0])
    depth = float(attrs.get("depth_cm") or DEFAULT_BOX_CM[1])
    return float(node.canvas_x_cm), float(node.canvas_y_cm), width, depth


def _placed(node: Any) -> bool:
    return node is not None and node.canvas_x_cm is not None and node.canvas_y_cm is not None


def _feed_phase(fed: Any, feed_key: str) -> str | None:
    attrs = fed.attributes or {}
    if feed_key == "primary":
        return attrs.get("phase")
    for feed in attrs.get("power_feeds") or []:
        if str(feed.get("feed_id")) == str(feed_key):
            return feed.get("phase")
    return None


async def power_layer(
    db: AsyncSession, devices: list, edges: list, job_id=None, venue_id=None
) -> dict:
    """What the report's power layer draws: ``nodes``, ``runs`` and ``loads`` (see module doc)."""
    hosts = {d.id: d for d in devices if (d.attributes or {}).get("power_id")}
    if not hosts:
        return {"nodes": [], "runs": [], "loads": []}
    evaluation = power_tree.evaluate(
        service.to_tree_nodes(
            await service.list_nodes(db, job_id, venue_id),
            await service.list_feeds(db, job_id, venue_id),
        ),
        service.to_tree_loads(await service.collect_loads(db, job_id, venue_id)),
    )
    status: dict = {}
    nodes = []
    for node_id, host in hosts.items():
        evaluated = evaluation.nodes.get(str(host.attributes["power_id"])) or {}
        state = evaluated.get("status", "unpowered")
        status[node_id] = state
        if not _placed(host):
            continue
        percent = evaluated.get("percent")
        x, y, width, depth = _box(host)
        nodes.append(
            {
                "name": evaluated.get("name") or host.name,
                "status": state,
                "color": STATUS_COLOR.get(state, STATUS_COLOR["unpowered"]),
                "text": f"{round(percent)} %"
                if percent is not None and state not in STATUS_TEXT
                else STATUS_TEXT.get(state, state),
                "box": (x, y, width, depth),
            }
        )
    by_id = {d.id: d for d in devices}
    # A device shown on the plot through its plot element has no box of its own: its line ends at
    # the element (the element's ``link`` edge with role ``device``), as on screen
    # (web utils/workspace cableAnchorsFor).
    anchors = {
        e.dst_device_id: by_id.get(e.src_device_id)
        for e in edges
        if e.signal == "link" and (e.attributes or {}).get("role") == "device"
    }

    def drawn(node_id: Any) -> Any:
        node = by_id.get(node_id)
        if _placed(node):
            return node
        anchor = anchors.get(node_id)
        return anchor if _placed(anchor) else None

    def centre(node: Any) -> tuple[float, float]:
        x, y, width, depth = _box(node)
        return x + width / 2, y + depth / 2

    runs = []
    loads = []
    for edge in edges:
        if edge.signal != "power" or edge.src_device_id not in hosts:
            continue
        src = drawn(edge.src_device_id)
        dst = drawn(edge.dst_device_id)
        if src is None or dst is None:
            continue
        attrs = edge.attributes or {}
        feed_key = attrs.get("power_feed")
        if feed_key and edge.dst_device_id in hosts:
            label = " · ".join(
                p
                for p in (connector_short(attrs.get("connector")), _feed_phase(dst, feed_key))
                if p
            )
            runs.append(
                {
                    "points": [centre(src), centre(dst)],
                    "label": label,
                    "color": STATUS_COLOR.get(
                        status[edge.dst_device_id], STATUS_COLOR["unpowered"]
                    ),
                }
            )
        elif not feed_key:
            loads.append(
                {
                    "points": [centre(src), centre(dst)],
                    "color": STATUS_COLOR.get(
                        status[edge.src_device_id], STATUS_COLOR["unpowered"]
                    ),
                }
            )
    return {"nodes": nodes, "runs": runs, "loads": loads}


async def attach(db: AsyncSession, context: dict) -> None:
    """Evaluate the power layer into ``context["power"]`` for a stage plot drawn with show_power.

    Only then: it reads the whole power tree (and the loads' Stockwire specs). A failure drops the
    layer, logged, rather than the report: the rest of the plot is still right.
    """
    inputs = context.get("layer_inputs")
    if not inputs:
        return
    devices, edges, scope = inputs
    try:
        context["power"] = await power_layer(db, devices, edges, **scope)
    except Exception:  # noqa: BLE001 - the plot without its power layer beats no report
        logging.getLogger(__name__).exception("could not draw the power layer")
        context["power"] = {"nodes": [], "runs": [], "loads": []}
