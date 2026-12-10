"""graph_devices: elevation, vertical size, pitch and roll (issue #269, phase 4e)

Revision ID: p1l2a3c4e5d6
Revises: l1e2v3e4l5s6
Create Date: 2026-12-09

Every object gets the rest of its place in 3D (see app/domains/graph/placement.py). Speakers kept
two of these as plot-element attributes; they are moved into the columns here, the same way
``placement.lift_legacy`` moves them on every later write:

- ``tilt_deg`` -> ``canvas_pitch`` (same sign: positive tips the front down);
- ``mount_height_cm`` (the cabinet's centre, 0 = not set) -> ``canvas_elevation_cm`` (its bottom)
  = mount - size_z / 2, with the type's default vertical size (all are NULL at this point).

Downgrade puts them back into the attributes and drops the columns.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p1l2a3c4e5d6"
down_revision: str | None = "l1e2v3e4l5s6"
branch_labels: str | None = None
depends_on: str | None = None

# frozen copy of placement.DEFAULT_SIZE_Z_CM at the time of this migration
SIZE_Z = {
    "speaker": 60.0,
    "speaker_main": 60.0,
    "speaker_sub": 60.0,
    "speaker_delay": 50.0,
    "speaker_side": 60.0,
    "speaker_column": 150.0,
    "monitor": 35.0,
    "riser": 40.0,
    "person": 175.0,
}
FALLBACK = 50.0


def _attrs(value) -> dict:
    if isinstance(value, str):
        return json.loads(value or "{}")
    return dict(value or {})


def upgrade() -> Sequence:
    op.add_column("graph_devices", sa.Column("canvas_elevation_cm", sa.Float(), nullable=True))
    op.add_column("graph_devices", sa.Column("size_z_cm", sa.Float(), nullable=True))
    op.add_column(
        "graph_devices",
        sa.Column("canvas_pitch", sa.Float(), nullable=False, server_default="0"),
    )
    op.add_column(
        "graph_devices",
        sa.Column("canvas_roll", sa.Float(), nullable=False, server_default="0"),
    )
    bind = op.get_bind()
    devices = sa.table(
        "graph_devices",
        sa.column("id"),
        sa.column("kind", sa.String),
        sa.column("attributes", sa.JSON),
        sa.column("canvas_elevation_cm", sa.Float),
        sa.column("canvas_pitch", sa.Float),
    )
    rows = bind.execute(
        sa.select(devices.c.id, devices.c.attributes).where(devices.c.kind == "plot_element")
    ).all()
    for row in rows:
        attrs = _attrs(row.attributes)
        if "tilt_deg" not in attrs and "mount_height_cm" not in attrs:
            continue
        try:
            tilt = float(attrs.pop("tilt_deg", 0) or 0)
        except (TypeError, ValueError):
            tilt = 0.0
        try:
            mount = float(attrs.pop("mount_height_cm", 0) or 0)
        except (TypeError, ValueError):
            mount = 0.0
        size = SIZE_Z.get(str(attrs.get("element_type") or ""), FALLBACK)
        bind.execute(
            devices.update()
            .where(devices.c.id == row.id)
            .values(
                attributes=attrs,
                canvas_pitch=max(-90.0, min(90.0, tilt)),
                canvas_elevation_cm=max(0.0, mount - size / 2) if mount > 0 else None,
            )
        )


def downgrade() -> Sequence:
    bind = op.get_bind()
    devices = sa.table(
        "graph_devices",
        sa.column("id"),
        sa.column("kind", sa.String),
        sa.column("attributes", sa.JSON),
        sa.column("canvas_elevation_cm", sa.Float),
        sa.column("size_z_cm", sa.Float),
        sa.column("canvas_pitch", sa.Float),
    )
    rows = bind.execute(
        sa.select(
            devices.c.id,
            devices.c.attributes,
            devices.c.canvas_elevation_cm,
            devices.c.size_z_cm,
            devices.c.canvas_pitch,
        ).where(devices.c.kind == "plot_element")
    ).all()
    for row in rows:
        attrs = _attrs(row.attributes)
        size = row.size_z_cm or SIZE_Z.get(str(attrs.get("element_type") or ""), FALLBACK)
        attrs["tilt_deg"] = row.canvas_pitch or 0.0
        attrs["mount_height_cm"] = (
            row.canvas_elevation_cm + size / 2 if row.canvas_elevation_cm is not None else 0.0
        )
        bind.execute(devices.update().where(devices.c.id == row.id).values(attributes=attrs))
    for column in ("canvas_roll", "canvas_pitch", "size_z_cm", "canvas_elevation_cm"):
        op.drop_column("graph_devices", column)
