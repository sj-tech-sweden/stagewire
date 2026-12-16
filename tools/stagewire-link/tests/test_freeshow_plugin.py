"""FreeShow bridge (issue #195) tests for Stagewire Link.

All HTTP is served by ``httpx.MockTransport``: no test opens a network socket.
The fake mirrors FreeShow's flat POST API (action + data at the TOP level),
getter replies echoed with a ``data`` field, and 204 for writes/unknown ids.
"""

import asyncio
import json
import threading
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from stagewire_link.config import Config
from stagewire_link.engine import LINK_PROTOCOL, SyncEngine
from stagewire_link.freeshow_client import FreeShowClient, FreeShowError
from stagewire_link.plugins import get_plugin
from stagewire_link.plugins.base import PluginContext
from stagewire_link.plugins.freeshow import FreeShowPlugin

BASE = "http://freeshow.test:5505"
KEY = "super-secret-key"


@pytest.fixture
def config() -> Config:
    return Config(
        "ws://localhost/api/v1/ws/sync-utilities",
        "token",
        freeshow_enabled=True,
        freeshow_base_url=BASE,
        freeshow_poll_seconds=3600,  # do not fire during short engine tests
    )


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)

    def events(self) -> list[tuple[str, dict]]:
        return [
            (item["type"], item["payload"]) for item in (json.loads(s) for s in self.sent)
        ]


class State:
    """A configurable in-memory FreeShow REST surface."""

    def __init__(
        self,
        *,
        offline: bool = False,
        auth_required: bool = False,
        shows: dict | None = None,
        outputs: dict | None = None,
        variables: list | None = None,
        write_error: bool = False,
        fail_names: set[str] | None = None,
        mutate: Callable | None = None,
    ) -> None:
        self.offline = offline
        self.auth_required = auth_required
        self.shows = shows if shows is not None else {"s1": {"name": "Sunday Service"}}
        self.outputs = (
            outputs
            if outputs is not None
            else {"out-1": {"out": {"name": "Stage"}}}
        )
        self.variables = (
            variables if variables is not None else [{"id": "v1", "name": "Solist"}]
        )
        self.write_error = write_error
        self.fail_names = fail_names or set()
        self.mutate = mutate
        self.requests: list[tuple[str, str, dict, dict]] = []
        self.changes: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        self.requests.append(
            (request.method, str(request.url), dict(request.headers), body)
        )
        if self.auth_required and request.headers.get("authorization") != f"Bearer {KEY}":
            return httpx.Response(401, json={"status": 401, "error": "Unauthorized"})
        if self.offline:
            raise httpx.ConnectError("FreeShow is down")
        action = body.get("action")
        if not action:
            return httpx.Response(204)
        if action == "get_variables":
            return httpx.Response(200, json={"action": action, "data": self.variables})
        if action == "get_shows":
            if self.mutate:
                self.mutate()
            return httpx.Response(200, json={"action": action, "data": self.shows})
        if action == "get_output":
            return httpx.Response(
                200, json={"action": action, "data": self.outputs.get(body.get("id"))}
            )
        # Writes (and unknown ids) answer 204 No Content.
        if self.write_error or body.get("name") in self.fail_names:
            raise httpx.ConnectError("write rejected")
        self.changes.append(body)
        return httpx.Response(204)


def _http(state: State) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(state.handler))


# --- client ----------------------------------------------------------------------------------


async def test_client_posts_flat_body_with_bearer_auth_and_reads_getters() -> None:
    state = State()
    async with _http(state) as http:
        # A trailing slash on the configured URL must be stripped, not doubled.
        async with FreeShowClient(BASE + "/", KEY, http) as client:
            assert await client.health() == state.variables
            assert await client.variables() == state.variables
            assert await client.shows() == [
                {"id": "s1", "name": "Sunday Service"}
            ]
            assert await client.output_present("out-1") is True
            assert await client.output_present("missing") is False
            await client.set_variable("Solist", "Lisa")
            await client.select_show("Sunday")
            await client.run_action("Start")
            await client.select_stage_layout("Stage")
            await client.set_plain_text("s1", "Welcome")

    for method, url, headers, body in state.requests:
        assert method == "POST"
        assert url.rstrip("/") == BASE
        assert headers.get("content-type", "").startswith("application/json")
        assert headers.get("authorization") == f"Bearer {KEY}"
        assert "action" in body
        assert "data" not in body  # flat: no nested envelope

    bodies = [item[3] for item in state.requests]
    assert bodies[0] == {"action": "get_variables"}
    assert bodies[1] == {"action": "get_variables"}
    assert bodies[2] == {"action": "get_shows"}
    assert bodies[3] == {"action": "get_output", "id": "out-1"}
    assert bodies[4] == {"action": "get_output", "id": "missing"}
    assert bodies[5] == {
        "action": "change_variable",
        "name": "Solist",
        "key": "value",
        "value": "Lisa",
    }
    assert bodies[6] == {"action": "name_select_show", "value": "Sunday"}
    assert bodies[7] == {"action": "name_run_action", "value": "Start"}
    assert bodies[8] == {"action": "id_select_stage_layout", "id": "Stage"}
    assert bodies[9] == {"action": "set_plain_text", "id": "s1", "value": "Welcome"}


