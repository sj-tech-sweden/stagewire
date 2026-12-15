"""sync assignment: send mixer data without a mic plan

Revision ID: m1x2d3a4t5a6
Revises: s3w4v5e6n7u8
Create Date: 2026-12-15

#343. ``sync_assignments.mixer_without_plan`` lets the Link that serves a pushed list send mutes,
signal and meters for it to the job's display screens when no mic plan is live. Off by default
(``false`` as the server default, so existing rows keep today's behaviour).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m1x2d3a4t5a6"
down_revision: str | None = "s3w4v5e6n7u8"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sync_assignments",
        sa.Column("mixer_without_plan", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("sync_assignments", "mixer_without_plan")
