"""merge label_designs and own_fixtures

Revision ID: l2o3o4k5s6r7
Revises: l1a2b3d4e5s6, o1w2n3f4i5x6
Create Date: 2026-12-29
"""

from collections.abc import Sequence

revision: str = "l2o3o4k5s6r7"
down_revision: str | Sequence[str] | None = ("l1a2b3d4e5s6", "o1w2n3f4i5x6")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
