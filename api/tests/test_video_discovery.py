"""On-demand device discovery run directly by the Link utility."""

import json
import time

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from starlette.testclient import TestClient

from app.core import db as db_mod
from app.domains.sync.ws import manager
from app.domains.video.models import VideoDiscoveredDevice
from app.main import app

BASE = "/api/v1"


async def test_link_reports_discovery_to_the_setup_ui(auth_headers: dict) -> None:
    client = AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    )
    try:
        utility = (
            await client.post(f"{BASE}/sync/utilities", json={"name": "Discovery Link"})
        ).json()
        request = await client.post(
            f"{BASE}/sync/video/discover",
            json={"utility_id": utility["id"], "kind": "atem"},
        )
        assert request.status_code == 200, request.text
        request_id = request.json()["request_id"]

        with TestClient(app) as test_client:
            test_client.headers.update(auth_headers)
            seen: list[dict] = []

            class Observer:
                async def send_text(self, text):
                    seen.append(json.loads(text))

            observer = Observer()
            manager.add_observer(observer)  # type: ignore[arg-type]
            try:
                with test_client.websocket_connect(
                    f"/api/v1/ws/sync-utilities?token={utility['token']}"
                ) as ws:
                    ws.send_json(
                        {
                            "type": "video.discover.result",
                            "payload": {
                                "request_id": request_id,
                                "kind": "atem",
                                "devices": [
                                    {
                                        "identifier": "192.168.1.50",
                                        "ip": "192.168.1.50",
                                        "hostname": "studio-atem",
                                        "model": "ATEM Mini Pro",
                                        "source": "udp_response",
                                    }
                                ],
                            },
                        }
                    )
                    for _ in range(20):
                        if seen:
                            break
                        time.sleep(0.05)
            finally:
                manager.remove_observer(observer)  # type: ignore[arg-type]

        assert any(
            message.get("type") == "video.discovery.result"
            and message["payload"]["request_id"] == request_id
            for message in seen
        )

        listed = await client.get(
            f"{BASE}/sync/video/discovery",
            params={"utility_id": utility["id"], "kind": "atem"},
        )
        assert listed.status_code == 200
        assert listed.json()[0]["identifier"] == "192.168.1.50"

        async with db_mod.SessionLocal() as db:
            rows = (await db.scalars(select(VideoDiscoveredDevice))).all()
            for row in rows:
                await db.delete(row)
            await db.commit()
        await client.delete(f"{BASE}/sync/utilities/{utility['id']}")
    finally:
        await client.aclose()
