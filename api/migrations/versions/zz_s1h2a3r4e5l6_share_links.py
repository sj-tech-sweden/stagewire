"""share_links: revocable crew share links

Revision ID: s1h2a3r4e5l6
Revises: t1r2a3s4h5j6
Create Date: 2026-12-23

Each new share token carries a jti that names a share_links row, so a link can be listed and
revoked. share_link_resets lets an editor refuse old tokens (no jti) for a job.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "s1h2a3r4e5l6"
down_revision: str | None = "t1r2a3s4h5j6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "share_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("can_bind_assets", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("locale", sa.String(length=8), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["production_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_share_links_job_id", "share_links", ["job_id"])
    op.create_table(
        "share_link_resets",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("revoked_before", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["production_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("job_id"),
    )


def downgrade() -> None:
    op.drop_table("share_link_resets")
    op.drop_index("ix_share_links_job_id", table_name="share_links")
    op.drop_table("share_links")
