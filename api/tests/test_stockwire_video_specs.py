"""Video specs come through the API key, so products that are not public give their full specs."""

import httpx

from app.domains.stockwire.client import StockwireClient

VIDEO = {"role": "switcher", "me_count": 2, "aux_count": 6}


def _rental(calls: list[httpx.Request]):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        authed = request.headers.get("Authorization") == "Bearer key-1"
        if request.url.path == "/api/v1/inventory/products/7":
            if not authed:
                return httpx.Response(401, json={"detail": "Credentials not provided"})
            # a product that is not public: only an authenticated read sees it
            body = {"id": 7, "is_public": False, "specs": {"video": VIDEO}}
            return httpx.Response(200, json=body)
        if request.url.path == "/api/v1/inventory/products/8":
            return httpx.Response(200, json={"id": 8, "specs": {"audio": {}}})
        if request.url.path == "/api/v1/inventory/products/9":
            return httpx.Response(404, json={"detail": "Product not found"})
        if request.url.path == "/api/v1/public/products/7/video-specs":
            return httpx.Response(200, json={"role": "other", "video": {"role": "other"}})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


async def test_video_specs_read_with_api_key() -> None:
    calls: list[httpx.Request] = []
    sw = StockwireClient(base_url="http://rental", token="key-1", transport=_rental(calls))
    assert await sw.get_video_specs(7) == {"video": VIDEO}
    assert [c.url.path for c in calls] == ["/api/v1/inventory/products/7"]
    assert calls[0].headers["Authorization"] == "Bearer key-1"


async def test_video_specs_none_without_video_block_or_product() -> None:
    calls: list[httpx.Request] = []
    sw = StockwireClient(base_url="http://rental", token="key-1", transport=_rental(calls))
    assert await sw.get_video_specs(8) is None
    assert await sw.get_video_specs(9) is None
    assert all("/public/" not in c.url.path for c in calls)


async def test_video_specs_fall_back_to_public_without_key(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "stockwire_api_token", None)
    calls: list[httpx.Request] = []
    sw = StockwireClient(base_url="http://rental", transport=_rental(calls))
    assert await sw.get_video_specs(7) == {"role": "other", "video": {"role": "other"}}
    assert [c.url.path for c in calls] == ["/api/v1/public/products/7/video-specs"]


async def test_apply_video_specs_uses_saved_integration_key(
    auth_headers: dict, monkeypatch
) -> None:
    """Regression: the video specs button built its client from env settings, so the key saved
    under Settings > Stockwire was never sent and non-public products came back limited."""
    from httpx import ASGITransport, AsyncClient

    from app.core import db as db_mod
    from app.domains.stockwire.config import _write_integration_raw, save_integration_config
    from app.main import app

    async def quiet(*_args, **_kwargs):
        return None

    monkeypatch.setattr("app.domains.audio.ws.publish_job_event", quiet)
    calls: list[httpx.Request] = []
    monkeypatch.setattr(StockwireClient, "default_transport", _rental(calls))
    async with db_mod.SessionLocal() as db:
        await save_integration_config(
            db, enabled=True, base_url="http://rental.test", api_key="key-1", public_url=""
        )
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
        ) as client:
            job = await client.post("/api/v1/jobs", json={"title": "Video specs key"})
            job_id = job.json()["id"]
            batch = await client.post(
                f"/api/v1/jobs/{job_id}/graph/devices/batch",
                json=[
                    {
                        "domain": "video",
                        "kind": "switcher",
                        "name": "ATEM",
                        "stockwire_product_id": "7",
                    }
                ],
            )
            device_id = batch.json()[0]["id"]
            res = await client.post(f"/api/v1/jobs/{job_id}/video/devices/{device_id}/specs")
            assert res.status_code == 200, res.text
            assert res.json()["role"] == "switcher"
        assert calls[0].url.host == "rental.test"
        assert calls[0].url.path == "/api/v1/inventory/products/7"
        assert calls[0].headers["Authorization"] == "Bearer key-1"
    finally:
        async with db_mod.SessionLocal() as db:
            await _write_integration_raw(db, {})
