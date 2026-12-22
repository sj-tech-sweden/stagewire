"""Lamp check (#398): mark fixtures OK or faulty, everyone sees it, faults go to Stockwire.

Stockwire is a fake ``httpx.MockTransport``; a fixture is only sent once it is linked to its
Stockwire unit (``stockwire_device_id`` on its graph node), and only once.
"""

import json
import uuid

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.graph import fixtures_native
from app.domains.lighting import checks
from app.domains.stockwire.client import StockwireClient
from app.domains.stockwire.config import save_integration_config
from app.main import app

BASE = "/api/v1"


@pytest.mark.asyncio
async def test_lamp_check_marks_shares_and_sends_faults_to_stockwire(auth_headers, monkeypatch):
    from test_viewer_read_only import _user

    sent: list[dict] = []

    def rental(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/api/v1/inventory/defect-reports":
            body = json.loads(request.content)
            sent.append(body)
            return httpx.Response(200, json={"id": 77, **body})
        return httpx.Response(404)

    monkeypatch.setattr(StockwireClient, "default_transport", httpx.MockTransport(rental))
    published: list[tuple[str, str, dict]] = []

    async def capture(job_id, kind, payload):
        published.append((str(job_id), kind, payload))

    monkeypatch.setattr(checks, "publish_job_event", capture)
    viewer = await _user("lamp-viewer@test.local", "viewer")

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        job_id = (await api.post(f"{BASE}/jobs", json={"title": "Lamp show"})).json()["id"]
        fixture = (
            await api.post(
                f"{BASE}/jobs/{job_id}/fixtures",
                json={
                    "fixture_type": "Spot",
                    "location": "Truss 1",
                    "universe": 1,
                    "dmx_address": 9,
                },
            )
        ).json()
        fid = fixture["id"]
        url = f"{BASE}/jobs/{job_id}/lighting/checks"

        assert (await api.get(url)).json() == []
        # a viewer reads, never marks
        assert (await api.get(url, headers=viewer)).status_code == 200
        res = await api.put(f"{url}/{fid}", json={"status": "ok"}, headers=viewer)
        assert res.status_code == 403
        # an unknown fixture is refused
        assert (await api.put(f"{url}/{uuid.uuid4()}", json={"status": "ok"})).status_code == 404

        res = await api.put(f"{url}/{fid}", json={"status": "ok"})
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "ok"
        assert published[-1][1] == "lighting.check.upsert"
        # an OK fixture is not sent
        assert (await api.post(f"{url}/{fid}/stockwire")).status_code == 422

        res = await api.put(f"{url}/{fid}", json={"status": "faulty", "note": " Lamp flickers "})
        assert res.json()["note"] == "Lamp flickers"
        # not linked to a Stockwire unit yet: refused, nothing sent
        res = await api.post(f"{url}/{fid}/stockwire")
        assert res.status_code == 422
        assert "Stockwire unit" in res.json()["detail"]
        assert sent == []

        async with db_mod.SessionLocal() as db:
            host = (await fixtures_native.host_nodes(db, uuid.UUID(job_id)))[uuid.UUID(fid)]
            host.stockwire_device_id = "1234"
            await db.commit()
            # integration off: refused
            await save_integration_config(
                db, enabled=False, base_url="http://rental.test", api_key="k", public_url=""
            )
        res = await api.post(f"{url}/{fid}/stockwire")
        assert res.status_code == 422
        assert "integration is off" in res.json()["detail"]

        async with db_mod.SessionLocal() as db:
            await save_integration_config(
                db, enabled=True, base_url="http://rental.test", api_key="k", public_url=""
            )
        res = await api.post(f"{url}/{fid}/stockwire", headers=viewer)
        assert res.status_code == 403
        res = await api.post(f"{url}/{fid}/stockwire")
        assert res.status_code == 200, res.text
        assert res.json()["stockwire_defect_id"] == "77"
        assert sent[0]["device_id"] == 1234
        assert sent[0]["title"] == "Faulty: Spot Truss 1 (1/9)"
        assert sent[0]["description"].startswith("Lamp flickers")
        assert "Lamp show" in sent[0]["description"]
        # sent once
        assert (await api.post(f"{url}/{fid}/stockwire")).status_code == 409
        assert len(sent) == 1

        # marking it OK later keeps the record of the report
        res = await api.put(f"{url}/{fid}", json={"status": "ok"})
        assert res.json()["stockwire_defect_id"] == "77"

        # clear one, then reset all
        assert (await api.delete(f"{url}/{fid}")).status_code == 204
        assert published[-1][1] == "lighting.check.delete"
        await api.put(f"{url}/{fid}", json={"status": "ok"})
        assert (await api.delete(url, headers=viewer)).status_code == 403
        assert (await api.delete(url)).status_code == 204
        assert published[-1][1] == "lighting.check.reset"
        assert (await api.get(url)).json() == []

        # a removed fixture's check is left out
        await api.put(f"{url}/{fid}", json={"status": "faulty"})
        assert (await api.delete(f"{BASE}/jobs/{job_id}/fixtures/{fid}")).status_code in (200, 204)
        assert (await api.get(url)).json() == []
