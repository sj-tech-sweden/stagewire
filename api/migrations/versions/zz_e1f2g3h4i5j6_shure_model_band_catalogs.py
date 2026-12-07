"""split Shure receiver presets into model and RF-band catalogs

Revision ID: e1f2g3h4i5j6
Revises: d1s2h3u4r5e6
Create Date: 2026-12-07

The (model, rf_band) combined preset was replaced by two independent pickers: a model
catalog (name + channel count + Dante/encryption defaults) and an RF band catalog (just
the code). The old table was introduced on this same unmerged branch, so no production
rows need migrating.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e1f2g3h4i5j6"
down_revision: str | None = "d1s2h3u4r5e6"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table("shure_receiver_presets")
    op.create_table(
        "shure_receiver_models",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("channel_count", sa.Integer(), nullable=False),
        sa.Column("dante", sa.Boolean(), nullable=False),
        sa.Column("encryption", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shure_receiver_models")),
    )
    op.create_index(
        op.f("ix_shure_receiver_models_model"), "shure_receiver_models", ["model"], unique=True
    )
    op.create_table(
        "shure_rf_bands",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shure_rf_bands")),
    )
    op.create_index(op.f("ix_shure_rf_bands_code"), "shure_rf_bands", ["code"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_shure_rf_bands_code"), table_name="shure_rf_bands")
    op.drop_table("shure_rf_bands")
    op.drop_index(op.f("ix_shure_receiver_models_model"), table_name="shure_receiver_models")
    op.drop_table("shure_receiver_models")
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
