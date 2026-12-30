import asyncio
import os
from types import SimpleNamespace
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.domains.audio import service as audio_service
from app.domains.audio.ws import publish_job_event, publish_venue_event
from app.domains.auth.deps import get_current_user
from app.domains.graph.derive import DeriveEdgesRoute
from app.domains.lighting import importers, schemas, service
from app.domains.lighting.models import FixtureType
from app.domains.rigging import service as rigging_service

router = APIRouter(
    tags=["lighting"], dependencies=[Depends(get_current_user)], route_class=DeriveEdgesRoute
)

IMPORT_FORMATS = {".csv": importers.parse_csv, ".mvr": importers.parse_mvr}


async def _job_or_404(db: AsyncSession, job_id: UUID) -> None:
    if await audio_service.get_job(db, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")


async def _fixture_or_404(db: AsyncSession, job_id: UUID, fixture_id: UUID) -> SimpleNamespace:
    await _job_or_404(db, job_id)
    fixture = await service.get_fixture(db, job_id, fixture_id)
    if fixture is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fixture not found")
    return fixture


async def _check_links(db: AsyncSession, job_id: UUID, data: dict) -> None:
    if data.get("rigging_point_id") is not None:
        if await rigging_service.get_point(db, job_id, data["rigging_point_id"]) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Rigging point not found")
    if data.get("power_node_id") is not None:
        if await rigging_service.get_node(db, job_id, data["power_node_id"]) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Power node not found")


async def _type_or_404(
    db: AsyncSession, type_id: UUID, job_id: UUID | None = None, venue_id: UUID | None = None
) -> FixtureType:
    if job_id is not None:
        await _job_or_404(db, job_id)
    else:
        await _venue_or_404(db, venue_id)
    fixture_type = await service.get_type(db, job_id=job_id, type_id=type_id, venue_id=venue_id)
    if fixture_type is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fixture type not found")
    return fixture_type


async def _venue_or_404(db: AsyncSession, venue_id: UUID | None) -> None:
    from app.domains.venues import service as venue_service

    if venue_id is None or await venue_service.get_venue(db, venue_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venue not found")


def _event_payload(obj):
    """Return a JSON-serializable realtime payload for ``obj``.

    The publish path runs ``json.dumps`` on the payload (see ``manager.broadcast``),
    so it must be a Pydantic ``Read`` schema or a plain dict. Several lighting service
    methods hand back the SQLAlchemy ORM object, which is neither — passing it would
    raise inside the websocket broadcast and 500 the originating write. Convert the two
    ORM types we publish here into their ``Read`` schema (``from_attributes=True``).
    """
    if hasattr(obj, "model_dump") or isinstance(obj, dict):
        return obj
    from app.domains.lighting.models import FixtureMode, FixtureType

    if isinstance(obj, FixtureType):
        return schemas.FixtureTypeRead.model_validate(obj)
    if isinstance(obj, FixtureMode):
        return schemas.FixtureModeRead.model_validate(obj)
    return obj


async def _publish(job_id: UUID | None, venue_id: UUID | None, event_type: str, payload) -> None:
    """Emit a realtime event to the correct scope (job or venue).

    AGENTS.md §11 requires every shared mutation to broadcast; the fixture library is
    shared by jobs and venues, so the event must reach the room the editor is in.
    """
    payload = _event_payload(payload)
    if venue_id is not None:
        await publish_venue_event(venue_id, event_type, payload)
    else:
        await publish_job_event(job_id, event_type, payload)


async def publish_fixture_nodes(job_id: UUID | None, venue_id: UUID | None, nodes: list) -> None:
    """Tell the room about fixtures a library change gave another channel count
    (``service.follow_mode_footprint``): the plot and the Lights tab read fixtures from the graph
    store, which ``graph.device.upsert`` keeps current. Call it after the commit."""
    from app.domains.graph.router import _device_payload

    for node in nodes:
        await _publish(job_id, venue_id, "graph.device.upsert", _device_payload(node))


async def _reads(db: AsyncSession, job_id: UUID, fixtures: list) -> list[schemas.FixtureRead]:
    names = {str(d.id): d.name for d in await audio_service.list_devices(db, job_id)}
    flags = service.dmx_flags(fixtures)
    reads = []
    for fixture in fixtures:
        read = schemas.FixtureRead.model_validate(fixture)
        read.device_name = names.get(str(fixture.device_id)) if fixture.device_id else None
        read.dmx_conflict, read.dmx_overflow = flags[fixture.id]
        reads.append(read)
    return reads


async def _read(db: AsyncSession, job_id: UUID, fixture) -> schemas.FixtureRead:
    reads = await _reads(db, job_id, await service.list_fixtures(db, job_id))
    return next(read for read in reads if read.id == fixture.id)


@router.get("/jobs/{job_id}/fixtures", response_model=list[schemas.FixtureRead])
async def list_fixtures(
    job_id: UUID, db: AsyncSession = Depends(get_db)
) -> list[schemas.FixtureRead]:
    await _job_or_404(db, job_id)
    return await _reads(db, job_id, await service.list_fixtures(db, job_id))


@router.post(
    "/jobs/{job_id}/fixtures",
    response_model=schemas.FixtureRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_fixture(
    job_id: UUID,
    payload: schemas.FixtureCreate,
    db: AsyncSession = Depends(get_db),
) -> schemas.FixtureRead:
    await _job_or_404(db, job_id)
    data = payload.model_dump(exclude_unset=True)
    await _check_links(db, job_id, data)
    fixture = await service.create_fixture(db, job_id, data)
    read = await _read(db, job_id, fixture)
    await publish_job_event(job_id, "lighting.fixture.upsert", read)
    return read


@router.patch("/jobs/{job_id}/fixtures/{fixture_id}", response_model=schemas.FixtureRead)
async def update_fixture(
    job_id: UUID,
    fixture_id: UUID,
    payload: schemas.FixtureUpdate,
    db: AsyncSession = Depends(get_db),
) -> schemas.FixtureRead:
    fixture = await _fixture_or_404(db, job_id, fixture_id)
    data = payload.model_dump(exclude_unset=True)
    await _check_links(db, job_id, data)
    fixture = await service.update_fixture(db, job_id, fixture, data)
    read = await _read(db, job_id, fixture)
    await publish_job_event(job_id, "lighting.fixture.upsert", read)
    return read


@router.delete("/jobs/{job_id}/fixtures/{fixture_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_fixture(
    job_id: UUID, fixture_id: UUID, db: AsyncSession = Depends(get_db)
) -> None:
    fixture = await _fixture_or_404(db, job_id, fixture_id)
    await service.delete_fixture(db, fixture)
    await publish_job_event(job_id, "lighting.fixture.delete", {"id": str(fixture_id)})


@router.post("/jobs/{job_id}/fixtures/import", response_model=schemas.FixtureImportResult)
async def import_fixtures(
    job_id: UUID,
    file: UploadFile = File(...),
    clear_imported: bool = True,
    db: AsyncSession = Depends(get_db),
) -> schemas.FixtureImportResult:
    await _job_or_404(db, job_id)
    name = (file.filename or "").lower()
    ext = next((e for e in IMPORT_FORMATS if name.endswith(e)), None)
    if ext is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Import a .csv or .mvr file")
    # Its own limit, not the 5 MB image one: an MVR carries every GDTF of the rig, 3D models
    # included, and real ones run to hundreds of MB. Starlette has already spooled the upload to a
    # temp file, so the size is read from there and an MVR is parsed straight from that file
    # instead of being copied into memory first.
    limit = get_settings().max_fixture_import_bytes
    spool = file.file
    spool.seek(0, os.SEEK_END)
    size = spool.tell()
    spool.seek(0)
    if size > limit:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"The file is larger than {limit // (1024 * 1024)} MB",
        )
    try:
        source = spool if ext == ".mvr" else spool.read()
        rows, errors = await asyncio.to_thread(IMPORT_FORMATS[ext], source)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    created, devices_created, cleared = await service.import_rows(db, job_id, rows, clear_imported)
    await publish_job_event(
        job_id,
        "lighting.fixture.imported",
        {"job_id": str(job_id), "created_count": created, "cleared": cleared},
    )
    return schemas.FixtureImportResult(
        created=created, devices_created=devices_created, cleared=cleared, errors=errors
    )


@router.get("/jobs/{job_id}/fixture-types/{type_id}/model")
async def get_job_type_model(job_id: UUID, type_id: UUID, db: AsyncSession = Depends(get_db)):
    """The type's 3D model from its GDTF (geometry tree + base64 glb meshes), for its body."""
    fixture_type = await _type_or_404(db, type_id, job_id=job_id)
    model = await service.get_model(db, fixture_type)
    if model is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This fixture type has no 3D model")
    return model


@router.get("/venues/{venue_id}/fixture-types/{type_id}/model")
async def get_venue_type_model(venue_id: UUID, type_id: UUID, db: AsyncSession = Depends(get_db)):
    fixture_type = await _type_or_404(db, type_id, venue_id=venue_id)
    model = await service.get_model(db, fixture_type)
    if model is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This fixture type has no 3D model")
    return model


@router.get("/jobs/{job_id}/fixture-types", response_model=list[schemas.FixtureTypeRead])
async def list_types(job_id: UUID, db: AsyncSession = Depends(get_db)):
    await _job_or_404(db, job_id)
    return await service.list_types(db, job_id)


@router.post(
    "/jobs/{job_id}/fixture-types",
    response_model=schemas.FixtureTypeRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_type(
    job_id: UUID, payload: schemas.FixtureTypeCreate, db: AsyncSession = Depends(get_db)
):
    await _job_or_404(db, job_id)
    read = await service.create_type(db, job_id, payload.model_dump())
    await _publish(job_id, None, "lighting.fixture_type.upsert", read)
    return read


@router.post(
    "/jobs/{job_id}/fixture-types/from-stockwire",
    response_model=schemas.FixtureTypeRead,
    status_code=status.HTTP_201_CREATED,
)
async def import_type_from_stockwire(
    job_id: UUID, payload: schemas.StockwireTypeImport, db: AsyncSession = Depends(get_db)
):
    from app.domains.audio.router import stockwire_product_fetcher
    from app.domains.lighting.stockwire import type_from_product

    await _job_or_404(db, job_id)
    fetch = await stockwire_product_fetcher(db)
    if fetch is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Stockwire is not connected")
    try:
        product = await fetch(payload.product_id)
    except Exception as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Stockwire could not be reached") from exc
    if not product:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found in Stockwire")
    values = type_from_product(product)
    if not values["name"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The product has no name")
    read = await service.import_stockwire_type(db, job_id, payload.product_id, values)
    await _publish(job_id, None, "lighting.fixture_type.upsert", read)
    return read


@router.get("/lighting/qlcplus-library")
async def search_qlcplus_library(q: str = "", limit: int = 30) -> list[dict]:
    """Search the bundled QLC+ fixture library (maker and model contain every word of ``q``).

    Read-only reference data, so viewers may search it too. The library is a file in the image
    (data/qlcplus_visuals.json.gz), not a network call."""
    from app.domains.lighting import qlcplus

    if len(q.strip()) < 2:
        return []
    return qlcplus.search(q, limit=min(max(limit, 1), 100))


async def _fill_from_qlcplus(
    db: AsyncSession, fixture_type: FixtureType, payload: schemas.QlcplusTypeFill
):
    from app.domains.lighting import qlcplus

    entry = qlcplus.find(payload.manufacturer, payload.model)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fixture not in the QLC+ library")
    return await service.apply_qlcplus(db, fixture_type, entry)


@router.post(
    "/jobs/{job_id}/fixture-types/{type_id}/from-qlcplus",
    response_model=schemas.FixtureTypeRead,
)
async def fill_type_from_qlcplus(
    job_id: UUID,
    type_id: UUID,
    payload: schemas.QlcplusTypeFill,
    db: AsyncSession = Depends(get_db),
):
    """Fill the type's modes' 3D layouts (and any missing modes) from a QLC+ library fixture."""
    fixture_type = await _type_or_404(db, type_id, job_id=job_id)
    read = await _fill_from_qlcplus(db, fixture_type, payload)
    await _publish(job_id, None, "lighting.fixture_type.upsert", read)
    return read


@router.patch("/jobs/{job_id}/fixture-types/{type_id}", response_model=schemas.FixtureTypeRead)
async def update_type(
    job_id: UUID,
    type_id: UUID,
    payload: schemas.FixtureTypeUpdate,
    db: AsyncSession = Depends(get_db),
):
    fixture_type = await _type_or_404(db, type_id, job_id=job_id)
    read = await service.update_type(db, fixture_type, payload.model_dump(exclude_unset=True))
    await _publish(job_id, None, "lighting.fixture_type.upsert", read)
    return read


@router.delete("/jobs/{job_id}/fixture-types/{type_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_type(job_id: UUID, type_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    fixture_type = await _type_or_404(db, type_id, job_id=job_id)
    await service.delete_type(db, fixture_type)
    await _publish(job_id, None, "lighting.fixture_type.delete", {"id": str(type_id)})


@router.post(
    "/jobs/{job_id}/fixture-types/{type_id}/modes",
    response_model=schemas.FixtureModeRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_mode(
    job_id: UUID,
    type_id: UUID,
    payload: schemas.FixtureModeCreate,
    db: AsyncSession = Depends(get_db),
):
    fixture_type = await _type_or_404(db, type_id, job_id=job_id)
    read = await service.create_mode(db, fixture_type, payload.model_dump())
    await _publish(job_id, None, "lighting.fixture_mode.upsert", read)
    return read


@router.patch(
    "/jobs/{job_id}/fixture-types/{type_id}/modes/{mode_id}",
    response_model=schemas.FixtureModeRead,
)
async def update_mode(
    job_id: UUID,
    type_id: UUID,
    mode_id: UUID,
    payload: schemas.FixtureModeUpdate,
    db: AsyncSession = Depends(get_db),
):
    await _type_or_404(db, type_id, job_id=job_id)
    mode = next(
        (m for m in (await service.get_type(db, job_id, type_id)).modes if m.id == mode_id), None
    )
    if mode is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mode not found")
    try:
        read, nodes = await service.update_mode(db, mode, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await _publish(job_id, None, "lighting.fixture_mode.upsert", read)
    await publish_fixture_nodes(job_id, None, nodes)
    return read


@router.delete(
    "/jobs/{job_id}/fixture-types/{type_id}/modes/{mode_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_mode(
    job_id: UUID, type_id: UUID, mode_id: UUID, db: AsyncSession = Depends(get_db)
) -> None:
    fixture_type = await _type_or_404(db, type_id, job_id=job_id)
    mode = next((m for m in fixture_type.modes if m.id == mode_id), None)
    if mode is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mode not found")
    await service.delete_mode(db, mode)
    await _publish(job_id, None, "lighting.fixture_mode.delete", {"id": str(mode_id)})


# --- Venue-scoped fixture library -------------------------------------------------------------
# A venue's Standard Base Rig reuses the same fixture-type library machinery as a job; these routes
# are the venue counterpart of the /jobs/{job_id}/fixture-types* routes above, scoped to venue_id
# instead of job_id (the FixtureType/FixtureMode rows already carry a venue_id column).


@router.get("/venues/{venue_id}/fixture-types", response_model=list[schemas.FixtureTypeRead])
async def list_venue_types(venue_id: UUID, db: AsyncSession = Depends(get_db)):
    await _venue_or_404(db, venue_id)
    return await service.list_types(db, venue_id=venue_id)


@router.post(
    "/venues/{venue_id}/fixture-types",
    response_model=schemas.FixtureTypeRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_venue_type(
    venue_id: UUID, payload: schemas.FixtureTypeCreate, db: AsyncSession = Depends(get_db)
):
    await _venue_or_404(db, venue_id)
    read = await service.create_type(db, venue_id=venue_id, data=payload.model_dump())
    await _publish(None, venue_id, "lighting.fixture_type.upsert", read)
    return read


@router.post(
    "/venues/{venue_id}/fixture-types/from-stockwire",
    response_model=schemas.FixtureTypeRead,
    status_code=status.HTTP_201_CREATED,
)
async def import_venue_type_from_stockwire(
    venue_id: UUID, payload: schemas.StockwireTypeImport, db: AsyncSession = Depends(get_db)
):
    from app.domains.audio.router import stockwire_product_fetcher
    from app.domains.lighting.stockwire import type_from_product

    await _venue_or_404(db, venue_id)
    fetch = await stockwire_product_fetcher(db)
    if fetch is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Stockwire is not connected")
    try:
        product = await fetch(payload.product_id)
    except Exception as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Stockwire could not be reached") from exc
    if not product:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found in Stockwire")
    values = type_from_product(product)
    if not values["name"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The product has no name")
    read = await service.import_stockwire_type(
        db, venue_id=venue_id, product_id=payload.product_id, values=values
    )
    await _publish(None, venue_id, "lighting.fixture_type.upsert", read)
    return read


@router.get("/lighting/gdtf-share")
async def search_gdtf_share(q: str = "", limit: int = 30, db: AsyncSession = Depends(get_db)):
    """Search GDTF Share with the organisation's own login (Settings). Each row says whether a
    maker or a user uploaded it, as GDTF Share's rules ask."""
    from app.domains.lighting import gdtf_share

    config = await gdtf_share.load_config(db)
    if not config["enabled"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "GDTF Share is not switched on in Settings")
    if len(q.strip()) < 2:
        return []
    try:
        rows = await gdtf_share.fixture_list(config)
    except gdtf_share.GdtfShareError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return gdtf_share.search(rows, q, limit=min(max(limit, 1), 100))


async def _fill_from_gdtf_share(db: AsyncSession, fixture_type: FixtureType, rid: int):
    from app.domains.lighting import gdtf_share
    from app.domains.lighting.importers import parse_gdtf

    config = await gdtf_share.load_config(db)
    if not config["enabled"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "GDTF Share is not switched on in Settings")
    try:
        data = await gdtf_share.download(config, rid)
    except gdtf_share.GdtfShareError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    try:
        parsed = await asyncio.to_thread(parse_gdtf, data)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if not parsed["modes"]:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That GDTF file has no DMX modes"
        )
    return await service.apply_gdtf(db, fixture_type, parsed)


@router.post(
    "/jobs/{job_id}/fixture-types/{type_id}/from-gdtf-share",
    response_model=schemas.FixtureTypeRead,
)
async def fill_type_from_gdtf_share(
    job_id: UUID,
    type_id: UUID,
    payload: schemas.GdtfShareTypeFill,
    db: AsyncSession = Depends(get_db),
):
    """Fill the type's modes and their 3D layouts from a GDTF Share fixture revision."""
    fixture_type = await _type_or_404(db, type_id, job_id=job_id)
    read = await _fill_from_gdtf_share(db, fixture_type, payload.rid)
    await _publish(job_id, None, "lighting.fixture_type.upsert", read)
    return read


@router.post(
    "/venues/{venue_id}/fixture-types/{type_id}/from-gdtf-share",
    response_model=schemas.FixtureTypeRead,
)
async def fill_venue_type_from_gdtf_share(
    venue_id: UUID,
    type_id: UUID,
    payload: schemas.GdtfShareTypeFill,
    db: AsyncSession = Depends(get_db),
):
    fixture_type = await _type_or_404(db, type_id, venue_id=venue_id)
    read = await _fill_from_gdtf_share(db, fixture_type, payload.rid)
    await _publish(None, venue_id, "lighting.fixture_type.upsert", read)
    return read


@router.post(
    "/venues/{venue_id}/fixture-types/{type_id}/from-qlcplus",
    response_model=schemas.FixtureTypeRead,
)
async def fill_venue_type_from_qlcplus(
    venue_id: UUID,
    type_id: UUID,
    payload: schemas.QlcplusTypeFill,
    db: AsyncSession = Depends(get_db),
):
    fixture_type = await _type_or_404(db, type_id, venue_id=venue_id)
    read = await _fill_from_qlcplus(db, fixture_type, payload)
    await _publish(None, venue_id, "lighting.fixture_type.upsert", read)
    return read


@router.patch("/venues/{venue_id}/fixture-types/{type_id}", response_model=schemas.FixtureTypeRead)
async def update_venue_type(
    venue_id: UUID,
    type_id: UUID,
    payload: schemas.FixtureTypeUpdate,
    db: AsyncSession = Depends(get_db),
):
    fixture_type = await _type_or_404(db, type_id, venue_id=venue_id)
    read = await service.update_type(db, fixture_type, payload.model_dump(exclude_unset=True))
    await _publish(None, venue_id, "lighting.fixture_type.upsert", read)
    return read


@router.delete("/venues/{venue_id}/fixture-types/{type_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_venue_type(
    venue_id: UUID, type_id: UUID, db: AsyncSession = Depends(get_db)
) -> None:
    fixture_type = await _type_or_404(db, type_id, venue_id=venue_id)
    await service.delete_type(db, fixture_type)
    await _publish(None, venue_id, "lighting.fixture_type.delete", {"id": str(type_id)})


@router.post(
    "/venues/{venue_id}/fixture-types/{type_id}/modes",
    response_model=schemas.FixtureModeRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_venue_mode(
    venue_id: UUID,
    type_id: UUID,
    payload: schemas.FixtureModeCreate,
    db: AsyncSession = Depends(get_db),
):
    fixture_type = await _type_or_404(db, type_id, venue_id=venue_id)
    read = await service.create_mode(db, fixture_type, payload.model_dump())
    await _publish(None, venue_id, "lighting.fixture_mode.upsert", read)
    return read


@router.patch(
    "/venues/{venue_id}/fixture-types/{type_id}/modes/{mode_id}",
    response_model=schemas.FixtureModeRead,
)
async def update_venue_mode(
    venue_id: UUID,
    type_id: UUID,
    mode_id: UUID,
    payload: schemas.FixtureModeUpdate,
    db: AsyncSession = Depends(get_db),
):
    await _type_or_404(db, type_id, venue_id=venue_id)
    type_row = await service.get_type(db, venue_id=venue_id, type_id=type_id)
    mode = next((m for m in type_row.modes if m.id == mode_id), None) if type_row else None
    if mode is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mode not found")
    try:
        read, nodes = await service.update_mode(db, mode, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await _publish(None, venue_id, "lighting.fixture_mode.upsert", read)
    await publish_fixture_nodes(None, venue_id, nodes)
    return read


@router.delete(
    "/venues/{venue_id}/fixture-types/{type_id}/modes/{mode_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_venue_mode(
    venue_id: UUID, type_id: UUID, mode_id: UUID, db: AsyncSession = Depends(get_db)
) -> None:
    fixture_type = await _type_or_404(db, type_id, venue_id=venue_id)
    mode = next((m for m in fixture_type.modes if m.id == mode_id), None)
    if mode is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mode not found")
    await service.delete_mode(db, mode)
    await _publish(None, venue_id, "lighting.fixture_mode.delete", {"id": str(mode_id)})


async def _check_device(db: AsyncSession, job_id: UUID, device_id: UUID | None) -> None:
    if device_id is None:
        return
    device = await audio_service.get_device(db, device_id)
    if device is None or device.job_id != job_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Device not found for this job")
