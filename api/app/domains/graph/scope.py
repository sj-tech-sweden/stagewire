"""Which graph a patching / console operation works on: a job's, or a venue rig's (#267).

The patching core (``patching``), the console service and the console routes were written for a
job and take a ``job_id`` everywhere. A venue's Standard Base Rig patches exactly like a job, so
rather than give every function a second ``venue_id`` argument, the ``job_id`` slot carries a
*context*:

- a bare ``uuid.UUID`` is a job id, as before, so every existing caller keeps working;
- ``VenueScope(venue_id)`` is a venue rig.

Code that reads or writes rows narrows them with ``where(Model, ctx)``, stamps new rows with
``row_scope(ctx)`` and tells open pages with ``publish(ctx, ...)``, which goes to the job room
or the venue room (AGENTS.md section 11). ``split(ctx)`` gives the ``(job_id, venue_id)`` pair
the older ``scope_filter`` helpers take.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from app.domains.graph.models import scope_filter


@dataclass(frozen=True)
class VenueScope:
    """A venue's Standard Base Rig, passed where a job id would go."""

    venue_id: uuid.UUID


Ctx = uuid.UUID | VenueScope


def split(ctx: Ctx) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """``(job_id, venue_id)``: exactly one is set."""
    if isinstance(ctx, VenueScope):
        return None, ctx.venue_id
    return ctx, None


def is_venue(ctx: Ctx) -> bool:
    return isinstance(ctx, VenueScope)


def where(model: Any, ctx: Ctx):
    """The filter for rows of ``model`` (a graph device or edge) in this context."""
    return scope_filter(model, *split(ctx))


def row_scope(ctx: Ctx) -> dict:
    """The scope columns of a new row in this context."""
    job_id, venue_id = split(ctx)
    return {"job_id": job_id, "venue_id": venue_id}


def of_node(node: Any) -> Ctx:
    """The context a graph row belongs to."""
    return node.job_id if node.job_id is not None else VenueScope(node.venue_id)


async def publish(ctx: Ctx, kind: str, payload: Any) -> None:
    """Send a realtime event to the room of this context (job or venue)."""
    from app.domains.audio.ws import publish_job_event, publish_venue_event

    if isinstance(ctx, VenueScope):
        await publish_venue_event(ctx.venue_id, kind, payload)
    else:
        await publish_job_event(ctx, kind, payload)


async def require(db: Any, ctx: Ctx) -> None:
    """404 unless the job (or, for a ``VenueScope``, the venue) exists."""
    from fastapi import HTTPException, status

    if isinstance(ctx, VenueScope):
        from app.domains.venues import service as venue_service

        if await venue_service.get_venue(db, ctx.venue_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Venue not found")
        return
    from app.domains.audio import service as audio_service

    if await audio_service.get_job(db, ctx) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")
