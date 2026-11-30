"""video link sync assignments, telemetry and change proposals

Revision ID: v1d2e3o4s5y6
Revises: n5o6p7q8r9s0
Create Date: 2026-12-01

Video sync is per job (all the job's compound video devices) rather than per
channel list, and a device change observed after sync must be staged for a
human to approve before it is written back into the graph. Telemetry is stored
read-only. The snapshot column keeps the secret-stripped payload last sent to
the utility so change detection compares against what it was actually told.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "v1d2e3o4s5y6"
down_revision: str | None = "n5o6p7q8r9s0"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.create_table(
        "video_sync_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "utility_id", sa.Uuid(), sa.ForeignKey("sync_utilities.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_snapshot", sa.JSON(), nullable=False),
        sa.Column("last_pushed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_revision", sa.BigInteger(), nullable=False),
        sa.Column("last_error", sa.String(length=1024), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("utility_id", "job_id", name="uq_video_sync_assignment"),
    )
    op.create_index("ix_video_sync_assignments_utility_id", "video_sync_assignments", ["utility_id"])
    op.create_index("ix_video_sync_assignments_job_id", "video_sync_assignments", ["job_id"])

    op.create_table(
        "video_sync_telemetry",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "utility_id", sa.Uuid(), sa.ForeignKey("sync_utilities.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("identifier", sa.String(length=255), nullable=False),
        sa.Column(
            "device_id", sa.Uuid(), sa.ForeignKey("graph_devices.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("utility_id", "identifier", name="uq_video_sync_telemetry"),
    )
    op.create_index("ix_video_sync_telemetry_job", "video_sync_telemetry", ["job_id"])

    op.create_table(
        "video_sync_proposals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "assignment_id",
            sa.Uuid(),
            sa.ForeignKey("video_sync_assignments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "utility_id", sa.Uuid(), sa.ForeignKey("sync_utilities.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("identifier", sa.String(length=255), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("path", sa.String(length=255), nullable=False),
        sa.Column("proposed", sa.JSON(), nullable=False),
        sa.Column("previous", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "assignment_id", "identifier", "kind", "path", "status", name="uq_video_sync_proposal"
        ),
    )
    op.create_index(
        "ix_video_sync_proposals_job_status", "video_sync_proposals", ["job_id", "status"]
    )


def downgrade() -> Sequence:
    op.drop_index("ix_video_sync_proposals_job_status", table_name="video_sync_proposals")
    op.drop_table("video_sync_proposals")
    op.drop_index("ix_video_sync_telemetry_job", table_name="video_sync_telemetry")
    op.drop_table("video_sync_telemetry")
    op.drop_index("ix_video_sync_assignments_job_id", table_name="video_sync_assignments")
    op.drop_index("ix_video_sync_assignments_utility_id", table_name="video_sync_assignments")
    op.drop_table("video_sync_assignments")
