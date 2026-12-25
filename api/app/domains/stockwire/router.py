import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_db
from app.domains.audio import schemas as audio_schemas
from app.domains.audio.models import ProductionJob
from app.domains.audio.ws import publish_job_event, publish_venue_event
from app.domains.auth.deps import get_current_user
from app.domains.graph.models import GraphDevice
from app.domains.stockwire import client, job_sync, schemas
from app.domains.stockwire.config import (
    STAGEWIRE_RENTAL_INSTANCE_ID,
    load_integration_config,
)
from app.domains.stockwire.deeplink import VENUE_LINKS_SCOPE, sign_deeplink, verify_deeplink
from app.domains.venues import schemas as venue_schemas
from app.domains.venues import service as venue_service
from app.domains.venues.models import Venue

router = APIRouter(
    prefix="/stockwire", tags=["stockwire"], dependencies=[Depends(get_current_user)]
)

public_router = APIRouter(prefix="/stockwire", tags=["stockwire"])


async def _stockwire_client(db) -> client.StockwireClient:
    cfg = await load_integration_config(db)
    return client.StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])


async def _catalog_client(db):
    """Return a Stockwire client, or ``None`` when the integration is not configured.

    Catalog browsing (categories / product search) degrades gracefully to empty
    results so the UI works without the stockwire-rental integration set up.
    """
    cfg = await load_integration_config(db)
    if not cfg.get("api_key"):
        return None
    return client.StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, db=Depends(get_db)) -> dict:
    try:
        sw = await _stockwire_client(db)
        return await sw.get_job(job_id)
    except Exception as exc:  # noqa: BLE001 - surface upstream errors to caller
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


def _availability(resp) -> tuple[int, int, int]:
    """Pull (available, total, reserved) out of a Stockwire availability response.

    The endpoint returns a single object whose ``available_quantity`` is already the minimum
    available across the requested date range. We fall back to ``total_quantity`` minus
    ``max_reserved_quantity`` when the explicit field is missing, and tolerate a bare integer
    or a per-day mapping as a last resort. Unrecognised shapes count as zero available.
    """
    if isinstance(resp, dict):
        if "available_quantity" in resp:
            available = int(resp["available_quantity"])
        elif "total_quantity" in resp and "max_reserved_quantity" in resp:
            available = int(resp["total_quantity"]) - int(resp["max_reserved_quantity"])
        else:
            nums = [v for v in resp.values() if isinstance(v, (int, float))]
            available = int(min(nums)) if nums else 0
        total = int(resp.get("total_quantity", 0) or 0)
        reserved = int(resp.get("max_reserved_quantity", 0) or 0)
        return available, total, reserved
    if isinstance(resp, (int, float)):
        return int(resp), int(resp), 0
    return 0, 0, 0


