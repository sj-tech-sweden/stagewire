"""Company-wide channel templates (issue #323): defaults, admin-only edits, validation, realtime."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.auth.models import User
from app.domains.auth.security import create_access_token, hash_password
from app.domains.settings.channel_templates import ITEM_TYPES, default_templates
from app.main import app

BASE = "/api/v1"
URL = f"{BASE}/settings/channel-templates"


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _viewer_headers() -> dict:
    async with db_mod.SessionLocal() as db:
        user = User(
            email="viewer@test.local",
            password_hash=hash_password("viewerpass"),
            first_name="View",
            last_name="Er",
            full_name="View Er",
            role="viewer",
            is_active=True,
            is_admin=False,
            auth_source="local",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return {"Authorization": f"Bearer {create_access_token(user.id, user.email, user.role)}"}


def test_the_shipped_defaults_cover_every_item_type_with_one_default_each():
    templates = default_templates()
    assert [i.item_type for i in templates.items] == list(ITEM_TYPES)
    kit = templates.variant("drum_kit", None)
    assert kit.id == "standard"
    metal = templates.variant("drum_kit", "metal")
    names = [c.name for c in metal.channels]
    assert names[:3] == ["Kick In", "Kick Out 1", "Kick Out 2"] and "Ride" in names
    assert any(c.stereo and c.name == "OH" for c in metal.channels)
    assert templates.variant("keyboard", None).channels[0].input_type == "di"


@pytest.mark.asyncio
async def test_templates_are_read_by_anyone_edited_by_admins_and_published(
    auth_headers, monkeypatch
):
    """Covers: GET for a viewer (defaults), PUT/DELETE refused for a viewer, an admin's save
    (validated, merged with the defaults for item types it leaves out, sent to the company-wide
    room), and a reset back to the defaults."""
    seen: list[tuple[str, dict]] = []

    async def spy(event_type, payload):
        seen.append((event_type, payload.model_dump(mode="json")))

    monkeypatch.setattr("app.domains.audio.ws.publish_instance_event", spy)
    viewer = await _viewer_headers()
    async with _client() as client:
        got = await client.get(URL, headers=viewer)
        assert got.status_code == 200, got.text
        assert len(got.json()["items"]) == len(ITEM_TYPES)

        body = {
            "items": [
                {
                    "item_type": "drum_kit",
                    "variants": [
                        {
                            "id": "house",
                            "name": "House kit",
                            "default": True,
                            "channels": [
                                {"name": " Kick ", "input_type": "microphone"},
                                {
                                    "name": "OH",
                                    "phantom_power": True,
                                    "stereo": True,
                                    "mic_name": "KM184",
                                    "mic_product_id": "p-184",
                                },
                            ],
                        }
                    ],
                }
            ]
        }
        assert (await client.put(URL, json=body, headers=viewer)).status_code == 403
        assert (await client.delete(URL, headers=viewer)).status_code == 403

        saved = await client.put(URL, json=body, headers=auth_headers)
        assert saved.status_code == 200, saved.text
        items = {i["item_type"]: i for i in saved.json()["items"]}
        assert len(items) == len(ITEM_TYPES)  # the rest kept their defaults
        kit = items["drum_kit"]["variants"]
        assert [v["id"] for v in kit] == ["house"]
        assert kit[0]["channels"][0]["name"] == "Kick"  # trimmed
        assert kit[0]["channels"][1]["mic_product_id"] == "p-184"
        assert items["keyboard"]["variants"][0]["id"] == "stereo"
        # a viewer now reads the house kit
        got = (await client.get(URL, headers=viewer)).json()
        assert next(i for i in got["items"] if i["item_type"] == "drum_kit")["variants"] == kit
        assert seen[-1][0] == "channel_templates.update"
        assert seen[-1][1]["items"][0]["variants"][0]["id"] == "house"

        # validation: one default per item, known item types, unique ids, a name per channel
        def kit_with(variants):
            return {"items": [{"item_type": "drum_kit", "variants": variants}]}

        one = {"id": "a", "name": "A", "default": True, "channels": []}
        bad = [
            kit_with([{**one, "default": False}]),
            kit_with([one, {**one, "name": "B"}]),
            kit_with([one, {**one, "id": "b"}]),
            kit_with([{**one, "id": "Not A Slug"}]),
            kit_with([{**one, "channels": [{"name": "  "}]}]),
            kit_with([{**one, "channels": [{"name": "X", "input_type": "line"}]}]),
            {"items": [{"item_type": "spaceship", "variants": [one]}]},
        ]
        for payload in bad:
            refused = await client.put(URL, json=payload, headers=auth_headers)
            assert refused.status_code == 422, payload

        reset = await client.delete(URL, headers=auth_headers)
        assert reset.status_code == 200
        kit = next(i for i in reset.json()["items"] if i["item_type"] == "drum_kit")
        assert kit["variants"][0]["id"] == "standard"
        assert seen[-1][0] == "channel_templates.update"
        got = (await client.get(URL, headers=viewer)).json()
        assert next(i for i in got["items"] if i["item_type"] == "drum_kit") == kit


def test_the_instance_socket_needs_an_active_account(auth_headers):
    """The company-wide room admits a logged-in user and refuses a missing or bad token."""
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect

    token = auth_headers["Authorization"].split()[1]
    with TestClient(app) as client:
        with client.websocket_connect(f"{BASE}/ws/instance?token={token}"):
            pass
        for bad in ("", "?token=nope"):
            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect(f"{BASE}/ws/instance{bad}") as ws:
                    ws.receive_text()
