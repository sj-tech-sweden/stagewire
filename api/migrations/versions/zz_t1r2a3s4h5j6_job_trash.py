"""job_trash: deleted jobs go to a trash for 30 days

Revision ID: t1r2a3s4h5j6
Revises: i1n2v3i4t5e6
Create Date: 2026-12-23

Deleting a job now only marks it (deleted_at, deleted_by); it can be restored until it is purged 30
days later (audio/service.py, trash_job). Existing jobs are not in the trash.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "t1r2a3s4h5j6"
down_revision: str | None = "i1n2v3i4t5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "production_jobs", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "production_jobs",
        sa.Column("deleted_by", sa.String(length=255), nullable=False, server_default=""),
    )
    op.create_index("ix_production_jobs_deleted_at", "production_jobs", ["deleted_at"])


def downgrade() -> None:
    # Jobs still in the trash would reappear as live jobs; remove them first, as a delete did
    # before the trash existed. (Their dependent rows go with them through the cascades.)
    op.execute("DELETE FROM production_jobs WHERE deleted_at IS NOT NULL")
    op.drop_index("ix_production_jobs_deleted_at", table_name="production_jobs")
    op.drop_column("production_jobs", "deleted_by")
    op.drop_column("production_jobs", "deleted_at")