@router.get(
    "/jobs/{job_id}/availability",
    response_model=schemas.JobAvailabilityResponse,
)
async def job_availability(job_id: str, db=Depends(get_db)) -> dict:
    """Minimum available quantity per Stockwire product over the job's date range.

    Every device in the job that is linked to a Stockwire product is counted as "needed";
    for each product we ask Stockwire for the minimum available quantity across the job's
    start/end dates and flag ``short`` when the job needs more than is available. Degrades
    gracefully: ``configured`` is false when the integration is off, ``missing_dates`` when
    the job has no date range to query against.
    """
    try:
        job_uuid = UUID(job_id)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found") from None
    result = await db.execute(select(ProductionJob).where(ProductionJob.id == job_uuid))
    job = result.scalars().first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")

    cfg = await load_integration_config(db)
    if not cfg.get("api_key"):
        return {"configured": False, "items": []}

    start = job.start_date.isoformat() if job.start_date else None
    end = job.end_date.isoformat() if job.end_date else None
    if not start or not end:
        return {
            "configured": True,
            "missing_dates": True,
            "start_date": start,
            "end_date": end,
            "items": [],
        }

    devices = (
        (
            await db.execute(
                select(GraphDevice).where(
                    GraphDevice.job_id == job.id,
                    GraphDevice.stockwire_product_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )

    needed: dict[str, int] = {}
    names: dict[str, str | None] = {}
    for d in devices:
        pid = str(d.stockwire_product_id)
        needed[pid] = needed.get(pid, 0) + 1
        names.setdefault(pid, d.stockwire_product_name)

    sw = client.StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])

    async def fetch(pid: str) -> schemas.JobProductAvailability:
        try:
            resp = await sw.get_availability(pid, start, end)
            available, total, reserved = _availability(resp)
        except Exception:  # noqa: BLE001 - treat upstream errors as "cannot confirm stock"
            available, total, reserved = 0, 0, 0
        return schemas.JobProductAvailability(
            product_id=pid,
            product_name=names.get(pid),
            needed=needed[pid],
            available=available,
            total=total,
            reserved=reserved,
            short=available < needed[pid],
        )

    product_ids = list(needed)
    if not product_ids:
        items = []
    else:
        try:
            # One batch call covers every product the job links to, replacing the per-product loop.
            # The upstream returns a flat list; map it back onto product ids before parsing.
            raw = await sw.get_availability_batch(product_ids, start, end)
            items = []
            for pid in product_ids:
                available, total, reserved = _availability(raw.get(pid, {}))
                items.append(
                    schemas.JobProductAvailability(
                        product_id=pid,
                        product_name=names.get(pid),
                        needed=needed[pid],
                        available=available,
                        total=total,
                        reserved=reserved,
                        short=available < needed[pid],
                    )
                )
        except Exception:  # noqa: BLE001 - degrade to the isolated per-product path
            items = await asyncio.gather(*(fetch(pid) for pid in product_ids))
    items.sort(key=lambda i: (i.product_name or "", i.product_id))
    return {
        "configured": True,
        "missing_dates": False,
        "start_date": start,
        "end_date": end,
        "items": items,
    }


@router.get("/products")
async def search_products(
    search: str | None = None,
    category: str | None = None,
    category_id: int | None = None,
    brand: str | None = None,
    manufacturer: str | None = None,
    exclude_rental: bool = False,
    min_inputs: int | None = None,
    min_outputs: int | None = None,
    mixer_architecture: str | None = None,
    min_bus_slots: int | None = None,
    skip: int = 0,
    limit: int = 50,
    db=Depends(get_db),
) -> dict:
    sw = await _catalog_client(db)
    if sw is None:
        return {"items": []}
    try:
        return await sw.search_products(
            search=search,
            category=category,
            category_id=category_id,
            brand=brand,
            manufacturer=manufacturer,
            exclude_rental=exclude_rental,
            min_inputs=min_inputs,
            min_outputs=min_outputs,
            mixer_architecture=mixer_architecture,
            min_bus_slots=min_bus_slots,
            skip=skip,
            limit=limit,
        )
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@router.get("/own-products")
async def own_products(
    search: str | None = None,
    category_id: list[int] | None = Query(default=None),
    skip: int = 0,
    limit: int = 20,
    db=Depends(get_db),
) -> dict:
    """Own equipment: products that have devices, the device count being the quantity."""
    sw = await _catalog_client(db)
    if sw is None:
        return {"items": [], "total": 0}
    try:
        return await sw.search_own_products(
            q=search, category_ids=category_id, skip=skip, limit=limit
        )
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@router.get("/catalog/search")
async def search_catalog(
    q: str | None = None,
    category: list[str] | None = Query(default=None),
    manufacturer: list[str] | None = Query(default=None),
    attr: list[str] | None = Query(default=None, description="key:value spec filters"),
    job_id: str | None = Query(default=None, description="Stockwire rental job id"),
    start_date: str | None = Query(default=None, description="Inclusive rental start (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Inclusive rental end (YYYY-MM-DD)"),
    exclude_rental: bool = Query(default=True, description="Hide rental-in products by default"),
    skip: int = 0,
    limit: int = 50,
    db=Depends(get_db),
) -> dict:
    sw = await _catalog_client(db)
    if sw is None:
        return {
            "items": [],
            "total": 0,
            # same shape as a real search: the catalog drawer lists the keys of each facet
            "facets": {"category": {}, "manufacturer": {}},
            "availability": {"date_range_supported": False},
        }
    attributes = dict(pair.split(":", 1) for pair in attr or [] if ":" in pair)
    try:
        return await sw.search_catalog(
            q=q,
            categories=category,
            manufacturers=manufacturer,
            attributes=attributes,
            job_id=job_id,
            start_date=start_date,
            end_date=end_date,
            exclude_rental=exclude_rental,
            skip=skip,
            limit=limit,
        )
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@router.get("/catalog/cases")
async def list_cases(db=Depends(get_db)) -> dict:
    sw = await _catalog_client(db)
    if sw is None:
        return {"items": []}
    try:
        return {"items": await sw.list_cases()}
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@router.get("/catalog/cases/{case_device_id}/children")
async def case_children(case_device_id: str, db=Depends(get_db)) -> dict:
    sw = await _catalog_client(db)
    if sw is None:
        return {"items": []}
    try:
        return {"items": await sw.list_child_devices(case_device_id)}
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@router.get("/products/{product_id}/devices")
async def product_devices(product_id: str, db=Depends(get_db)) -> dict:
    """List physical inventory assets for a product, separate from case contents."""
    sw = await _catalog_client(db)
    if sw is None:
        return {"items": []}
    try:
        return {"items": await sw.list_product_devices(product_id)}
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@router.get("/products/{product_id}/device-specs")
async def get_device_specs(product_id: int | str, db=Depends(get_db)) -> dict:
    """What an import needs from a product: its connector groups, power inlet, I/O counts, weight
    and power, read with the tolerant rules in ``audio/device_specs.py``."""
    from app.domains.audio.device_specs import product_io_specs, product_physical_specs

    try:
        sw = await _stockwire_client(db)
        product = await sw.get_product(product_id)
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc
    return {
        "id": product.get("id"),
        "name": product.get("name"),
        **product_io_specs(product),
        **product_physical_specs(product),
    }


@router.get("/products/{product_id}")
async def get_product(product_id: int | str, db=Depends(get_db)) -> dict:
    try:
        sw = await _stockwire_client(db)
        return await sw.get_product(product_id)
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@router.get("/categories")
async def list_categories(db=Depends(get_db)) -> dict:
    sw = await _catalog_client(db)
    if sw is None:
        return {"categories": []}
    try:
        return {"categories": await sw.list_categories()}
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@router.post("/jobs/{job_id}/request-additions", status_code=202)
async def request_additions(
    job_id: str, payload: schemas.StockwireRequestAdditions, db=Depends(get_db)
):
    try:
        sw = await _stockwire_client(db)
        result = await sw.request_additions(job_id, [item.model_dump() for item in payload.items])
        await publish_job_event(
            job_id,
            "stockwire.gear_request.upsert",
            {"job_id": str(job_id), "items": [item.model_dump() for item in payload.items]},
        )
        return result
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@public_router.get("/deeplink/job")
async def deeplink_resolve_job(token: str, db=Depends(get_db)):
    """Deeplink from stockwire-rental → opens the linked Stagewire job.

    The token carries the stockwire-rental job id. If no Stagewire job is linked to
    it yet, one is created from the rental job's details.
    """
    cfg = await load_integration_config(db)
    secret = cfg.get("deeplink_secret")
    if not secret:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Connect stockwire-rental first (deeplinks are not set up)"
        )
    try:
        payload = verify_deeplink(secret, token)
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Invalid or expired deeplink token"
        ) from exc
    if payload.get("src") != "stockwire" or payload.get("scope"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid deeplink source")

    raw = str(payload.get("job_id") or "").strip()
    web = get_settings().effective_frontend_base_url.rstrip("/")
    try:
        as_uuid = UUID(raw)
    except ValueError:
        as_uuid = None
    if as_uuid is not None:
        existing = await db.get(ProductionJob, as_uuid)
        if existing is not None:
            return RedirectResponse(url=f"{web}/jobs/{existing.id}")

    result = await db.execute(select(ProductionJob).where(ProductionJob.stockwire_job_id == raw))
    job = result.scalars().first()
    if job is None:
        sw = client.StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])
        try:
            rental = await sw.get_rental_job(raw)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY, f"Could not load stockwire-rental job {raw}"
            ) from exc
        job = ProductionJob(
            title=str(rental.get("description") or rental.get("job_code") or f"Job {raw}"),
            venue_name=str(rental.get("venue_name") or ""),
            notes=str(rental.get("notes") or ""),
            stockwire_job_id=raw,
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)
        # The rental-owned details, and the venue when the rental venue is already linked (its
        # base rig seeds the new job). An unlinked rental venue is asked about when the job page
        # opens and refreshes (POST /stockwire/jobs/{id}/refresh).
        await job_sync.apply_rental_job(db, job, rental, sw)
        await _tag_rental_job(sw, raw, job)
    return RedirectResponse(url=f"{web}/jobs/{job.id}")


@public_router.get("/deeplink/venues", response_model=list[schemas.StockwireVenueLink])
async def deeplink_venues(
    authorization: str = Header(default=""), db=Depends(get_db)
) -> list[schemas.StockwireVenueLink]:
    """The rental venues that are linked to a Stagewire venue, and the page each one opens.

    stockwire-rental's *server* asks this to show "Open in Stagewire" on its linked venues: the
    link is only stored here (``Venue.stockwire_venue_id``). It proves who it is with a short-lived
    token signed with the shared deeplink secret and scoped to this list; a job deeplink, which
    people can pass on, is refused. The pages themselves still need a Stagewire login.
    """
    secret = (await load_integration_config(db)).get("deeplink_secret")
    scheme, _, token = authorization.partition(" ")
    try:
        if not secret or scheme.lower() != "bearer":
            raise ValueError("No usable token")
        payload = verify_deeplink(secret, token.strip())
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from exc
    if payload.get("src") != "stockwire" or payload.get("scope") != VENUE_LINKS_SCOPE:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    web = get_settings().effective_frontend_base_url.rstrip("/")
    venues = await db.scalars(
        select(Venue).where(Venue.stockwire_venue_id.is_not(None)).order_by(Venue.name)
    )
    return [
        schemas.StockwireVenueLink(
            stockwire_venue_id=v.stockwire_venue_id,
            name=v.name,
            url=f"{web}/venues/{v.id}/base-rig",
        )
        for v in venues
    ]


