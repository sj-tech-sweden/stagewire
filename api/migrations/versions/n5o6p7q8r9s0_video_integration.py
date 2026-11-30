"""video discovery queue and encrypted stream secrets

Revision ID: n5o6p7q8r9s0
Revises: m4n5o6p7q8r9
Create Date: 2026-12-01

Switcher buses, MultiViews and video ports live in the graph device's JSON so
adding a window doesn't create a row. Two things need tables: discovered local
devices must be staged before they can be assigned to an active job, and stream
keys must be encrypted at rest rather than stored in a JSON blob.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "n5o6p7q8r9s0"
down_revision: str | None = "m4n5o6p7q8r9"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.create_table(
        "video_discovered_devices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("production_jobs.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column(
            "venue_id", sa.Uuid(), sa.ForeignKey("venues.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("identifier", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False, server_default="other"),
        sa.Column("name", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="unassigned"),
        sa.Column(
            "device_id", sa.Uuid(), sa.ForeignKey("graph_devices.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "identifier", name="uq_video_discovered_job_identifier"),
    )
    op.create_index("ix_video_discovered_job_id", "video_discovered_devices", ["job_id"])
    op.create_index(
        "ix_video_discovered_venue_identifier",
        "video_discovered_devices",
        ["venue_id", "identifier"],
    )

    op.create_table(
        "video_stream_secrets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("slot", sa.String(length=64), nullable=False),
        sa.Column("secret_enc", sa.String(length=1024), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", "owner_id", "slot", name="uq_video_stream_secret"),
    )
    op.create_index("ix_video_stream_secrets_owner_id", "video_stream_secrets", ["owner_id"])


def downgrade() -> Sequence:
    op.drop_index("ix_video_stream_secrets_owner_id", table_name="video_stream_secrets")
    op.drop_table("video_stream_secrets")
    op.drop_index("ix_video_discovered_venue_identifier", table_name="video_discovered_devices")
    op.drop_index("ix_video_discovered_job_id", table_name="video_discovered_devices")
    op.drop_table("video_discovered_devices")