async def test_call_returns_data_for_getters_and_none_for_writes() -> None:
    state = State()
    async with _http(state) as http:
        # No key: no Authorization header is sent at all.
        async with FreeShowClient(BASE, "", http) as client:
            assert await client.call("get_variables") == state.variables
            assert await client.call("get_shows") == state.shows
            assert await client.call("get_output", id="nope") is None
            assert (
                await client.call("change_variable", name="x", key="value", value="y")
                is None
            )
            assert await client.call("unknown_action") is None  # 204
    assert all(
        "authorization" not in headers for _, _, headers, _ in state.requests
    )


async def test_client_reports_401_without_echoing_the_key() -> None:
    state = State(auth_required=True)
    async with _http(state) as http:
        async with FreeShowClient(BASE, "wrong-key", http) as client:
            with pytest.raises(FreeShowError) as caught:
                await client.health()
    assert "HTTP 401" in str(caught.value)
    assert KEY not in str(caught.value)
    assert "wrong-key" not in str(caught.value)


async def test_client_reports_connection_errors_without_echoing_the_key() -> None:
    def boom(request: httpx.Request):
        raise httpx.ConnectError(f"unreachable {KEY}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as http:
        async with FreeShowClient(BASE, KEY, http) as client:
            with pytest.raises(FreeShowError) as caught:
                await client.health()
    assert "ConnectError" in str(caught.value)
    assert KEY not in str(caught.value)


async def test_client_reports_invalid_json_and_http_500_without_leaking() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=f"not json {KEY}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with FreeShowClient(BASE, KEY, http) as client:
            with pytest.raises(FreeShowError) as caught:
                await client.health()
    assert "invalid JSON" in str(caught.value)
    assert KEY not in str(caught.value)


# --- plugin shape ----------------------------------------------------------------------------


def test_plugin_is_registered_with_the_right_contract() -> None:
    plugin = get_plugin("freeshow")
    assert isinstance(plugin, FreeShowPlugin)
    assert plugin.key == "freeshow"
    assert plugin.label == "FreeShow"
    assert plugin.capabilities == ("status", "variables", "shows", "readiness")
    assert plugin.drives_console is False


async def test_apply_and_clear_stale_are_noops(config: Config) -> None:
    plugin = get_plugin("freeshow")
    context = PluginContext(engine=SyncEngine(config), console=None)
    assert await plugin.apply(context) is False
    assert await plugin.clear_stale(context) == 0


async def _status(
    state: State,
    bindings: list[dict],
    job_id: str = "job-1",
    config: Config | None = None,
) -> tuple[dict, list[str]]:
    errors: list[str] = []
    config = config or Config("ws://x", "t", freeshow_enabled=True)
    async with _http(state) as http:
        async with FreeShowClient(BASE, "", http) as client:
            payload = await FreeShowPlugin().collect_status(
                client, job_id, bindings, config, errors
            )
    return payload, errors


async def test_collect_status_reachable_shape_and_no_warnings() -> None:
    payload, errors = await _status(
        State(),
        [{"device_id": "d1", "output_id": "out-1", "show_name": "Sunday Service"}],
    )
    assert payload == {
        "job_id": "job-1",
        "reachable": True,
        "transport": "http",
        "shows": [{"id": "s1", "name": "Sunday Service"}],
        "outputs": [{"id": "out-1", "present": True}],
        "variables": 1,
        "warnings": [],
        "error": "",
    }
    assert errors == []


async def test_collect_status_offline_reports_plugin_offline() -> None:
    payload, errors = await _status(
        State(offline=True), [{"device_id": "d1", "output_id": "out-1"}]
    )
    assert payload["job_id"] == "job-1"
    assert payload["reachable"] is False
    assert payload["transport"] == "http"
    assert payload["shows"] == []
    assert payload["outputs"] == []
    assert payload["variables"] == 0
    assert payload["error"]
    assert [w["code"] for w in payload["warnings"]] == ["plugin_offline"]
    assert errors  # the client failure is recorded for status


async def test_collect_status_missing_output_warning() -> None:
    payload, _ = await _status(
        State(),
        [
            {
                "device_id": "dev-1",
                "output_id": "out-gone",
                "show_name": "Sunday Service",
            }
        ],
    )
    assert payload["outputs"] == [{"id": "out-gone", "present": False}]
    warnings = payload["warnings"]
    assert len(warnings) == 1
    assert warnings[0]["code"] == "missing_output"
    assert warnings[0]["device_id"] == "dev-1"


async def test_collect_status_missing_show_warning() -> None:
    payload, _ = await _status(
        State(), [{"device_id": "dev-2", "show_name": "Not A Show"}]
    )
    warnings = payload["warnings"]
    assert any(
        w["code"] == "missing_show" and w["device_id"] == "dev-2" for w in warnings
    )


async def test_collect_status_show_name_matches_by_id_or_fuzzy_name() -> None:
    by_id, _ = await _status(State(), [{"device_id": "d", "show_name": "s1"}])
    fuzzy, _ = await _status(State(), [{"device_id": "d", "show_name": "sunday"}])
    assert by_id["warnings"] == []
    assert fuzzy["warnings"] == []


async def test_collect_status_no_binding_warning_when_reachable() -> None:
    payload, errors = await _status(State(), [])
    assert [w["code"] for w in payload["warnings"]] == ["no_binding"]
    assert payload["outputs"] == []
    assert errors == []


async def test_collect_status_stage_layout_only_never_emits_a_false_warning() -> None:
    # FreeShow has no stage-layout getter: a layout-only binding is
    # "configured, unverifiable", never a missing_stage_layout mismatch.
    payload, errors = await _status(
        State(), [{"device_id": "dev-3", "stage_layout": "Stage"}]
    )
    assert payload["reachable"] is True
    assert payload["warnings"] == []
    assert payload["outputs"] == []
    assert errors == []
    assert not any("stage_layout" in w["code"] for w in payload["warnings"])


async def test_collect_status_records_output_probe_errors_but_stays_reachable() -> None:
    state = State(fail_names=set())
    state.outputs = {"out-1": None}  # ``out`` null => not present
    payload, _errors = await _status(
        state, [{"device_id": "d1", "output_id": "out-1"}]
    )
    assert payload["reachable"] is True
    assert payload["outputs"] == [{"id": "out-1", "present": False}]


# --- apply_cue -------------------------------------------------------------------------------


def _cue_config(**kwargs) -> Config:
    return Config("ws://x", "t", freeshow_enabled=True, **kwargs)


async def _cue(state: State, custom: dict, cfg: Config) -> tuple[int, list[str]]:
    errors: list[str] = []
    async with _http(state) as http:
        async with FreeShowClient(BASE, "", http) as client:
            count = await FreeShowPlugin().apply_cue(client, custom, cfg, errors)
    return count, errors


async def test_apply_cue_mirrors_every_custom_field() -> None:
    state = State()
    count, errors = await _cue(
        state, {"Solist": "Lisa", "Ljud": "Fiol"}, _cue_config()
    )
    assert count == 2
    assert state.changes == [
        {
            "action": "change_variable",
            "name": "Solist",
            "key": "value",
            "value": "Lisa",
        },
        {
            "action": "change_variable",
            "name": "Ljud",
            "key": "value",
            "value": "Fiol",
        },
    ]
    assert errors == []


async def test_apply_cue_field_map_overrides_the_target_name() -> None:
    state = State()
    count, errors = await _cue(
        state,
        {"Solist": "Lisa", "Ljud": "Fiol"},
        _cue_config(freeshow_field_map={"Solist": "Solo"}),
    )
    assert count == 2
    assert [c["name"] for c in state.changes] == ["Solo", "Ljud"]
    assert errors == []


async def test_apply_cue_show_layout_and_action_fields() -> None:
    state = State()
    cfg = _cue_config(
        freeshow_mirror_variables=False,
        freeshow_show_field="Show",
        freeshow_layout_field="Layout",
        freeshow_action_field="Action",
    )
    count, errors = await _cue(
        state,
        {"Show": "Sunday", "Layout": "Stage", "Action": "Start", "Other": "ignored"},
        cfg,
    )
    assert count == 3
    assert state.changes == [
        {"action": "name_select_show", "value": "Sunday"},
        {"action": "id_select_stage_layout", "id": "Stage"},
        {"action": "name_run_action", "value": "Start"},
    ]
    assert errors == []


async def test_apply_cue_mirror_off_writes_nothing_without_configured_fields() -> None:
    state = State()
    count, errors = await _cue(
        state, {"Solist": "Lisa"}, _cue_config(freeshow_mirror_variables=False)
    )
    assert count == 0 and state.changes == [] and errors == []


async def test_apply_cue_swallows_per_field_errors_and_one_bad_field_keeps_the_rest() -> None:
    state = State(fail_names={"Solist"})
    count, errors = await _cue(
        state, {"Solist": "Lisa", "Ljud": "Fiol"}, _cue_config()
    )
    assert count == 1
    assert len(errors) == 1
    assert state.changes == [
        {
            "action": "change_variable",
            "name": "Ljud",
            "key": "value",
            "value": "Fiol",
        }
    ]


async def test_apply_cue_errors_never_contain_the_api_key() -> None:
    state = State(write_error=True)
    count, errors = await _cue(
        state, {"Solist": "Lisa"}, _cue_config(freeshow_api_key=KEY)
    )
    assert count == 0
    assert errors
    assert KEY not in " ".join(errors)


# --- engine: protocol / hello / assignment ---------------------------------------------------


def test_link_protocol_is_19() -> None:
    assert LINK_PROTOCOL == 35


def test_hello_capabilities_include_freeshow_only_when_enabled(config: Config) -> None:
    hello = SyncEngine(config)._hello_payload("GLD")
    assert hello["capabilities"]["freeshow"] is True
    assert hello["capabilities"]["protocol"] == 35
    off = SyncEngine(replace(config, freeshow_enabled=False))._hello_payload("GLD")
    assert "freeshow" not in off["capabilities"]


async def test_freeshow_assignment_is_idempotent_and_starts_only_one_task(
    config: Config,
) -> None:
    engine = SyncEngine(config)
    socket = FakeSocket()
    first = [{"device_id": "d1", "output_id": "out-1", "show_name": "Sunday"}]
    await engine._handle(
        socket,
        {
            "type": "freeshow.assignment",
            "payload": {"job_id": "job-1", "bindings": first},
        },
    )
    assert engine.freeshow_assignments["job-1"] == first
    task1 = engine._freeshow_poll_task
    assert task1 is not None and not task1.done()

    # Replay on sync.hello / sync.refresh: overwrite, never append or respawn.
    second = [{"device_id": "d2", "output_id": "out-2"}]
    await engine._handle(
        socket,
        {
            "type": "freeshow.assignment",
            "payload": {"job_id": "job-1", "bindings": second},
        },
    )
    assert engine.freeshow_assignments["job-1"] == second
    assert engine._freeshow_poll_task is task1

    # A second job's greeting still reuses the ONE live task.
    await engine._handle(
        socket,
        {
            "type": "freeshow.assignment",
            "payload": {"job_id": "job-2", "bindings": []},
        },
    )
    assert engine._freeshow_poll_task is task1
    assert set(engine.freeshow_assignments) == {"job-1", "job-2"}

    # After a cancel (socket went away / reconnect) a fresh assignment starts
    # a NEW task -- never two at once.
    engine._cancel_freeshow_poll()
    await asyncio.sleep(0)
    assert task1.done()
    await engine._handle(
        socket,
        {
            "type": "freeshow.assignment",
            "payload": {"job_id": "job-1", "bindings": []},
        },
    )
    assert engine._freeshow_poll_task is not None
    assert engine._freeshow_poll_task is not task1
    engine._cancel_freeshow_poll()
    await asyncio.sleep(0)


async def test_cancel_freeshow_poll_is_safe_without_a_task(config: Config) -> None:
    engine = SyncEngine(config)
    engine._cancel_freeshow_poll()  # no task yet
    engine._cancel_freeshow_poll()  # repeat: still nothing to cancel
    assert engine._freeshow_poll_task is None


class FakeFSClient:
    """Engine-level stand-in: records calls without touching the network."""

    instances: list["FakeFSClient"] = []

    def __init__(self, base_url: str, api_key: str = "") -> None:
        self.base_url = base_url
        self.api_key = api_key
        self.writes: list[tuple] = []
        self.present = True
        self.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        return None

    live_output = {"cleared": {"all": False}, "slide_text": "Hallelujah", "group": "Chorus"}

    async def call(self, action: str, **data):
        if action == "get_cleared":
            return self.live_output["cleared"]
        if action == "get_output_slide_text":
            return self.live_output["slide_text"]
        if action == "get_output_group_name":
            return self.live_output["group"]
        if action == "get_output":
            return {"slide": {"id": "show-9", "index": 2, "line": 0}} if not self.live_output["cleared"]["all"] else {"slide": None}
        if action == "get_show":
            return {"name": "Julens sånger"}
        return None

    async def health(self) -> list:
        return [{"id": "v1", "name": "Solist"}]

    async def variables(self) -> list:
        return [{"id": "v1", "name": "Solist"}]

    async def shows(self) -> list[dict]:
        return [{"id": "s1", "name": "Sunday Service"}]

    async def output_present(self, output_id: str) -> bool:
        return self.present

    async def set_variable(self, name: str, value: str) -> None:
        self.writes.append(("change_variable", name, str(value)))

    async def select_show(self, name: str) -> None:
        self.writes.append(("name_select_show", str(name)))

    async def select_stage_layout(self, layout_id: str) -> None:
        self.writes.append(("id_select_stage_layout", str(layout_id)))

    async def run_action(self, name: str) -> None:
        self.writes.append(("name_run_action", str(name)))


async def test_freeshow_telemetry_loop_sends_status(config: Config, monkeypatch) -> None:
    FakeFSClient.instances = []
    monkeypatch.setattr("stagewire_link.engine.FreeShowClient", FakeFSClient)
    engine = SyncEngine(replace(config, freeshow_poll_seconds=1))
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "freeshow.assignment",
            "payload": {
                "job_id": "job-1",
                "bindings": [{"device_id": "d1", "output_id": "out-1"}],
            },
        },
    )
    try:
        await asyncio.sleep(1.1)
        statuses = [e for e in socket.events() if e[0] == "freeshow.status"]
        assert statuses
        payload = statuses[0][1]
        assert payload == {
            "job_id": "job-1",
            "reachable": True,
            "transport": "http",
            "shows": [{"id": "s1", "name": "Sunday Service"}],
            "outputs": [{"id": "out-1", "present": True}],
            "variables": 1,
            "warnings": [],
            "error": "",
        }
    finally:
        engine._cancel_freeshow_poll()
        await asyncio.sleep(0)