async def _tag_rental_job(sw: client.StockwireClient, rental_id: str, job: ProductionJob) -> None:
    """Record on the rental job which Stagewire job it is (best effort; older rental ignores it)."""
    try:
        await sw.update_job(
            rental_id,
            {"external_source": job_sync.EXTERNAL_SOURCE, "external_reference": str(job.id)},
        )
    except Exception:  # noqa: BLE001 - only a back-reference; the link itself is stored here
        return


async def _publish_job(job: ProductionJob) -> audio_schemas.ProductionJobRead:
    """Tell everyone with the job open (and the crew view) about a Stockwire-driven change.

    ``stockwire.job.upsert`` carries the whole job, like ``job.update``, so clients apply it the
    same way.
    """
    read = audio_schemas.ProductionJobRead.model_validate(job)
    await publish_job_event(job.id, "stockwire.job.upsert", read)
    return read


async def _job_or_404(db, job_id: str) -> ProductionJob:
    # job_id arrives as a path string; coerce to UUID to bind against the Uuid primary key.
    try:
        key = UUID(job_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found") from exc
    job = await db.get(ProductionJob, key)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Production job not found")
    return job


async def _configured_client(db) -> client.StockwireClient:
    cfg = await load_integration_config(db)
    if not cfg.get("api_key"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Stockwire integration is not configured")
    return client.StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])


def _upstream(exc: Exception) -> HTTPException:
    return HTTPException(
        status.HTTP_502_BAD_GATEWAY, f"Stockwire upstream error: {type(exc).__name__}: {exc}"
    )


