"""Rigging trim heights against the roof over them (issue #269, phase 3).

A rigging point has no place on the plot of its own; the items hung on it do. Every graph node with
a ``rigging_point_id`` attribute and a canvas position is one of them, so a point's *headroom* is
the smallest gap between the roof and the floor under it over all of its items' spots (venue cm:
the canvas position is stage-relative, plus half the item's size to reach its centre).

The trim height is read as a height above that floor (the lowest floor one can stand on there,
the same floor a speaker's ``mount_height_cm`` is measured from). A point trimmed higher than its
headroom gets a warning; where no roof is known (nothing drawn and no ceiling height) there is no
limit and nothing to warn about.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio import surfaces as sf
from app.domains.graph.ids import public_id
from app.domains.graph.models import GraphDevice, scope_filter


async def _source(db: AsyncSession, job, venue_id: UUID | None) -> sf.Source | None:
    if job is not None:
        return sf.job_source(job)
    from app.domains.venues import service as venue_service

    venue = await venue_service.get_venue(db, venue_id)
    return sf.venue_source(venue) if venue is not None else None


async def headroom(
    db: AsyncSession, job, job_id: UUID | None, venue_id: UUID | None
) -> dict[str, float]:
    """Point public id -> the least roof-minus-floor gap (cm) over the items hung on it. Points
    with no hung item on the plot, or no roof over any of them, are left out."""
    src = await _source(db, job, venue_id if job is None else None)
    if src is None:
        return {}
    surfaces = sf.effective_surfaces(src)
    if not any(s.kind == "roof" for s in surfaces):
        return {}
    nodes = (
        await db.scalars(select(GraphDevice).where(scope_filter(GraphDevice, job_id, venue_id)))
    ).all()
    # an item names its point by the point's graph node id or (imported) its legacy id
    point_of: dict[str, str] = {}
    for node in nodes:
        if node.kind == "rigging_point":
            pid = str(public_id(node))
            point_of[str(node.id)] = pid
            point_of[pid] = pid
    limits: dict[str, float] = {}
    for node in nodes:
        attrs = node.attributes or {}
        pid = point_of.get(str(attrs.get("rigging_point_id") or ""))
        if pid is None or node.canvas_x_cm is None or node.canvas_y_cm is None:
            continue
        x = node.canvas_x_cm + src.stage_x_cm + float(attrs.get("width_cm") or 0) / 2
        y = node.canvas_y_cm + src.stage_y_cm + float(attrs.get("depth_cm") or 0) / 2
        roof = sf.roof_height_at(surfaces, x, y)
        if roof is None:
            continue
        floor = sf.floor_height_at(surfaces, x, y) or 0.0
        limits[pid] = min(limits.get(pid, roof - floor), roof - floor)
    return limits


def trimmed_into_roof(points: list[dict], limits: dict[str, float]) -> list[dict]:
    """The points trimmed above the roof over what hangs on them: ``{id, name, message}``.

    The id lets a reader (the "Ready for show" page, #379) point at the point itself; names need
    not be unique.
    """
    out = []
    for point in points:
        trim = point.get("trim_height_cm")
        limit = limits.get(str(point["id"]))
        if trim and limit is not None and trim > limit:
            label = point["name"] or "Rigging point"
            message = (
                f"{label}: trimmed at {trim / 100:.2f} m, "
                f"but the roof over what hangs on it is {limit / 100:.2f} m up"
            )
            out.append({"id": str(point["id"]), "name": point["name"] or "", "message": message})
    return out


def warnings_for(points: list[dict], limits: dict[str, float]) -> list[str]:
    """One line per point trimmed above the roof over what hangs on it."""
    return [t["message"] for t in trimmed_into_roof(points, limits)]
