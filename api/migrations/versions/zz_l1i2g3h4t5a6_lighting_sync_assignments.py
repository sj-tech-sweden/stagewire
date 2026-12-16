"""lighting sync assignments: which Link serves a job's lighting

Revision ID: l1i2g3h4t5a6
Revises: m1x2d3a4t5a6
Create Date: 2026-12-16

One row per Link (``utility_id`` is unique): a Link serves the lighting of one job at a time, the
same rule as one sound list per Link (#375). Linking another job's lighting replaces the row.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "l1i2g3h4t5a6"
down_revision: str | None = "m1x2d3a4t5a6"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lighting_sync_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("utility_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["utility_id"], ["sync_utilities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["production_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_lighting_sync_assignments_utility_id",
        "lighting_sync_assignments",
        ["utility_id"],
        unique=True,
    )
    op.create_index("ix_lighting_sync_assignments_job_id", "lighting_sync_assignments", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_lighting_sync_assignments_job_id", "lighting_sync_assignments")
    op.drop_index("ix_lighting_sync_assignments_utility_id", "lighting_sync_assignments")
    op.drop_table("lighting_sync_assignments")
