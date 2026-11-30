"""backfill NULL sync utility settings

Revision ID: x9y0z1a2b3c4
Revises: v7w8x9y0z1a2
Create Date: 2026-11-30

Rows created before the settings columns were added hold NULL in the new JSON
column. Pydantic reads those rows as empty dicts, but backfilling keeps the
database honest and makes queries simpler.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "x9y0z1a2b3c4"
down_revision: str | None = "v7w8x9y0z1a2"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.execute("UPDATE sync_utilities SET settings = '{}' WHERE settings IS NULL")


def downgrade() -> Sequence:
    return None
