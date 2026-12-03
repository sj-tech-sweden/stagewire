"""Ontime (mic plan) integration tests.

All HTTP is served by an in-memory fake Ontime on httpx.MockTransport: no test opens a socket.
The fake mirrors what was verified against a real Ontime 4.16.0 (paths, response shapes, the
500 "ID do not exits in rundown" for an unknown event id).
"""

import asyncio
import json
from dataclasses import replace

import httpx
import pytest

from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine
from stagewire_link.ontime_client import OntimeClient, OntimeClientError
from stagewire_link.plugins import get_plugin
from stagewire_link.plugins.ontime import slim_rundown

BASE = "http://ontime.test"


class FakeOntime:
    """A tiny stateful Ontime: one loaded rundown, optionally a second unloaded one."""

    def __init__(self) -> None:
        self.revision = 1
        self.changes: list[dict] = []
        self.entries = {
            "e1": {
                "id": "e1",
                "type": "event",
                "title": "Song one",
                "cue": "7",
                "skip": False,
                "parent": None,
                # timing and notes must never be forwarded to Stagewire
                "timeStart": 1000,
                "note": "secret stage note",
                "custom": {"Solist": "Lisa, Mikael", "Ljud": "Fiol"},
            },
            "e2": {
                "id": "e2",
                "type": "event",
                "title": "Song two",
                "cue": "7",
                "custom": {"Solist": "Julia & Karoline"},
            },
        }

    def rundown(self, rundown_id: str = "r1") -> dict:
        return {
            "id": rundown_id,
            "title": "Default",
            "entries": self.entries,
            "order": ["e1", "e2"],
            "flatOrder": ["e1", "e2"],
            "revision": self.revision,
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/data/rundowns":
            return httpx.Response(
                200,
                json={
                    "loaded": "r1",
                    "rundowns": [
                        {"id": "r1", "numEntries": 2, "title": "Default", "revision": self.revision},
                        {"id": "r2", "numEntries": 0, "title": "Other", "revision": 5},
                    ],
                },
            )
        if path.startswith("/data/rundowns/"):
            requested = path.rsplit("/", 1)[1]
            return httpx.Response(200, json=self.rundown("r1" if requested == "current" else requested))
        if path == "/data/custom-fields":
            return httpx.Response(
                200, json={"Ljud": {"label": "Ljud", "type": "text"}, "Solist": {"label": "Solist"}}
            )
        if path == "/api/version":
            return httpx.Response(202, json={"payload": "4.16.0"})
        if path.startswith("/api/change/"):
            event_id = path.rsplit("/", 1)[1]
            if event_id not in self.entries:
                return httpx.Response(500, json={"message": "ID do not exits in rundown"})
            for name, value in request.url.params.items():
                assert name.startswith("custom:"), name
                self.entries[event_id].setdefault("custom", {})[name[len("custom:") :]] = value
                self.changes.append({"event_id": event_id, "key": name[7:], "value": value})
            self.revision += 1
            return httpx.Response(202, json={"payload": "success"})
        return httpx.Response(404, text="Unhandled request")

    def client(self) -> OntimeClient:
        return OntimeClient(
            BASE, httpx.AsyncClient(transport=httpx.MockTransport(self.handler))
        )


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)

    def events(self) -> list[tuple[str, dict]]:
        return [(item["type"], item["payload"]) for item in (json.loads(s) for s in self.sent)]


@pytest.fixture
def config() -> Config:
    return Config(
        "ws://localhost/api/v1/ws/sync-utilities",
        "token",
        ontime_base_url=BASE,
        ontime_poll_seconds=1,
    )


@pytest.fixture
def ontime() -> FakeOntime:
    return FakeOntime()


@pytest.fixture
def engine(config: Config, ontime: FakeOntime, monkeypatch) -> SyncEngine:
    engine = SyncEngine(config)
    monkeypatch.setattr(engine, "_ontime_client", ontime.client)
    return engine


# --- client --------------------------------------------------------------------------------


async def test_client_reads_version_listing_rundown_and_fields(ontime: FakeOntime) -> None:
    async with ontime.client() as client:
        assert await client.version() == "4.16.0"
        assert (await client.rundowns())["loaded"] == "r1"
        assert (await client.rundown())["id"] == "r1"
        assert (await client.rundown("r2"))["id"] == "r2"
        assert "Ljud" in await client.custom_fields()


async def test_client_refuses_a_rundown_id_that_could_alter_the_path(ontime: FakeOntime) -> None:
    async with ontime.client() as client:
        with pytest.raises(OntimeClientError):
            await client.rundown("../api/change/e1")


