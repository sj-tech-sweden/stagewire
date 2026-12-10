"""Update from Stockwire: fill empty size / weight / power on Stockwire-linked devices.

Pins that only empty fields are filled (a typed value always wins), decimal-comma catalog values
are read, devices without a product are left alone, one bad product does not stop the rest, and
every changed device is published to the room so a second editor sees it live.
"""

from httpx import ASGITransport, AsyncClient

from app.domains.graph.router import get_stockwire_client
from app.main import app

BASE = "/api/v1"

PRODUCTS = {
    # width x depth become the plan footprint; Stockwire's height is the own vertical size
    "1": {
        "width_cm": "120,5",
        "depth_cm": "45.5",
        "height_cm": "200",
        "weight_kg": "5,55",
        "power_consumption_watts": "300",
    },
    "2": {"width_cm": "10", "depth_cm": "20", "weight_kg": "1", "power_consumption_watts": "50"},
}


class FakeStockwire:
    def __init__(self) -> None:
        self.fetched: list[str] = []

    async def get_product(self, product_id):
        self.fetched.append(str(product_id))
        if str(product_id) not in PRODUCTS:
            raise RuntimeError("unknown product")
        return PRODUCTS[str(product_id)]


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _add(client, headers, base, name, product_id=None, attributes=None):
    body = {"domain": "audio", "name": name, "attributes": attributes or {}}
    if product_id:
        body["stockwire_product_id"] = product_id
    res = await client.post(f"{base}/devices", json=body, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def _device(client, headers, base, device_id):
    graph = (await client.get(base, headers=headers)).json()
    return next(d for d in graph["devices"] if d["id"] == device_id)


async def _attributes(client, headers, base, device_id):
    return (await _device(client, headers, base, device_id))["attributes"]


async def _run(client, headers, base, publish_target, monkeypatch):
    seen: list[tuple[str, dict]] = []

    async def spy(scope_id, event_type, payload):
        seen.append((event_type, payload))

    monkeypatch.setattr(publish_target, spy)
    fake = FakeStockwire()
    app.dependency_overrides[get_stockwire_client] = lambda: fake
    try:
        res = await client.post(f"{base}/stockwire-specs", headers=headers)
    finally:
        app.dependency_overrides.pop(get_stockwire_client, None)
    return res, seen, fake


JOB_PUBLISH = "app.domains.graph.router.publish_job_event"
VENUE_PUBLISH = "app.domains.graph.router.publish_venue_event"


async def test_job_backfill_fills_only_empty_fields(auth_headers, monkeypatch):
    async with _client() as client:
        job = (await client.post(f"{BASE}/jobs", json={"title": "J"}, headers=auth_headers)).json()
        base = f"{BASE}/jobs/{job['id']}/graph"
        empty = await _add(client, auth_headers, base, "Empty", "1")
        # the user typed a width and a weight: those must survive; the rest is filled in
        typed = await _add(
            client, auth_headers, base, "Typed", "1", {"width_cm": 99, "weight_kg": 7}
        )
        full = await _add(
            client,
            auth_headers,
            base,
            "Full",
            "2",
            # an older client's height_cm: stored as the depth (graph/placement.py)
            {"width_cm": 1, "height_cm": 2, "weight_kg": 3, "power_w": 4},
        )
        # a height typed by hand is kept
        tall = await _add(client, auth_headers, base, "Tall", "1")
        node = await _device(client, auth_headers, base, tall)
        await client.patch(
            f"{base}/devices/{tall}",
            json={"size_z_cm": 33, "expected_revision": node["revision"]},
            headers=auth_headers,
        )
        plain = await _add(client, auth_headers, base, "No product")
        res, seen, fake = await _run(client, auth_headers, base, JOB_PUBLISH, monkeypatch)
        assert res.status_code == 200, res.text
        assert res.json() == {"checked": 4, "updated": 3, "failed_products": 0}
        # each product is fetched once even though two devices use it
        assert sorted(fake.fetched) == ["1", "2"]

        got = await _attributes(client, auth_headers, base, empty)
        assert (got["width_cm"], got["depth_cm"]) == (120.5, 45.5)
        # Stockwire's height fills the empty own height (#269 phase 4)
        assert (await _device(client, auth_headers, base, empty))["size_z_cm"] == 200
        assert (await _device(client, auth_headers, base, tall))["size_z_cm"] == 33
        assert (got["weight_kg"], got["power_w"]) == (5.55, 300)
        got = await _attributes(client, auth_headers, base, typed)
        assert (got["width_cm"], got["weight_kg"]) == (99, 7)
        assert (got["depth_cm"], got["power_w"]) == (45.5, 300)
        got = await _attributes(client, auth_headers, base, full)
        assert (got["width_cm"], got["depth_cm"], got["weight_kg"], got["power_w"]) == (1, 2, 3, 4)
        assert "height_cm" not in got
        assert "width_cm" not in await _attributes(client, auth_headers, base, plain)

        assert sorted(p["id"] for _, p in seen) == sorted([empty, typed, tall])
        assert {t for t, _ in seen} == {"graph.device.upsert"}

        # a second run has nothing left to fill
        again, _, _ = await _run(client, auth_headers, base, JOB_PUBLISH, monkeypatch)
        assert again.json()["updated"] == 0


async def test_backfill_counts_a_product_stockwire_cannot_return(auth_headers, monkeypatch):
    async with _client() as client:
        job = (await client.post(f"{BASE}/jobs", json={"title": "J"}, headers=auth_headers)).json()
        base = f"{BASE}/jobs/{job['id']}/graph"
        await _add(client, auth_headers, base, "Gone", "404")
        ok = await _add(client, auth_headers, base, "Ok", "2")
        res, _, _ = await _run(client, auth_headers, base, JOB_PUBLISH, monkeypatch)
        assert res.json() == {"checked": 2, "updated": 1, "failed_products": 1}
        assert (await _attributes(client, auth_headers, base, ok))["power_w"] == 50


async def test_venue_backfill_fills_and_publishes_to_the_venue_room(auth_headers, monkeypatch):
    async with _client() as client:
        venue = (
            await client.post(
                f"{BASE}/venues",
                json={"name": "V", "venue_width_cm": 1000, "venue_height_cm": 800},
                headers=auth_headers,
            )
        ).json()
        base = f"{BASE}/venues/{venue['id']}/graph"
        device = await _add(client, auth_headers, base, "Rig", "1")
        res, seen, _ = await _run(client, auth_headers, base, VENUE_PUBLISH, monkeypatch)
        assert res.json() == {"checked": 1, "updated": 1, "failed_products": 0}
        got = await _attributes(client, auth_headers, base, device)
        assert got["width_cm"] == 120.5 and got["power_w"] == 300
        assert [(t, p["id"]) for t, p in seen] == [("graph.device.upsert", device)]


async def test_backfill_404s_for_unknown_job_and_venue(auth_headers):
    missing = "00000000-0000-0000-0000-000000000000"
    app.dependency_overrides[get_stockwire_client] = lambda: FakeStockwire()
    try:
        async with _client() as client:
            job = await client.post(
                f"{BASE}/jobs/{missing}/graph/stockwire-specs", headers=auth_headers
            )
            venue = await client.post(
                f"{BASE}/venues/{missing}/graph/stockwire-specs", headers=auth_headers
            )
        assert job.status_code == 404 and venue.status_code == 404
    finally:
        app.dependency_overrides.pop(get_stockwire_client, None)