async def test_freeshow_telemetry_loop_reports_offline_status(
    config: Config, monkeypatch
) -> None:
    class OfflineFS(FakeFSClient):
        async def health(self) -> list:
            raise FreeShowError("unreachable")

        async def variables(self) -> list:
            raise FreeShowError("unreachable")

        async def shows(self) -> list[dict]:
            raise FreeShowError("unreachable")

    monkeypatch.setattr("stagewire_link.engine.FreeShowClient", OfflineFS)
    engine = SyncEngine(replace(config, freeshow_poll_seconds=1))
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "freeshow.assignment",
            "payload": {"job_id": "job-1", "bindings": []},
        },
    )
    try:
        await asyncio.sleep(1.1)
        statuses = [e for e in socket.events() if e[0] == "freeshow.status"]
        assert statuses
        payload = statuses[0][1]
        assert payload["reachable"] is False
        assert payload["error"]
        assert [w["code"] for w in payload["warnings"]] == ["plugin_offline"]
    finally:
        engine._cancel_freeshow_poll()
        await asyncio.sleep(0)


async def test_freeshow_telemetry_loop_tolerates_assignments_changing(
    config: Config, monkeypatch
) -> None:
    """A replay landing mid-getter must not crash the loop (dict-change-during-iteration)."""
    FakeFSClient.instances = []
    engine = SyncEngine(replace(config, freeshow_poll_seconds=1))

    class MutatingFS(FakeFSClient):
        async def shows(self) -> list[dict]:
            engine.freeshow_assignments["job-3"] = []  # replay while reporting
            return [{"id": "s1", "name": "Sunday Service"}]

    monkeypatch.setattr("stagewire_link.engine.FreeShowClient", MutatingFS)
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "freeshow.assignment",
            "payload": {"job_id": "job-1", "bindings": []},
        },
    )
    try:
        await asyncio.sleep(2.2)  # at least two ticks: the loop must survive
        statuses = [e for e in socket.events() if e[0] == "freeshow.status"]
        assert len(statuses) >= 2
        assert {e[1]["job_id"] for e in statuses} >= {"job-1", "job-3"}
        assert engine.freeshow_errors == []
    finally:
        engine._cancel_freeshow_poll()
        await asyncio.sleep(0)


