"""merge migration heads after main/feature merge

Revision ID: m4n5o6p7q8r9
Revises: j3k4l5m6n7o8, z2a3b4c5d6e7
Create Date: 2026-12-01

`main` added j3k4l5m6n7o8 (stockwire link source) from the old shared ancestor
while this branch continued with the sync-utility revisions. This merge joins
the two chains; it applies no schema changes of its own.
"""

from collections.abc import Sequence

revision: str = "m4n5o6p7q8r9"
down_revision: str | tuple[str, ...] = ("j3k4l5m6n7o8", "z2a3b4c5d6e7")
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> Sequence:
    pass


def downgrade() -> Sequence:
    pass
