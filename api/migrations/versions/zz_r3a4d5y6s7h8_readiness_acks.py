"""readiness_acks: acknowledged "Ready for show" warnings

Revision ID: r3a4d5y6s7h8
Revises: f5r6e7e8s9h0
Create Date: 2026-12-17

#379: a warning on the job's "Ready for show" page can be marked "known, fine for this show". One
row per job and finding key; the job's deletion takes its marks with it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "r3a4d5y6s7h8"
down_revision: str | None = "f5r6e7e8s9h0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "readiness_acks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=255), nullable=False),
        sa.Column("acknowledged_by", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["production_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "key", name="uq_readiness_ack_key"),
    )
    op.create_index("ix_readiness_acks_job_id", "readiness_acks", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_readiness_acks_job_id", table_name="readiness_acks")
    op.drop_table("readiness_acks")
