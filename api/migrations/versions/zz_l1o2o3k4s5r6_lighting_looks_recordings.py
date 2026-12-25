"""lighting_looks_recordings: shared looks, recorded DMX and GDTF 3D models for the 3D view

Revision ID: l1o2o3k4s5r6
Revises: v1i2s3u4a5l6
Create Date: 2026-12-25

Looks were kept per browser; now they belong to the job so the whole crew sees them. Recordings
hold DMX the Link heard, played back in the 3D view without a desk (gzip'd JSON frames). A fixture
type filled from a GDTF keeps the GDTF's 3D model (geometry tree + glb meshes) for its body.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "l1o2o3k4s5r6"
down_revision: str | None = "v1i2s3u4a5l6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lighting_looks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("production_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(80), nullable=False, server_default=""),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("data", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("updated_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_lighting_looks_job_id", "lighting_looks", ["job_id"])
    op.create_table(
        "lighting_recordings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("production_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(80), nullable=False, server_default=""),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("universes", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("frame_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_lighting_recordings_job_id", "lighting_recordings", ["job_id"])
    op.add_column(
        "fixture_types",
        sa.Column("has_model", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "fixture_type_models",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "fixture_type_id",
            sa.Uuid(),
            sa.ForeignKey("fixture_types.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("parts", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("files", sa.LargeBinary(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("fixture_type_models")
    op.drop_column("fixture_types", "has_model")
    op.drop_index("ix_lighting_recordings_job_id", table_name="lighting_recordings")
    op.drop_table("lighting_recordings")
    op.drop_index("ix_lighting_looks_job_id", table_name="lighting_looks")
    op.drop_table("lighting_looks")
