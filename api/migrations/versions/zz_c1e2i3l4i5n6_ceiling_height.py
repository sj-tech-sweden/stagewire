"""venue + job ceiling height, target level and listening height

Revision ID: c1e2i3l4i5n6
Revises: s2t3a4g5e6s7
Create Date: 2026-12-04

The room-modes calculation and the 3D speaker coverage need the room's floor-to-ceiling height.
0 means "not filled in". Jobs get a snapshot when a venue is assigned, like the stage deck height.

The speaker level map's two inputs, the target level (dB SPL) and the listening height, are stored on
the venue and the job too, so the PDF report and every co-editor use the same ones the map is
shown with (they used to live in one browser's local storage).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1e2i3l4i5n6"
down_revision: str | None = "s2t3a4g5e6s7"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.add_column(
        "venues",
        sa.Column("ceiling_height_cm", sa.Float(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "production_jobs",
        sa.Column(
            "venue_ceiling_height_cm", sa.Float(), nullable=False, server_default=sa.text("0")
        ),
    )
    for table in ("venues", "production_jobs"):
        op.add_column(
            table,
            sa.Column("target_spl_db", sa.Float(), nullable=False, server_default=sa.text("95")),
        )
        op.add_column(
            table,
            sa.Column(
                "listening_height_cm", sa.Float(), nullable=False, server_default=sa.text("170")
            ),
        )


def downgrade() -> Sequence:
    for table in ("production_jobs", "venues"):
        op.drop_column(table, "listening_height_cm")
        op.drop_column(table, "target_spl_db")
    op.drop_column("production_jobs", "venue_ceiling_height_cm")
    op.drop_column("venues", "ceiling_height_cm")
