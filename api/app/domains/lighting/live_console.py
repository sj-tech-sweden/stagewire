"""Live light straight from a lighting console that is connected to the job (Stagewire Console).

The console opens the job's own socket (``/ws/jobs/{id}``) as an editor and sends:

- ``lighting.console.hello`` ``{name}`` when it connects and every ``HELLO_SECONDS`` after, so the
  3D view knows it is there. The job room hears ``lighting.console.status`` when that changes.
- ``lighting.console.frame``, the levels of one universe, in the same shape as Link's
  ``lighting.monitor.frame`` (whole ``levels`` or ``changes``). It goes to the views that show live
  DMX (``dmx_room``) as an ordinary ``lighting.monitor.frame``, so they draw it the same way.

It only sends while someone looks: a view's ``lighting.monitor.follow`` (repeated while it is open)
becomes ``lighting.console.wanted`` ``{seconds}`` for the console, which then sends every universe
whole at once and stops when that time is up. No Link, Art-Net or sACN is needed for it.
"""

import json
import time
import uuid

from fastapi import APIRouter, Depends
from pydantic import ValidationError

from app.domains.auth.deps import get_current_user
from app.domains.lighting.network import MonitorFrame

router = APIRouter(tags=["lighting"], dependencies=[Depends(get_current_user)])

HELLO_SECONDS = 10
# a console that says nothing for this long is gone (its computer lost the network)
GONE_SECONDS = 25
WANTED_SECONDS = 25
# one view asks at most this often, however often its socket says "follow"
ASK_AGAIN_SECONDS = 2


def _console_key(job_id) -> str:
    return f"stagewire:lighting:console:{job_id}"


def _wanted_key(job_id) -> str:
    return f"stagewire:lighting:console-wanted:{job_id}"


async def console_of(job_id) -> dict:
    """``{online, name}`` of the console connected to the job, whichever worker holds its socket."""
    from app.domains.audio.ws import realtime_bus

    raw = await realtime_bus.cache_get(_console_key(job_id))
    return {"online": True, "name": json.loads(raw)["name"]} if raw else {"online": False}


async def want(job_id: str, state: dict) -> None:
    """A view shows live DMX: ask the console, if there is one, to send for a while."""
    from app.domains.audio.ws import publish_job_event, realtime_bus

    now = time.monotonic()
    if now - state.get("asked_at", float("-inf")) < ASK_AGAIN_SECONDS:
        return
    state["asked_at"] = now
    # kept for a console that connects while a view is already open
    await realtime_bus.cache_set(_wanted_key(job_id), "1", WANTED_SECONDS)
    if await realtime_bus.cache_get(_console_key(job_id)):
        await publish_job_event(job_id, "lighting.console.wanted", {"seconds": WANTED_SECONDS})


async def receive(job_id: str, kind: str, payload, state: dict) -> None:
    from app.domains.audio.ws import publish_job_event, publish_monitor_frame, realtime_bus

    payload = payload if isinstance(payload, dict) else {}
    if kind == "lighting.console.hello":
        # ``console`` tells this socket apart from another console's on the same job
        mine = state.setdefault("console", uuid.uuid4().hex)
        name = str(payload.get("name") or "Console")[:80]
        before = await console_of(job_id)
        await realtime_bus.cache_set(
            _console_key(job_id), json.dumps({"name": name, "socket": mine}), GONE_SECONDS
        )
        if before != {"online": True, "name": name}:
            await publish_job_event(
                job_id, "lighting.console.status", {"online": True, "name": name}
            )
        if not state.get("greeted"):
            state["greeted"] = True
            if await realtime_bus.cache_get(_wanted_key(job_id)):
                await publish_job_event(
                    job_id, "lighting.console.wanted", {"seconds": WANTED_SECONDS}
                )
    elif kind == "lighting.console.frame" and state.get("console"):
        try:
            frame = MonitorFrame.model_validate(payload)
        except ValidationError:
            return
        await publish_monitor_frame(
            job_id, frame.model_dump(mode="json", exclude={"context", "job_id"}, exclude_none=True)
        )


async def gone(job_id: str, state: dict) -> None:
    """The console's socket closed: say so now, unless another console has taken its place."""
    from app.domains.audio.ws import publish_job_event, realtime_bus

    raw = await realtime_bus.cache_get(_console_key(job_id))
    if raw and json.loads(raw).get("socket") == state["console"]:
        await realtime_bus.cache_delete(_console_key(job_id))
        await publish_job_event(job_id, "lighting.console.status", {"online": False})


@router.get("/jobs/{job_id}/lighting/console")
async def read_console(job_id: uuid.UUID) -> dict:
    """Is a console connected to the job? Read when a view opens; the job room says the rest."""
    return await console_of(job_id)
