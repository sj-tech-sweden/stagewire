"""Make the database match the models where the two had drifted apart

Revision ID: d1r2i3f4t5s6
Revises: l2o3o4k5s6r7
Create Date: 2026-12-30

``alembic check`` listed these differences (whole-app review 2026-12-30). Each one goes the way the
code expects:

- ``created_at`` / ``updated_at`` that every write fills, and ``sync_utilities.capabilities`` /
  ``settings`` that default to ``{}``, become NOT NULL, after any NULL is filled in;
- ``stockwire_requirement_links.job_id`` becomes nullable: a link may belong to a venue's base rig
  instead (``venue_id``, migration i3s4t5u6v7w8), as the model says;
- the job index of ``video_discovered_devices`` gets the name the model gives it.

``tests/test_migrations.py`` now runs ``alembic check`` after the upgrade, so a new difference
fails CI instead of waiting for a review.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1r2i3f4t5s6"
down_revision: str | Sequence[str] | None = "l2o3o4k5s6r7"
branch_labels: str | None = None
depends_on: str | None = None

TIMES = (
    ("connector_kinds", "created_at"),
    ("display_screens", "created_at"),
    ("display_screens", "updated_at"),
    ("history_entries", "created_at"),
    ("screen_presets", "created_at"),
    ("shure_receiver_models", "created_at"),
    ("shure_rf_bands", "created_at"),
)
JSONS = (("sync_utilities", "capabilities"), ("sync_utilities", "settings"))


def upgrade() -> None:
    for table, column in TIMES:
        op.execute(f"UPDATE {table} SET {column} = now() WHERE {column} IS NULL")
        op.alter_column(
            table, column, existing_type=sa.DateTime(timezone=True), nullable=False
        )
    for table, column in JSONS:
        op.execute(f"UPDATE {table} SET {column} = '{{}}' WHERE {column} IS NULL")
        op.alter_column(table, column, existing_type=sa.JSON(), nullable=False)
    op.alter_column(
        "stockwire_requirement_links", "job_id", existing_type=sa.Uuid(), nullable=True
    )
    op.drop_index("ix_video_discovered_job_id", table_name="video_discovered_devices")
    op.create_index(
        op.f("ix_video_discovered_devices_job_id"),
        "video_discovered_devices",
        ["job_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_video_discovered_devices_job_id"), table_name="video_discovered_devices"
    )
    op.create_index(
        "ix_video_discovered_job_id", "video_discovered_devices", ["job_id"], unique=False
    )
    # a venue's link has no job: it can't be kept under NOT NULL
    op.execute("DELETE FROM stockwire_requirement_links WHERE job_id IS NULL")
    op.alter_column(
        "stockwire_requirement_links", "job_id", existing_type=sa.Uuid(), nullable=False
    )
    for table, column in JSONS:
        op.alter_column(table, column, existing_type=sa.JSON(), nullable=True)
    for table, column in TIMES:
        op.alter_column(table, column, existing_type=sa.DateTime(timezone=True), nullable=True)
