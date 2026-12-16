"""Display screens: pairing, claim, live config and control (issue #199).

Screens are driven through ``LiveSocket`` on the test's own loop, like the utility sockets, so the
suite never depends on TestClient's portal teardown.
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.core import db as db_mod
from app.domains.audio.ws import job_ws, meters_room
from app.domains.audio.ws import manager as job_manager
from app.domains.display import live as display_live
from app.domains.display import presets
from app.domains.display.models import DisplayScreen
from app.domains.display.service import hash_token
from app.domains.display.ws import display_pending_ws, display_ws, manager
from app.domains.sync.ws import sync_utility_ws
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


async def test_a_screen_language_defaults_to_auto_and_is_pushed_live(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        token = "tok-" + uuid.uuid4().hex
        screen_id = await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        first = await screen.wait_for("display.config")
        # Existing and new screens keep following the browser language until an operator picks one.
        assert first["payload"]["screen"]["locale"] == "auto"

        res = await api.patch(
            f"{BASE}/display/screens/{screen_id}",
            params={"job_id": job_id},
            json={"locale": "sv"},
        )
        assert res.status_code == 200, res.text
        assert res.json()["locale"] == "sv"
        switched = await screen.wait_for("display.config")
        assert switched["payload"]["screen"]["locale"] == "sv"
        await screen.finish()

        listed = await api.get(f"{BASE}/display/screens", params={"job_id": job_id})
        assert listed.json()[0]["locale"] == "sv"

        bad = await api.patch(
            f"{BASE}/display/screens/{screen_id}",
            params={"job_id": job_id},
            json={"locale": "de"},
        )
        assert bad.status_code == 422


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


async def _section(screen, name: str) -> dict:
    """The next ``display.live`` message for one section; a screen also gets ``link`` on connect."""
    while True:
        message = await screen.wait_for("display.live")
        if message["payload"]["section"] == name:
            return message


async def _plan_for_utility(api: AsyncClient, job_id: str) -> tuple[str, dict]:
    """A channel list bound to a Link utility with the Ontime domain, as the mic plan needs."""
    list_id = (await api.post(f"{BASE}/jobs/{job_id}/channel-lists", json={"name": "FOH"})).json()[
        "id"
    ]
    utility = (await api.post(f"{BASE}/sync/utilities", json={"name": "Timer Link"})).json()
    res = await api.patch(
        f"{BASE}/sync/utilities/{utility['id']}/settings",
        json={"domains": ["audio", "ontime"], "ontime_base_url": "http://ontime:4001"},
    )
    assert res.status_code == 200, res.text
    config = await api.put(
        f"{BASE}/jobs/{job_id}/mic-plan/{list_id}/config",
        json={
            "utility_id": utility["id"],
            "solist_field": "Solist",
            "write_field": "Ljud",
            "roles": [],
            "ignored": [],
        },
    )
    assert config.status_code == 200, config.text
    return list_id, utility


async def test_the_running_block_timer_reaches_the_screens_and_late_screens(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        list_id, utility = await _plan_for_utility(api, job_id)
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")

        link = LiveSocket(token=utility["token"])
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        await link.send(
            "ontime.playback",
            {
                "job_id": job_id,
                "list_id": list_id,
                "playback": "play",
                "event_id": "e1",
                "event_title": "Opening",
                "current_ms": 90000,
                "duration_ms": 120000,
            },
        )
        live = await _section(screen, "ontime")
        assert live["payload"]["data"]["playback"] == "play"
        assert live["payload"]["data"]["current_ms"] == 90000
        assert live["payload"]["data"]["event_title"] == "Opening"
        assert live["payload"]["data"]["received_at"] > 0

        # a screen that pairs now is told the current timer with its config
        late_token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, late_token, job_id, name="Late screen")
        late = LiveSocket(token=late_token)
        late.start(display_ws)
        config = await late.wait_for("display.config")
        assert config["payload"]["live"]["ontime"]["playback"] == "play"

        await late.finish()
        await link.finish()
        await screen.finish()


async def test_a_timer_for_a_list_the_utility_does_not_serve_is_ignored(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        _list_id, utility = await _plan_for_utility(api, job_id)
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")

        link = LiveSocket(token=utility["token"])
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        await link.send(
            "ontime.playback",
            {
                "job_id": job_id,
                "list_id": str(uuid.uuid4()),
                "playback": "play",
                "current_ms": 1000,
            },
        )
        # A hello after the timer proves it was handled, and that nothing reached the screen.
        await link.send("sync.hello", {"capabilities": {"ontime": True}})
        await link.wait_for("sync.ready")
        assert not [t for t in screen.types() if t == "display.live"] or all(
            m["payload"]["section"] == "link" for m in screen.of_type("display.live")
        )

        await link.finish()
        await screen.finish()


def test_shure_status_becomes_channel_rows_for_the_screen():
    from app.domains.display import live

    report = {
        "receivers": [
            {
                "device_id": "rx-1",
                "model": "SLXD4",
                "reachable": True,
                "channels": [
                    {
                        "channel": 1,
                        "chan_name": "Vox",
                        "frequency_mhz": 514.1,
                        "rf_lvl": 42,
                        "audio_lvl": 17,
                        "battery_bars": 4,
                    },
                ],
            },
            {"device_id": "rx-2", "reachable": False, "channels": []},
        ]
    }
    section = live.shure_section(report)
    assert section["receivers"][0]["channels"][0] == {
        "channel": 1,
        "name": "Vox",
        "frequency_mhz": 514.1,
        "rf_lvl": 42,
        "audio_lvl": 17,
        "battery_bars": 4,
    }
    assert section["receivers"][1]["reachable"] is False


def test_the_mic_block_reads_back_what_the_plan_wrote():
    from app.domains.micplan import ontime_block

    block = ontime_block.format_block([("Anna", "Mic 3"), ("Kalle", "Mic 1")])
    text = f"Fiol {block}"
    assert ontime_block.parse_block(text) == [("Anna", "Mic 3"), ("Kalle", "Mic 1")]
    assert ontime_block.parse_block("Fiol, no block here") == []


def test_the_changeover_lists_joins_leaves_and_mic_swaps():
    from app.domains.display.live import changeover_section
    from app.domains.micplan import ontime_block

    songs = [
        {
            "event_id": "s1",
            "title": "One",
            "cue": "1",
            "ljud": ontime_block.format_block([("Anna", "Mic 3"), ("Bo", "Mic 2")]),
            "changes": "",
        },
        {
            "event_id": "s2",
            "title": "Two",
            "cue": "2",
            "ljud": ontime_block.format_block([("Anna", "Mic 5"), ("Dan", "Mic 1")]),
            "changes": "Anna: Mic 3 -> Mic 5",
        },
        {"event_id": "s3", "title": "Three", "cue": "3", "ljud": "", "changes": ""},
    ]
    section = changeover_section(songs, "s1")
    assert section["current"]["title"] == "One"
    assert section["next"]["title"] == "Two"
    assert section["people_in"] == [{"person": "Dan", "mic": "Mic 1"}]
    assert section["people_out"] == [{"person": "Bo", "mic": "Mic 2"}]
    assert section["mic_changes"] == [{"person": "Anna", "from": "Mic 3", "to": "Mic 5"}]
    assert section["changes"] == "Anna: Mic 3 -> Mic 5"
    # Anna moved mic, nobody took over a held mic: no handover between people
    assert section["handovers"] == []
    # Handover: Mic 1 goes from Dan (song two) to Eva (song three); a mic nobody held is no handover
    songs[2]["ljud"] = ontime_block.format_block([("Eva", "Mic 1"), ("Cy", "Mic 9")])
    assert changeover_section(songs, "s2")["handovers"] == [
        {"mic": "Mic 1", "from": "Dan", "to": "Eva"}
    ]


def test_the_changeover_handovers_keep_two_mics_per_person_sets_and_own_mics():
    from app.domains.display.live import changeover_section
    from app.domains.micplan import ontime_block

    def song(event_id, pairs):
        return {"event_id": event_id, "title": event_id, "ljud": ontime_block.format_block(pairs)}

    # Anna holds two mics now (a dict keyed by person would drop one): both are handed over
    songs = [
        song("s1", [("Anna", "Mic 1"), ("Anna", "Mic 2")]),
        song("s2", [("Bo", "Mic 1"), ("Cia", "Mic 2")]),
    ]
    assert changeover_section(songs, "s1")["handovers"] == [
        {"mic": "Mic 1", "from": "Anna", "to": "Bo"},
        {"mic": "Mic 2", "from": "Anna", "to": "Cia"},
    ]
    # a role/own mic of the next song is never a handover, even with another player
    assert changeover_section(songs, "s1", {"s2": {"Mic 2"}})["handovers"] == [
        {"mic": "Mic 1", "from": "Anna", "to": "Bo"}
    ]
    # shared mic: people are compared as a set and only who moves is named
    shared = [
        song("s1", [("Anna", "Mic 1"), ("Bo", "Mic 1"), ("Dan", "Mic 2")]),
        song("s2", [("Anna", "Mic 1"), ("Dan", "Mic 2"), ("Eva", "Mic 2")]),
    ]
    # Bo leaves Mic 1 (no handover); Eva joins Dan on Mic 2 (a pickup, not a handover)
    assert changeover_section(shared, "s1")["handovers"] == []
    swap = [
        song("s1", [("Anna", "Mic 1"), ("Bo", "Mic 1")]),
        song("s2", [("Bo", "Mic 1"), ("Cia", "Mic 1")]),
    ]
    assert changeover_section(swap, "s1")["handovers"] == [
        {"mic": "Mic 1", "from": "Anna", "to": "Cia"}
    ]


def test_the_changeover_has_no_next_block_on_the_last_song_and_no_event_now():
    from app.domains.display.live import changeover_section

    songs = [{"event_id": "s1", "title": "Only", "ljud": ""}]
    last = changeover_section(songs, "s1")
    assert last["current"]["title"] == "Only" and last["next"] is None
    nothing = changeover_section(songs, None)
    assert nothing["current"] is None and nothing["next"] is None


async def test_the_mixer_mutes_reach_the_screens_for_a_list_the_utility_serves(auth_headers):
    """Mutes, and (issue #341) the meter lease and levels: Link is told to send levels while an
    online screen shows a meter widget, levels go to that screen without being cached, and they
    stop when no screen shows a meter any more. The PAFL selection (issue #339) rides along."""
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        list_id, utility = await _plan_for_utility(api, job_id)
        token = "tok-" + uuid.uuid4().hex
        screen_id = await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")

        link = LiveSocket(token=utility["token"])
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        await link.send(
            "mixer.status",
            {
                "job_id": job_id,
                "list_id": list_id,
                "channels": [
                    # near full scale lately (issue #347); a malformed flag is unknown
                    {"number": 1, "muted": False, "signal": True, "clip": True},
                    {"number": 2, "muted": True, "signal": None, "clip": "yes"},
                    {"number": 999, "muted": False},
                    {"number": 3, "muted": "yes"},
                ],
            },
        )
        live = await _section(screen, "mixer")
        assert live["payload"]["section"] == "mixer"
        # no fresh reading stays "unknown": it is never reported as silence or as signal
        assert live["payload"]["data"]["channels"] == [
            {"number": 1, "muted": False, "signal": True, "clip": True},
            {"number": 2, "muted": True, "signal": None, "clip": None},
        ]

        # the screen is online and its default preset has the mixer widget: Link gets a lease
        lease = await link.wait_for("mixer.meters")
        assert lease["payload"] == {
            "job_id": job_id,
            "list_id": list_id,
            "want": True,
            "ttl_seconds": 15,
        }
        await link.send(
            "mixer.levels",
            {
                "job_id": job_id,
                "list_id": list_id,
                "channels": [
                    {"number": 1, "level": -12, "peak": -6},
                    {"number": 2, "level": None, "peak": None},
                    {"number": 3, "level": 99, "peak": -200},  # out of range: no reading
                    {"number": 0, "level": -10},
                ],
            },
        )
        levels = await _section(screen, "mixer_levels")
        assert levels["payload"]["data"]["channels"] == [
            {"number": 1, "level": -12, "peak": -6},
            {"number": 2, "level": None, "peak": None},
            {"number": 3, "level": None, "peak": None},
        ]
        # levels are never cached: a screen that reconnects starts with an empty meter
        assert "mixer_levels" not in await display_live.snapshot(job_id)

        # the same mixer report from a list this utility does not serve goes nowhere
        await link.send(
            "mixer.status",
            {
                "job_id": job_id,
                "list_id": str(uuid.uuid4()),
                "channels": [{"number": 4, "muted": True}],
            },
        )
        await link.send(
            "mixer.levels",
            {"job_id": job_id, "list_id": str(uuid.uuid4()), "channels": [{"number": 4}]},
        )
        await link.send("sync.hello", {"capabilities": {"ontime": True}})
        await link.wait_for("sync.ready")
        sections = [m["payload"]["section"] for m in screen.of_type("display.live")]
        assert [x for x in sections if x != "link"] == ["mixer", "mixer_levels"]
        assert len(link.of_type("mixer.meters")) == 1  # no lease for a list it does not serve

        # the screen switches to a view without meters: the lease ends and levels go nowhere
        res = await api.patch(
            f"{BASE}/display/screens/{screen_id}",
            params={"job_id": job_id},
            json={"preset_id": "foh_overview"},
        )
        assert res.status_code == 200, res.text
        await link.send(
            "mixer.status",
            {"job_id": job_id, "list_id": list_id, "channels": [{"number": 1, "muted": True}]},
        )
        await _section(screen, "mixer")
        assert (await link.wait_for("mixer.meters"))["payload"]["want"] is False
        await link.send(
            "mixer.levels",
            {"job_id": job_id, "list_id": list_id, "channels": [{"number": 1, "level": -1}]},
        )
        await link.send("sync.hello", {"capabilities": {"ontime": True}})
        await link.wait_for("sync.ready")
        sections = [m["payload"]["section"] for m in screen.of_type("display.live")]
        assert [x for x in sections if x != "link"] == ["mixer", "mixer_levels", "mixer"]

        # a mic plan view (issue #342) asks for meters on its job socket: the lease comes back and
        # levels reach that socket only, tagged with their list; the screen without meters gets none
        viewer = LiveSocket(token=auth_headers["Authorization"].removeprefix("Bearer "))
        bystander = LiveSocket(token=auth_headers["Authorization"].removeprefix("Bearer "))
        viewer.start(job_ws, job_id)
        bystander.start(job_ws, job_id)
        await viewer.send("mixer.watch", {})
        # the viewer's socket and Link's are separate tasks: wait until the watch has landed
        while viewer not in job_manager.rooms.get(meters_room(job_id), set()):
            await asyncio.sleep(0.01)
        await link.send(
            "mixer.status",
            {"job_id": job_id, "list_id": list_id, "channels": [{"number": 1, "muted": False}]},
        )
        assert (await link.wait_for("mixer.meters"))["payload"]["want"] is True
        await link.send(
            "mixer.levels",
            {"job_id": job_id, "list_id": list_id, "channels": [{"number": 1, "level": -20}]},
        )
        heard = await viewer.wait_for("mixer.levels")
        assert heard["payload"]["list_id"] == list_id
        assert heard["payload"]["channels"] == [{"number": 1, "level": -20, "peak": None}]
        # the rest of the job room (other editors, Link itself) never gets the meter stream
        await bystander.send("mixer.unwatch", {})
        await link.send("sync.hello", {"capabilities": {"ontime": True}})
        await link.wait_for("sync.ready")
        assert bystander.of_type("mixer.levels") == []
        assert link.of_type("mixer.levels") == []
        sections = [m["payload"]["section"] for m in screen.of_type("display.live")]
        assert sections.count("mixer_levels") == 1

        # the input in PAFL (issue #339) goes to every tab of the job, tagged with its list, and is
        # cleaned (valid numbers, at most a stereo pair); it is never cached for the screens
        await link.send(
            "mixer.selection",
            {"job_id": job_id, "list_id": list_id, "numbers": [46, 45, 0]},
        )
        picked = await bystander.wait_for("mixer.selection")
        assert picked["payload"] == {"list_id": list_id, "numbers": [45, 46]}
        assert (await viewer.wait_for("mixer.selection"))["payload"]["numbers"] == [45, 46]
        # more than one input's worth is passed on as none, never as a guess among them
        await link.send(
            "mixer.selection", {"job_id": job_id, "list_id": list_id, "numbers": [1, 2, 3]}
        )
        assert (await bystander.wait_for("mixer.selection"))["payload"]["numbers"] == []
        assert "mixer_selection" not in await display_live.snapshot(job_id)
        # a list this utility does not serve, or a malformed report, goes nowhere
        await link.send(
            "mixer.selection",
            {"job_id": job_id, "list_id": str(uuid.uuid4()), "numbers": [1]},
        )
        await link.send("mixer.selection", {"job_id": job_id, "list_id": list_id, "numbers": 3})
        await link.send("sync.hello", {"capabilities": {"ontime": True}})
        await link.wait_for("sync.ready")
        assert len(bystander.of_type("mixer.selection")) == 2
        await viewer.finish()
        await bystander.finish()

        await link.finish()
        await screen.finish()


async def test_mixer_data_without_a_mic_plan_is_asked_for_only_when_switched_on(auth_headers):
    """Issue #343: a pushed list with no mic plan. With "mixer data without a mic plan" on, each
    heartbeat of a screen showing a mixer widget asks its Link for the list's data, and the Link's
    reports are accepted; switched off, nothing is asked for or accepted, and the Link is told to
    stop at once."""
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        list_id = (
            await api.post(f"{BASE}/jobs/{job_id}/channel-lists", json={"name": "FOH"})
        ).json()["id"]
        utility = (await api.post(f"{BASE}/sync/utilities", json={"name": "FOH Link"})).json()
        pushed = await api.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility["id"], "job_id": job_id, "list_id": list_id},
        )
        assert pushed.status_code == 200, pushed.text
        assignment = pushed.json()
        assert assignment["mixer_without_plan"] is False  # off by default
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id)  # the default view has the mixer widget

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")
        link = LiveSocket(token=utility["token"])
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        viewer = LiveSocket(token=auth_headers["Authorization"].removeprefix("Bearer "))
        viewer.start(job_ws, job_id)
        mixer = {"job_id": job_id, "list_id": list_id, "channels": [{"number": 1, "muted": True}]}

        # switched off: a heartbeat asks for nothing, and a report is not accepted
        await screen.send("display.heartbeat", {})
        await link.send("mixer.status", mixer)
        await link.send("sync.hello", {"capabilities": {"ontime": True}})
        await link.wait_for("sync.ready")
        assert link.of_type("mixer.demand") == []
        assert link.of_type("mixer.meters") == []

        res = await api.patch(
            f"{BASE}/sync/assignments/{assignment['id']}", json={"mixer_without_plan": True}
        )
        assert res.status_code == 200, res.text
        assert res.json()["mixer_without_plan"] is True
        # other open tabs of the job see the switch move
        update = await viewer.wait_for("sync.assignment.update")
        assert update["payload"]["mixer_without_plan"] is True
        assert (await api.get(f"{BASE}/sync/assignments", params={"job_id": job_id})).json()[0][
            "mixer_without_plan"
        ] is True

        # switched on: the Link is asked at once (the screen is online with a mixer widget), and
        # again on every heartbeat; its report reaches the screen (with the usual meter lease back)
        first = await link.wait_for("mixer.demand")
        assert first["payload"]["want"] is True
        await screen.send("display.heartbeat", {})
        demand = await link.wait_for("mixer.demand")
        assert demand["payload"] == {
            "job_id": job_id,
            "list_id": list_id,
            "want": True,
            "ttl_seconds": display_live.MIXER_DEMAND_SECONDS,
        }
        await link.send("mixer.status", mixer)
        live = await _section(screen, "mixer")
        assert live["payload"]["data"]["channels"] == [
            {"number": 1, "muted": True, "signal": None, "clip": None}
        ]
        assert (await link.wait_for("mixer.meters"))["payload"]["want"] is True
        # following the console's PAFL works for this list too
        await link.send("mixer.selection", {"job_id": job_id, "list_id": list_id, "numbers": [1]})
        assert (await viewer.wait_for("mixer.selection"))["payload"]["numbers"] == [1]

        # switched off again: the Link is told to stop now, not when the demand runs out
        await api.patch(
            f"{BASE}/sync/assignments/{assignment['id']}", json={"mixer_without_plan": False}
        )
        assert (await link.wait_for("mixer.demand"))["payload"]["want"] is False
        missing = await api.patch(
            f"{BASE}/sync/assignments/{uuid.uuid4()}", json={"mixer_without_plan": True}
        )
        assert missing.status_code == 404

        await viewer.finish()
        await link.finish()
        await screen.finish()


