"""3D models from Stockwire (#418): what a gear item linked to a Stockwire product looks like in 3D.

Stockwire (since its warehouse 3D view) can give a product, a category or a product type a 3D
model: one that comes with the app (``base_model``, a key such as ``speaker`` that the web draws
from simple shapes at the item's real size) or an uploaded .glb (``file_id``). The closest one
wins: the product's own, then its category and the categories above it, then its product type.
With none, a case is drawn as a flight case and anything else as a box. This file does that same
resolution (stockwire-rental ``frontend/src/utils/product-models.js``) so the browser asks once
for all the products on a plot, and it proxies the .glb files, so the browser never needs a
Stockwire login.

Only files that a model assignment points at are proxied: this is not a general file download.
Stockwire answers are cached in Valkey for a short while (every API worker shares them); a model
changed in Stockwire shows in Stagewire within a minute.
"""

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.db import get_db
from app.domains.auth.deps import get_current_user
from app.domains.stockwire.client import StockwireClient
from app.domains.stockwire.config import load_integration_config

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/stockwire", tags=["stockwire"], dependencies=[Depends(get_current_user)]
)

PLAIN_BOX = "box"  # chosen on purpose in Stockwire: a box, even when the category has a model
DEFAULT_CASE = "flight_case"
MAX_PRODUCTS = 200
# Stockwire refuses uploads past 5 MB; a little room in case that limit grows.
MAX_FILE_BYTES = 8 * 1024 * 1024
MODELS_TTL = 60
PRODUCT_TTL = 300
CATEGORY_TTL = 300


def _bus():
    from app.domains.display.live import _realtime

    return _realtime()


async def _cached(key: str, ttl: int, fetch) -> Any:
    raw = await _bus().cache_get(key)
    if raw is not None:
        try:
            return json.loads(raw)
        except ValueError:
            pass
    value = await fetch()
    await _bus().cache_set(key, json.dumps(value), ttl)
    return value


async def _client(db) -> StockwireClient | None:
    cfg = await load_integration_config(db)
    if not cfg.get("enabled") or not cfg.get("api_key"):
        return None
    return StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])


def _category_parents(tree: list[dict]) -> dict[str, str | None]:
    """category id -> parent id, from Stockwire's category tree."""
    out: dict[str, str | None] = {}

    def walk(nodes: list[dict], parent: str | None) -> None:
        for node in nodes or []:
            cid = str(node.get("id"))
            out[cid] = parent
            walk(node.get("children") or [], cid)

    walk(tree, None)
    return out


def resolve(
    product: dict | None, assignments: dict[str, dict], parents: dict[str, str | None]
) -> dict | None:
    """What to draw for one product: ``{"base", "turn", "paint"?}`` (``paint`` only when a colour
    is chosen), ``{"file_id", "fit", "turn", "base"}`` (``base`` is drawn until the file loads,
    or if it cannot be read) or None for a box."""
    if product is None:
        return None
    is_case = product.get("product_type") == "case"
    found = assignments.get(f"product:{product.get('id')}")
    category = product.get("category_id")
    depth = 0
    while found is None and category is not None and depth < 20:
        found = assignments.get(f"category:{category}")
        category = parents.get(str(category))
        depth += 1
    if found is None:
        found = assignments.get(f"product_type:{product.get('product_type') or 'equipment'}")
    if found is None:
        return {"base": DEFAULT_CASE, "turn": 0} if is_case else None
    turn = found.get("turn") or 0
    if found.get("source") == "file" and found.get("file_id"):
        return {
            "file_id": int(found["file_id"]),
            "fit": found.get("fit") or "contain",
            "turn": turn,
            "base": DEFAULT_CASE if is_case else None,
        }
    base = found.get("base_model")
    if not base or base == PLAIN_BOX:
        return None
    # the colour chosen for its cloth or lacquer; an older Stockwire has none to give
    paint = found.get("color")
    return {"base": base, "turn": turn, **({"paint": paint} if paint else {})}


async def _assignments(sw: StockwireClient) -> dict[str, dict]:
    rows = await _cached("stockwire:models3d:list", MODELS_TTL, sw.list_product_models)
    return {f"{r.get('scope')}:{r.get('ref')}": r for r in rows if isinstance(r, dict)}


async def _product(sw: StockwireClient, product_id: str) -> dict | None:
    async def fetch() -> dict | None:
        try:
            p = await sw.get_product(product_id)
        except Exception as exc:  # noqa: BLE001 - a missing product is drawn as a box
            logger.info("Stockwire product %s for 3D: %s", product_id, exc)
            return None
        return {
            "id": p.get("id"),
            "category_id": p.get("category_id"),
            "product_type": p.get("product_type") or "equipment",
        }

    return await _cached(f"stockwire:models3d:product:{product_id}", PRODUCT_TTL, fetch)


@router.get("/product-models")
async def product_models(
    ids: str = Query("", description="Comma-separated Stockwire product ids"),
    db=Depends(get_db),
) -> dict:
    """The 3D model of each product, by product id (null: draw a box).

    Without the Stockwire integration every product is a box (``enabled: false``), so the 3D view
    works the same without it.
    """
    wanted = [i.strip() for i in ids.split(",") if i.strip().isdigit()][:MAX_PRODUCTS]
    sw = await _client(db)
    if sw is None or not wanted:
        return {"enabled": sw is not None, "models": dict.fromkeys(wanted)}
    try:
        assignments = await _assignments(sw)
        parents = await _cached(
            "stockwire:models3d:categories",
            CATEGORY_TTL,
            lambda: _parents_of(sw),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, f"Stockwire upstream error: {type(exc).__name__}"
        ) from exc
    out: dict[str, dict | None] = {}
    for pid in dict.fromkeys(wanted):
        out[pid] = resolve(await _product(sw, pid), assignments, parents)
    return {"enabled": True, "models": out}


async def _parents_of(sw: StockwireClient) -> dict[str, str | None]:
    return _category_parents(await sw.list_category_tree())


@router.get("/product-models/files/{file_id}")
async def product_model_file(file_id: int, db=Depends(get_db)) -> Response:
    """An uploaded .glb model, only when a Stockwire model assignment points at it.

    A file id never changes content (a new upload gets a new id), so the browser may keep it.
    """
    sw = await _client(db)
    if sw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stockwire is not connected")
    try:
        assignments = await _assignments(sw)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Stockwire upstream error") from exc
    if not any(str(a.get("file_id")) == str(file_id) for a in assignments.values()):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found")
    try:
        payload = await sw.download_file(file_id, MAX_FILE_BYTES)
    except ValueError as exc:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Stockwire upstream error") from exc
    return Response(
        content=payload,
        media_type="model/gltf-binary",
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )
