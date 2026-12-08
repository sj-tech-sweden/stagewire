"""copy the soft patch onto chain hops as exact sockets (issue #263)

Revision ID: p2a3t4c5h6s7
Revises: f1g2h3i4j5k6
Create Date: 2026-12-08

Data only, no DDL. Chain points now carry exact ``in_port``/``in_socket`` (and ``out_port``/
``out_socket``), and the soft patch is derived from them. Jobs saved before that keep the socket
only in ``dsp_source`` / ``out_endpoints`` and the hop's "In 5" label; this fills the missing
fields on the hop (``patching.sockets_from_soft_patch``), so the chain is the source of truth
without waiting for the next graph sync. Existing values are never overwritten, so it is safe to
run again. Sockets the old data uses twice are not changed: they are counted per job in the log
and reported by ``GET /graph/validate`` (``socket_conflict``) for a person to resolve.
"""

import logging
from collections.abc import Sequence
from types import SimpleNamespace

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "p2a3t4c5h6s7"
down_revision: str | None = "f1g2h3i4j5k6"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

JSON = sa.JSON().with_variant(JSONB(), "postgresql")
devices = sa.table(
    "graph_devices",
    sa.column("id", sa.Uuid()),
    sa.column("job_id", sa.Uuid()),
    sa.column("kind", sa.String()),
    sa.column("name", sa.String()),
    sa.column("legacy_ref", sa.String()),
    sa.column("attributes", JSON),
    sa.column("ports", JSON),
)


def upgrade() -> None:
    from app.domains.graph import patching

    bind = op.get_bind()
    rows = bind.execute(
        sa.select(
            devices.c.id,
            devices.c.job_id,
            devices.c.kind,
            devices.c.name,
            devices.c.legacy_ref,
            devices.c.attributes,
            devices.c.ports,
        ).where(devices.c.job_id.is_not(None))
    ).all()
    by_job: dict = {}
    updated = 0
    for row in rows:
        attrs = row.attributes or {}
        if row.kind in (patching.CHANNEL, patching.OUTPUT):
            new = patching.sockets_from_soft_patch(row.kind, attrs)
            if new is not None:
                bind.execute(devices.update().where(devices.c.id == row.id).values(attributes=new))
                attrs = new
                updated += 1
        by_job.setdefault(row.job_id, []).append(
            SimpleNamespace(
                id=row.id,
                kind=row.kind,
                name=row.name,
                legacy_ref=row.legacy_ref,
                attributes=attrs,
                ports=row.ports or [],
            )
        )
    logger.info("patch sockets: copied the soft patch onto %d chain(s)", updated)
    # Hand-made cables count too, but a log line only needs the chain/soft-patch clashes: the
    # full report (cables included) is GET /graph/validate.
    for job_id, nodes in by_job.items():
        clashes = patching.Occupancy(nodes, []).clashes()
        if clashes:
            logger.warning(
                "patch sockets: job %s has %d socket conflict(s); see GET /graph/validate",
                job_id,
                len(clashes),
            )


def downgrade() -> None:
    # The copied fields are what the sync would write anyway (and old code ignores them).
    pass