@router.get("/jobs/{job_id}/deeplink")
async def outbound_deeplink(job_id: str, db=Depends(get_db)) -> dict:
    """Signed URL that opens this job in stockwire-rental (needs stockwire_job_id)."""
    cfg = await load_integration_config(db)
    secret = cfg.get("deeplink_secret")
    if not secret:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Connect stockwire-rental first (deeplinks are not set up)"
        )
    # job_id arrives as a path string; coerce to UUID so it binds against the
    # Uuid-typed primary key (a bare str fails to bind on SQLite/Postgres).
    result = await db.execute(select(ProductionJob).where(ProductionJob.id == UUID(job_id)))
    job = result.scalars().first()
    if job is None or not job.stockwire_job_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This job is not linked to a stockwire job"
        )
    token = sign_deeplink(
        secret,
        src="stagewire",
        job_id=job.stockwire_job_id,
        instance_id=STAGEWIRE_RENTAL_INSTANCE_ID,
        ttl_seconds=60 * 60 * 24 * 7,
    )
    # The deeplink is opened in the browser against the rental *backend*: its
    # /api/v1/settings/integrations/stagewire/open endpoint verifies the token and then
    # 302-redirects to the rental frontend job page (using the backend's own configured
    # frontend base URL). No separate frontend URL setting is needed on the Stagewire side;
    # the browser reaches the backend directly and the backend drives the redirect.
    api_host = cfg["base_url"].rstrip("/")
    url = f"{api_host}/api/v1/settings/integrations/stagewire/open?token={token}"
    return {"url": url}


class LinkJobBody(BaseModel):
    stockwire_job_id: str | None = None


@router.get("/rental-jobs")
async def search_rental_jobs(search: str | None = None, db=Depends(get_db)) -> dict:
    """Search existing stockwire-rental jobs to link a Stagewire job to."""
    try:
        sw = await _stockwire_client(db)
        return await sw.search_rental_jobs(search)
    except Exception as exc:  # noqa: BLE001
        detail = f"Stockwire upstream error: {type(exc).__name__}: {exc}"
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail) from exc


@router.post("/jobs/{job_id}/link")
async def link_job(job_id: str, payload: LinkJobBody | None = None, db=Depends(get_db)) -> dict:
    """Link this Stagewire job to an existing stockwire-rental job, or create one.

    With ``stockwire_job_id`` in the body the existing rental job is linked after it is
    verified; without it a new rental job is created from this job.

    Field ownership applies from this moment (stockwire/job_sync.py): Stagewire sends its title
    and notes (and its venue, when the rental job has none) and takes the rental job's dates,
    customer, location, status and venue. The venue goes over as the linked rental venue when
    the user has linked one (``PUT /stockwire/venues/{id}/link``), otherwise as its name only.
    ``venue_question`` is set when the rental job's venue is not linked to a Stagewire venue yet.
    """
    sw = await _configured_client(db)
    job = await _job_or_404(db, job_id)
    wanted = (payload.stockwire_job_id or "").strip() if payload else ""
    if job.stockwire_job_id:
        if wanted and wanted != job.stockwire_job_id:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This job is already linked to a different Stockwire job. Unlink it first.",
            )
        return {"stockwire_job_id": job.stockwire_job_id, "created": False, "venue_question": None}
    venue = await db.get(Venue, job.venue_id) if job.venue_id else None
    mapped = venue.stockwire_venue_id if venue is not None else None
    if wanted:
        try:
            rental = await sw.get_rental_job(wanted)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, f"Stockwire job {wanted} was not found"
            ) from exc
        push: dict = {
            **job_sync.rental_update({"title": job.title, "notes": job.notes}),
            "external_source": job_sync.EXTERNAL_SOURCE,
            "external_reference": str(job.id),
        }
        if rental.get("venue_id") in (None, "") and venue is not None:
            # The rental job has no venue: Stagewire's goes over once, then rental owns it.
            if mapped:
                push["venue_id"] = int(mapped) if mapped.isdigit() else mapped
            else:
                push["venue_name"] = venue.name
        try:
            rental = await sw.update_job(wanted, push)
        except Exception:  # noqa: BLE001 - link anyway; the next title/notes edit pushes again
            pass
        job.stockwire_job_id = str(rental.get("id") or wanted)
        created = False
    else:
        try:
            rental = await sw.create_job(client.rental_job_payload(job, mapped))
        except Exception as exc:  # noqa: BLE001
            raise _upstream(exc) from exc
        job.stockwire_job_id = str(rental.get("id"))
        created = True
    await db.commit()
    result = await job_sync.apply_rental_job(db, job, rental, sw)
    await _publish_job(job)
    return {
        "stockwire_job_id": job.stockwire_job_id,
        "created": created,
        "venue_question": result["venue_question"],
    }