async def test_client_errors_carry_status_only_not_the_body(ontime: FakeOntime) -> None:
    async with ontime.client() as client:
        with pytest.raises(OntimeClientError) as caught:
            await client.set_custom("missing", "Ljud", "x")
    assert "HTTP 500" in str(caught.value)
    assert "exits" not in str(caught.value)


async def test_set_custom_encodes_awkward_values(ontime: FakeOntime) -> None:
    value = "Fiol [Mic: Lisa:Mic 3] & åäö #1"
    async with ontime.client() as client:
        await client.set_custom("e1", "Ljud", value)
    assert ontime.changes == [{"event_id": "e1", "key": "Ljud", "value": value}]


# --- plugin: fetch -------------------------------------------------------------------------


async def test_fetch_returns_a_slim_rundown_without_timing_or_notes(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    async with ontime.client() as client:
        data = await plugin.fetch(client, {})
    assert data["ok"] and data["loaded"] and data["rundown_id"] == "r1"
    assert [r["id"] for r in data["rundowns"]] == ["r1", "r2"]
    assert "Solist" in data["custom_fields"]
    event = data["rundown"]["entries"]["e1"]
    assert event["custom"]["Ljud"] == "Fiol"
    assert "timeStart" not in event and "note" not in event


async def test_fetch_of_a_rundown_that_is_not_loaded_says_so(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    async with ontime.client() as client:
        data = await plugin.fetch(client, {"rundown_id": "r2"})
    assert data["rundown_id"] == "r2" and data["loaded"] is False


async def test_fetch_of_a_rundown_ontime_no_longer_has_returns_the_real_list(
    ontime: FakeOntime,
) -> None:
    """Regression: a stale saved id used to surface as 'GET /data/rundowns/<id>: HTTP 404' with no
    list, so Stagewire's rundown picker stayed empty and the user could not choose another."""
    plugin = get_plugin("ontime")
    async with ontime.client() as client:
        data = await plugin.fetch(client, {"rundown_id": "gone"})
    assert data["ok"] is False and data["code"] == "rundown_missing"
    assert "gone" in data["error"] and data["loaded_id"] == "r1"
    assert [r["id"] for r in data["rundowns"]] == ["r1", "r2"]
    assert "rundown" not in data  # nothing is read from a rundown that is not there


async def test_engine_sends_the_list_with_the_missing_rundown_error(
    engine: SyncEngine, ontime: FakeOntime
) -> None:
    result = await engine._ontime_collect(
        {"job_id": "j", "list_id": "l", "request_id": "q", "rundown_id": "gone"}
    )
    assert result["ok"] is False and result["code"] == "rundown_missing"
    assert [r["title"] for r in result["rundowns"]] == ["Default", "Other"]
    assert result["list_id"] == "l"  # still addressed to the plan that asked


async def test_an_empty_rundown_id_still_means_whichever_is_loaded(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    async with ontime.client() as client:
        data = await plugin.fetch(client, {"rundown_id": ""})
    assert data["ok"] is True and data["rundown_id"] == "r1" and data["loaded"] is True


def test_slim_rundown_keeps_order_and_ids() -> None:
    slim = slim_rundown(FakeOntime().rundown())
    assert slim["flatOrder"] == ["e1", "e2"] and set(slim["entries"]) == {"e1", "e2"}


# --- plugin: write -------------------------------------------------------------------------


async def test_write_updates_only_the_requested_field_when_unchanged(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    request = {
        "write_key": "Ljud",
        "writes": [{"event_id": "e1", "expected": "Fiol", "value": "Fiol [Mic: Lisa:Mic 3]"}],
    }
    async with ontime.client() as client:
        results = await plugin.write(client, request)
    assert results == [{"event_id": "e1", "status": "written", "key": "Ljud"}]
    assert ontime.entries["e1"]["custom"]["Ljud"] == "Fiol [Mic: Lisa:Mic 3]"
    # the other custom field on the event is untouched
    assert ontime.entries["e1"]["custom"]["Solist"] == "Lisa, Mikael"


async def test_write_skips_an_event_edited_since_the_preview(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    ontime.entries["e1"]["custom"]["Ljud"] = "Fiol, Cello"  # someone edited it meanwhile
    request = {
        "write_key": "Ljud",
        "writes": [{"event_id": "e1", "expected": "Fiol", "value": "Fiol [Mic: A:Mic 1]"}],
    }
    async with ontime.client() as client:
        results = await plugin.write(client, request)
    assert results == [{"event_id": "e1", "status": "stale", "key": "Ljud"}]
    assert ontime.changes == []  # nothing was sent to Ontime


async def test_write_treats_an_empty_field_as_empty_string(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    request = {
        "write_key": "Ljud",
        "writes": [{"event_id": "e2", "expected": "", "value": "[Mic: Julia:Mic 2]"}],
    }
    async with ontime.client() as client:
        results = await plugin.write(client, request)
    assert results[0]["status"] == "written"


async def test_write_reports_missing_events_and_never_creates_them(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    request = {
        "write_key": "Ljud",
        "writes": [{"event_id": "gone", "expected": "", "value": "x"}],
    }
    async with ontime.client() as client:
        results = await plugin.write(client, request)
    assert results == [{"event_id": "gone", "status": "missing", "key": "Ljud"}]
    assert ontime.changes == []


async def test_write_refuses_when_the_rundown_is_not_the_loaded_one(ontime: FakeOntime) -> None:
    # /api/change only targets the loaded rundown, so writing for r2 would hit r1 by mistake.
    plugin = get_plugin("ontime")
    request = {
        "write_key": "Ljud",
        "rundown_id": "r2",
        "writes": [{"event_id": "e1", "expected": "Fiol", "value": "x"}],
    }
    async with ontime.client() as client:
        results = await plugin.write(client, request)
    assert results == [{"event_id": "e1", "status": "not_loaded", "key": "Ljud"}]
    assert ontime.changes == []


async def test_write_without_a_field_name_writes_nothing(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    async with ontime.client() as client:
        results = await plugin.write(
            client, {"writes": [{"event_id": "e1", "expected": "Fiol", "value": "x"}]}
        )
    assert results[0]["status"] == "error" and ontime.changes == []


async def test_write_reports_a_failed_patch_per_event_and_continues(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    original = ontime.handler

    def flaky(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/change/e1":
            return httpx.Response(500, json={"message": "boom"})
        return original(request)

    def client() -> OntimeClient:
        return OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(flaky)))

    request = {
        "write_key": "Ljud",
        "writes": [
            {"event_id": "e1", "expected": "Fiol", "value": "a"},
            {"event_id": "e2", "expected": "", "value": "b"},
        ],
    }
    async with client() as c:
        results = await plugin.write(c, request)
    assert [r["status"] for r in results] == ["error", "written"]


# --- engine --------------------------------------------------------------------------------


async def test_engine_fetch_round_trips_with_the_request_ids(engine: SyncEngine) -> None:
    socket = FakeSocket()
    await engine._handle(
        socket, {"type": "ontime.fetch", "payload": {"request_id": "q1", "job_id": "j", "list_id": "l"}}
    )
    (kind, payload), = socket.events()
    assert kind == "ontime.rundown"
    assert payload["ok"] and payload["request_id"] == "q1"
    assert payload["job_id"] == "j" and payload["list_id"] == "l"


async def test_engine_fetch_always_answers_when_ontime_is_not_configured(config: Config) -> None:
    engine = SyncEngine(replace(config, ontime_base_url=""))
    socket = FakeSocket()
    await engine._handle(socket, {"type": "ontime.fetch", "payload": {"request_id": "q2"}})
    (kind, payload), = socket.events()
    assert kind == "ontime.rundown" and payload["ok"] is False and payload["request_id"] == "q2"


async def test_engine_fetch_reports_an_unreachable_ontime(config: Config, monkeypatch) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    engine = SyncEngine(config)
    monkeypatch.setattr(
        engine,
        "_ontime_client",
        lambda: OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(refuse))),
    )
    socket = FakeSocket()
    await engine._handle(socket, {"type": "ontime.fetch", "payload": {"request_id": "q3"}})
    (_, payload), = socket.events()
    assert payload["ok"] is False and "ConnectError" in payload["error"]


async def test_engine_write_returns_per_event_results(engine: SyncEngine, ontime: FakeOntime) -> None:
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "ontime.write",
            "payload": {
                "request_id": "w1",
                "job_id": "j",
                "list_id": "l",
                "write_key": "Ljud",
                "writes": [{"event_id": "e1", "expected": "Fiol", "value": "Fiol [Mic: A:Mic 1]"}],
            },
        },
    )
    (kind, payload), = socket.events()
    assert kind == "ontime.write.result" and payload["ok"]
    assert payload["results"] == [{"event_id": "e1", "status": "written", "key": "Ljud"}]
    assert payload["request_id"] == "w1"


async def test_watch_sends_once_then_only_when_the_revision_moves(
    engine: SyncEngine, ontime: FakeOntime
) -> None:
    socket = FakeSocket()
    watch = {"job_id": "j", "list_id": "l", "rundown_id": "r1"}
    await engine._handle(socket, {"type": "ontime.watch", "payload": {"watches": [watch]}})
    try:
        await asyncio.sleep(0.3)
        assert len(socket.events()) == 1  # first pass always delivers a rundown
        await asyncio.sleep(1.2)
        assert len(socket.events()) == 1  # revision unchanged: stay quiet
        ontime.revision += 1  # someone edits the show in Ontime
        await asyncio.sleep(1.3)
        assert len(socket.events()) == 2
    finally:
        engine._cancel_ontime_poll()
    kinds = {kind for kind, _ in socket.events()}
    assert kinds == {"ontime.rundown"}


async def test_an_empty_watch_list_stops_polling(engine: SyncEngine) -> None:
    socket = FakeSocket()
    watch = {"job_id": "j", "list_id": "l"}
    await engine._handle(socket, {"type": "ontime.watch", "payload": {"watches": [watch]}})
    assert engine._ontime_poll is not None
    await engine._handle(socket, {"type": "ontime.watch", "payload": {"watches": []}})
    assert engine._ontime_poll is None and engine.ontime_watches == []


async def test_watch_reports_an_outage_once(config: Config, monkeypatch) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    engine = SyncEngine(config)
    monkeypatch.setattr(
        engine,
        "_ontime_client",
        lambda: OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(refuse))),
    )
    socket = FakeSocket()
    await engine._handle(
        socket, {"type": "ontime.watch", "payload": {"watches": [{"job_id": "j", "list_id": "l"}]}}
    )
    try:
        await asyncio.sleep(2.4)  # several ticks, identical error each time
    finally:
        engine._cancel_ontime_poll()
    errors = [p for k, p in socket.events() if k == "ontime.rundown"]
    assert len(errors) == 1 and errors[0]["ok"] is False


def test_ontime_domain_enables_the_ontime_plugin(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("STAGEWIRE_WS_URL", "ws://x/ws")
    monkeypatch.setenv("STAGEWIRE_UTILITY_TOKEN", "t")
    engine = SyncEngine(Config.load())
    socket = FakeSocket()
    asyncio.run(
        engine._handle(
            socket,
            {
                "type": "sync.settings",
                "payload": {
                    "revision": 3,
                    "settings": {"domains": ["audio", "ontime"], "ontime_base_url": "http://o:4001/"},
                },
            },
        )
    )
    assert engine.config.plugins == ["mixing_station", "ontime"]
    assert engine.config.ontime_base_url == "http://o:4001"


def test_ontime_poll_interval_is_operator_local(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"ontime_poll_seconds": 7}))
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(settings))
    monkeypatch.setenv("STAGEWIRE_WS_URL", "ws://x/ws")
    monkeypatch.setenv("STAGEWIRE_UTILITY_TOKEN", "t")
    engine = SyncEngine(Config.load())
    asyncio.run(
        engine._handle(
            FakeSocket(),
            {"type": "sync.settings", "payload": {"revision": 1, "settings": {"ontime_poll_seconds": 99}}},
        )
    )
    assert engine.config.ontime_poll_seconds == 7  # a Stagewire push must not override it


