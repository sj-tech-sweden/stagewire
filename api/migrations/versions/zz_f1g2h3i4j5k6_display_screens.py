"""add display screens and screen presets (issue #199)

Revision ID: f1g2h3i4j5k6
Revises: e1f2g3h4i5j6
Create Date: 2026-12-08

``display_screens`` holds one row per paired browser screen. ``screen_presets`` holds the custom
presets an operator adds for one job; built-in presets live in code (``domains/display/presets.py``)
and need no rows. Only a hash of each screen's device token is stored.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f1g2h3i4j5k6"
down_revision: str | None = "e1f2g3h4i5j6"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "display_screens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("pairing_code", sa.String(length=8), nullable=True),
        sa.Column("pairing_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("device_token_hash", sa.String(length=64), nullable=True),
        sa.Column("active_preset_id", sa.String(length=64), nullable=False),
        sa.Column("custom_layout_json", sa.JSON(), nullable=False),
        sa.Column("viewport_width", sa.Integer(), nullable=False),
        sa.Column("viewport_height", sa.Integer(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["production_jobs.id"],
            name=op.f("fk_display_screens_job_id_production_jobs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_display_screens")),
        sa.UniqueConstraint("pairing_code", name=op.f("uq_display_screens_pairing_code")),
    )
    op.create_index(op.f("ix_display_screens_job_id"), "display_screens", ["job_id"], unique=False)
    op.create_index(
        op.f("ix_display_screens_device_token_hash"),
        "display_screens",
        ["device_token_hash"],
        unique=True,
    )
    op.create_table(
        "screen_presets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("grid_config_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["production_jobs.id"],
            name=op.f("fk_screen_presets_job_id_production_jobs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_screen_presets")),
    )
    op.create_index(op.f("ix_screen_presets_job_id"), "screen_presets", ["job_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_screen_presets_job_id"), table_name="screen_presets")
    op.drop_table("screen_presets")
    op.drop_index(op.f("ix_display_screens_device_token_hash"), table_name="display_screens")
    op.drop_index(op.f("ix_display_screens_job_id"), table_name="display_screens")
    op.drop_table("display_screens")