async def test_a_line_check_ticks_each_channel_the_first_time_it_is_heard(auth_headers):
    """Issue #344: start, ticks from Link's signal (never from "no reading"), live to tabs and
    screens, reset and end. A running check also asks the Link the list is pushed to for its data
    (no mic plan, no switch needed) and accepts its reports until the check ends."""
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        list_id, utility = await _plan_for_utility(api, job_id)
        params = {"job_id": job_id, "list_id": list_id}
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id)
        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")
        link = LiveSocket(token=utility["token"])
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        viewer = LiveSocket(token=auth_headers["Authorization"].removeprefix("Bearer "))
        viewer.start(job_ws, job_id)
        # a second Link the list is pushed to, with no mic plan and the switch off
        pushed_to = (await api.post(f"{BASE}/sync/utilities", json={"name": "FOH Link"})).json()
        pushed = await api.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": pushed_to["id"], "job_id": job_id, "list_id": list_id},
        )
        assert pushed.status_code == 200, pushed.text
        foh = LiveSocket(token=pushed_to["token"])
        foh.start(sync_utility_ws)
        await foh.wait_for("sync.settings")

        idle = (await api.get(f"{BASE}/display/line-check", params=params)).json()
        assert idle["running"] is False and idle["seen"] == {}
        # signal before a check runs ticks nothing
        report = {"job_id": job_id, "list_id": list_id}
        await link.send(
            "mixer.status", {**report, "channels": [{"number": 1, "muted": False, "signal": True}]}
        )
        await _section(screen, "mixer")

        started = await api.post(f"{BASE}/display/line-check", params=params)
        assert started.status_code == 200, started.text
        assert started.json()["running"] is True and started.json()["seen"] == {}
        assert (await viewer.wait_for("line_check.update"))["payload"]["running"] is True
        section = (await _section(screen, "line_check"))["payload"]["data"]
        assert section["running"] is True and section["checks"][list_id]["seen"] == {}
        demand = await foh.wait_for("mixer.demand")
        assert demand["payload"] == {
            "job_id": job_id,
            "list_id": list_id,
            "want": True,
            "ttl_seconds": 2 * 60 * 60,
        }

        await link.send(
            "mixer.status",
            {
                **report,
                "channels": [
                    {"number": 1, "muted": False, "signal": True},
                    {"number": 2, "muted": False, "signal": None},  # no reading is not heard
                    {"number": 3, "muted": True, "signal": False},
                ],
            },
        )
        ticked = await viewer.wait_for("line_check.update")
        assert sorted(ticked["payload"]["seen"]) == ["1"]
        assert sorted(
            (await _section(screen, "line_check"))["payload"]["data"]["checks"][list_id]["seen"]
        ) == ["1"]
        # 1 goes quiet and 3 is heard: 1 stays ticked
        await link.send(
            "mixer.status",
            {
                **report,
                "channels": [
                    {"number": 1, "muted": False, "signal": False},
                    {"number": 3, "muted": True, "signal": True},
                ],
            },
        )
        assert sorted((await viewer.wait_for("line_check.update"))["payload"]["seen"]) == ["1", "3"]
        # switching the pushed-to Link's "mixer data without a mic plan" off while the check runs
        # must not stop it reading: Link keeps one demand per list (release review)
        switched_off = await api.patch(
            f"{BASE}/sync/assignments/{pushed.json()['id']}", json={"mixer_without_plan": False}
        )
        assert switched_off.status_code == 200, switched_off.text
        assert not [m for m in foh.of_type("mixer.demand") if m["payload"]["want"] is False]
        # the pushed-to Link's report counts while the check runs
        await foh.send(
            "mixer.status", {**report, "channels": [{"number": 4, "muted": False, "signal": True}]}
        )
        assert sorted((await viewer.wait_for("line_check.update"))["payload"]["seen"]) == [
            "1",
            "3",
            "4",
        ]
        state = (await api.get(f"{BASE}/display/line-check", params=params)).json()
        assert sorted(state["seen"]) == ["1", "3", "4"]
        # a new screen gets the running check with the rest of the live state
        snap = await display_live.snapshot(job_id)
        assert sorted(snap["line_check"]["checks"][list_id]["seen"]) == ["1", "3", "4"]
        # a check on a second list of the job sits beside this one on the screens, and ending it
        # leaves this one showing (release review: one list's check used to replace the other's)
        other = (
            await api.post(f"{BASE}/jobs/{job_id}/channel-lists", json={"name": "MON"})
        ).json()["id"]
        other_params = {"job_id": job_id, "list_id": other}
        assert (
            await api.post(f"{BASE}/display/line-check", params=other_params)
        ).status_code == 200
        both = (await display_live.snapshot(job_id))["line_check"]
        assert sorted(both["checks"]) == sorted([list_id, other])
        assert (
            await api.delete(f"{BASE}/display/line-check", params=other_params)
        ).status_code == 200
        left = (await display_live.snapshot(job_id))["line_check"]
        assert left["running"] is True and list(left["checks"]) == [list_id]
        assert sorted(left["checks"][list_id]["seen"]) == ["1", "3", "4"]

        # start over: nothing ticked; end: not running
        reset = (await api.post(f"{BASE}/display/line-check", params=params)).json()
        assert reset["running"] is True and reset["seen"] == {}
        ended = (await api.delete(f"{BASE}/display/line-check", params=params)).json()
        assert ended["running"] is False
        # ending tells the pushed-to Link to stop (the start over asked it again)
        assert (await foh.wait_for("mixer.demand"))["payload"]["want"] is True
        assert (await foh.wait_for("mixer.demand"))["payload"]["want"] is False
        # and its reports are no longer accepted (nothing more reaches the screen)
        mixer_sections = [
            m for m in screen.of_type("display.live") if m["payload"]["section"] == "mixer"
        ]
        await foh.send(
            "mixer.status", {**report, "channels": [{"number": 5, "muted": False, "signal": True}]}
        )
        await foh.send("sync.hello", {"capabilities": {"ontime": True}})
        await foh.wait_for("sync.ready")
        after = [m for m in screen.of_type("display.live") if m["payload"]["section"] == "mixer"]
        assert len(after) == len(mixer_sections)
        assert (await api.get(f"{BASE}/display/line-check", params=params)).json()[
            "running"
        ] is False
        missing = await api.post(
            f"{BASE}/display/line-check", params={"job_id": job_id, "list_id": str(uuid.uuid4())}
        )
        assert missing.status_code == 404

        await foh.finish()
        await viewer.finish()
        await link.finish()
        await screen.finish()


