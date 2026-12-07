"""On-demand device discovery run directly by the Link utility."""

import asyncio
import json

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core import db as db_mod
from app.domains.sync.ws import manager, sync_utility_ws
from app.domains.video.models import VideoDiscoveredDevice
from app.main import app
from tests.live_socket import LiveSocket

BASE = "/api/v1"


async def test_link_reports_discovery_to_the_setup_ui(auth_headers: dict) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as client:
        utility = (
            await client.post(f"{BASE}/sync/utilities", json={"name": "Discovery Link"})
        ).json()
        request = await client.post(
            f"{BASE}/sync/video/discover",
            json={"utility_id": utility["id"], "kind": "atem"},
        )
        assert request.status_code == 200, request.text
        request_id = request.json()["request_id"]

        seen: list[dict] = []

        class Observer:
            async def send_text(self, text):
                seen.append(json.loads(text))

        observer = Observer()
        manager.add_observer(observer)  # type: ignore[arg-type]
        try:
            socket = LiveSocket(token=utility["token"])
            socket.start(sync_utility_ws)
            await socket.send(
                "video.discover.result",
                {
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
            )
            for _ in range(200):
                if seen:
                    break
                await asyncio.sleep(0.05)
            await socket.finish()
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
