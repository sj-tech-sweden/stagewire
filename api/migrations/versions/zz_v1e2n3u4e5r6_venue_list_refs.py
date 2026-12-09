"""clear the device: ref old whole-rig saves put on venue list nodes (issue #267)

Revision ID: v1e2n3u4e5r6
Revises: p2a3t4c5h6s7
Create Date: 2026-12-09

Data only, no DDL. Before #267, saving a venue's whole base rig (``PUT /venues/{id}/graph``)
stamped ``legacy_ref = 'device:<id>'`` on every node, its channel lists, channels and buses
included. The list reader skips nodes with a ``legacy_ref``, so those lists stayed out of the new
console tab and out of the copy into jobs. This clears that ref on venue list nodes
(``base_rig.stale_native_refs``). Safe to run again. Downgrade does nothing: the old refs were
wrong, and nothing reads them.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "v1e2n3u4e5r6"
down_revision: str | None = "p2a3t4c5h6s7"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    from app.domains.venues.base_rig import stale_native_refs

    op.get_bind().execute(stale_native_refs())


def downgrade() -> None:
    pass
