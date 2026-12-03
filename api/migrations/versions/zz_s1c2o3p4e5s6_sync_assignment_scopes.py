"""sync assignments: per-scope fingerprints of the last push

Revision ID: s1c2o3p4e5s6
Revises: p1r2e3s4e5t6
Create Date: 2026-12-03

One JSON column (nullable: rows pushed earlier stay "unknown" rather than stale) so Stagewire can
say "names and patch changed since the last send" without storing the whole snapshot.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "s1c2o3p4e5s6"
down_revision: str | None = "p1r2e3s4e5t6"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    op.add_column("sync_assignments", sa.Column("pushed_scopes", sa.JSON(), nullable=True))


def downgrade() -> Sequence:
    op.drop_column("sync_assignments", "pushed_scopes")