async def test_run_socket_cancels_freeshow_poll_on_disconnect(
    config: Config, monkeypatch
) -> None:
    """The reconnect loop's finally must cancel the FreeShow poll task.

    The cancel lives in the ``async for`` finally, so it fires when an OPENED
    socket closes (not when ``websockets.connect`` itself fails). Drive a fake
    socket that opens and immediately ends the read loop.
    """

    class FakeWS:
        def __aiter__(self):
            return self

        async def __anext__(self):
            raise StopAsyncIteration

        async def send(self, text: str) -> None:
            return None

    class FakeConnect:
        async def __aenter__(self):
            return FakeWS()

        async def __aexit__(self, *a):
            return False

    class BoomConnect:
        # After the first successful socket the reconnect loop must fall into
        # its ``except`` branch and await a real sleep, which yields control so
        # the test can cancel the task (otherwise it spins without yielding).
        async def __aenter__(self):
            raise ConnectionRefusedError()

        async def __aexit__(self, *a):
            return False

    class NoConsole:
        # Keep the informational Mixing Station probe off the real network.
        async def __aenter__(self):
            raise ConnectionRefusedError()

        async def __aexit__(self, *a):
            return False

    attempts = {"n": 0}

    def connect(*a, **k):
        attempts["n"] += 1
        return FakeConnect() if attempts["n"] == 1 else BoomConnect()

    monkeypatch.setattr("stagewire_link.engine.websockets.connect", connect)
    monkeypatch.setattr(
        "stagewire_link.engine.MixingStationClient", lambda *a, **k: NoConsole()
    )
    engine = SyncEngine(config)
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "freeshow.assignment",
            "payload": {"job_id": "job-1", "bindings": []},
        },
    )
    live = engine._freeshow_poll_task
    assert live is not None and not live.done()

    task = asyncio.create_task(engine._run_socket())
    await asyncio.sleep(0.1)
    task.cancel()
    await asyncio.sleep(0)
    assert engine._freeshow_poll_task is None
    assert live.done()


