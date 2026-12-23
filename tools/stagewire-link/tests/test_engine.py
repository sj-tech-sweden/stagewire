import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from stagewire_link.ms_client import MixingStationClient

from stagewire_link.colors import map_gld_colour
from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine


class FakeConsole:
    def __init__(self) -> None:
        self.writes: list[tuple] = []
        self.current = {
            0: {"name": "Ch 1", "color": "2"},
            1: {"name": "Ch 2", "color": "2"},
        }

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def check(self):
        return {"topState": "connected"}

    async def console_info(self):
        return {"currentModel": "GLD", "manufacturer": "Allen&Heath"}

    async def get_value(self, path):
        return False

    async def set_value(self, path, value, value_format):
        self.writes.append(("param", path, value))

    async def routing_enums(self):
        return {"dsnake01": 1}

    async def console_layout(self):
        return [
            {"name": "Input", "offset": 0, "count": 44, "stereo": False},
            {"name": "Aux", "offset": 44, "count": 2, "stereo": False},
            {"name": "Mix", "offset": 54, "count": 4, "stereo": False},
            {"name": "FX Return", "offset": 46, "count": 8, "stereo": False},
            {"name": "DCA", "offset": 76, "count": 16, "stereo": False},
        ]

    @staticmethod
    def normalise_socket(label):
        return "".join(ch for ch in str(label).lower() if ch.isalnum())

    async def get_channel(self, index):
        return self.current[index]

    async def set_name(self, index, name):
        self.writes.append(("name", index, name))

    async def set_color(self, index, color_id):
        self.writes.append(("color", index, color_id))


@pytest.fixture
def config() -> Config:
    return Config("ws://localhost/api/v1/ws/sync-utilities", "token", "http://127.0.0.1:8080")


def test_status_snapshot_is_shared() -> None:
    from stagewire_link import status

    status.update(
        utility_name="FOH laptop",
        stagewire="connected",
        mixing_station="connected",
        console_model="GLD",
    )
    current = status.snapshot()
    assert current["stagewire"] == "connected"
    assert current["mixing_station"] == "connected"
    assert current["console_model"] == "GLD"
    assert current["utility_name"] == "FOH laptop"


async def test_settings_page_exposes_status_json(monkeypatch, tmp_path: Path) -> None:
    from stagewire_link.settings_ui import build_server

    monkeypatch.chdir(tmp_path)
    server = build_server(0)
    thread = __import__("threading").Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_port

        def fetch(path: str):
            return httpx.get(f"http://127.0.0.1:{port}{path}", timeout=5)

        page = fetch("/")
        assert page.status_code == 200 and "Stagewire" in page.text
        status_response = fetch("/status")
        assert status_response.status_code == 200
        assert set(status_response.json()) == {
            "utility_name",
            "stagewire",
            "mixing_station",
            "video",
            "ontime",
            "shure",  # issue #198: Shure receiver reachability
            "console_model",
            "last_error",
            # a newer Link is out (sync.ready): the page shows a download link
            "update_available",
            "latest_protocol",
            "download_url",
            "pid",  # lets the restart page tell the new copy of Link from the old one
        }
    finally:
        server.shutdown()
        server.server_close()


def test_stagebox_patch_device_overrides_local_default(config: Config) -> None:
    local = replace(config, routing_prefix="Local")
    routing = {"dsnake01": 1, "lcl41": 49}
    engine = SyncEngine(local)
    assert (
        engine._route_id(
            FakeConsole(),
            routing,
            {"patch": "xlr3", "patch_label": "In 1", "patch_device": "AR2412"},
        )
        == 1
    )


async def test_ar84_patch_uses_dsnake_expansion(config: Config) -> None:
    routing = {"dsnakeexp01": 25, "dsnake01": 1}
    engine = SyncEngine(config)
    assert (
        engine._route_id(
            FakeConsole(),
            routing,
            {"patch": "xlr3", "patch_label": "In 1", "patch_device": "AR84"},
        )
        == 25
    )


