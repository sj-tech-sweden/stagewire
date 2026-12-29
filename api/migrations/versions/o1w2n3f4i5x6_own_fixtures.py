"""own_fixtures: fixtures the company described itself, for use in every job and venue

Revision ID: o1w2n3f4i5x6
Revises: l1o2o3k4s5r6
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "o1w2n3f4i5x6"
down_revision: str | None = "l1o2o3k4s5r6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "own_fixtures",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("key", sa.String(512), nullable=False),
        sa.Column("manufacturer", sa.String(255), nullable=False, server_default=""),
        sa.Column("name", sa.String(255), nullable=False, server_default=""),
        sa.Column("weight_kg", sa.Float(), nullable=True),
        sa.Column("power_watts", sa.Float(), nullable=True),
        sa.Column("modes", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("console", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("updated_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("key", name="uq_own_fixtures_key"),
    )


def downgrade() -> None:
    op.drop_table("own_fixtures")