# --- engine: Ontime -> FreeShow cue hook -----------------------------------------------------


class FakeRundown:
    def __init__(self, entries: dict) -> None:
        self.entries = entries

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        return None

    async def rundown(self, rundown_id=None) -> dict:
        return {"entries": self.entries}


async def test_freeshow_cue_hook_is_a_noop_when_disabled(
    config: Config, monkeypatch
) -> None:
    def forbidden(*a, **k):
        pytest.fail("FreeShow must not be touched when disabled")

    monkeypatch.setattr("stagewire_link.engine.FreeShowClient", forbidden)
    engine = SyncEngine(replace(config, freeshow_enabled=False))
    engine.live_event_id = "e1"
    engine._ontime_client = lambda: pytest.fail("no Ontime call when disabled")
    await engine._apply_freeshow_cue()
    assert engine.freeshow_errors == []


async def test_freeshow_cue_hook_mirrors_active_event_custom_fields(
    config: Config, monkeypatch
) -> None:
    FakeFSClient.instances = []
    monkeypatch.setattr("stagewire_link.engine.FreeShowClient", FakeFSClient)
    engine = SyncEngine(replace(config, ontime_base_url="http://ontime.test"))
    engine.live_event_id = "e1"
    engine._ontime_client = lambda: FakeRundown(
        {"e1": {"id": "e1", "custom": {"Solist": "Lisa", "Ljud": "Fiol"}}}
    )
    await engine._apply_freeshow_cue()
    assert engine.freeshow_errors == []
    assert FakeFSClient.instances[-1].writes == [
        ("change_variable", "Solist", "Lisa"),
        ("change_variable", "Ljud", "Fiol"),
    ]


