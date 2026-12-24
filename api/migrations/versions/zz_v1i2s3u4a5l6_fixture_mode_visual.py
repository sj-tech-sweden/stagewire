"""fixture_mode_visual: the channel layout the 3D view draws a fixture from

Revision ID: v1i2s3u4a5l6
Revises: s1h2a3r4e5l6
Create Date: 2026-12-24

Live lighting in the 3D view: Link streams what it hears on Art-Net/sACN, and the view needs to
know which channel of a mode is the dimmer, the colour, pan and tilt. Stored per fixture mode as
JSON ({channels, beam_deg, beam_full_deg, pan_deg, tilt_deg}); existing modes start with none.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "v1i2s3u4a5l6"
down_revision: str | None = "s1h2a3r4e5l6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "fixture_modes",
        sa.Column("visual", sa.JSON(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_column("fixture_modes", "visual")
