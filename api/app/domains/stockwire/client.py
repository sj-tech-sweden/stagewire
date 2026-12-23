import asyncio
import time
from typing import Any

import httpx

from app.core.config import get_settings


def rental_job_payload(job, stockwire_venue_id: str | None = None) -> dict:
    """Map a Stagewire production job onto stockwire-rental's JobCreate schema.

    The rental job's dates are the *rental period* (``start_date``/``end_date`` on the
    Stagewire job), not the one-off ``event_date``. stockwire-rental shows the rental
    window and runs availability against it, so both bounds must be sent: previously we
    only forwarded ``event_date`` as ``start_date`` (with no ``end_date``), which made the
    rental job span a single day and left the rental period empty/weird. When an ``end_date``
    is missing but a ``start_date`` exists we close the window to a single day so the rental
    still has a valid, non-open-ended period.

    ``stockwire_venue_id`` is the rental venue the job's venue is linked to (#293); with it the
    rental job gets a real venue, without it only the venue name as text. Customer and location
    typed on the unlinked job travel along (company_name without a company_id is free text in
    rental). ``external_source``/``external_reference`` let rental find this job again; an older
    rental server ignores them.
    """
    code = f"SW-{str(job.id).replace('-', '')[:8].upper()}"
    payload: dict = {
        "job_code": code,
        "description": job.title or None,
        "venue_name": job.venue_name or None,
        "notes": job.notes or None,
        "status": "draft",
        "company_name": getattr(job, "company_name", "") or None,
        "location_in_venue": getattr(job, "location_in_venue", "") or None,
        "external_source": "stagewire",
        "external_reference": str(job.id),
    }
    if stockwire_venue_id:
        sid = str(stockwire_venue_id)
        payload["venue_id"] = int(sid) if sid.isdigit() else sid
    start = getattr(job, "start_date", None)
    end = getattr(job, "end_date", None)
    if start is not None:
        payload["start_date"] = start.isoformat() if hasattr(start, "isoformat") else str(start)
        # Close an open-ended rental window to a single day rather than leaving end_date blank.
        if end is None:
            end = start
    if end is not None:
        payload["end_date"] = end.isoformat() if hasattr(end, "isoformat") else str(end)
    return payload


CACHE_TTL_SECONDS = 60.0
_PAGE_CACHE: dict[tuple, tuple[float, list[dict]]] = {}