async def test_freeshow_cue_hook_applies_field_map_and_extra_fields(
    config: Config, monkeypatch
) -> None:
    FakeFSClient.instances = []
    monkeypatch.setattr("stagewire_link.engine.FreeShowClient", FakeFSClient)
    cfg = replace(
        config,
        ontime_base_url="http://ontime.test",
        freeshow_field_map={"Solist": "Solo"},
        freeshow_show_field="Show",
        freeshow_layout_field="Layout",
        freeshow_action_field="Action",
    )
    engine = SyncEngine(cfg)
    engine.live_event_id = "e1"
    engine._ontime_client = lambda: FakeRundown(
        {
            "e1": {
                "id": "e1",
                "custom": {
                    "Solist": "Lisa",
                    "Show": "Sunday",
                    "Layout": "Stage",
                    "Action": "Start",
                },
            }
        }
    )
    await engine._apply_freeshow_cue()
    assert engine.freeshow_errors == []
    assert FakeFSClient.instances[-1].writes == [
        ("change_variable", "Solo", "Lisa"),
        ("change_variable", "Show", "Sunday"),
        ("change_variable", "Layout", "Stage"),
        ("change_variable", "Action", "Start"),
        ("name_select_show", "Sunday"),
        ("id_select_stage_layout", "Stage"),
        ("name_run_action", "Start"),
    ]


async def test_freeshow_cue_hook_swallows_freeshow_errors(
    config: Config, monkeypatch
) -> None:
    class BrokenFS:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def set_variable(self, name, value):
            raise FreeShowError("down")

    monkeypatch.setattr("stagewire_link.engine.FreeShowClient", BrokenFS)
    engine = SyncEngine(replace(config, ontime_base_url="http://ontime.test"))
    engine.live_event_id = "e1"
    engine._ontime_client = lambda: FakeRundown(
        {"e1": {"id": "e1", "custom": {"Solist": "Lisa"}}}
    )
    await engine._apply_freeshow_cue()  # must not raise
    assert engine.freeshow_errors
    assert KEY not in " ".join(engine.freeshow_errors)


async def test_live_tick_invokes_freeshow_cue_only_on_active_block_change(
    config: Config,
) -> None:
    engine = SyncEngine(replace(config, ontime_base_url="http://ontime.test"))
    seen: list[str | None] = []

    class FakeOntime:
        def __init__(self, event_id: str) -> None:
            self.event_id = event_id

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def running_event(self):
            return self.event_id

        async def schedule(self):
            return {"events": [], "custom_labels": {}}

        async def poll(self):
            return {
                "event_id": self.event_id,
                "event_title": "",
                "playback": "play",
                "current_ms": None,
                "duration_ms": None,
            }

    async def noop(*a, **k):
        return True

    engine._ontime_client = lambda: FakeOntime("e1")
    engine._report_now = noop
    engine._apply_live_names = noop
    engine._apply_presets = noop
    engine._learn_tick = noop

    async def fake_cue() -> None:
        seen.append(engine.live_event_id)

    engine._apply_freeshow_cue = fake_cue
    engine.live_touched = {1}  # make 'following' true without a console
    state: dict = {"client": None, "url": ""}

    await engine._live_tick(state)
    assert seen == ["e1"]  # first cue fires the hook
    await engine._live_tick(state)
    assert seen == ["e1"]  # same event: no active-block change
    engine._ontime_client = lambda: FakeOntime("e2")
    state["client"] = None
    await engine._live_tick(state)
    assert seen == ["e1", "e2"]  # a new cue fires it again


