"""label_designs: the label designs that users save in the label editor

Revision ID: l1a2b3d4e5s6
Revises: l1o2o3k4s5r6
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "l1a2b3d4e5s6"
down_revision: str | None = "l1o2o3k4s5r6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "label_designs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("design", sa.JSON(), nullable=False),
        sa.Column("updated_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_label_designs_kind", "label_designs", ["kind"])


def downgrade() -> None:
    op.drop_index("ix_label_designs_kind", table_name="label_designs")
    op.drop_table("label_designs")