async def test_freeshow_output_reaches_the_screens_for_a_job_the_utility_serves(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        utility = (await api.post(f"{BASE}/sync/utilities", json={"name": "FreeShow Link"})).json()
        await api.post(
            f"{BASE}/jobs/{job_id}/graph/devices",
            json={
                "domain": "video",
                "kind": "freeshow_playback",
                "name": "Playback",
                "attributes": {"freeshow": {"output_id": "PGM"}},
            },
        )
        pushed = await api.post(
            f"{BASE}/sync/video/assignments", json={"utility_id": utility["id"], "job_id": job_id}
        )
        assert pushed.status_code == 200, pushed.text
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")

        link = LiveSocket(token=utility["token"])
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        await link.send(
            "freeshow.live",
            {"job_id": job_id, "cleared": False, "slide_text": "Hallelujah", "group": "Chorus"},
        )
        live = await _section(screen, "freeshow")
        assert live["payload"]["data"]["slide_text"] == "Hallelujah"
        assert live["payload"]["data"]["cleared"] is False

        # a job this utility does not serve is ignored
        await link.send("freeshow.live", {"job_id": str(uuid.uuid4()), "cleared": True})
        await link.send("sync.hello", {"capabilities": {"ontime": True}})
        await link.wait_for("sync.ready")
        sections = [m["payload"]["section"] for m in screen.of_type("display.live")]
        assert [x for x in sections if x != "link"] == ["freeshow"]

        await link.finish()
        await screen.finish()


def test_the_run_of_show_starts_at_the_running_entry():
    from app.domains.display.live import rundown_section

    songs = [{"event_id": f"e{i}", "title": f"T{i}", "cue": str(i)} for i in range(1, 9)]
    section = rundown_section(songs, "e3")
    assert [item["event_id"] for item in section["items"]] == ["e3", "e4", "e5", "e6", "e7", "e8"]
    assert section["items"][0]["current"] is True and section["items"][1]["current"] is False
    assert section["running"] is True
    # nothing running: the run of show starts at the top, with nothing marked current
    idle = rundown_section(songs, None)
    assert idle["running"] is False and idle["items"][0]["event_id"] == "e1"
    assert not any(item["current"] for item in idle["items"])


def test_the_custom_fields_are_the_running_events_and_stay_in_order():
    from app.domains.display.live import custom_section

    customs = {"e1": {"Vem": "Lisa", "Typ": "Sång", "Pianist": ""}}
    section = custom_section(customs, "e1")
    assert section["fields"] == [{"key": "Typ", "value": "Sång"}, {"key": "Vem", "value": "Lisa"}]
    assert custom_section(customs, "e9")["fields"] == []
    assert custom_section(customs, None)["event_id"] is None


async def test_a_link_shows_online_on_the_screens_and_offline_when_it_leaves(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        list_id, utility = await _plan_for_utility(api, job_id)
        assigned = await api.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility["id"], "job_id": job_id, "list_id": list_id},
        )
        assert assigned.status_code == 200, assigned.text
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")

        link = LiveSocket(token=utility["token"])
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        await link.send(
            "sync.hello", {"platform": "linux", "version": "1.0", "capabilities": {"protocol": 1}}
        )
        await link.wait_for("sync.ready")
        online = [
            m["payload"]["data"]
            for m in screen.of_type("display.live")
            if m["payload"]["section"] == "link"
        ]
        assert online and online[-1]["connected"] is True
        assert online[-1]["outdated"] is True  # protocol 1 is older than the server's

        await link.finish()
        offline = [
            m["payload"]["data"]
            for m in screen.of_type("display.live")
            if m["payload"]["section"] == "link"
        ]
        assert offline[-1]["connected"] is False
        await screen.finish()


