"""stockwire venue link, rental-owned job details, venue_name derived from the venue

Revision ID: s3w4v5e6n7u8
Revises: l2o3c4a5l6e7
Create Date: 2026-12-14

#293. ``venues.stockwire_venue_id`` remembers which stockwire-rental venue a Stagewire venue is, so
only the first job at a venue asks. The job gets the details stockwire-rental owns once linked
(customer, contact, location in the venue, the rental status and when it was last refreshed); they
are plain strings with ``""`` as the explicit server default so existing rows are valid.

A job's ``venue_name`` is now the name of its linked venue (the API refuses another value while a
venue is linked and a venue rename rewrites it), so existing jobs are aligned to their venue here.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "s3w4v5e6n7u8"
down_revision: str | None = "l2o3c4a5l6e7"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

_JOB_TEXT_COLUMNS = (
    ("company_name", 255),
    ("contact_name", 255),
    ("location_in_venue", 255),
    ("stockwire_status", 32),
)


def upgrade() -> None:
    op.add_column("venues", sa.Column("stockwire_venue_id", sa.String(length=64), nullable=True))
    op.create_index(
        op.f("ix_venues_stockwire_venue_id"), "venues", ["stockwire_venue_id"], unique=True
    )
    for name, length in _JOB_TEXT_COLUMNS:
        op.add_column(
            "production_jobs",
            sa.Column(name, sa.String(length=length), nullable=False, server_default=""),
        )
    op.add_column(
        "production_jobs",
        sa.Column("stockwire_synced_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Align every venue-linked job's venue_name with its venue (it could have been typed over, or
    # the venue renamed since it was assigned). Correlated subquery: portable across Postgres and
    # SQLite, unlike UPDATE ... FROM.
    op.execute(
        """
        UPDATE production_jobs
        SET venue_name = (SELECT venues.name FROM venues WHERE venues.id = production_jobs.venue_id)
        WHERE venue_id IS NOT NULL
          AND EXISTS (SELECT 1 FROM venues WHERE venues.id = production_jobs.venue_id)
        """
    )


def downgrade() -> None:
    op.drop_column("production_jobs", "stockwire_synced_at")
    for name, _length in reversed(_JOB_TEXT_COLUMNS):
        op.drop_column("production_jobs", name)
    op.drop_index(op.f("ix_venues_stockwire_venue_id"), table_name="venues")
    op.drop_column("venues", "stockwire_venue_id")
