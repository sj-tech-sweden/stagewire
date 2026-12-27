"""3D models from Stockwire (#418): the closest assignment wins; only model files are proxied."""

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.stockwire import models3d
from app.domains.stockwire.client import StockwireClient
from app.domains.stockwire.config import save_integration_config
from app.main import app

BASE = "/api/v1"
GLB = b"glTF\x02\x00\x00\x00" + b"\x00" * 64

PRODUCTS = {
    1: {"id": 1, "category_id": 11, "product_type": "equipment"},  # own model (a file)
    2: {"id": 2, "category_id": 11, "product_type": "equipment"},  # parent category's model
    3: {"id": 3, "category_id": 20, "product_type": "case"},  # nothing: a case is a flight case
    4: {"id": 4, "category_id": 20, "product_type": "accessory"},  # product type's model
    5: {"id": 5, "category_id": 20, "product_type": "equipment"},  # nothing: a box
    6: {"id": 6, "category_id": 11, "product_type": "equipment"},  # "box" on purpose
}
MODELS = [
    {"scope": "product", "ref": "1", "source": "file", "file_id": 77, "fit": "stretch", "turn": 90},
    {
        "scope": "product",
        "ref": "6",
        "source": "base",
        "base_model": "box",
        "fit": "contain",
        "turn": 0,
    },
    {
        "scope": "category",
        "ref": "10",
        "source": "base",
        "base_model": "sofa",
        "turn": 180,
        "color": "#7a2633",
    },
    {"scope": "product_type", "ref": "accessory", "source": "base", "base_model": "mic_stand"},
]
TREE = [
    {"id": 10, "name": "Audio", "children": [{"id": 11, "name": "Tops", "children": []}]},
    {"id": 20, "name": "Other", "children": []},
]


@pytest.fixture
async def rental(monkeypatch):
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        asked.append(path)
        if path == "/api/v1/inventory/models":
            return httpx.Response(200, json=MODELS)
        if path == "/api/v1/inventory/categories/tree":
            return httpx.Response(200, json=TREE)
        if path.startswith("/api/v1/inventory/products/"):
            product = PRODUCTS.get(int(path.rsplit("/", 1)[1]))
            return httpx.Response(200, json=product) if product else httpx.Response(404)
        if path.startswith("/api/v1/storage/files/"):
            return httpx.Response(200, content=GLB)
        return httpx.Response(404)

    monkeypatch.setattr(StockwireClient, "default_transport", httpx.MockTransport(handle))
    bus = models3d._bus()
    for key in list(getattr(bus, "_cache", {})):
        if key.startswith("stockwire:models3d"):
            bus._cache.pop(key, None)
    async with db_mod.SessionLocal() as db:
        await save_integration_config(
            db, enabled=True, base_url="http://rental.test", api_key="k", public_url=""
        )
    yield asked
    async with db_mod.SessionLocal() as db:
        await save_integration_config(
            db, enabled=False, base_url="http://rental.test", api_key="k", public_url=""
        )


@pytest.mark.asyncio
async def test_each_product_gets_its_closest_model_and_files_are_proxied(auth_headers, rental):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        res = await api.get(f"{BASE}/stockwire/product-models", params={"ids": "1,2,3,4,5,6,999,x"})
        assert res.status_code == 200, res.text
        models = res.json()["models"]
        assert models["1"] == {"file_id": 77, "fit": "stretch", "turn": 90, "base": None}
        assert models["2"] == {"base": "sofa", "turn": 180, "paint": "#7a2633"}
        assert models["3"] == {"base": "flight_case", "turn": 0}
        assert models["4"] == {"base": "mic_stand", "turn": 0}
        assert models["5"] is None and models["6"] is None and models["999"] is None
        assert "x" not in models

        # cached: a second ask does not list the models again
        listed = rental.count("/api/v1/inventory/models")
        await api.get(f"{BASE}/stockwire/product-models", params={"ids": "2"})
        assert rental.count("/api/v1/inventory/models") == listed

        glb = await api.get(f"{BASE}/stockwire/product-models/files/77")
        assert glb.status_code == 200 and glb.content == GLB
        assert glb.headers["content-type"] == "model/gltf-binary"
        assert "immutable" in glb.headers["cache-control"]
        # a file no model points at is not served
        assert (await api.get(f"{BASE}/stockwire/product-models/files/78")).status_code == 404


@pytest.mark.asyncio
async def test_without_stockwire_everything_is_a_box(auth_headers):
    async with db_mod.SessionLocal() as db:
        await save_integration_config(
            db, enabled=False, base_url="http://rental.test", api_key="", public_url=""
        )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        res = await api.get(f"{BASE}/stockwire/product-models", params={"ids": "1"})
        assert res.json() == {"enabled": False, "models": {"1": None}}
        assert (await api.get(f"{BASE}/stockwire/product-models/files/77")).status_code == 404
