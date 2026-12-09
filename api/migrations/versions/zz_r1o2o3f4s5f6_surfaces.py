"""venue + job roofs and floors as surfaces (issue #269, phase 1)

Revision ID: r1o2o3f4s5f6
Revises: v1e2n3u4e5r6
Create Date: 2026-12-09

A venue's roofs and floors become planar polygon surfaces with a height per corner (JSON list,
see ``app/domains/audio/surfaces.py``); jobs get a snapshot when a venue is assigned. No data is
written: an empty list means the surfaces are derived from the footprint, ceiling and deck fields
until someone draws them, so existing venues and plots read exactly as before.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "r1o2o3f4s5f6"
down_revision: str | None = "v1e2n3u4e5r6"
branch_labels: str | None = None
depends_on: str | None = None

_JSON_DEFAULT = sa.text("'[]'")


def upgrade() -> Sequence:
    op.add_column(
        "venues", sa.Column("surfaces", sa.JSON(), nullable=False, server_default=_JSON_DEFAULT)
    )
    op.add_column(
        "production_jobs",
        sa.Column("venue_surfaces", sa.JSON(), nullable=False, server_default=_JSON_DEFAULT),
    )


def downgrade() -> Sequence:
    op.drop_column("production_jobs", "venue_surfaces")
    op.drop_column("venues", "surfaces")
