"""remove the FreeShow bridge's stored data

Revision ID: f5r6e7e8s9h0
Revises: m1x2d3a4t5a6
Create Date: 2026-12-16

#385 removes the FreeShow bridge (#195). No table held its data, but JSON did:

- ``graph_devices.attributes.freeshow`` (the device-level binding),
- ``freeshow_output_id`` and ``stage_layout`` on ports in ``graph_devices.ports``,
- ``"freeshow"`` in ``sync_utilities.settings.domains``,
- ``freeshow_context`` widgets in saved screen layouts (``display_screens.custom_layout_json``)
  and job presets (``screen_presets.grid_config_json``).

They are stripped so no device carries a dead binding and no screen keeps a tile that renders
nothing. A custom layout left with no widgets is cleared, so the screen falls back to its preset;
a job preset left with no widgets gets a clock, since a preset needs at least one widget.

The downgrade does nothing: the data has no meaning without the feature.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "f5r6e7e8s9h0"
down_revision: str | None = "m1x2d3a4t5a6"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

PORT_KEYS = ("freeshow_output_id", "stage_layout")
WIDGET = "freeshow_context"


def strip_attributes(attributes: Any) -> Any:
    if isinstance(attributes, dict) and "freeshow" in attributes:
        return {k: v for k, v in attributes.items() if k != "freeshow"}
    return attributes


def strip_ports(ports: Any) -> Any:
    if not isinstance(ports, list):
        return ports
    return [
        {k: v for k, v in port.items() if k not in PORT_KEYS} if isinstance(port, dict) else port
        for port in ports
    ]


def strip_domains(settings: Any) -> Any:
    if not isinstance(settings, dict) or not isinstance(settings.get("domains"), list):
        return settings
    return {**settings, "domains": [d for d in settings["domains"] if d != "freeshow"]}


def strip_grid(grid: Any, empty: Any) -> Any:
    """The grid without FreeShow widgets; ``empty`` when none are left."""
    if not isinstance(grid, dict) or not isinstance(grid.get("widgets"), list):
        return grid
    widgets = [w for w in grid["widgets"] if not (isinstance(w, dict) and w.get("type") == WIDGET)]
    if len(widgets) == len(grid["widgets"]):
        return grid
    return {**grid, "widgets": widgets} if widgets else empty


def _rewrite(table: str, columns: dict[str, Any], needle: str, jsonb: bool = False) -> None:
    """Apply each column's strip function to the rows whose JSON mentions ``needle``.

    ``jsonb``: the column is JSONB on Postgres (``graph_devices``, see ``graph/models.py``
    ``JsonType``), so values are bound as JSONB rather than JSON.
    """
    bind = op.get_bind()
    json_type = sa.JSON().with_variant(JSONB(), "postgresql") if jsonb else sa.JSON()
    t = sa.table(table, sa.column("id"), *(sa.column(name, json_type) for name in columns))
    mentions = sa.or_(*(sa.cast(t.c[name], sa.Text).like(f"%{needle}%") for name in columns))
    rows = bind.execute(sa.select(t).where(mentions)).mappings().all()
    for row in rows:
        values = {name: strip(row[name]) for name, strip in columns.items()}
        changed = {name: value for name, value in values.items() if value != row[name]}
        if changed:
            bind.execute(t.update().where(t.c.id == row["id"]).values(**changed))


def upgrade() -> None:
    _rewrite(
        "graph_devices",
        {"attributes": strip_attributes, "ports": strip_ports},
        "freeshow",
        jsonb=True,
    )
    # stage_layout without a FreeShow id is still a FreeShow binding: only the bridge wrote it
    _rewrite("graph_devices", {"ports": strip_ports}, "stage_layout", jsonb=True)
    _rewrite("sync_utilities", {"settings": strip_domains}, "freeshow")
    _rewrite(
        "display_screens",
        {"custom_layout_json": lambda grid: strip_grid(grid, {})},
        WIDGET,
    )
    _rewrite(
        "screen_presets",
        {
            "grid_config_json": lambda grid: strip_grid(
                grid, {"widgets": [{"type": "clock", "span": 1}]}
            )
        },
        WIDGET,
    )


def downgrade() -> None:
    pass
