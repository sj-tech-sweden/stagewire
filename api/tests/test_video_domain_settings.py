"""Domain-grouped sync settings: one utility can serve audio and video."""

import json
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.sync import service
from app.domains.sync.models import SyncUtility
from app.domains.sync.ws import SyncUtilityManager
from app.main import app

BASE = "/api/v1"


async def test_utility_can_serve_both_domains_without_exposing_tokens(
    auth_headers: dict,
) -> None:
    client = AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    )
    try:
        utility = (
            await client.post(f"{BASE}/sync/utilities", json={"name": "Both domains"})
        ).json()
        response = await client.patch(
            f"{BASE}/sync/utilities/{utility['id']}/settings",
            json={
                "domains": ["audio", "video", "unknown"],
                "video_base_url": "http://hyperdeck.local:8008",
                "video_token": "very-secret-token",
                "ms_base_url": "http://console.local",
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["video_has_token"] is True
        assert "very-secret-token" not in json.dumps(body)

        async with db_mod.SessionLocal() as db:
            row = await db.get(SyncUtility, UUID(utility["id"]))
            assert row is not None
            assert row.settings["domains"] == ["audio", "video"]
            assert row.settings["video_base_url"] == "http://hyperdeck.local:8008"
            assert row.settings["video_token_enc"] != "very-secret-token"
            payload = service.settings_payload(row)
            assert payload["settings"]["video_token"] == "very-secret-token"
            assert payload["settings"]["video_base_url"] == "http://hyperdeck.local:8008"

        # Browser observers must never receive the decrypted token.
        seen: list[dict] = []

        class Observer:
            async def send_text(self, text):
                seen.append(json.loads(text))

        manager = SyncUtilityManager()
        manager.add_observer(Observer())  # type: ignore[arg-type]
        await manager.broadcast(
            utility["id"], {"type": "sync.settings", "utility_only": True, "payload": payload}
        )
        assert seen == []

        await client.delete(f"{BASE}/sync/utilities/{utility['id']}")
    finally:
        await client.aclose()
