"""sync utilities and channel-list assignments

Revision ID: s1y2n3c4u5t6
Revises: i3s4t5u6v7w8
Create Date: 2026-11-27

Local sync utilities register in Stagewire, connect out over WebSocket and receive
an explicitly pushed channel list. The raw utility token is never stored: the
lookup hash and peppered verification hash mirror the API-key pattern. Assignments
reference a graph-native channel-list node by its public id, so no FK to a list
table is appropriate (imported lists keep their legacy id).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "s1y2n3c4u5t6"
down_revision: str | None = "i3s4t5u6v7w8"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.create_table(
        "sync_utilities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("token_lookup", sa.String(length=64), nullable=False),
        sa.Column("token_hash", sa.String(length=255), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("version", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("console_model", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("capabilities", sa.JSON(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_sync_utilities_token_lookup"),
        "sync_utilities",
        ["token_lookup"],
        unique=True,
    )

    op.create_table(
        "sync_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "utility_id",
            sa.Uuid(),
            sa.ForeignKey("sync_utilities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("production_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("list_id", sa.Uuid(), nullable=False),
        sa.Column(
            "enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("last_pushed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_revision", sa.Integer(), nullable=False, server_default="-1"),
        sa.Column("last_error", sa.String(length=1024), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "utility_id", "job_id", "list_id", name="uq_sync_assignment"
        ),
    )
    op.create_index(
        op.f("ix_sync_assignments_utility_id"), "sync_assignments", ["utility_id"], unique=False
    )
    op.create_index(
        op.f("ix_sync_assignments_job_id"), "sync_assignments", ["job_id"], unique=False
    )


def downgrade() -> Sequence:
    op.drop_index(op.f("ix_sync_assignments_job_id"), table_name="sync_assignments")
    op.drop_index(op.f("ix_sync_assignments_utility_id"), table_name="sync_assignments")
    op.drop_table("sync_assignments")
    op.drop_index(op.f("ix_sync_utilities_token_lookup"), table_name="sync_utilities")
    op.drop_table("sync_utilities")
