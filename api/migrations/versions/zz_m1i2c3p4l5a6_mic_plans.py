"""mic plans: Ontime-driven singer-to-mic suggestions per channel list

Revision ID: m1i2c3p4l5a6
Revises: v1d2e3o4s5y6
Create Date: 2026-12-01

One row per (job, channel list). Configuration, the last parsed rundown, the accepted assignment
and the pending proposal are JSON columns so a new role or warning never needs another migration.
``list_id`` is the public id of a graph channel-list node, so it is deliberately not a foreign key
(same as ``sync_assignments``).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m1i2c3p4l5a6"
down_revision: str | None = "v1d2e3o4s5y6"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.create_table(
        "mic_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("production_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("list_id", sa.Uuid(), nullable=False),
        sa.Column(
            "utility_id",
            sa.Uuid(),
            sa.ForeignKey("sync_utilities.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("rundown_id", sa.String(length=64), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("accepted", sa.JSON(), nullable=False),
        sa.Column("proposal", sa.JSON(), nullable=True),
        sa.Column("last_fetch", sa.JSON(), nullable=False),
        sa.Column("last_write", sa.JSON(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "list_id", name="uq_mic_plan_list"),
    )
    op.create_index(op.f("ix_mic_plans_job_id"), "mic_plans", ["job_id"], unique=False)


def downgrade() -> Sequence:
    op.drop_index(op.f("ix_mic_plans_job_id"), table_name="mic_plans")
    op.drop_table("mic_plans")