@router.post("/jobs/{job_id}/refresh")
async def refresh_job(job_id: str, db=Depends(get_db)) -> dict:
    """Copy what stockwire-rental owns from the linked rental job (the job page calls this on open).

    There is no rental webhook, so this is how rental-side edits reach Stagewire. A change is
    published to everyone with the job open. Not linked or no integration: nothing to do.
    """
    job = await _job_or_404(db, job_id)
    cfg = await load_integration_config(db)
    if not job.stockwire_job_id or not cfg.get("api_key"):
        return {"changed": False, "venue_question": None}
    sw = client.StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])
    try:
        rental = await sw.get_rental_job(job.stockwire_job_id)
    except Exception as exc:  # noqa: BLE001
        raise _upstream(exc) from exc
    result = await job_sync.apply_rental_job(db, job, rental, sw)
    if result["changed"]:
        await _publish_job(job)
    return result


class JobVenueAnswer(BaseModel):
    """Answer to "which Stagewire venue is the rental job's venue?": existing or new."""

    venue_id: UUID | None = None
    create: bool = False


@router.post("/jobs/{job_id}/venue")
async def answer_job_venue(job_id: str, body: JobVenueAnswer, db=Depends(get_db)) -> dict:
    """Link the rental job's venue to a Stagewire venue (remembered) and give the job that venue.

    The rental -> Stagewire side of the venue question. ``create`` makes a Stagewire venue with
    the rental venue's name. The answer is stored on the venue, so the next job there is not asked.
    """
    job = await _job_or_404(db, job_id)
    if not job.stockwire_job_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This job is not linked to a stockwire job"
        )
    sw = await _configured_client(db)
    try:
        rental = await sw.get_rental_job(job.stockwire_job_id)
    except Exception as exc:  # noqa: BLE001
        raise _upstream(exc) from exc
    rental_venue_id = rental.get("venue_id")
    if rental_venue_id in (None, ""):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The Stockwire job has no venue")
    if body.create:
        name = str(rental.get("venue_name") or "").strip() or f"Venue {rental_venue_id}"
        venue = await venue_service.create_venue(db, {"name": name})
    elif body.venue_id is not None:
        venue = await db.get(Venue, body.venue_id)
        if venue is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Venue not found")
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Pick a venue or create one")
    await job_sync.remember_venue(db, venue, rental_venue_id)
    await db.commit()
    await venue_service.assign_venue(db, job, venue)
    await publish_venue_event(
        venue.id, "venue.update", venue_schemas.VenueRead.model_validate(venue)
    )
    return {"job": (await _publish_job(job)).model_dump(mode="json")}


@router.get("/jobs/{job_id}/venue-details")
async def job_venue_details(job_id: str, db=Depends(get_db)) -> dict:
    """The rental venue's address and contact, read live and never copied (#293).

    Empty when the job's venue is not linked to a rental venue or Stockwire is unreachable.
    """
    job = await _job_or_404(db, job_id)
    venue = await db.get(Venue, job.venue_id) if job.venue_id else None
    if venue is None or not venue.stockwire_venue_id:
        return {}
    sw = await _catalog_client(db)
    if sw is None:
        return {}
    try:
        rental_venue = await sw.get_venue(venue.stockwire_venue_id)
    except Exception:  # noqa: BLE001 - details are a nicety; the job page works without them
        return {}
    if not rental_venue:
        return {}
    keys = ("name", "address", "city", "country", "phone", "email", "contact_person")
    details = {k: rental_venue.get(k) for k in keys if rental_venue.get(k)}
    if rental_venue.get("latitude") is not None and rental_venue.get("longitude") is not None:
        details["latitude"] = rental_venue["latitude"]
        details["longitude"] = rental_venue["longitude"]
    return details


def _rental_venue_row(v: dict) -> dict:
    return {"id": str(v.get("id")), "name": v.get("name") or "", "city": v.get("city") or ""}