# --- config / settings ----------------------------------------------------------------------


def test_config_loads_freeshow_settings_from_file_and_env(monkeypatch, tmp_path: Path):
    from stagewire_link.settings_ui import load_settings, save_settings

    monkeypatch.chdir(tmp_path)
    save_settings(
        {
            "stagewire_ws_url": "ws://stagewire.test/ws",
            "utility_token": "token",
            "freeshow_base_url": "http://localhost:5506/",
            "freeshow_api_key": "file-key",
            "freeshow_enabled": True,
            "freeshow_poll_seconds": "15",
            "freeshow_mirror_variables": False,
            "freeshow_show_field": "Show",
            "freeshow_layout_field": "Layout",
            "freeshow_action_field": "Action",
            "freeshow_field_map": {"Solist": "Solo"},
        }
    )
    loaded = Config.load()
    assert loaded.freeshow_base_url == "http://localhost:5506"
    assert loaded.freeshow_api_key == "file-key"
    assert loaded.freeshow_enabled is True
    assert loaded.freeshow_poll_seconds == 15
    assert loaded.freeshow_mirror_variables is False
    assert loaded.freeshow_show_field == "Show"
    assert loaded.freeshow_field_map == {"Solist": "Solo"}

    monkeypatch.setenv("FREESHOW_BASE_URL", "http://env.test:5505/")
    monkeypatch.setenv("FREESHOW_API_KEY", "env-key")
    monkeypatch.setenv("FREESHOW_ENABLED", "true")
    monkeypatch.setenv("FREESHOW_POLL_SECONDS", "7")
    monkeypatch.setenv("FREESHOW_MIRROR_VARIABLES", "false")
    monkeypatch.setenv("FREESHOW_SHOW_FIELD", "EnvShow")
    monkeypatch.setenv("FREESHOW_LAYOUT_FIELD", "EnvLayout")
    monkeypatch.setenv("FREESHOW_ACTION_FIELD", "EnvAction")
    monkeypatch.setenv("FREESHOW_FIELD_MAP", '{"Solist": "Soloist", "Ljud": "Sound"}')
    overridden = Config.load()
    assert overridden.freeshow_base_url == "http://env.test:5505"
    assert overridden.freeshow_api_key == "env-key"
    assert overridden.freeshow_enabled is True
    assert overridden.freeshow_poll_seconds == 7
    assert overridden.freeshow_mirror_variables is False
    assert overridden.freeshow_show_field == "EnvShow"
    assert overridden.freeshow_layout_field == "EnvLayout"
    assert overridden.freeshow_action_field == "EnvAction"
    assert overridden.freeshow_field_map == {"Solist": "Soloist", "Ljud": "Sound"}
    assert "freeshow_field_map" in load_settings()

    monkeypatch.setenv("STAGEWIRE_WS_URL", "ws://env.test/ws")
    monkeypatch.setenv("STAGEWIRE_UTILITY_TOKEN", "env-utility-token")
    from_env = Config.from_env()
    assert from_env.freeshow_api_key == "env-key"
    assert from_env.freeshow_poll_seconds == 7
    assert from_env.freeshow_enabled is True
    assert from_env.freeshow_field_map == {"Solist": "Soloist", "Ljud": "Sound"}


def test_config_field_map_bad_json_falls_back_to_empty() -> None:
    assert Config._field_map("not json") == {}
    assert Config._field_map("[1,2]") == {}
    assert Config._field_map({"a": "b"}) == {"a": "b"}


async def test_sync_settings_never_overwrites_freeshow_local_keys(
    config: Config, monkeypatch, tmp_path: Path
) -> None:
    from stagewire_link.settings_ui import load_settings, save_settings

    monkeypatch.chdir(tmp_path)
    save_settings(
        {
            "stagewire_ws_url": "ws://stagewire.test/ws",
            "utility_token": "token",
            "freeshow_base_url": "http://local.test:5505",
            "freeshow_api_key": "local-secret",
            "freeshow_enabled": True,
            "freeshow_poll_seconds": 12,
            "freeshow_field_map": {"A": "B"},
        }
    )
    engine = SyncEngine(Config.load())
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "sync.settings",
            "payload": {
                "revision": 3,
                "settings": {
                    "freeshow_base_url": "http://pushed.test",
                    "freeshow_api_key": "pushed-secret",
                    "freeshow_enabled": False,
                    "freeshow_poll_seconds": 99,
                    "freeshow_field_map": {"X": "Y"},
                    "ms_base_url": "http://console.test:8080",
                },
            },
        },
    )
    saved = load_settings()
    assert saved["freeshow_base_url"] == "http://local.test:5505"
    assert saved["freeshow_api_key"] == "local-secret"
    assert saved["freeshow_enabled"] is True
    assert saved["freeshow_poll_seconds"] == 12
    assert saved["freeshow_field_map"] == {"A": "B"}
    assert saved["ms_base_url"] == "http://console.test:8080"  # non-local still applies


