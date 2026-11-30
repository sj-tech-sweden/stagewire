"""Mixing Station API credentials for sync utilities

Revision ID: y0z1a2b3c4d5
Revises: x9y0z1a2b3c4
Create Date: 2026-11-30

Lets an administrator configure the Mixing Station API user/password from the
Stagewire UI. The password is Fernet-encrypted at rest and only decrypted when
building the settings snapshot sent to that utility.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "y0z1a2b3c4d5"
down_revision: str | None = "x9y0z1a2b3c4"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.add_column(
        "sync_utilities",
        sa.Column("ms_api_user", sa.String(length=255), nullable=False, server_default=""),
    )
    op.add_column(
        "sync_utilities",
        sa.Column(
            "ms_api_password_enc", sa.String(length=1024), nullable=False, server_default=""
        ),
    )


def downgrade() -> Sequence:
    op.drop_column("sync_utilities", "ms_api_password_enc")
    op.drop_column("sync_utilities", "ms_api_user")