async def test_expansion_base_offset_avoids_collisions(config: Config) -> None:
    routing = {f"dsnakeexp{i:02d}": i for i in range(25, 41)}
    engine = SyncEngine(config)
    first = engine._route_id(
        FakeConsole(),
        routing,
        {
            "patch": "xlr3",
            "patch_label": "In 1",
            "patch_family": "dSnakeExp",
            "patch_base": 24,
        },
    )
    second = engine._route_id(
        FakeConsole(),
        routing,
        {
            "patch": "xlr3",
            "patch_label": "In 1",
            "patch_family": "dSnakeExp",
            "patch_base": 32,
        },
    )
    assert first == 25 and second == 33


async def test_send_tap_sync_is_opt_in(config: Config, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    console = FakeConsole()
    monkeypatch.setattr(
        "stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console
    )
    engine = SyncEngine(replace(config, sync_sends=True, sync_dca=False, sync_patch=False))
    engine.desired = {
        1: {"name": "", "color": "", "tap_point": "post_fade", "dca": [], "patch": ""}
    }
    await engine.apply()
    taps = [w for w in console.writes if w[1].endswith(".tap")]
    assert taps and all(w[2] == 5 for w in taps)


def test_tray_labels_reflect_current_status() -> None:
    from stagewire_link import status, tray

    status.update(
        utility_name="FOH laptop",
        stagewire="connected",
        mixing_station="connected",
        video="connected",
        console_model="GLD",
    )
    assert tray.utility_label() == "Utility: FOH laptop"
    assert (
        tray.status_label()
        == "Stagewire: connected · Mixer: connected · GLD · Video: connected"
    )


def test_color_mapping(config: Config) -> None:
    assert map_gld_colour("#e53935") == 1
    assert map_gld_colour("#039be5") == 4
    assert map_gld_colour("#42a45c") is None


def test_config_requires_ws_url_and_token(monkeypatch) -> None:
    monkeypatch.delenv("STAGEWIRE_WS_URL", raising=False)
    monkeypatch.delenv("STAGEWIRE_UTILITY_TOKEN", raising=False)
    with pytest.raises(ValueError):
        Config.from_env()


def test_settings_roundtrip_and_env_override(monkeypatch, tmp_path: Path) -> None:
    from stagewire_link.settings_ui import load_settings, save_settings

    monkeypatch.chdir(tmp_path)
    save_settings(
        {
            "stagewire_ws_url": "wss://stagewire.test/api/v1/ws/sync-utilities",
            "utility_token": "saved-token",
            "ms_base_url": "http://127.0.0.1:8080",
        }
    )
    assert load_settings()["utility_token"] == "saved-token"
    monkeypatch.setenv("MS_BASE_URL", "http://example.test:8080")
    loaded = Config.load()
    assert loaded.utility_token == "saved-token"
    assert loaded.ms_base_url == "http://example.test:8080"


async def test_apply_writes_only_changed_fields(config: Config, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    console = FakeConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_args, **_kwargs: console)
    engine = SyncEngine(config)
    engine.desired = {
        1: {"name": "Kick", "color": "#e53935"},
        2: {"name": "Ch 2", "color": "#42a45c"},
    }
    assert await engine.apply() == ""
    assert ("param", "ch.0.cfg.name", "Kick") in console.writes
    assert ("param", "ch.0.cfg.color", 1) in console.writes
    assert (tmp_path / "stagewire-sync-snapshot.json").exists()


async def test_48v_is_only_written_when_opted_in(config: Config, monkeypatch, tmp_path: Path) -> None:
    from dataclasses import replace

    monkeypatch.chdir(tmp_path)
    console = FakeConsole()
    monkeypatch.setattr(
        "stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console
    )
    enabled = replace(config, sync_48v=True, sync_dca=False, sync_patch=False)
    engine = SyncEngine(enabled)
    engine.desired = {1: {"name": "", "color": "", "phantom_power": True, "dca": [], "patch": ""}}
    await engine.apply()
    assert any(write[1] == "ch.0.headamp.%2B48v" and write[2] is True for write in console.writes)


async def test_clear_stale_removes_only_unowned_names(config: Config) -> None:
    class NamedConsole(FakeConsole):
        def __init__(self) -> None:
            super().__init__()
            self.names = {0: "Input 1", 46: "Stale FX", 63: "Stale Send"}

        async def get_value(self, path):
            index = int(path.split(".")[1])
            return self.names.get(index, "")

        async def set_value(self, path, value, value_format):
            index = int(path.split(".")[1])
            self.names[index] = value
            await super().set_value(path, value, value_format)

    console = NamedConsole()
    engine = SyncEngine(config)
    engine.desired = {1: {"name": "Kick", "color": ""}}
    cleared = await engine.clear_stale(console)
    assert cleared == 2
    assert console.names[0] == "Input 1"
    assert console.names[46] == "" and console.names[63] == ""


def test_routing_fallback_uses_console_naming(config: Config) -> None:
    engine = SyncEngine(config)
    routing = {"dsnake01": 1, "lcl41": 49}
    assert engine._route_id(FakeConsole(), routing, {"patch": "xlr3", "patch_label": "In 1"}) == 1
    local = replace(config, routing_prefix="Local")
    assert (
        SyncEngine(local)._route_id(
            FakeConsole(), routing, {"patch": "xlr3", "patch_label": "In 1"}
        )
        == 49
    )


async def test_bus_and_dca_names_are_written(config: Config, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    console = FakeConsole()
    monkeypatch.setattr(
        "stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console
    )
    engine = SyncEngine(config)
    engine.buses = [{"position": 0, "name": "Aux 1", "role": "aux", "color": "#e53935"}]
    engine.dcas = [{"index": 1, "name": "Drums", "color": "#039be5"}]
    await engine.apply()
    paths = [write[1] for write in console.writes]
    assert "ch.44.cfg.name" in paths
    assert "ch.44.cfg.color" in paths
    assert "ch.76.cfg.name" in paths
    assert "ch.76.cfg.color" in paths


async def test_extra_buses_do_not_spill_into_fx_or_main(config: Config, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    console = FakeConsole()
    monkeypatch.setattr(
        "stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console
    )
    engine = SyncEngine(config)
    engine.buses = [
        {"position": i, "name": f"Bus {i + 1}", "role": None, "mode": "mono", "color": ""}
        for i in range(20)
    ]
    await engine.apply()
    name_paths = [write[1] for write in console.writes if write[1].endswith("cfg.name")]
    assert len(name_paths) == 4
    assert all(path.startswith("ch.5") for path in name_paths)
    assert not any(path.startswith("ch.63") or path.startswith("ch.74") for path in name_paths)


async def test_dry_run_never_writes(config: Config, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    console = FakeConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_args, **_kwargs: console)
    engine = SyncEngine(config, dry_run=True)
    engine.desired = {1: {"name": "Kick", "color": "#e53935"}}
    await engine.apply()
    assert console.writes == []


async def test_set_uses_mixing_station_object_body() -> None:
    seen: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://console.test"
    ) as client:
        console = MixingStationClient("http://console.test", client)
        await console.set_name(0, "Kick")
        await console.set_color(0, 1)

    assert seen[0] == (
        "/console/data/set/ch.0.cfg.name/val",
        {"format": "string", "value": "Kick"},
    )
    assert seen[1] == (
        "/console/data/set/ch.0.cfg.color/val",
        {"format": "int", "value": 1},
    )


async def test_password_logs_in_and_sends_raw_authorization_token() -> None:
    logins: list[dict] = []
    headers: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/login":
            logins.append(json.loads(request.content))
            return httpx.Response(200, json={"roles": ["write"], "token": "tok123"})
        headers.append(request.headers.get("authorization"))
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://console.test"
    ) as client:
        console = MixingStationClient(
            "http://console.test", client, password="secret", user="admin"
        )
        await console.check()
        await console.set_name(0, "Kick")
        await console.set_color(0, 1)

    assert logins == [{"user": "admin", "password": "secret"}]
    assert headers == ["tok123", "tok123", "tok123"]


async def test_console_model_is_read_from_mixing_station() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/app/mixers/current"
        return httpx.Response(
            200,
            json={"currentModel": "GLD", "manufacturer": "Allen&Heath", "name": "GLD"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://console.test"
    ) as client:
        console = MixingStationClient("http://console.test", client)
        info = await console.console_info()
    assert info["currentModel"] == "GLD"
    assert info["manufacturer"] == "Allen&Heath"


async def test_failed_login_is_actionable() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"errorMsg": "Access Denied"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://console.test"
    ) as client:
        console = MixingStationClient("http://console.test", client, password="wrong")
        with pytest.raises(PermissionError, match="login failed"):
            await console.set_name(0, "Kick")


async def test_access_denied_is_actionable() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"errorMsg": "Access Denied"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://console.test"
    ) as client:
        console = MixingStationClient("http://console.test", client)
        with pytest.raises(PermissionError, match="Global Settings"):
            await console.set_name(0, "Kick")


