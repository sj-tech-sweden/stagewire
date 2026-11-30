"""widen sync assignment applied_revision to BIGINT

Revision ID: z2a3b4c5d6e7
Revises: y0z1a2b3c4d5
Create Date: 2026-11-30

Push revisions are nanosecond timestamps. They do not fit in PostgreSQL's
INTEGER (max 2147483647), so recording a sync status crashed the WebSocket
handler and caused an endless reconnect loop.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "z2a3b4c5d6e7"
down_revision: str | None = "y0z1a2b3c4d5"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.alter_column(
        "sync_assignments",
        "applied_revision",
        existing_type=sa.Integer(),
        type_=sa.BigInteger(),
        existing_nullable=False,
    )


def downgrade() -> Sequence:
    op.alter_column(
        "sync_assignments",
        "applied_revision",
        existing_type=sa.BigInteger(),
        type_=sa.Integer(),
        existing_nullable=False,
    )
