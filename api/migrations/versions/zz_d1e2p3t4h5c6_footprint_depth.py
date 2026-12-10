"""graph_devices: the footprint's height_cm attribute is depth_cm (issue #269, phase 4)

Revision ID: d1e2p3t4h5c6
Revises: p1l2a3c4e5d6
Create Date: 2026-12-10

The plan footprint's front-to-back size was stored as ``attributes.height_cm``, which reads like
the vertical height (that is the ``size_z_cm`` column now). It becomes ``attributes.depth_cm``,
the same way ``placement.lift_legacy`` moves an incoming ``height_cm`` on every later write:

- every device and plot element: ``height_cm`` -> ``depth_cm``;
- a projection screen on the plot (``plot_element`` with ``element_type`` "screen"): its
  ``height_cm`` was the picture height (the plan draws a screen as a thin strip), so it goes to
  ``size_z_cm`` instead, unless one is already set. Its plan depth falls back to the default.

Downgrade puts ``height_cm`` back (a screen's from ``size_z_cm`` when it has one).
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1e2p3t4h5c6"
down_revision: str | None = "p1l2a3c4e5d6"
branch_labels: str | None = None
depends_on: str | None = None


def _attrs(value) -> dict:
    if isinstance(value, str):
        return json.loads(value or "{}")
    return dict(value or {})


def _positive(value) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _table():
    return sa.table(
        "graph_devices",
        sa.column("id"),
        sa.column("kind", sa.String),
        sa.column("attributes", sa.JSON),
        sa.column("size_z_cm", sa.Float),
    )


def _is_screen(kind, attrs: dict) -> bool:
    return kind == "plot_element" and attrs.get("element_type") == "screen"


def upgrade() -> Sequence:
    bind = op.get_bind()
    devices = _table()
    rows = bind.execute(
        sa.select(devices.c.id, devices.c.kind, devices.c.attributes, devices.c.size_z_cm)
    ).all()
    for row in rows:
        attrs = _attrs(row.attributes)
        if "height_cm" not in attrs:
            continue
        old = _positive(attrs.pop("height_cm"))
        size_z = row.size_z_cm
        if old is not None:
            if _is_screen(row.kind, attrs):
                size_z = size_z or old
            else:
                attrs.setdefault("depth_cm", old)
        bind.execute(
            devices.update()
            .where(devices.c.id == row.id)
            .values(attributes=attrs, size_z_cm=size_z)
        )


def downgrade() -> Sequence:
    bind = op.get_bind()
    devices = _table()
    rows = bind.execute(
        sa.select(devices.c.id, devices.c.kind, devices.c.attributes, devices.c.size_z_cm)
    ).all()
    for row in rows:
        attrs = _attrs(row.attributes)
        if _is_screen(row.kind, attrs):
            old = row.size_z_cm or attrs.pop("depth_cm", None)
            attrs.pop("depth_cm", None)
        elif "depth_cm" in attrs:
            old = attrs.pop("depth_cm")
        else:
            continue
        if old is not None:
            attrs["height_cm"] = old
        bind.execute(devices.update().where(devices.c.id == row.id).values(attributes=attrs))
