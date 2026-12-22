"""fixture_mode_identify: the channels identify flashes, per fixture mode

Revision ID: i1d2e3n4t5f6
Revises: r3a4d5y6s7h8
Create Date: 2026-12-22

#397: identify (Link protocol 37) drives only the channels an editor set for the fixture's mode,
as a JSON list of {offset, value}. Existing modes start with none.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "i1d2e3n4t5f6"
down_revision: str | None = "r3a4d5y6s7h8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "fixture_modes",
        sa.Column("identify_channels", sa.JSON(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("fixture_modes", "identify_channels")