def test_a_custom_fields_widget_keeps_its_chosen_fields_in_order():
    from app.domains.display import presets

    grid = presets.validate_grid(
        {
            "widgets": [
                {"type": "custom_fields", "span": 2, "fields": ["Vem", " Typ ", "Vem", ""]},
                {"type": "mic_board", "span": 2, "fields": ["ignored"]},
            ]
        }
    )
    assert grid["widgets"][0]["fields"] == ["Vem", "Typ"]
    assert "fields" not in grid["widgets"][1]  # only the custom fields widget carries names
    with pytest.raises(ValueError):
        presets.validate_grid({"widgets": [{"type": "custom_fields", "fields": ["x" * 65]}]})


def test_the_clock_widget_is_valid_and_needs_no_plan_or_link():
    grid = presets.validate_grid({"widgets": [{"type": "clock", "span": 2}]})
    assert grid["widgets"] == [{"type": "clock", "span": 2}]
    assert presets.WIDGET_SOURCES["clock"] == "local"
    with pytest.raises(ValueError):
        presets.validate_grid({"widgets": [{"type": "custom_fields", "fields": "Vem"}]})


async def test_a_custom_view_can_be_renamed_and_its_grid_changed(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        created = await api.post(
            f"{BASE}/display/presets",
            json={
                "job_id": job_id,
                "name": "Notes",
                "grid": {"widgets": [{"type": "mic_board", "span": 2}]},
            },
        )
        preset_id = created.json()["id"]
        updated = await api.patch(
            f"{BASE}/display/presets/{preset_id}",
            params={"job_id": job_id},
            json={
                "name": "Notes and fields",
                "grid": {
                    "widgets": [
                        {"type": "custom_fields", "span": 1, "fields": ["Vem"]},
                        {"type": "mic_board", "span": 3},
                    ]
                },
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["name"] == "Notes and fields"
        assert [w["type"] for w in updated.json()["grid"]["widgets"]] == [
            "custom_fields",
            "mic_board",
        ]
        bad = await api.patch(
            f"{BASE}/display/presets/{preset_id}",
            params={"job_id": job_id},
            json={"grid": {"widgets": [{"type": "not-a-widget"}]}},
        )
        assert bad.status_code == 422
        other_job = await api.patch(
            f"{BASE}/display/presets/{preset_id}",
            params={"job_id": str(uuid.uuid4())},
            json={"name": "Nope"},
        )
        assert other_job.status_code in (404, 422)


async def test_the_editor_preview_carries_the_widget_sources(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        preview = (await api.get(f"{BASE}/display/preview", params={"job_id": job_id})).json()
        assert preview["widget_sources"]["mic_board"] == "planning"
        assert preview["widget_sources"]["custom_fields"] == "link"
        assert "planning" in preview and "live" in preview


async def test_the_running_order_from_link_fills_the_run_of_show_without_a_plan_read(auth_headers):
    async with _client(auth_headers) as api:
        job_id = await _job(api)
        list_id, utility = await _plan_for_utility(api, job_id)
        token = "tok-" + uuid.uuid4().hex
        await _paired_screen(api, token, job_id)

        screen = LiveSocket(token=token)
        screen.start(display_ws)
        await screen.wait_for("display.config")

        link = LiveSocket(token=utility["token"])
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        await link.send(
            "ontime.playback",
            {
                "job_id": job_id,
                "list_id": list_id,
                "playback": "play",
                "event_id": "e2",
                "event_title": "Second",
                "current_ms": 60000,
                "duration_ms": 120000,
                "schedule": [
                    {"id": "e1", "title": "First", "cue": "1", "custom": {"Vem": "Lisa"}},
                    {"id": "e2", "title": "Second", "cue": "2", "custom": {"Typ": "Sång"}},
                    {"id": "e3", "title": "Third", "cue": "3", "custom": {}},
                ],
                "custom_labels": {"Vem": "Who", "Typ": "Type"},
            },
        )
        rundown = await _section(screen, "rundown")
        items = rundown["payload"]["data"]["items"]
        assert [i["title"] for i in items] == ["Second", "Third"]
        assert items[0]["current"] is True
        schedule = await _section(screen, "schedule")
        assert [e["id"] for e in schedule["payload"]["data"]["events"]] == ["e1", "e2", "e3"]
        custom = await _section(screen, "custom")
        assert custom["payload"]["data"]["keys"] == ["Typ", "Vem"]
        assert custom["payload"]["data"]["labels"] == {"Typ": "Type", "Vem": "Who"}
        assert custom["payload"]["data"]["fields"] == [{"key": "Typ", "value": "Sång"}]

        await link.finish()
        await screen.finish()


def test_a_mic_plan_card_keeps_its_scope_and_fields():
    from app.domains.display import presets

    grid = presets.validate_grid(
        {
            "widgets": [
                {
                    "type": "mic_plan",
                    "span": 4,
                    "scope": "current_next",
                    "follow": True,
                    "fields": ["Vem", "Vem", " Typ "],
                },
                {"type": "mic_plan", "span": 2},
            ]
        }
    )
    assert grid["widgets"][0] == {
        "type": "mic_plan",
        "span": 4,
        "scope": "current_next",
        "follow": True,
        "max_songs": None,
        "fields": ["Vem", "Typ"],
    }
    assert grid["widgets"][1]["scope"] == "all" and grid["widgets"][1]["fields"] == []
    # follow defaults to off, and only a real bool is accepted (not the string "false")
    assert grid["widgets"][1]["follow"] is False
    with pytest.raises(ValueError):
        presets.validate_grid({"widgets": [{"type": "mic_plan", "follow": "false"}]})
    with pytest.raises(ValueError):
        presets.validate_grid({"widgets": [{"type": "mic_plan", "scope": "everything"}]})
    # max_songs: a whole number 1..50 is kept; absent, null and "" mean no limit (None)
    for value, kept in ((5, 5), (1, 1), (50, 50), (None, None), ("", None)):
        grid = presets.validate_grid(
            {"widgets": [{"type": "mic_plan", "follow": True, "max_songs": value}]}
        )
        assert grid["widgets"][0]["max_songs"] == kept
    assert grid["widgets"][0]["max_songs"] is None
    # out of range, a bool (an int subclass), a string and a float are all rejected
    for bad in (0, -1, 51, True, False, "5", 2.5):
        with pytest.raises(ValueError):
            presets.validate_grid({"widgets": [{"type": "mic_plan", "max_songs": bad}]})


async def test_the_planned_mics_of_each_song_reach_the_planning_data(auth_headers):
    from sqlalchemy import update

    from app.domains.micplan.models import MicPlan

    async with _client(auth_headers) as api:
        job_id = await _job(api)
        list_id, _utility = await _plan_for_utility(api, job_id)
        from app.domains.micplan.ontime_block import format_block

        songs = [
            {
                "event_id": "e1",
                "title": "First",
                "cue": "1",
                "ljud": format_block([("Anna", "Mic 3")]),
                "changes": "",
            },
            {"event_id": "e2", "title": "Second", "cue": "2", "ljud": "", "changes": ""},
        ]
        async with db_mod.SessionLocal() as db:
            await db.execute(
                update(MicPlan)
                .where(MicPlan.list_id == uuid.UUID(list_id))
                .values(snapshot={"songs": songs})
            )
            await db.commit()
        preview = (await api.get(f"{BASE}/display/preview", params={"job_id": job_id})).json()
        planned = [lst for lst in preview["planning"] if lst["id"] == list_id][0]
        assert planned["uses"] == {"e1": [{"person": "Anna", "mic": "Mic 3"}]}
        # the plan's own songs back the card when an older Link sends no running order
        assert [song["event_id"] for song in planned["songs"]] == ["e1", "e2"]
