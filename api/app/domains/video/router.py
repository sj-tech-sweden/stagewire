from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio import service as audio_service
from app.domains.auth.deps import get_current_user
from app.domains.graph.video_readers import load_video_lists
from app.domains.video import schemas, service

# Video lists are authored on the graph (/jobs/{id}/graph/video-*); these endpoints only read them,
# in the shapes the reports page and the exports already use.
router = APIRouter(tags=["video"], dependencies=[Depends(get_current_user)])


async def _publish_device(db: AsyncSession, job_id: UUID, device_id: UUID) -> None:
    """Send the device's row to everyone in the job after a video config or streaming write.

    These settings live in the device's ``attributes["video"]``, so the regular
    ``graph.device.upsert`` keeps every open workspace current (AGENTS.md rule 11); the video editor
    reloads its config and streaming profiles when it sees that part of the device change. The
    secret itself is never in the payload (it is stored in its own row). Lazy import, like
    ``shure.service.device_payload``, keeps the graph/video imports acyclic."""
    from app.domains.audio.ws import publish_job_event
    from app.domains.graph.router import _device_payload

    device = await _device_or_404(db, job_id, device_id)
    await db.refresh(device)
    await publish_job_event(job_id, "graph.device.upsert", _device_payload(device))


async def _job_or_404(db: AsyncSession, job_id: UUID) -> None:
    if await audio_service.get_job(db, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")


@router.get("/jobs/{job_id}/video-patch-sheets", response_model=list[schemas.VideoSheet])
async def list_video_patch_sheets(job_id: UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _job_or_404(db, job_id)
    return await service.build_video_sheets(db, job_id, await load_video_lists(db, job_id))


@router.get("/jobs/{job_id}/video-lists", response_model=list[schemas.VideoInputListRead])
async def list_video_lists(
    job_id: UUID, db: AsyncSession = Depends(get_db)
) -> list[schemas.VideoInputListRead]:
    await _job_or_404(db, job_id)
    lists = await load_video_lists(db, job_id)
    return [schemas.VideoInputListRead.model_validate(lst) for lst in lists]


# --- Switcher / recorder / encoder integration --------------------------------------------


async def _device_or_404(db: AsyncSession, job_id: UUID, device_id: UUID):
    from app.domains.video import integration

    try:
        return await integration.get_device(db, job_id, device_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get(
    "/jobs/{job_id}/video/devices/{device_id}/config", response_model=schemas.DeviceVideoConfig
)
async def get_video_device_config(
    job_id: UUID, device_id: UUID, db: AsyncSession = Depends(get_db)
) -> schemas.DeviceVideoConfig:
    await _job_or_404(db, job_id)
    from app.domains.video import integration

    return integration.config_of(await _device_or_404(db, job_id, device_id))


@router.patch(
    "/jobs/{job_id}/video/devices/{device_id}/config", response_model=schemas.DeviceVideoConfig
)
async def update_video_device_config(
    job_id: UUID,
    device_id: UUID,
    payload: schemas.DeviceVideoConfigUpdate,
    db: AsyncSession = Depends(get_db),
) -> schemas.DeviceVideoConfig:
    await _job_or_404(db, job_id)
    from app.domains.video import integration

    saved = await integration.save_config(db, await _device_or_404(db, job_id, device_id), payload)
    await _publish_device(db, job_id, device_id)
    return saved


@router.post(
    "/jobs/{job_id}/video/devices/{device_id}/specs", response_model=schemas.DeviceVideoConfig
)
async def apply_rental_video_specs(
    job_id: UUID, device_id: UUID, db: AsyncSession = Depends(get_db)
) -> schemas.DeviceVideoConfig:
    """Best-effort apply of the device's Stockwire ``specs.video``; manual config stays intact."""
    await _job_or_404(db, job_id)
    from app.domains.stockwire.client import StockwireClient
    from app.domains.stockwire.config import load_integration_config
    from app.domains.video import capabilities, integration

    device = await _device_or_404(db, job_id, device_id)
    product_id = device.stockwire_product_id
    if not product_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Device has no Stockwire product")
    # The saved integration key and URL, like every other Stockwire read: products that are not
    # public in stockwire-rental only give their full specs to an authenticated request.
    cfg = await load_integration_config(db)
    sw = StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])
    payload = await sw.get_video_specs(product_id)
    config = capabilities.from_rental(payload)
    if config is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No video spec available for this product")
    saved = await integration.save_config(
        db,
        device,
        schemas.DeviceVideoConfigUpdate.model_validate(config.model_dump(exclude={"spec_source"})),
    )
    await _publish_device(db, job_id, device_id)
    return saved


@router.get(
    "/jobs/{job_id}/video/devices/{device_id}/streaming",
    response_model=list[schemas.StreamingProfile],
)
async def list_streaming_profiles(
    job_id: UUID, device_id: UUID, db: AsyncSession = Depends(get_db)
) -> list[schemas.StreamingProfile]:
    await _job_or_404(db, job_id)
    from app.domains.video import integration

    return await integration.streaming_profiles(db, await _device_or_404(db, job_id, device_id))


@router.put(
    "/jobs/{job_id}/video/devices/{device_id}/streaming/{slot}",
    response_model=schemas.StreamingProfile,
)
async def put_streaming_profile(
    job_id: UUID,
    device_id: UUID,
    slot: str,
    payload: schemas.StreamingProfileUpdate,
    db: AsyncSession = Depends(get_db),
) -> schemas.StreamingProfile:
    await _job_or_404(db, job_id)
    from app.domains.video import integration

    saved = await integration.save_streaming_profile(
        db, await _device_or_404(db, job_id, device_id), slot, payload
    )
    await _publish_device(db, job_id, device_id)
    return saved


@router.delete(
    "/jobs/{job_id}/video/devices/{device_id}/streaming/{slot}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_streaming_profile(
    job_id: UUID, device_id: UUID, slot: str, db: AsyncSession = Depends(get_db)
) -> None:
    await _job_or_404(db, job_id)
    from app.domains.video import integration

    device = await _device_or_404(db, job_id, device_id)
    await integration.delete_streaming_profile(db, device, slot)
    await _publish_device(db, job_id, device_id)


@router.get("/jobs/{job_id}/video/validate", response_model=schemas.FormatValidation)
async def validate_video_formats(
    job_id: UUID, db: AsyncSession = Depends(get_db)
) -> schemas.FormatValidation:
    await _job_or_404(db, job_id)
    from app.domains.video import integration

    return await integration.validate_formats(db, job_id)


@router.post("/jobs/{job_id}/video/discovery", response_model=schemas.DiscoveredDevice)
async def ingest_video_discovery(
    job_id: UUID, payload: schemas.DiscoveryIngest, db: AsyncSession = Depends(get_db)
) -> schemas.DiscoveredDevice:
    await _job_or_404(db, job_id)
    from app.domains.video import integration

    try:
        return schemas.DiscoveredDevice.model_validate(
            await integration.ingest_discovery(db, job_id, payload)
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/jobs/{job_id}/video/discovered", response_model=list[schemas.DiscoveredDevice])
async def list_video_discovered(
    job_id: UUID, db: AsyncSession = Depends(get_db)
) -> list[schemas.DiscoveredDevice]:
    await _job_or_404(db, job_id)
    from app.domains.video import integration

    return [
        schemas.DiscoveredDevice.model_validate(row)
        for row in await integration.discovered_devices(db, job_id)
    ]


@router.post(
    "/jobs/{job_id}/video/discovered/{discovery_id}/assign",
    response_model=schemas.DiscoveredDevice,
)
async def assign_video_discovered(
    job_id: UUID,
    discovery_id: UUID,
    device_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> schemas.DiscoveredDevice:
    await _job_or_404(db, job_id)
    from app.domains.video import integration

    try:
        return schemas.DiscoveredDevice.model_validate(
            await integration.assign_discovered(db, job_id, discovery_id, device_id)
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
