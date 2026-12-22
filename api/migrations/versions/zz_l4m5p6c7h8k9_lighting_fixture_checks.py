"""lighting_fixture_checks: the lamp check per job (#398)

Revision ID: l4m5p6c7h8k9
Revises: i1d2e3n4t5f6
Create Date: 2026-12-22

Each fixture in a job is marked OK or faulty, with a note; a faulty unit can be sent to Stockwire
as a defect report once (its id is kept).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "l4m5p6c7h8k9"
down_revision: str | None = "i1d2e3n4t5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lighting_fixture_checks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("production_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("fixture_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("checked_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stockwire_defect_id", sa.String(64), nullable=True),
        sa.Column("stockwire_sent_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("stockwire_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("job_id", "fixture_id", name="uq_lighting_fixture_check"),
    )
    op.create_index(
        "ix_lighting_fixture_checks_job_id", "lighting_fixture_checks", ["job_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_lighting_fixture_checks_job_id", table_name="lighting_fixture_checks")
    op.drop_table("lighting_fixture_checks")