def test_colour_float_from_console_matches_scene_int() -> None:
    assert SyncEngine._same_color(2.0, 2)
    assert SyncEngine._same_color("1", 1)
    assert not SyncEngine._same_color(3.0, 4)


async def test_stagewire_settings_are_saved_and_acked(monkeypatch, tmp_path: Path) -> None:
    from stagewire_link.settings_ui import load_settings, save_settings

    monkeypatch.chdir(tmp_path)
    save_settings(
        {
            "stagewire_ws_url": "ws://stagewire.test/ws",
            "utility_token": "token",
            "ms_base_url": "http://old:8080",
            "ms_api_password": "local-secret",
        }
    )
    config = Config.load()

    class FakeSocket:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send(self, text: str) -> None:
            self.sent.append(text)

    socket = FakeSocket()
    engine = SyncEngine(config)
    await engine._handle(
        socket,
        {
            "type": "sync.settings",
            "payload": {
                "revision": 7,
                "settings": {
                    "ms_base_url": "http://new:8080",
                    "scan_interval": 5,
                    "ms_api_password": "pushed-secret",
                    "utility_name": "FOH laptop",
                },
            },
        },
    )
    saved = load_settings()
    assert saved["ms_base_url"] == "http://new:8080"
    assert saved["scan_interval"] == 5
    assert saved["ms_api_password"] == "pushed-secret"
    assert engine.config.ms_base_url == "http://new:8080"
    ack = json.loads(socket.sent[0])
    assert ack["type"] == "sync.settings.ack" and ack["payload"]["revision"] == 7
    from stagewire_link import status

    assert status.snapshot()["utility_name"] == "FOH laptop"


