"""The stage plot report's rigging layer (#383): trusses and hang points drawn where they hang.

The same rules as the web plot's layer (``web/src/utils/plotRigging.js``), so paper and screen
agree:

- a rigging point (graph node, kind ``rigging_point``) with a shape in ``attributes.plot_shape``
  (``{"kind": "line", "points": [[x1, y1], [x2, y2]]}`` for a truss or pipe, ``{"kind": "point",
  "points": [[x, y]]}`` for a motor or hang point; stage-relative cm like plot elements) is drawn
  in its capacity colour: under, near (80 % or more) or over its capacity, grey without one;
- its name and trim height, and its load against its capacity ("120 / 250 kg"), are printed by its
  first point (paper has no hover, so the load is always shown);
- a load hung on it that is drawn on the plot (its own box, or the plot element that shows it) gets
  a thin dashed tie to where it meets the truss. One not on the plot is not drawn.

A rigging point without a shape is left out, as on screen. The load per point is the rigging
summary's (``graph.rigging.rigging_summary``, the numbers of the Rigging & power tab); capacity is
the one number the crew enter, there are no structural calculations here on purpose.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

STATUS_COLOR = {
    "under": "#43A047",
    "near": "#FB8C00",
    "over": "#E53935",
    "unrated": "#90A4AE",
}
NEAR_AT = 0.8
DEFAULT_BOX_CM = (60.0, 30.0)


def shape_of(node: Any) -> dict | None:
    """The node's stored plot shape, or None when it has none or it is broken."""
    shape = (node.attributes or {}).get("plot_shape")
    if not isinstance(shape, dict) or not isinstance(shape.get("points"), list):
        return None
    points = []
    for point in shape["points"]:
        try:
            x, y = point
            points.append((float(x), float(y)))
        except (TypeError, ValueError):
            continue
    if shape.get("kind") == "line" and len(points) == 2:
        return {"kind": "line", "points": points}
    if shape.get("kind") == "point" and len(points) == 1:
        return {"kind": "point", "points": points}
    return None


def status_of(load_kg: float, capacity_kg: float | None) -> str:
    if not capacity_kg:
        return "unrated"
    if load_kg > capacity_kg:
        return "over"
    return "near" if load_kg >= capacity_kg * NEAR_AT else "under"


def load_text(load_kg: float, capacity_kg: float | None) -> str:
    load = round((load_kg or 0) * 10) / 10
    return f"{load:g} / {capacity_kg:g} kg" if capacity_kg else f"{load:g} kg"


def nearest_on_segment(p, a, b) -> tuple[float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if not length2:
        return a
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return a[0] + t * dx, a[1] + t * dy


def _placed(node: Any) -> bool:
    return node is not None and node.canvas_x_cm is not None and node.canvas_y_cm is not None


def _centre(node: Any) -> tuple[float, float]:
    attrs = node.attributes or {}
    width = float(attrs.get("width_cm") or DEFAULT_BOX_CM[0])
    depth = float(attrs.get("depth_cm") or DEFAULT_BOX_CM[1])
    return float(node.canvas_x_cm) + width / 2, float(node.canvas_y_cm) + depth / 2


def rigging_layer(devices: list, edges: list, summary: dict) -> dict:
    """What the report's rigging layer draws: ``shapes`` and ``ties`` (see module doc).

    ``summary`` is the graph rigging summary (points and loads keyed by graph node id).
    """
    loads_by_point = {str(p["id"]): p.get("load_kg") or 0 for p in summary.get("points", [])}
    shapes = []
    for node in devices:
        if node.kind != "rigging_point":
            continue
        shape = shape_of(node)
        if shape is None:
            continue
        attrs = node.attributes or {}
        try:
            capacity = float(attrs.get("weight_capacity_kg") or 0) or None
        except (TypeError, ValueError):
            capacity = None
        load = float(loads_by_point.get(str(node.id), 0))
        state = status_of(load, capacity)
        trim = attrs.get("trim_height_cm")
        shapes.append(
            {
                "id": str(node.id),
                "kind": shape["kind"],
                "points": shape["points"],
                "name": node.name or "",
                "label": f"{node.name or ''} · trim {trim:g} cm"
                if isinstance(trim, int | float)
                else node.name or "",
                "text": load_text(load, capacity),
                "status": state,
                "color": STATUS_COLOR[state],
            }
        )
    by_shape = {s["id"]: s for s in shapes}
    by_id = {str(d.id): d for d in devices}
    # A device shown through its plot element hangs where the element is (as for cables and the
    # power layer: the element's ``link`` edge with role ``device``).
    anchors = {
        str(e.dst_device_id): by_id.get(str(e.src_device_id))
        for e in edges
        if e.signal == "link" and (e.attributes or {}).get("role") == "device"
    }
    ties = []
    for load in summary.get("loads", []):
        shape = by_shape.get(str(load.get("rigging_point_id")))
        if shape is None:
            continue
        node = by_id.get(str(load.get("id")))
        if not _placed(node):
            node = anchors.get(str(load.get("id")))
        if not _placed(node):
            continue
        at = _centre(node)
        meet = (
            nearest_on_segment(at, *shape["points"])
            if shape["kind"] == "line"
            else shape["points"][0]
        )
        ties.append({"points": [at, meet], "color": shape["color"]})
    return {"shapes": shapes, "ties": ties}


async def attach(db: AsyncSession, context: dict) -> None:
    """Evaluate the rigging layer into ``context["rigging"]`` for a plot drawn with show_rigging.

    Only then: it reads every rigging load and its weight. A failure drops the layer, logged,
    rather than the report: the rest of the plot is still right.
    """
    inputs = context.get("layer_inputs")
    if not inputs:
        return
    devices, edges, scope = inputs
    if not any(d.kind == "rigging_point" and shape_of(d) for d in devices):
        context["rigging"] = {"shapes": [], "ties": []}
        return
    try:
        from app.domains.graph.rigging import rigging_summary

        summary = await rigging_summary(db=db, **scope)
        context["rigging"] = rigging_layer(devices, edges, summary)
    except Exception:  # noqa: BLE001 - the plot without its rigging layer beats no report
        logging.getLogger(__name__).exception("could not draw the rigging layer")
        context["rigging"] = {"shapes": [], "ties": []}
