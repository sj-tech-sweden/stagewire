"""mic plans: person presets and mic baselines

Revision ID: p1r2e3s4e5t6
Revises: l1i2v3e4m5i6
Create Date: 2026-12-02

One JSON column holding the captured console blobs (a preset per person, a baseline per mic) and
the capture bookkeeping, so a new field never needs another migration. See docs/person-presets.md.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p1r2e3s4e5t6"
down_revision: str | None = "l1i2v3e4m5i6"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.add_column("mic_plans", sa.Column("presets", sa.JSON(), nullable=True))


def downgrade() -> Sequence:
    op.drop_column("mic_plans", "presets")