async def test_each_write_can_name_its_own_field_and_is_judged_against_that_field(
    ontime: FakeOntime,
) -> None:
    """Stagewire fills a second field (the mic changes) in the same request as Ljud."""
    plugin = get_plugin("ontime")
    ontime.entries["e1"]["custom"]["Mikbyten"] = "old"
    request = {
        "write_key": "Ljud",
        "writes": [
            {"event_id": "e1", "expected": "Fiol", "value": "Fiol [Mic: A:Mic 1]"},
            {"event_id": "e1", "expected": "old", "value": "Mic 1: A", "key": "Mikbyten"},
            {"event_id": "e2", "expected": "stale text", "value": "x", "key": "Mikbyten"},
        ],
    }
    async with ontime.client() as client:
        results = await plugin.write(client, request)
    assert results == [
        {"event_id": "e1", "status": "written", "key": "Ljud"},
        {"event_id": "e1", "status": "written", "key": "Mikbyten"},
        {"event_id": "e2", "status": "stale", "key": "Mikbyten"},  # judged on its own field
    ]
    assert ontime.entries["e1"]["custom"]["Ljud"] == "Fiol [Mic: A:Mic 1]"
    assert ontime.entries["e1"]["custom"]["Mikbyten"] == "Mic 1: A"
    assert "Mikbyten" not in ontime.entries["e2"]["custom"]  # the stale one was left alone


async def test_a_write_with_no_field_anywhere_is_refused_not_guessed(ontime: FakeOntime) -> None:
    plugin = get_plugin("ontime")
    async with ontime.client() as client:
        results = await plugin.write(
            client, {"writes": [{"event_id": "e1", "expected": "", "value": "x"}]}
        )
    assert results[0]["status"] == "error" and ontime.changes == []
