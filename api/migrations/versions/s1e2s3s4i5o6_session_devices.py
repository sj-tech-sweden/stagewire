"""user_sessions: family_id, name and started_at, for the list of signed-in devices

Revision ID: s1e2s3s4i5o6
Revises: l2o3o4k5s6r7
Create Date: 2026-12-30

A refresh session is rotated on every refresh, so the rows of one signed-in browser or program
share a ``family_id``. Existing rows each become their own family (their session_id), and a name
and start time are unknown for them.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "s1e2s3s4i5o6"
down_revision: str | Sequence[str] | None = "l2o3o4k5s6r7"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "user_sessions",
        sa.Column("family_id", sa.String(length=64), nullable=False, server_default=""),
    )
    op.add_column(
        "user_sessions",
        sa.Column("name", sa.String(length=120), nullable=False, server_default=""),
    )
    op.add_column(
        "user_sessions", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute("UPDATE user_sessions SET family_id = left(session_id, 64), started_at = created_at")
    op.create_index(
        op.f("ix_user_sessions_family_id"), "user_sessions", ["family_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_user_sessions_family_id"), table_name="user_sessions")
    op.drop_column("user_sessions", "started_at")
    op.drop_column("user_sessions", "name")
    op.drop_column("user_sessions", "family_id")