@router.get("/rental-venues")
async def search_rental_venues(search: str = "", db=Depends(get_db)) -> list[dict]:
    """Rental venues whose name contains ``search``, for "pick another" in the venue question."""
    sw = await _configured_client(db)
    try:
        return [_rental_venue_row(v) for v in await sw.search_venues(search)][:50]
    except Exception as exc:  # noqa: BLE001
        raise _upstream(exc) from exc


@router.get("/venues/{venue_id}/match")
async def match_venue(venue_id: UUID, db=Depends(get_db)) -> dict:
    """The Stagewire -> rental side of the venue question, asked before a job is sent over.

    ``stockwire_venue_id`` set: the venue is already linked, nothing to ask. Otherwise
    ``matches`` lists the rental venues with the same name (ignoring case) to suggest.
    """
    venue = await db.get(Venue, venue_id)
    if venue is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venue not found")
    if venue.stockwire_venue_id:
        return {"stockwire_venue_id": venue.stockwire_venue_id, "matches": []}
    sw = await _configured_client(db)
    try:
        found = await sw.search_venues(venue.name)
    except Exception as exc:  # noqa: BLE001
        raise _upstream(exc) from exc
    wanted = venue.name.strip().casefold()
    matches = [
        _rental_venue_row(v) for v in found if str(v.get("name") or "").strip().casefold() == wanted
    ]
    return {"stockwire_venue_id": None, "matches": matches}


class VenueLinkBody(BaseModel):
    """Use this rental venue, or ``create`` one in stockwire-rental with the venue's name."""

    stockwire_venue_id: str | None = None
    create: bool = False


@router.put("/venues/{venue_id}/link", response_model=venue_schemas.VenueRead)
async def link_venue(venue_id: UUID, body: VenueLinkBody, db=Depends(get_db)):
    """Remember which rental venue a Stagewire venue is (the answer to the venue question)."""
    venue = await db.get(Venue, venue_id)
    if venue is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venue not found")
    sw = await _configured_client(db)
    if body.create:
        try:
            created = await sw.create_venue({"name": venue.name})
        except Exception as exc:  # noqa: BLE001
            raise _upstream(exc) from exc
        rental_id = str(created.get("id"))
    elif body.stockwire_venue_id:
        try:
            found = await sw.get_venue(body.stockwire_venue_id)
        except Exception as exc:  # noqa: BLE001
            raise _upstream(exc) from exc
        if found is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Stockwire venue not found")
        rental_id = str(found.get("id"))
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Pick a Stockwire venue")
    await job_sync.remember_venue(db, venue, rental_id)
    await db.commit()
    await db.refresh(venue)
    read = venue_schemas.VenueRead.model_validate(venue)
    await publish_venue_event(venue.id, "venue.update", read)
    return read


@router.get("/venue-links")
async def list_venue_links(db=Depends(get_db)) -> list[dict]:
    """Every remembered venue link, for the Settings page (rental names best effort)."""
    venues = (
        await db.scalars(
            select(Venue).where(Venue.stockwire_venue_id.is_not(None)).order_by(Venue.name)
        )
    ).all()
    names: dict[str, str] = {}
    sw = await _catalog_client(db) if venues else None
    if sw is not None:
        try:
            names = {str(v.get("id")): v.get("name") or "" for v in await sw.list_venues()}
        except Exception:  # noqa: BLE001 - the list still shows the ids
            names = {}
    return [
        {
            "venue_id": str(v.id),
            "venue_name": v.name,
            "stockwire_venue_id": v.stockwire_venue_id,
            "stockwire_venue_name": names.get(v.stockwire_venue_id or "", ""),
        }
        for v in venues
    ]


@router.delete("/venue-links/{venue_id}", status_code=204)
async def unlink_venue(venue_id: UUID, db=Depends(get_db)) -> None:
    """Forget a venue's rental link; the next job there asks again. Jobs keep their venue."""
    venue = await db.get(Venue, venue_id)
    if venue is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venue not found")
    venue.stockwire_venue_id = None
    await db.commit()
    await db.refresh(venue)
    await publish_venue_event(
        venue.id, "venue.update", venue_schemas.VenueRead.model_validate(venue)
    )
