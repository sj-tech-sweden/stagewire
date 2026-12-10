"""venues / production_jobs: walls on the outline, with a material per side (issue #269)

Revision ID: w1a2l3l4s5d6
Revises: d1e2p3t4h5c6
Create Date: 2026-12-10

Walls stand on the footprint's outline (audio/surfaces.py ``wall_outline``) and are not drawn, so
only two things are stored: whether the venue has walls at all (false = open air) and one
``{material, absorption}`` per outline edge. A job keeps a snapshot of both, like its surfaces.
Existing rows have walls (the room was always closed for the room modes) with the default
material on every side (an empty list).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "w1a2l3l4s5d6"
down_revision: str | None = "d1e2p3t4h5c6"
branch_labels: str | None = None
depends_on: str | None = None

COLUMNS: Sequence[tuple[str, str, str]] = (
    ("venues", "has_walls", "wall_sides"),
    ("production_jobs", "venue_has_walls", "venue_wall_sides"),
)


def upgrade() -> None:
    for table, flag, sides in COLUMNS:
        op.add_column(
            table, sa.Column(flag, sa.Boolean(), server_default=sa.true(), nullable=False)
        )
        # the JSON default is filled in, then dropped, so the ORM's default=list stays the source
        op.add_column(table, sa.Column(sides, sa.JSON(), server_default="[]", nullable=False))
        op.alter_column(table, sides, server_default=None)


def downgrade() -> None:
    for table, flag, sides in COLUMNS:
        op.drop_column(table, sides)
        op.drop_column(table, flag)