async def test_assignment_event_pushes_status(config: Config, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    console = FakeConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_args, **_kwargs: console)

    class FakeSocket:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send(self, text: str) -> None:
            self.sent.append(text)

    socket = FakeSocket()
    engine = SyncEngine(config)
    await engine._handle(
        socket,
        {
            "type": "sync.assignment",
            "payload": {
                "assignment_id": "assignment-1",
                "snapshot": {
                    "revision": 42,
                    "channels": [{"channel_number": 1, "name": "Kick", "color": "#e53935"}],
                },
            },
        },
    )
    assert ("param", "ch.0.cfg.name", "Kick") in console.writes
    assert ("param", "ch.0.cfg.color", 1) in console.writes
    status = json.loads(socket.sent[0])
    assert status["type"] == "sync.status"
    assert status["payload"]["applied_revision"] == 42


async def test_the_audio_apply_never_hands_the_console_to_the_video_plugin(
    config: Config, monkeypatch, tmp_path: Path
) -> None:
    """Regression: with the video plugin enabled the audio pass ran it against the Mixing Station
    client and reported "video labels: 'MixingStationClient' object has no attribute 'labels'",
    even when no video device was set up."""
    from dataclasses import replace

    monkeypatch.chdir(tmp_path)
    console = FakeConsole()  # has no .labels(): exactly what a video plugin must never be given
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine = SyncEngine(replace(config, plugins=["mixing_station", "video", "ontime"]))
    engine.desired = {1: {"name": "Kick", "color": ""}}
    # a video snapshot that carries labels would make the plugin call client.labels()
    engine.video_snapshot = {"devices": [{"labels": {"input1": "Cam 1"}}]}
    assert await engine.apply() == ""  # no "video labels" error
    assert ("param", "ch.0.cfg.name", "Kick") in console.writes  # audio still applied


async def test_no_console_selected_in_mixing_station_is_not_an_error() -> None:
    """Regression: an empty 200 body from /app/mixers/current crashed with "'str' has no .get"."""
    import httpx

    from stagewire_link.ms_client import MixingStationClient

    for response in (httpx.Response(200, content=b""), httpx.Response(200, json="")):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r, response=response: response),
            base_url="http://console.test",
        ) as client:
            console = MixingStationClient("http://console.test", client)
            assert await console.console_info() == {}

