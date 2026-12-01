"""mic plans: the song Link last reported as running

Revision ID: l1i2v3e4m5i6
Revises: m1i2c3p4l5a6
Create Date: 2026-12-02

Display-only JSON (``{"event_id", "at"}``) for the Mic plan tab's "Now playing" line. Link applies
live names itself, so nothing reads this to drive the console.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "l1i2v3e4m5i6"
down_revision: str | None = "m1i2c3p4l5a6"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.add_column("mic_plans", sa.Column("live", sa.JSON(), nullable=True))


def downgrade() -> Sequence:
    op.drop_column("mic_plans", "live")
