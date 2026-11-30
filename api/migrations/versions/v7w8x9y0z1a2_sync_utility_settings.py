"""sync utility settings pushed from Stagewire

Revision ID: v7w8x9y0z1a2
Revises: t5u6v7w8x9y0
Create Date: 2026-11-30

Utilities now receive their configuration from Stagewire over the same WebSocket
they use for assignments. ``settings_revision`` is bumped on each change and the
utility echoes it back in ``sync.settings.ack`` so the UI can show sync status.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "v7w8x9y0z1a2"
down_revision: str | None = "t5u6v7w8x9y0"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.add_column(
        "sync_utilities",
        sa.Column("ms_base_url", sa.String(length=512), nullable=False, server_default=""),
    )
    op.add_column("sync_utilities", sa.Column("settings", sa.JSON(), nullable=True))
    op.add_column(
        "sync_utilities",
        sa.Column("settings_revision", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "sync_utilities",
        sa.Column("settings_acked_revision", sa.Integer(), nullable=False, server_default="-1"),
    )


def downgrade() -> Sequence:
    op.drop_column("sync_utilities", "settings_acked_revision")
    op.drop_column("sync_utilities", "settings_revision")
    op.drop_column("sync_utilities", "settings")
    op.drop_column("sync_utilities", "ms_base_url")
