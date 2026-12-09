"""The console tab for a venue's Standard Base Rig (issue #267).

A venue's channel lists are graph nodes like a job's, and the console handlers
(``console_router``) and the list / bus / channel handlers the console tab uses (``router``) work
on them through the patching / console *context* (``graph.scope``): a job id, or a
``VenueScope``. So instead of a second copy of every handler, each one is registered again under
``/venues/{venue_id}/...`` with a thin twin that calls the job handler with
``job_id=VenueScope(venue_id)``.

- Paths: ``/jobs/{job_id}/<rest>`` becomes ``/venues/{venue_id}/<rest>``, same methods, body,
  query, response model and status code, so the web's ConsolePanel only swaps its URL prefix.
- After a successful write the venue's patch cables are redrawn (``VenueSyncRoute``, the
  counterpart of the job routes' ``MirrorToGraphRoute``).
- A handler twinned here must reach the job only through the context-aware helpers
  (``scope.require``, ``scope.publish``, ``audio_native`` / ``console_service`` / ``patching``
  with the ``job_id`` it was given). ``TWINNED_AUDIO`` lists the ``router`` handlers that do;
  every ``console_router`` handler does.
"""

import inspect
import logging
from collections.abc import Awaitable, Callable
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.routing import APIRoute

from app.core import db as db_mod
from app.domains.audio import console_router
from app.domains.audio import router as audio_router
from app.domains.auth.deps import get_current_user
from app.domains.graph.scope import VenueScope

logger = logging.getLogger(__name__)

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# The list / bus / channel handlers of ``audio.router`` the console tab calls, made context-safe
# for #267 (a scoped list / channel / bus lookup, ``scope.require``, ``scope.publish``).
TWINNED_AUDIO = {
    "list_channel_lists",
    "update_channel_list",
    "create_channel",
    "update_channel",
    "create_output",
    "create_outputs_batch",
    "update_output",
    "delete_output",
}


async def sync_venue_patch(venue_id: UUID) -> None:
    """Redraw a venue rig's patch cables after a console write (own session, never raises)."""
    from app.domains.graph.backfill import backfill_venue

    try:
        async with db_mod.SessionLocal() as db:
            await backfill_venue(db, venue_id)
    except Exception:  # noqa: BLE001 - the write already succeeded; the next write heals
        logger.exception("patch sync failed for venue %s", venue_id)


class VenueSyncRoute(APIRoute):
    """After a successful write under /venues/{venue_id}/..., redraw the venue's patch cables."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            response = await original(request)
            raw = request.path_params.get("venue_id")
            if raw and request.method in WRITE_METHODS and response.status_code < 300:
                try:
                    venue_id = UUID(str(raw))
                except ValueError:
                    return response
                await sync_venue_patch(venue_id)
            return response

        return handler


router = APIRouter(
    tags=["audio:console:venue"],
    dependencies=[Depends(get_current_user)],
    route_class=VenueSyncRoute,
)


def _twin(endpoint: Callable) -> Callable:
    """``endpoint`` with its ``job_id`` parameter replaced by ``venue_id`` (the venue's scope)."""
    signature = inspect.signature(endpoint, eval_str=True)
    params = [
        p.replace(name="venue_id", annotation=UUID) if p.name == "job_id" else p
        for p in signature.parameters.values()
    ]

    async def twin(**kwargs):
        venue_id = kwargs.pop("venue_id")
        return await endpoint(job_id=VenueScope(venue_id), **kwargs)

    twin.__signature__ = signature.replace(parameters=params)
    twin.__name__ = f"{endpoint.__name__}_venue"
    twin.__doc__ = endpoint.__doc__
    return twin


def _register(source: APIRouter, only: set[str] | None = None) -> None:
    for route in source.routes:
        if not isinstance(route, APIRoute) or "{job_id}" not in route.path:
            continue
        if only is not None and route.endpoint.__name__ not in only:
            continue
        router.add_api_route(
            route.path.replace("/jobs/{job_id}", "/venues/{venue_id}", 1),
            _twin(route.endpoint),
            methods=list(route.methods),
            response_model=route.response_model,
            status_code=route.status_code,
            name=f"{route.name}_venue",
        )


_register(console_router.router)
_register(audio_router.router, TWINNED_AUDIO)
