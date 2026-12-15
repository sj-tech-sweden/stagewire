"""REST surface for display screens (issue #199).

Two routers. ``public_router`` has the one unauthenticated call: a display registers its token and
gets a pairing code, and it must work on a browser that has never logged in. ``router`` has
everything an operator does, and requires a manager or admin to change anything. Viewers can read
the screens and presets of a job.

Every change re-sends the affected screen its full config (``display.config``) and updates the job
room (``display.upsert`` / ``display.removed``), so open screens and operator tabs stay live
(AGENTS.md section 11). Banners are not stored: they are pushed once to the screens they target.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio.models import ProductionJob
from app.domains.audio.ws import publish_job_event
from app.domains.auth.deps import get_current_user, require_editor
from app.domains.display import linecheck, presets, schemas, service
from app.domains.display.models import DisplayScreen
from app.domains.display.service import DisplayError
from app.domains.display.ws import announce, manager, publish_display_event

public_router = APIRouter(tags=["display"])
router = APIRouter(tags=["display"], dependencies=[Depends(get_current_user)])


async def display_error_handler(_request: Any, exc: DisplayError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


async def _require_job(db: AsyncSession, job_id: uuid.UUID) -> None:
    if await db.get(ProductionJob, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")


async def _screen_in_job(
    db: AsyncSession, job_id: uuid.UUID, screen_id: uuid.UUID
) -> DisplayScreen:
    screen = await service.get_screen(db, screen_id)
    if screen is None or screen.job_id != job_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Screen not found in this job")
    return screen


async def _push_config(db: AsyncSession, screen: DisplayScreen) -> None:
    await publish_display_event(
        screen.id,
        {"type": "display.config", "payload": await service.build_config(db, screen)},
    )
    await announce(screen)


@public_router.post("/display/pairing", status_code=status.HTTP_201_CREATED)
async def start_pairing(
    payload: schemas.PairingRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    screen = await service.register_pairing(db, payload.device_token)
    claimed = screen.job_id is not None
    return {
        "screen_id": str(screen.id),
        "claimed": claimed,
        "pairing_code": None if claimed else screen.pairing_code,
        "expires_at": None
        if claimed or screen.pairing_expires_at is None
        else screen.pairing_expires_at.isoformat(),
    }


@router.get("/display/screens")
async def list_screens(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _require_job(db, job_id)
    return [
        service.screen_read(screen, connected=manager.connected(str(screen.id)))
        for screen in await service.list_screens(db, job_id)
    ]


@router.post("/display/claim", dependencies=[Depends(require_editor)])
async def claim_screen(payload: schemas.ClaimRequest, db: AsyncSession = Depends(get_db)) -> dict:
    await _require_job(db, payload.job_id)
    screen = await service.claim(
        db,
        pairing_code=payload.pairing_code,
        job_id=payload.job_id,
        name=payload.name,
        preset_id=payload.preset_id,
    )
    await publish_display_event(
        screen.id,
        {
            "type": "display.claimed",
            "payload": {"screen_id": str(screen.id), "job_id": str(screen.job_id)},
        },
    )
    await announce(screen)
    return service.screen_read(screen, connected=manager.connected(str(screen.id)))


@router.patch("/display/screens/{screen_id}", dependencies=[Depends(require_editor)])
async def update_screen(
    screen_id: uuid.UUID,
    payload: schemas.ScreenUpdate,
    job_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    screen = await _screen_in_job(db, job_id, screen_id)
    if payload.name is not None:
        screen.name = payload.name.strip()
    if payload.preset_id is not None:
        if await service.preset_for(db, job_id, payload.preset_id) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That preset does not exist")
        screen.active_preset_id = payload.preset_id
    if payload.locale is not None:
        screen.locale = payload.locale
    if payload.custom_layout is not None:
        try:
            screen.custom_layout_json = (
                presets.validate_grid(payload.custom_layout) if payload.custom_layout else {}
            )
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await db.commit()
    await db.refresh(screen)
    await _push_config(db, screen)
    return service.screen_read(screen, connected=manager.connected(str(screen.id)))


@router.delete(
    "/display/screens/{screen_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_editor)],
)
async def unpair_screen(
    screen_id: uuid.UUID, job_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> Response:
    screen = await _screen_in_job(db, job_id, screen_id)
    # Tell the screen first, while its socket is still attached, then revoke the token.
    await publish_display_event(screen.id, {"type": "display.unpaired", "payload": {}})
    await service.unpair(db, screen)
    await publish_job_event(job_id, "display.removed", {"id": str(screen_id)})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/display/screens/preset", dependencies=[Depends(require_editor)])
async def switch_presets(
    payload: schemas.BulkPreset, db: AsyncSession = Depends(get_db)
) -> list[dict]:
    await _require_job(db, payload.job_id)
    if await service.preset_for(db, payload.job_id, payload.preset_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That preset does not exist")
    switched = []
    for screen_id in payload.screen_ids:
        screen = await _screen_in_job(db, payload.job_id, screen_id)
        screen.active_preset_id = payload.preset_id
        await db.commit()
        await db.refresh(screen)
        await _push_config(db, screen)
        switched.append(service.screen_read(screen, connected=manager.connected(str(screen.id))))
    return switched


@router.post(
    "/display/screens/banner",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_editor)],
)
async def send_banner(payload: schemas.BulkBanner, db: AsyncSession = Depends(get_db)) -> dict:
    await _require_job(db, payload.job_id)
    screens = await service.list_screens(db, payload.job_id)
    if payload.screen_ids is not None:
        wanted = set(payload.screen_ids)
        screens = [s for s in screens if s.id in wanted]
        if len(screens) != len(wanted):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "A screen is not in this job")
    banner = {
        "id": str(uuid.uuid4()),
        "text": payload.text,
        "tone": payload.tone,
        "seconds": payload.seconds,
    }
    for screen in screens:
        await publish_display_event(screen.id, {"type": "display.banner", "payload": banner})
    return {"banner": banner, "screen_ids": [str(s.id) for s in screens]}


@router.get("/display/presets")
async def list_presets(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _require_job(db, job_id)
    return await service.list_presets(db, job_id)


@router.post(
    "/display/presets", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_editor)]
)
async def create_preset(payload: schemas.PresetCreate, db: AsyncSession = Depends(get_db)) -> dict:
    await _require_job(db, payload.job_id)
    row = await service.create_preset(db, payload.job_id, payload.name, payload.grid)
    return {"id": str(row.id), "name": row.name, "grid": row.grid_config_json, "builtin": False}


@router.get("/display/preview")
async def preview(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> dict:
    await _require_job(db, job_id)
    return await service.preview_data(db, job_id)


@router.patch("/display/presets/{preset_id}", dependencies=[Depends(require_editor)])
async def update_preset(
    preset_id: uuid.UUID,
    payload: schemas.PresetUpdate,
    job_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_job(db, job_id)
    row = await service.update_preset(db, job_id, preset_id, payload.name, payload.grid)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Preset not found in this job")
    # Every screen on this view gets the new layout straight away.
    for screen in await service.list_screens(db, job_id):
        if screen.active_preset_id == str(preset_id):
            await _push_config(db, screen)
    return {"id": str(row.id), "name": row.name, "grid": row.grid_config_json, "builtin": False}


@router.delete(
    "/display/presets/{preset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_editor)],
)
async def delete_preset(
    preset_id: uuid.UUID, job_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> Response:
    await _require_job(db, job_id)
    if not await service.delete_preset(db, job_id, preset_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Preset not found in this job")
    for screen in await service.list_screens(db, job_id):
        await _push_config(db, screen)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Line-check checklist (issue #344) ------------------------------------------------------------
# A check belongs to one channel list of a job. Anyone who can read the job can see it; starting,
# resetting and ending it change what the crew sees, so they need an editor like the screens do.


async def _require_list(db: AsyncSession, job_id: uuid.UUID, list_id: uuid.UUID) -> None:
    from app.domains.graph import audio_native

    await _require_job(db, job_id)
    if await audio_native.find_node(db, audio_native.LIST, list_id, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")


@router.get("/display/line-check")
async def get_line_check(
    job_id: uuid.UUID, list_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> dict:
    await _require_list(db, job_id, list_id)
    return await linecheck.state(job_id, list_id)


@router.post("/display/line-check", dependencies=[Depends(require_editor)])
async def start_line_check(
    job_id: uuid.UUID, list_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> dict:
    """Start a line check, or start it over (nothing ticked)."""
    await _require_list(db, job_id, list_id)
    return await linecheck.start(db, job_id, list_id)


@router.delete("/display/line-check", dependencies=[Depends(require_editor)])
async def end_line_check(
    job_id: uuid.UUID, list_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> dict:
    await _require_list(db, job_id, list_id)
    return await linecheck.end(db, job_id, list_id)
