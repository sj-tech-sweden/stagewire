"""console base files imported per channel list

Revision ID: t5u6v7w8x9y0
Revises: s1y2n3c4u5t6
Create Date: 2026-11-27

Qu .DAT and Mixing Station .msz formats are proprietary, so Stagewire patches a
base file supplied by the user. One file per (channel list, format); the bytes
are stored verbatim. The scope (job or venue) mirrors wwb_show_files.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "t5u6v7w8x9y0"
down_revision: str | None = "s1y2n3c4u5t6"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.create_table(
        "console_base_files",
        sa.Column("list_node_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("production_jobs.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "venue_id",
            sa.Uuid(),
            sa.ForeignKey("venues.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("filename", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("list_node_id", "kind"),
        sa.UniqueConstraint("list_node_id", "kind", name="uq_console_base_file"),
    )
    op.create_index(
        op.f("ix_console_base_files_job_id"), "console_base_files", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_console_base_files_venue_id"), "console_base_files", ["venue_id"], unique=False
    )


def downgrade() -> Sequence:
    op.drop_index(op.f("ix_console_base_files_venue_id"), table_name="console_base_files")
    op.drop_index(op.f("ix_console_base_files_job_id"), table_name="console_base_files")
    op.drop_table("console_base_files")
