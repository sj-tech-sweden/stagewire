"""Derive a job's graph edges inside the same save as the write that changed its nodes (#377).

Nodes are the data; some edges are derived from them (the audio patch from channel and output
points, plot element links, the power edge of a plugged device). ``backfill.derive_job_edges``
draws them. Every write on the job routes that are not graph-native (``audio/router.py``,
``audio/console_router.py``, ``lighting/router.py``, ``rigging/router.py``) must leave those edges
matching the nodes.

How it works:

- Those routers use ``DeriveEdgesRoute``. For a write (POST/PATCH/PUT/DELETE) under
  ``/jobs/{job_id}/...`` it puts the job id in ``derive_job`` before the handler runs.
- ``get_db`` copies it onto the request's session (``session.info["derive_job"]``), and the session
  class (``DerivingSession`` in ``core/db.py``) runs ``commit_with_derive`` instead of a plain
  commit. So the edges are derived in the same transaction, right before the handler's own
  commit: a failure fails the request (the write is rolled back and the user sees an error), and
  nobody can read the nodes without their edges.

Before this, a route class ran a full rebuild in a second session after the write had committed,
and only logged a failure ("the next read heals"). Sessions opened elsewhere (``SessionLocal()``
directly, background tasks) never derive: only the request's session carries the job id.

Concurrency: a job write holds the per-job lock (this process) for the whole request, and each of
its transactions takes the job's Postgres advisory lock (other workers) as it begins, before the
handler's first statement. Both are taken before any row lock, so two writes to one job queue
instead of deadlocking. A commit that wrote nothing skips the derive; a handler that commits
several times derives at each commit, so every committed state has matching edges.
"""

import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from uuid import UUID

from fastapi import Request, Response
from fastapi.routing import APIRoute
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}

# The job whose edges the current request's session derives on commit (None: plain commits).
derive_job: ContextVar[UUID | None] = ContextVar("derive_job", default=None)


class DeriveEdgesRoute(APIRoute):
    """A write under /jobs/{job_id}/... derives that job's edges in the same transaction."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            job_id = None
            if request.method in WRITE_METHODS:
                try:
                    job_id = UUID(str(request.path_params.get("job_id")))
                except ValueError:
                    job_id = None
            token = derive_job.set(job_id)
            try:
                if job_id is None:
                    return await original(request)
                from app.domains.graph.backfill import job_lock

                # Held for the whole write, before the handler touches a row: a write that
                # flushed and then waited for the lock at commit could deadlock with a derive
                # that needs those rows. The lock is re-entrant for this task.
                async with job_lock(job_id):
                    return await original(request)
            finally:
                derive_job.reset(token)

        return handler


async def commit_with_derive(
    db: AsyncSession, job_id: UUID, commit: Callable[[], Awaitable[None]]
) -> None:
    """Derive ``job_id``'s edges, then commit with ``commit`` (the session's plain commit).

    Realtime events for the edges and nodes the derive changed go out after the commit, so a
    client never hears of a row that was rolled back.
    """
    from app.domains.audio.models import ProductionJob
    from app.domains.graph.backfill import derive_job_edges, job_lock, publish_changes

    if await db.get(ProductionJob, job_id) is None:
        # a deleted job (or a 404 in the making): nothing left to derive
        await commit()
        return
    async with job_lock(job_id):  # already held by DeriveEdgesRoute; re-entrant
        db.info["in_derive"] = True
        try:
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                key = job_id.int & 0x7FFFFFFFFFFFFFFF
                await db.execute(text("select pg_advisory_xact_lock(:key)"), {"key": key})
            result = await derive_job_edges(db, job_id)
            await commit()
        finally:
            db.info["in_derive"] = False
            db.info.pop("written", None)
    try:
        await publish_changes(db, job_id, result)
    except Exception:  # the save is committed: a lost realtime event must not turn it into a 500
        logger.exception("graph events for job %s were not published", job_id)
