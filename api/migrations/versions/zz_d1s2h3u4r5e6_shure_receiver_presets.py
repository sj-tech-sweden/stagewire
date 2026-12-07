"""global Shure receiver model / RF-band presets

Revision ID: d1s2h3u4r5e6
Revises: c1e2i3l4i5n6
Create Date: 2026-12-07

Operators can add a receiver model / RF band when the built-in list is missing one. The
built-ins ship in the web app, so only the user-added rows are stored here; a receiver
unit itself is still a GraphDevice with free-form JSON attributes (no table of its own).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1s2h3u4r5e6"
down_revision: str | None = "c1e2i3l4i5n6"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "shure_receiver_presets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("rf_band", sa.String(length=64), nullable=False),
        sa.Column("channel_count", sa.Integer(), nullable=False),
        sa.Column("dante", sa.Boolean(), nullable=False),
        sa.Column("encryption", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shure_receiver_presets")),
        sa.UniqueConstraint("model", "rf_band", name="uq_shure_receiver_preset_model_band"),
    )


def downgrade() -> None:
    op.drop_table("shure_receiver_presets")