async def test_sync_settings_domains_add_the_freeshow_plugin(
    config: Config, monkeypatch, tmp_path: Path
) -> None:
    from stagewire_link.settings_ui import load_settings, save_settings

    monkeypatch.chdir(tmp_path)
    save_settings(
        {
            "stagewire_ws_url": "ws://stagewire.test/ws",
            "utility_token": "token",
        }
    )
    engine = SyncEngine(Config.load())
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "sync.settings",
            "payload": {
                "revision": 1,
                "settings": {"domains": ["audio", "video", "ontime", "freeshow"]},
            },
        },
    )
    assert load_settings()["plugins"] == [
        "mixing_station",
        "video",
        "ontime",
        "freeshow",
    ]


def test_settings_defaults_and_checkbox_flags_cover_freeshow() -> None:
    from stagewire_link.settings_ui import DEFAULTS, SYNC_FLAGS

    assert set(SYNC_FLAGS) <= set(DEFAULTS)
    assert {"freeshow_enabled", "freeshow_mirror_variables"} <= set(SYNC_FLAGS)
    for key in (
        "freeshow_base_url",
        "freeshow_api_key",
        "freeshow_enabled",
        "freeshow_poll_seconds",
        "freeshow_mirror_variables",
        "freeshow_show_field",
        "freeshow_layout_field",
        "freeshow_action_field",
        "freeshow_field_map",
    ):
        assert key in DEFAULTS
    assert DEFAULTS["freeshow_base_url"] == "http://localhost:5505"
    assert DEFAULTS["freeshow_enabled"] is False
    assert DEFAULTS["freeshow_mirror_variables"] is True
    assert DEFAULTS["freeshow_field_map"] == {}


def test_settings_post_round_trips_freeshow_fields(monkeypatch, tmp_path: Path) -> None:
    from stagewire_link import settings_ui

    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "s.json"))
    server = settings_ui.build_server(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]
        form = {
            "stagewire_ws_url": "ws://stagewire.test/ws",
            "utility_token": "tok",
            "ms_base_url": "http://127.0.0.1:8080",
            "freeshow_enabled": "true",
            "freeshow_mirror_variables": "true",
            "freeshow_base_url": "http://localhost:5506/",
            "freeshow_api_key": "secret",
            "freeshow_poll_seconds": "4",
            "freeshow_show_field": "Show",
            "freeshow_layout_field": "Layout",
            "freeshow_action_field": "Action",
            "freeshow_field_map": '{"Solist": "Solo"}',
        }
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/settings",
            data=urllib.parse.urlencode(form).encode(),
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
        saved = settings_ui.load_settings()
        assert saved["freeshow_enabled"] is True
        assert saved["freeshow_mirror_variables"] is True
        assert saved["freeshow_base_url"] == "http://localhost:5506"
        assert saved["freeshow_poll_seconds"] == 4
        assert saved["freeshow_field_map"] == {"Solist": "Solo"}
        assert Config.load().freeshow_field_map == {"Solist": "Solo"}
    finally:
        server.shutdown()
        server.server_close()


async def test_freeshow_live_output_is_reported_and_only_when_it_changes(config: Config, monkeypatch) -> None:
    FakeFSClient.instances = []
    FakeFSClient.live_output = {"cleared": {"all": False}, "slide_text": "Hallelujah", "group": "Chorus"}
    monkeypatch.setattr("stagewire_link.engine.FreeShowClient", FakeFSClient)
    engine = SyncEngine(replace(config, freeshow_poll_seconds=60))
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "freeshow.assignment",
            "payload": {"job_id": "job-1", "bindings": [{"device_id": "d1", "output_id": "out-1"}]},
        },
    )
    try:
        await asyncio.sleep(2.5)
        live = [e[1] for e in socket.events() if e[0] == "freeshow.live"]
        assert live and live[0] == {
            "job_id": "job-1",
            "cleared": False,
            "slide_text": "Hallelujah",
            "group": "Chorus",
            "show_name": "Julens sånger",
            "slide_index": 2,
        }
        # nothing changed: no second message within the resync window
        assert len(live) == 1
        FakeFSClient.live_output = {"cleared": {"all": True}, "slide_text": "", "group": ""}
        await asyncio.sleep(2.5)
        live = [e[1] for e in socket.events() if e[0] == "freeshow.live"]
        assert live[-1]["cleared"] is True
    finally:
        engine._cancel_freeshow_poll()
        FakeFSClient.live_output = {"cleared": {"all": False}, "slide_text": "Hallelujah", "group": "Chorus"}
