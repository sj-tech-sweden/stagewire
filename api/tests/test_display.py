"""Display screens: pairing, claim, live config and control (issue #199).

Screens are driven through ``LiveSocket`` on the test's own loop, like the utility sockets, so the
suite never depends on TestClient's portal teardown.
"""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.core import db as db_mod
from app.domains.display import presets
from app.domains.display.models import DisplayScreen
from app.domains.display.service import hash_token
from app.domains.display.ws import display_pending_ws, display_ws, manager
from app.main import app
from tests.live_socket import LiveSocket

BASE = "/api/v1"
ALPHABET = set("ABCDEFGHJKMNPQRSTUVWXYZ23456789")


def _client(headers: dict | None = None) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers or {}
    )


async def _pair(token: str) -> dict:
    """What the display does on load: register its token and receive a code."""
    async with _client() as anon:
        res = await anon.post(f"{BASE}/display/pairing", json={"device_token": token})
    assert res.status_code == 201, res.text
    return res.json()


async def _job(api: AsyncClient) -> str:
    return (await api.post(f"{BASE}/jobs", json={"title": "Showday"})).json()["id"]


async def _claim(
    api: AsyncClient, code: str, job_id: str, name: str = "Stage Left RF", preset="stage_tech"
):
    return await api.post(
        f"{BASE}/display/claim",
        json={"pairing_code": code, "job_id": job_id, "name": name, "preset_id": preset},
    )


async def _paired_screen(api: AsyncClient, token: str, job_id: str, name="Stage Left RF") -> str:
    """Pair a token, claim it into the job, and return the screen id."""
    code = (await _pair(token))["pairing_code"]
    res = await _claim(api, code, job_id, name)
    assert res.status_code == 200, res.text
    return res.json()["id"]


async def test_pairing_shows_a_six_character_code_and_is_stable_for_one_token(auth_headers):
    token = "tok-" + uuid.uuid4().hex
    first = await _pair(token)
    assert len(first["pairing_code"]) == 6
    assert set(first["pairing_code"]) <= ALPHABET
    assert first["claimed"] is False
    # a reloaded display keeps its code while it is still valid
    assert (await _pair(token))["pairing_code"] == first["pairing_code"]


