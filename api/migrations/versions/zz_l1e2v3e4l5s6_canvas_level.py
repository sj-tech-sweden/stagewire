"""graph_devices.canvas_level: the floor an item on the plot stands on (issue #269, phase 2)

Revision ID: l1e2v3e4l5s6
Revises: r1o2o3f4s5f6
Create Date: 2026-12-09

NULL means auto (the lowest floor that can be stood on at the item's spot), so every existing item
keeps standing where it did: on the deck on stage, on the ground elsewhere.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "l1e2v3e4l5s6"
down_revision: str | None = "r1o2o3f4s5f6"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.add_column("graph_devices", sa.Column("canvas_level", sa.String(64), nullable=True))


def downgrade() -> Sequence:
    op.drop_column("graph_devices", "canvas_level")