class StockwireClient:
    """Thin async client for the Stockwire Rental API."""

    # Tests set this to an httpx.MockTransport so every client the routes create talks to a fake
    # rental server (only calls that go through ``_client()`` use it).
    default_transport: httpx.AsyncBaseTransport | None = None

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._transport = transport or type(self).default_transport
        self.truncated = False
        settings = get_settings()
        self.base_url = (base_url or settings.stockwire_api_base_url).rstrip("/")
        self.token = token or settings.stockwire_api_token

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def get_video_specs(self, product_id: str | int) -> dict | None:
        """Best-effort lookup of structured ``specs.video`` for a product.

        Reads the product through the authenticated inventory API with the integration's API
        key, so products that are not public in stockwire-rental give their full specs. Only
        without a key, or when that read fails, does it fall back to the unauthenticated
        ``/public/.../video-specs`` endpoint. Returns None when there is no video spec;
        local/manual config still works.
        """
        if self.token:
            try:
                async with self._client(timeout=10.0) as client:
                    response = await client.get(f"/api/v1/inventory/products/{product_id}")
                    if response.status_code == 404:
                        return None
                    response.raise_for_status()
                    product = response.json()
                specs = product.get("specs") if isinstance(product, dict) else None
                video = specs.get("video") if isinstance(specs, dict) else None
                return {"video": video} if isinstance(video, dict) and video else None
            except (httpx.HTTPError, ValueError):
                pass
        try:
            async with self._client(timeout=10.0) as client:
                response = await client.get(f"/api/v1/public/products/{product_id}/video-specs")
                if response.status_code == 404:
                    return None
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError):
            return None

    async def get_job(self, job_id: str) -> dict:
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=self._headers(), timeout=15.0
        ) as client:
            response = await client.get(f"/api/v1/jobs/{job_id}")
            response.raise_for_status()
            return response.json()

    async def get_rental_job(self, job_id: int | str) -> dict:
        async with self._client() as client:
            response = await client.get(f"/api/v1/jobs/{job_id}")
            response.raise_for_status()
            return response.json()

    async def update_job(self, job_id: int | str, payload: dict) -> dict:
        """Partial update of a rental job (rental ``PUT`` only applies the fields sent)."""
        async with self._client() as client:
            response = await client.put(f"/api/v1/jobs/{job_id}", json=payload)
            if response.status_code >= 400:
                body = response.text[:400]
                raise RuntimeError(f"HTTP {response.status_code} from stockwire-rental: {body}")
            return response.json()

    async def search_venues(self, name: str) -> list[dict]:
        """Rental venues whose name contains ``name`` (any case).

        Uses ``GET /venues?search=``; a rental server older than that parameter ignores it and
        returns every venue, so the result is always filtered here as well. Paged to a cap: the
        venue list is small, and the lookup only runs when a venue has no remembered link yet.
        """
        term = (name or "").strip()
        if not term:
            return []
        items = await self._all_pages("/api/v1/venues", {"search": term}, cap=1000)
        folded = term.casefold()
        return [v for v in items if folded in str(v.get("name") or "").casefold()]

    async def list_venues(self) -> list[dict]:
        """Every rental venue (capped), e.g. to name the linked ones on the Settings page."""
        return await self._all_pages("/api/v1/venues", {}, cap=1000)

    async def get_venue(self, venue_id: int | str) -> dict | None:
        """One rental venue, or ``None`` when it does not exist (any more).

        Falls back to scanning the list on a rental server without ``GET /venues/{id}`` (405).
        """
        async with self._client() as client:
            response = await client.get(f"/api/v1/venues/{venue_id}")
            if response.status_code == 404:
                return None
            if response.status_code != 405:
                response.raise_for_status()
                return response.json()
        for item in await self.list_venues():
            if str(item.get("id")) == str(venue_id):
                return item
        return None

    async def create_venue(self, payload: dict) -> dict:
        async with self._client() as client:
            response = await client.post("/api/v1/venues", json=payload)
            if response.status_code >= 400:
                body = response.text[:400]
                raise RuntimeError(f"HTTP {response.status_code} from stockwire-rental: {body}")
            return response.json()

    async def get_person(self, person_id: int | str) -> dict | None:
        """A rental contact person (for the job's contact name), or ``None`` if unavailable."""
        try:
            async with self._client() as client:
                response = await client.get(f"/api/v1/persons/{person_id}")
                if response.status_code >= 400:
                    return None
                return response.json()
        except httpx.HTTPError:
            return None

    async def resolve_asset(self, code: str) -> dict | None:
        """Best-effort lookup of a physical inventory asset by any supported scan identifier.

        The inventory list may filter by asset tag, which would hide barcode/QR/RFID matches, so
        walk the unfiltered pages and compare all known identifiers locally. A hard cap bounds the
        work; any network/integration failure leaves local binding available offline.
        """
        code = (code or "").strip()
        if not code:
            return None
        cap = 2000  # don't scan an unbounded inventory inside a bind request
        skip = 0
        limit = 100
        target = code.casefold()
        identity_fields = ("asset_tag", "serial_number", "barcode", "qr_code", "rfid", "id")
        try:
            async with self._client(timeout=10.0) as client:
                while skip < cap:
                    resp = await client.get(
                        "/api/v1/inventory/devices",
                        params={"skip": skip, "limit": limit},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    items = data.get("items") or data.get("devices") or []
                    for item in items:
                        identities = {
                            str(item.get(field)).strip().casefold()
                            for field in identity_fields
                            if item.get(field) is not None
                        }
                        if target in identities:
                            return {
                                "asset_id": item.get("id"),
                                "product_id": item.get("product_id"),
                                "asset_tag": item.get("asset_tag"),
                                "serial_number": item.get("serial_number"),
                                "barcode": item.get("barcode"),
                                "qr_code": item.get("qr_code"),
                                "rfid": item.get("rfid"),
                                "description": item.get("description")
                                or item.get("name")
                                or item.get("product_name"),
                            }
                    # Stop once the list is drained (rental pagination envelope).
                    if not data.get("has_more", False) or len(items) < limit:
                        break
                    skip += limit
        except Exception:
            return None
        return None

    async def search_rental_jobs(self, search: str | None, limit: int = 20) -> dict:
        params: dict[str, object] = {"limit": limit}
        if search:
            params["search"] = search
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=self._headers(), timeout=15.0
        ) as client:
            response = await client.get("/api/v1/jobs", params=params)
            response.raise_for_status()
            return response.json()

    async def create_job(self, payload: dict) -> dict:
        async with self._client() as client:
            response = await client.post("/api/v1/jobs", json=payload)
            if response.status_code >= 400:
                body = response.text[:400]
                raise RuntimeError(f"HTTP {response.status_code} from stockwire-rental: {body}")
            return response.json()

    async def search_products(
        self,
        *,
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
    ) -> dict:
        params: dict[str, object] = {
            "skip": skip,
            "limit": limit,
            "exclude_rental": exclude_rental,
        }
        if search:
            params["search"] = search
        if category:
            params["category"] = category
        if category_id is not None:
            params["category_id"] = category_id
        if brand:
            params["brand"] = brand
        if manufacturer:
            params["manufacturer"] = manufacturer
        if min_inputs is not None:
            params["min_inputs"] = min_inputs
        if min_outputs is not None:
            params["min_outputs"] = min_outputs
        # digital-console filters: read from the product's specs.mixer block (absent = excluded)
        if mixer_architecture:
            params["mixer_architecture"] = mixer_architecture
        if min_bus_slots is not None:
            params["min_bus_slots"] = min_bus_slots
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=self._headers(), timeout=15.0
        ) as client:
            response = await client.get("/api/v1/inventory/products", params=params)
            response.raise_for_status()
            return response.json()

    def _client(self, timeout: float = 15.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            headers=self._headers(),
            timeout=timeout,
            transport=self._transport,
        )

    async def _all_pages(self, path: str, params: dict[str, object], cap: int = 2000) -> list[dict]:
        """Collect every page of a list endpoint (``{items, total, has_more}`` envelope).

        Results are cached for a minute (typeahead searches would otherwise refetch the whole
        catalog per keystroke); ``self.truncated`` is set when the cap cuts the list short.
        """
        key = (self.base_url, hash(self.token), path, tuple(sorted(params.items())))
        cached = _PAGE_CACHE.get(key) if self._transport is None else None
        if cached and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
            return cached[1]
        rows: list[dict] = []
        async with self._client() as client:
            while len(rows) < cap:
                response = await client.get(
                    path, params={**params, "skip": len(rows), "limit": 200}
                )
                response.raise_for_status()
                body = response.json()
                page = body if isinstance(body, list) else body.get("items", [])
                rows.extend(page)
                if not page or isinstance(body, list) or not body.get("has_more"):
                    break
            else:
                self.truncated = True
        if self._transport is None:
            _PAGE_CACHE[key] = (time.monotonic(), rows)
        return rows

    async def _product_names(self, product_ids: set[str]) -> dict[str, dict]:
        async with self._client() as client:

            async def fetch(pid: str) -> tuple[str, dict | None]:
                response = await client.get(f"/api/v1/inventory/products/{pid}")
                return pid, response.json() if response.status_code == 200 else None

            found = await asyncio.gather(*(fetch(pid) for pid in product_ids))
        return {pid: body for pid, body in found if body is not None}

    async def booked_quantities(self, stockwire_job_id: str | int) -> dict[str, int]:
        """product_id -> quantity required on a rental job.

        The upstream ``job_id`` filter on ``/jobs/requirements`` is ignored, so rows are
        filtered here.
        """
        async with self._client() as client:
            response = await client.get(
                "/api/v1/jobs/requirements", params={"job_id": stockwire_job_id}
            )
            response.raise_for_status()
            body = response.json()
        rows = body if isinstance(body, list) else body.get("items", [])
        booked: dict[str, int] = {}
        for row in rows:
            if str(row.get("job_id")) == str(stockwire_job_id):
                pid = str(row["product_id"])
                booked[pid] = booked.get(pid, 0) + int(row.get("quantity_required") or 0)
        return booked

    async def search_catalog(
        self,
        *,
        q: str | None = None,
        categories: list[str] | None = None,
        manufacturers: list[str] | None = None,
        attributes: dict[str, str] | None = None,
        job_id: str | None = None,
        skip: int = 0,
        limit: int = 50,
        start_date: str | None = None,
        end_date: str | None = None,
        exclude_rental: bool = True,
    ) -> dict:
        """Faceted global catalog search over the Stockwire product list.

        Not limited to items booked on the job. The upstream only filters on one value per
        facet and has no attribute filters and no facet counts, so multi-value facets,
        ``attributes`` and the facet counts are computed here over the search result. ``job_id``
        (a rental job id) marks each hit with the quantity already booked. ``exclude_rental``
        hides rental-in products (e.g. from Eventory) by default so the catalog shows the
        company's own stock unless the caller opts in.

        When ``start_date``/``end_date`` are supplied the window is a rental period. We call the
        upstream ``with-availability`` endpoint, which returns the same paginated product list but
        with ``available_quantity`` (the minimum available across the window) inlined on every
        product — a single sweep replaces the one availability call per product we used to make.
        Without a window we fall back to the plain product list and use each product's
        current-stock count. Both endpoints reuse the same filters/pagination, so facets, ``total``
        and truncation are identical either way.
        """
        date_supported = bool(start_date and end_date)
        # The availability-bearing list endpoint reuses the same filters/pagination as the plain
        # list endpoint, so pointing ``_all_pages`` at it keeps facets/total/truncation intact
        # while inlining availability on every row.
        path = (
            "/api/v1/inventory/products/with-availability"
            if date_supported
            else "/api/v1/inventory/products"
        )
        params: dict[str, object] = {"exclude_rental": exclude_rental}
        if date_supported:
            params["start_date"] = start_date
            params["end_date"] = end_date
        if q:
            params["search"] = q
        if categories and len(categories) == 1:
            params["category"] = categories[0]
        if manufacturers and len(manufacturers) == 1:
            params["manufacturer"] = manufacturers[0]
        rows = await self._all_pages(path, params)

        def facet(field: str) -> dict[str, int]:
            counts: dict[str, int] = {}
            for row in rows:
                value = row.get(field)
                if value:
                    counts[value] = counts.get(value, 0) + 1
            return dict(sorted(counts.items()))

        facets = {"category": facet("category"), "manufacturer": facet("manufacturer")}
        if categories:
            rows = [r for r in rows if r.get("category") in categories]
        if manufacturers:
            rows = [r for r in rows if r.get("manufacturer") in manufacturers]
        for key, wanted in (attributes or {}).items():
            rows = [r for r in rows if str(r.get(key, "")).lower() == str(wanted).lower()]
        booked = await self.booked_quantities(job_id) if job_id else {}

        def available_qty(row: dict) -> int | None:
            if date_supported:
                ranged = row.get("available_quantity")
                if ranged is not None:
                    return int(ranged)
            return row.get("eventory_available_qty")

        items = [
            {
                **row,
                "available_qty": available_qty(row),
                "booked_qty": booked.get(str(row.get("id")), 0),
                "booked": booked.get(str(row.get("id")), 0) > 0 if job_id else None,
            }
            for row in rows[skip : skip + limit]
        ]
        return {
            "items": items,
            "total": len(rows),
            "facets": facets,
            "availability": {"date_range_supported": date_supported},
            "truncated": self.truncated,
        }

    async def search_own_products(
        self,
        *,
        q: str | None = None,
        category_ids: list[int] | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> dict:
        """Products of the company's own equipment, each with how many devices it has.

        ``GET /inventory/products`` lists everything, including rental-in products
        (``exclude_rental`` leaves those out). Own equipment is a product with devices in
        ``/inventory/devices``, and its quantity is the number of those devices. The upstream has
        no availability for a date yet, so ``available_qty`` is the device count for now; a date
        range can replace it once Stockwire exposes one (see docs/stockwire-integration-spec.md).
        """
        params: dict[str, object] = {"exclude_rental": True}
        if q:
            params["search"] = q
        products = await self._all_pages("/api/v1/inventory/products", params)
        devices = await self._all_pages("/api/v1/inventory/devices", {})
        counts: dict[str, int] = {}
        for device in devices:
            if device.get("product_id") is not None:
                key = str(device["product_id"])
                counts[key] = counts.get(key, 0) + 1
        wanted = set(category_ids or [])
        items = [
            {
                **product,
                "device_count": counts[str(product.get("id"))],
                "available_qty": counts[str(product.get("id"))],
            }
            for product in products
            if counts.get(str(product.get("id")))
            and (not wanted or product.get("category_id") in wanted)
        ]
        return {"items": items[skip : skip + limit], "total": len(items)}

    async def list_cases(self) -> list[dict]:
        """Devices that contain other devices (Stockwire has no "is a case" flag).

        A device is a case when another device points at it through ``case_device_id``.
        """
        rows = await self._all_pages("/api/v1/inventory/devices", {})
        counts: dict[str, int] = {}
        for row in rows:
            if row.get("case_device_id"):
                key = str(row["case_device_id"])
                counts[key] = counts.get(key, 0) + 1
        cases = [r for r in rows if str(r.get("id")) in counts]
        products = await self._product_names(
            {str(r["product_id"]) for r in cases if r.get("product_id")}
        )
        names = {pid: body.get("name") for pid, body in products.items()}
        return [
            {
                "id": case["id"],
                "asset_tag": case.get("asset_tag"),
                "name": names.get(str(case.get("product_id"))) or case.get("asset_tag"),
                "child_count": counts[str(case["id"])],
            }
            for case in cases
        ]

    async def list_child_devices(self, case_device_id: int | str) -> list[dict]:
        """Devices inside a case/rack, each with its product summary.

        ``/inventory/devices`` ignores a ``case_device_id`` query parameter and returns every
        device, so the children are selected here by their ``case_device_id`` field.
        """
        rows = await self._all_pages("/api/v1/inventory/devices", {})
        children = [r for r in rows if str(r.get("case_device_id")) == str(case_device_id)]
        products = await self._product_names(
            {str(r["product_id"]) for r in children if r.get("product_id")}
        )
        return [
            {
                **child,
                "product": {
                    k: products[str(child.get("product_id"))].get(k)
                    for k in ("id", "name", "sku", "manufacturer", "category")
                }
                if str(child.get("product_id")) in products
                else None,
            }
            for child in children
        ]

    async def list_product_devices(self, product_id: int | str) -> list[dict]:
        """Return physical inventory devices that belong to one Stockwire product."""
        rows = await self._all_pages("/api/v1/inventory/devices", {})
        return [row for row in rows if str(row.get("product_id")) == str(product_id)]

    async def get_product(self, product_id: int | str) -> dict:
        async with self._client() as client:
            response = await client.get(f"/api/v1/inventory/products/{product_id}")
            response.raise_for_status()
            return response.json()

    async def list_product_accessories(self, product_id: int | str) -> Any:
        """Accessories / components Stockwire lists for a product (stageboxes, expansion cards).

        ``GET /api/v1/inventory/products/{id}/accessories``. The envelope is returned as-is;
        ``console_router.normalize_accessories`` reads it tolerantly.
        """
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=self._headers(), timeout=15.0
        ) as client:
            response = await client.get(f"/api/v1/inventory/products/{product_id}/accessories")
            response.raise_for_status()
            return response.json()

    async def get_availability(self, product_id: int | str, start_date: str, end_date: str) -> dict:
        """Minimum available device quantity for an inclusive date range.

        The upstream response is a single object such as
        ``{"product_id": 888, "start_date": "...", "end_date": "...", "total_quantity": 2,
        "max_reserved_quantity": 0, "available_quantity": 2}`` where ``available_quantity`` is
        already the minimum available across the range. We request through the shared
        ``_client`` so the mock-transport used in tests is honoured.
        """
        async with self._client() as client:
            response = await client.get(
                f"/api/v1/inventory/products/{product_id}/availability",
                params={"start_date": start_date, "end_date": end_date},
            )
            response.raise_for_status()
            return response.json()

    async def get_availability_batch(
        self, product_ids: list[str | int], start_date: str, end_date: str
    ) -> dict[str, dict]:
        """Availability for many products over a window in a single call.

        Hits ``GET /api/v1/inventory/products/availability?product_ids=1,2,3`` and returns
        ``{str(product_id): raw availability dict}`` so callers can map straight back onto their
        product ids — the upstream returns a flat list, not a keyed object. Replaces the
        per-product loop the job-level availability endpoint used to run.

        A failed upstream call (e.g. a 404 for a product id that no longer exists) is raised to the
        caller, which can degrade to the isolated per-product path rather than blanking every row.
        """
        if not product_ids:
            return {}
        ids = ",".join(str(p) for p in product_ids)
        async with self._client() as client:
            response = await client.get(
                "/api/v1/inventory/products/availability",
                params={"product_ids": ids, "start_date": start_date, "end_date": end_date},
            )
            response.raise_for_status()
            rows = response.json()
        return {str(r.get("product_id")): r for r in rows}

    async def list_category_tree(self) -> list[dict]:
        async with self._client() as client:
            response = await client.get("/api/v1/inventory/categories/tree")
            response.raise_for_status()
            return response.json()

    async def list_categories(self) -> list[dict]:
        tree = await self.list_category_tree()
        out: list[dict] = []

        def walk(nodes: list[dict], prefix: str) -> None:
            for node in nodes:
                name = node.get("name") or ""
                path = f"{prefix} > {name}" if prefix else name
                out.append({"id": node.get("id"), "path": path})
                children = node.get("children") or []
                if children:
                    walk(children, path)

        walk(tree, "")
        return out

    async def list_product_models(self) -> list[dict]:
        """Every 3D model assignment (``GET /api/v1/inventory/models``): product, category and
        product type rows, each a model that comes with Stockwire (``base_model``) or an uploaded
        .glb (``file_id``)."""
        async with self._client() as client:
            response = await client.get("/api/v1/inventory/models")
            response.raise_for_status()
            data = response.json()
            return data if isinstance(data, list) else []

    async def download_file(self, file_id: int, max_bytes: int) -> bytes:
        """The bytes of one stored file, refused past ``max_bytes`` (the response is streamed)."""
        async with self._client(timeout=30.0) as client:
            async with client.stream(
                "GET", f"/api/v1/storage/files/{file_id}/download"
            ) as response:
                response.raise_for_status()
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise ValueError("The model file is larger than allowed")
                    chunks.append(chunk)
                return b"".join(chunks)

    async def create_defect_report(self, body: dict) -> dict:
        """Report a faulty unit (``POST /api/v1/inventory/defect-reports``).

        The rental side marks the unit as having an open defect; its key needs the editor role.
        """
        async with self._client() as client:
            response = await client.post("/api/v1/inventory/defect-reports", json=body)
            if response.status_code >= 400:
                raise RuntimeError(
                    f"HTTP {response.status_code} from stockwire-rental: {response.text[:300]}"
                )
            return response.json()

    async def add_requirement(self, job_id: str, body: dict) -> dict:
        """Add one device to a stockwire-rental job (``POST /api/v1/jobs/{id}/requirements``)."""
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=self._headers(), timeout=15.0
        ) as client:
            response = await client.post(f"/api/v1/jobs/{job_id}/requirements", json=body)
            if response.status_code >= 400:
                raise RuntimeError(
                    f"HTTP {response.status_code} from stockwire-rental: {response.text[:300]}"
                )
            return response.json()

    async def update_requirement(self, requirement_id: int, body: dict) -> dict:
        """Change an existing requirement (e.g. its quantity)."""
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=self._headers(), timeout=15.0
        ) as client:
            response = await client.put(f"/api/v1/jobs/requirements/{requirement_id}", json=body)
            if response.status_code >= 400:
                raise RuntimeError(
                    f"HTTP {response.status_code} from stockwire-rental: {response.text[:300]}"
                )
            return response.json()

    async def delete_requirement(self, requirement_id: int) -> bool:
        """Remove a device requirement. Returns False if it was already gone (404)."""
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=self._headers(), timeout=15.0
        ) as client:
            response = await client.delete(f"/api/v1/jobs/requirements/{requirement_id}")
            if response.status_code == 404:
                return False
            if response.status_code >= 400:
                raise RuntimeError(
                    f"HTTP {response.status_code} from stockwire-rental: {response.text[:300]}"
                )
            return True

    async def request_additions(self, job_id: str, items: list[dict]) -> list[dict]:
        """Add each item as a requirement (one POST per item, as stockwire-rental expects)."""
        created: list[dict] = []
        for item in items:
            created.append(await self.add_requirement(job_id, item))
        return created
