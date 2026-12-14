"""add a per-screen language to display screens

Revision ID: l2o3c4a5l6e7
Revises: w1a2l3l4s5d6
Create Date: 2026-12-13

A display screen has no login, so its language is a setting on the screen row. ``auto`` (the
default, so existing screens behave as before) means follow the screen browser's language.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "l2o3c4a5l6e7"
down_revision: str | None = "w1a2l3l4s5d6"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "display_screens",
        sa.Column("locale", sa.String(length=8), nullable=False, server_default="auto"),
    )


def downgrade() -> None:
    op.drop_column("display_screens", "locale")