def test_connection_errors_get_an_actionable_reason():
    """The retry loop used to log only "disconnected"; nobody could tell a bad token from bad TLS."""
    import socket
    import ssl
    from types import SimpleNamespace

    from stagewire_link.engine import describe_connection_error as describe

    cert = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] unable to get issuer")
    cert.verify_message = "unable to get local issuer certificate"
    assert "certificate not trusted" in describe(cert)
    assert "cannot resolve" in describe(socket.gaierror(8, "nodename nor servname"))
    assert "refused" in describe(ConnectionRefusedError())
    rejected = Exception("bad")
    rejected.response = SimpleNamespace(status_code=403)
    assert "rejected the token" in describe(rejected)
    missing = Exception("bad")
    missing.response = SimpleNamespace(status_code=404)
    assert "sync-utilities" in describe(missing)
    assert describe(RuntimeError("boom")) == "RuntimeError: boom"


def test_wss_gets_a_certifi_context_and_ws_none():
    from stagewire_link.engine import ssl_context_for

    assert ssl_context_for("ws://localhost:8010/x") is None
    assert ssl_context_for("wss://stagewire.example/x").verify_mode.name == "CERT_REQUIRED"


async def test_a_failed_connection_is_recorded_in_the_status(monkeypatch):
    """A refused/failed connect must show in the shared status (tray + settings page), not just a log."""
    import asyncio

    from stagewire_link import engine, status
    from stagewire_link.config import Config

    class Boom:
        async def __aenter__(self):
            raise ConnectionRefusedError()

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(engine.websockets, "connect", lambda *a, **k: Boom())
    status.update(stagewire="connected", last_error="")
    sync = engine.SyncEngine(
        Config(stagewire_ws_url="ws://127.0.0.1:1/x", utility_token="t", ms_base_url="http://x"),
    )
    task = asyncio.create_task(sync._run_socket())
    await asyncio.sleep(0.2)
    task.cancel()
    snap = status.snapshot()
    assert snap["stagewire"] == "disconnected" and "refused" in snap["last_error"]


async def test_sync_restart_calls_the_restart_hook_and_is_ignored_without_one(monkeypatch) -> None:
    import asyncio

    from stagewire_link.config import Config
    from stagewire_link.engine import SyncEngine

    config = Config(stagewire_ws_url="ws://x/y", utility_token="t", ms_base_url="http://x")
    calls = []
    engine = SyncEngine(config, on_restart=lambda: calls.append(1))
    assert await engine._handle(None, {"type": "sync.restart"}) is False  # keeps the loop alive
    await asyncio.sleep(0.5)  # the hook is deferred a moment so the socket can close first
    assert calls == [1]
    assert await SyncEngine(config)._handle(None, {"type": "sync.restart"}) is False



async def test_sync_ready_says_when_a_newer_link_is_out(config: Config) -> None:
    """Stagewire's sync.ready names its newest protocol; Link shows an update notice when older."""
    from stagewire_link import status
    from stagewire_link.engine import DEFAULT_DOWNLOAD_URL, LINK_PROTOCOL, update_notice

    newer = update_notice(
        {"latest_protocol": LINK_PROTOCOL + 1, "download_url": "https://x.test/dl"}
    )
    assert newer == {
        "update_available": True,
        "latest_protocol": LINK_PROTOCOL + 1,
        "download_url": "https://x.test/dl",
    }
    assert update_notice({"latest_protocol": LINK_PROTOCOL})["update_available"] is False
    # An older Stagewire sends nothing: no notice. A non-http link is replaced by the default page.
    assert update_notice({})["update_available"] is False
    assert update_notice({"latest_protocol": True})["update_available"] is False
    odd = update_notice(
        {"latest_protocol": LINK_PROTOCOL + 1, "download_url": "javascript:alert(1)"}
    )
    assert odd["download_url"] == DEFAULT_DOWNLOAD_URL

    engine = SyncEngine(config)
    status.update(update_available=False, latest_protocol=0, download_url="")
    try:
        ready = {"type": "sync.ready", "payload": {"latest_protocol": LINK_PROTOCOL + 2}}
        await engine._handle(None, ready)
        current = status.snapshot()
        assert current["update_available"] is True
        assert current["download_url"] == DEFAULT_DOWNLOAD_URL
    finally:
        status.update(update_available=False, latest_protocol=0, download_url="")