async def test_a_claimed_screen_is_bound_to_the_job_and_named(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        token = "tok-" + uuid.uuid4().hex
        code = (await _pair(token))["pairing_code"]
        res = await _claim(api, code, job_id, name="Green Room")
        assert res.status_code == 200, res.text
        screen = res.json()
        assert screen["name"] == "Green Room" and screen["job_id"] == job_id
        assert screen["pairing_code"] is None  # the code is spent
        listed = (await api.get(f"{BASE}/display/screens", params={"job_id": job_id})).json()
        assert [s["name"] for s in listed] == ["Green Room"]


async def test_the_device_token_is_stored_only_as_a_hash(auth_headers):
    token = "tok-" + uuid.uuid4().hex
    await _pair(token)
    async with db_mod.SessionLocal() as db:
        stored = await db.scalar(
            select(DisplayScreen.device_token_hash).where(
                DisplayScreen.device_token_hash == hash_token(token)
            )
        )
    assert stored == hash_token(token) and stored != token


async def test_claiming_needs_a_signed_in_user():
    async with _client() as anon:
        res = await anon.post(
            f"{BASE}/display/claim",
            json={"pairing_code": "ABC234", "job_id": str(uuid.uuid4()), "name": "x"},
        )
    assert res.status_code == 401


async def test_an_expired_code_cannot_be_claimed(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        token = "tok-" + uuid.uuid4().hex
        code = (await _pair(token))["pairing_code"]
        async with db_mod.SessionLocal() as db:
            await db.execute(
                update(DisplayScreen)
                .where(DisplayScreen.pairing_code == code)
                .values(pairing_expires_at=datetime.now(UTC) - timedelta(minutes=1))
            )
            await db.commit()
        res = await _claim(api, code, job_id)
        assert res.status_code == 410


async def test_the_pending_screen_receives_its_claim_without_reloading(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        token = "tok-" + uuid.uuid4().hex
        registered = await _pair(token)
        pending = LiveSocket(token=token)
        pending.start(display_pending_ws)
        shown = await pending.wait_for("display.pending")
        assert shown["payload"]["pairing_code"] == registered["pairing_code"]

        await _claim(api, registered["pairing_code"], job_id)
        claimed = await pending.wait_for("display.claimed")
        assert claimed["payload"]["job_id"] == job_id
        await pending.finish()


async def test_a_paired_screen_receives_its_planning_and_preset(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        lst = (await api.post(f"{BASE}/jobs/{job_id}/channel-lists", json={"name": "FOH"})).json()
        await api.post(
            f"{BASE}/jobs/{job_id}/channel-lists/{lst['id']}/channels",
            json={"channel_number": 1, "source_label": "Vox 1", "performer_name": "Anna"},
        )
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        config = await screen.wait_for("display.config")
        payload = config["payload"]
        assert payload["preset"]["id"] == "stage_tech"
        widgets = payload["grid"]["widgets"]
        assert [w["type"] for w in widgets] == [
            w["type"] for w in presets.BUILTIN_BY_ID["stage_tech"]["grid"]["widgets"]
        ]
        # planning widgets are marked as such; live widgets wait for Link
        assert {w["type"]: w["source"] for w in widgets}["mic_board"] == "planning"
        assert {w["type"]: w["source"] for w in widgets}["ontime_clock"] == "link"
        channel = payload["planning"][0]["channels"][0]
        assert channel["performer_name"] == "Anna" and channel["source_label"] == "Vox 1"
        await screen.finish()


async def test_changing_the_preset_pushes_the_new_view_to_the_screen_live(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        token = "tok-" + uuid.uuid4().hex
        screen_id = await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")

        res = await api.patch(
            f"{BASE}/display/screens/{screen_id}",
            params={"job_id": job_id},
            json={"preset_id": "line_check"},
        )
        assert res.status_code == 200, res.text
        switched = await screen.wait_for("display.config")
        assert switched["payload"]["preset"]["id"] == "line_check"
        shape = [(w["type"], w["span"]) for w in switched["payload"]["grid"]["widgets"]]
        assert shape == [
            (w["type"], w["span"]) for w in presets.BUILTIN_BY_ID["line_check"]["grid"]["widgets"]
        ]
        await screen.finish()


async def test_a_bulk_switch_and_a_banner_reach_each_selected_screen(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        first_token, second_token = "tok-" + uuid.uuid4().hex, "tok-" + uuid.uuid4().hex
        first = await _paired_screen(api, first_token, job_id, name="Stage Left")
        second = await _paired_screen(api, second_token, job_id, name="Stage Right")

        sockets = [LiveSocket(token=first_token), LiveSocket(token=second_token)]
        for socket in sockets:
            socket.start(display_ws)
            await socket.wait_for("display.config")

        res = await api.post(
            f"{BASE}/display/screens/preset",
            json={"job_id": job_id, "screen_ids": [first, second], "preset_id": "green_room"},
        )
        assert res.status_code == 200, res.text
        for socket in sockets:
            config = await socket.wait_for("display.config")
            assert config["payload"]["preset"]["id"] == "green_room"

        banner = await api.post(
            f"{BASE}/display/screens/banner",
            json={"job_id": job_id, "screen_ids": [first], "text": "10 min hold", "tone": "warn"},
        )
        assert banner.status_code == 202, banner.text
        message = await sockets[0].wait_for("display.banner")
        assert message["payload"]["text"] == "10 min hold"
        assert message["payload"]["tone"] == "warn"
        assert "display.banner" not in sockets[1].types()

        for socket in sockets:
            await socket.finish()


async def test_a_custom_preset_is_validated_and_can_be_used(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        bad = await api.post(
            f"{BASE}/display/presets",
            json={"job_id": job_id, "name": "Oops", "grid": {"widgets": [{"type": "nope"}]}},
        )
        assert bad.status_code == 422

        good = await api.post(
            f"{BASE}/display/presets",
            json={
                "job_id": job_id,
                "name": "Mics only",
                "grid": {"widgets": [{"type": "mic_board", "span": 4}]},
            },
        )
        assert good.status_code == 201, good.text
        preset_id = good.json()["id"]
        names = [
            p["name"]
            for p in (await api.get(f"{BASE}/display/presets", params={"job_id": job_id})).json()
        ]
        assert "Mics only" in names and "FOH / booth overview" in names

        token = "tok-" + uuid.uuid4().hex
        screen_id = await _paired_screen(api, token, job_id)
        res = await api.patch(
            f"{BASE}/display/screens/{screen_id}",
            params={"job_id": job_id},
            json={"preset_id": preset_id},
        )
        assert res.status_code == 200, res.text
        assert res.json()["active_preset_id"] == preset_id


async def test_unpairing_revokes_the_token_and_tells_the_screen(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        token = "tok-" + uuid.uuid4().hex
        screen_id = await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")

        res = await api.delete(f"{BASE}/display/screens/{screen_id}", params={"job_id": job_id})
        assert res.status_code == 204
        await screen.wait_for("display.unpaired")
        await screen.finish()

        # the same token can no longer connect as a screen
        again = LiveSocket(token=token)
        again.start(display_ws)
        await again.connection_refused()
        assert again.closed_code == 1008


async def test_a_screen_is_online_while_connected_and_offline_after(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id)

        def status_now():
            return api.get(f"{BASE}/display/screens", params={"job_id": job_id})

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")
        assert (await status_now()).json()[0]["status"] == "online"

        await screen.finish()
        assert (await status_now()).json()[0]["status"] == "offline"


async def test_a_screen_reconnects_with_its_token_after_a_reload(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id, name="Booth")

    for _ in range(2):
        screen = LiveSocket(token=token)
        screen.start(display_ws)
        config = await screen.wait_for("display.config")
        assert config["payload"]["screen"]["name"] == "Booth"
        await screen.finish()
    assert manager.paired == {}
