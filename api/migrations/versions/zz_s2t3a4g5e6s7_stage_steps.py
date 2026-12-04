"""venue + job stage deck height and steps

Revision ID: s2t3a4g5e6s7
Revises: s1c2o3p4e5s6
Create Date: 2026-12-04

A venue's stage can sit on a deck with staircases up to it. Each stair is a floor footprint placed
anywhere (JSON list of {id, x, y, w, h, steps, dir}), so the plot shows the on-stage area and the
floor the stairs take. Jobs get a snapshot of both values when a venue is assigned.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "s2t3a4g5e6s7"
down_revision: str | None = "s1c2o3p4e5s6"
branch_labels: str | None = None
depends_on: str | None = None

_JSON_DEFAULT = sa.text("'[]'")


def upgrade() -> Sequence:
    op.add_column(
        "venues",
        sa.Column("stage_deck_height_cm", sa.Float(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "venues", sa.Column("stage_stairs", sa.JSON(), nullable=False, server_default=_JSON_DEFAULT)
    )
    op.add_column(
        "production_jobs",
        sa.Column(
            "venue_stage_deck_height_cm", sa.Float(), nullable=False, server_default=sa.text("0")
        ),
    )
    op.add_column(
        "production_jobs",
        sa.Column("venue_stage_stairs", sa.JSON(), nullable=False, server_default=_JSON_DEFAULT),
    )


def downgrade() -> Sequence:
    op.drop_column("production_jobs", "venue_stage_stairs")
    op.drop_column("production_jobs", "venue_stage_deck_height_cm")
    op.drop_column("venues", "stage_stairs")
    op.drop_column("venues", "stage_deck_height_cm")
