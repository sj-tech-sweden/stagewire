"""Video (hyperdeck-tools) integration tests.

All HTTP is served by httpx.MockTransport: no test ever opens a network socket.
"""

import asyncio
import json
import logging
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine
from stagewire_link.plugins import get_plugin
from stagewire_link.plugins.base import PluginContext
from stagewire_link.plugins.video import VideoPlugin
from stagewire_link.video_client import VideoClient, VideoClientError

BASE = "http://hyperdeck.test"
TOKEN = "local-token"
PREFIX = "/api/integration/stagewire"
DEVICE_ID = "11111111-1111-1111-1111-111111111111"
SWITCHER_ID = "22222222-2222-2222-2222-222222222222"


@pytest.fixture
def config() -> Config:
    return Config("ws://localhost/api/v1/ws/sync-utilities", "token", video_poll_seconds=3600)


def _snapshot(secret: str = "KEY-ONE", labels: dict | None = None) -> dict:
    return {
        "job_id": "job-1",
        "assignment_id": "assignment-1",
        "revision": 42,
        "devices": [
            {
                "device_id": DEVICE_ID,
                "name": "Deck 1",
                "kind": "hyperdeck",
                "identifier": "ser123",
                "config": {"role": "encoder", "system_standard": "1080p50", "per_input_scalers": False},
                "streaming": [
                    {
                        "slot": "primary",
                        "platform": "YouTube",
                        "protocol": "rtmp",
                        "primary_url": "rtmp://ingest.example/live",
                        "backup_url": "rtmp://backup.example/live",
                        "bitrate_kbps": 6000,
                        "quality": "High",
                        "active": True,
                        "secret": secret,
                    }
                ],
                "labels": labels if labels is not None else {"mv/1/0": "Cam 1"},
            },
            {
                "device_id": SWITCHER_ID,
                "name": "Switcher",
                "kind": "switcher",
                "identifier": "switcher-ip",
                "config": {"role": "switcher"},
                "streaming": [],
                "labels": {},
            },
        ],
    }


def _redacted_profile(**overrides) -> dict:
    profile = {
        "slot": 0,
        "name": "slot_0",
        "platform": "",
        "protocol": "rtmp",
        "primary_url": "",
        "backup_url": "",
        "quality": "",
        "video_mode": "",
        "bitrate": None,
        "active_slot": "primary",
        "secrets": {
            "primary_key": False,
            "backup_key": False,
            "srt_passphrase": False,
            "srt_backup_passphrase": False,
        },
    }
    profile.update(overrides)
    return profile


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)

    def events(self) -> list[tuple[str, dict]]:
        return [(item["type"], item["payload"]) for item in (json.loads(s) for s in self.sent)]


async def test_client_uses_bearer_auth_and_all_endpoints() -> None:
    requests: list[tuple[str, str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(
            (request.method, request.url.path, request.headers.get("authorization"))
        )
        if request.method == "GET" and request.url.path.endswith("/sync/labels"):
            # Older hyperdeck-tools builds have no GET /sync/labels.
            return httpx.Response(404, json={"detail": "Not Found"})
        return httpx.Response(200, json={"devices": [], "profiles": [], "labels": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with VideoClient(BASE, TOKEN, http) as client:
            assert await client.discovery() == []
            assert await client.state() == []
            assert await client.streaming_profiles() == []
            await client.put_streaming_profile(0, {"name": "new"})
            await client.sync_labels([{"source": "mv/1/0", "label": "Cam 1", "multiview": None}])
            assert await client.labels() == []  # 404 is a clean "no labels yet"

    assert [item[0] for item in requests] == ["GET", "GET", "GET", "PUT", "POST", "GET"]
    assert [item[1] for item in requests] == [
        f"{PREFIX}/discovery",
        f"{PREFIX}/state",
        f"{PREFIX}/streaming-profiles",
        f"{PREFIX}/streaming-profiles/0",
        f"{PREFIX}/sync/labels",
        f"{PREFIX}/sync/labels",
    ]
    assert {item[2] for item in requests} == {f"Bearer {TOKEN}"}


async def test_client_reports_http_errors_without_echoing_secrets() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"echo: {TOKEN} and KEY-ONE")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with VideoClient(BASE, TOKEN, http) as client:
            with pytest.raises(VideoClientError) as error:
                await client.put_streaming_profile(0, {"primary_key": "KEY-ONE"})
            assert "HTTP 500" in str(error.value)
            assert TOKEN not in str(error.value)
            assert "KEY-ONE" not in str(error.value)
            with pytest.raises(ValueError, match="non-negative integer"):
                await client.put_streaming_profile(-1, {})


async def test_apply_maps_slots_and_never_replays_an_unchanged_key(caplog) -> None:
    caplog.set_level(logging.DEBUG, logger="stagewire_link.plugins.video")
    # Start with no profiles: the first apply creates slot 0, the next ones see
    # its redacted GET representation (exactly like the real integration API).
    state = {"profiles": [], "labels": [], "labels_available": False}
    puts: list[dict] = []
    posts: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/streaming-profiles"):
            return httpx.Response(200, json={"profiles": state["profiles"]})
        if request.method == "GET" and path.endswith("/sync/labels"):
            if not state["labels_available"]:
                return httpx.Response(404, json={"detail": "Not Found"})
            return httpx.Response(200, json={"labels": state["labels"]})
        if request.method == "PUT":
            body = json.loads(request.content)
            puts.append(body)
            slot = int(request.url.path.rsplit("/", 1)[1])
            current = state["profiles"][slot] if slot < len(state["profiles"]) else _redacted_profile(slot=slot)
            updated = dict(current)
            updated.update({key: value for key, value in body.items() if key != "name"})
            # Secrets are booleans in a GET response; a write flips the flag.
            secrets = dict(updated["secrets"])
            for key in ("primary_key", "backup_key", "srt_passphrase", "srt_backup_passphrase"):
                if key in body and body[key]:
                    secrets[key] = True
            updated["secrets"] = secrets
            updated["name"] = body.get("name", updated["name"])
            if slot >= len(state["profiles"]):
                state["profiles"].append(updated)
            else:
                state["profiles"][slot] = updated
            return httpx.Response(200, json={"status": "ok", "profile": updated})
        if request.method == "POST":
            body = json.loads(request.content)
            posts.append(body)
            state["labels"] = body["labels"]
            state["labels_available"] = True
            return httpx.Response(200, json={"status": "ok", "count": len(body["labels"])})
        return httpx.Response(200, json={})

    plugin = get_plugin("video")
    assert isinstance(plugin, VideoPlugin)
    assert plugin.capabilities and "streaming" in plugin.capabilities

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with VideoClient(BASE, TOKEN, http) as client:
            applied: dict[int, str] = {}
            errors: list[str] = []
            snapshot = _snapshot()

            await plugin.apply_snapshot(client, snapshot, applied, errors)
            assert errors == []
            assert len(puts) == 1
            first = puts[0]
            assert first["name"] == "Stagewire primary"  # from string slot, not index
            assert first["platform"] == "YouTube"
            assert first["quality"] == "High"
            assert first["primary_url"] == "rtmp://ingest.example/live"
            assert first["bitrate"] == 6000
            assert first["primary_key"] == "KEY-ONE"
            assert first["backup_key"] == "KEY-ONE"
            # Stagewire-only fields and the raw secret field are never sent.
            assert "secret" not in first and "active" not in first
            assert len(posts) == 1
            assert posts[0]["labels"] == [
                {"source": "mv/1/0", "label": "Cam 1", "multiview": {"id": "1", "window": 0}}
            ]
            assert list(applied) == [0]

            # Replaying the same snapshot after a reconnect writes nothing.
            await plugin.apply_snapshot(client, snapshot, applied, errors)
            assert errors == [] and len(puts) == 1 and len(posts) == 1

            # A rotated key is sent; unchanged non-secret fields are not.
            await plugin.apply_snapshot(client, _snapshot(secret="KEY-TWO"), applied, errors)
            assert errors == []
            assert len(puts) == 2
            assert puts[1] == {"primary_key": "KEY-TWO", "backup_key": "KEY-TWO"}
            assert applied[0] != _fingerprint("KEY-ONE")
            assert len(posts) == 1  # labels unchanged

    bodies = json.dumps([puts, posts])
    assert "KEY-ONE" in bodies and "KEY-TWO" in bodies
    assert "KEY-ONE" not in caplog.text and "KEY-TWO" not in caplog.text


def _fingerprint(secret: str) -> str:
    import hashlib

    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _telemetry_handler(labels_status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/discovery"):
            return httpx.Response(
                200,
                json={
                    "devices": [
                        {
                            "id": "hyperdeck:ser123",
                            "type": "hyperdeck",
                            "ip": "10.0.0.5",
                            "identifiers": {"ip": "10.0.0.5", "serial": "ser123"},
                            "model": "HyperDeck Studio",
                            "last_seen": "2026-01-01T00:00:00Z",
                        }
                    ]
                },
            )
        if path.endswith("/state"):
            return httpx.Response(
                200,
                json={
                    "devices": [
                        {
                            "id": "hyperdeck:ser123",
                            "type": "hyperdeck",
                            "ip": "10.0.0.5",
                            "name": "Deck 1",
                            "connected": True,
                            "transport_state": "play",
                            "remaining_recording_seconds": 42,
                            "stream_status": "Live",
                            "bitrate": "6000",
                            "dropped_frames": 3,
                        }
                    ]
                },
            )
        if path.endswith("/streaming-profiles"):
            return httpx.Response(
                200,
                json={
                    "profiles": [
                        {
                            **_redacted_profile(
                                platform="YouTube",
                                primary_url="rtmp://ingest.example/live",
                                quality="High",
                                bitrate=6000,
                            )
                        }
                    ]
                },
            )
        if path.endswith("/sync/labels"):
            if labels_status == 404:
                return httpx.Response(404, json={"detail": "Not Found"})
            return httpx.Response(
                200,
                json={"labels": [{"source": "mv/1/0", "label": "Cam 1", "multiview": {"id": "1"}}]},
            )
        return httpx.Response(200, json={})

    return httpx.MockTransport(handler)


def _assert_secret_free(value) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            assert key.casefold() not in {"secret", "key", "password", "passphrase"}
            _assert_secret_free(item)
    elif isinstance(value, list):
        for item in value:
            _assert_secret_free(item)


@pytest.mark.parametrize("labels_status", [200, 404])
async def test_telemetry_shape_maps_slots_back_and_avoids_duplicates(labels_status) -> None:
    plugin = get_plugin("video")
    async with httpx.AsyncClient(transport=_telemetry_handler(labels_status)) as http:
        async with VideoClient(BASE, TOKEN, http) as client:
            errors: list[str] = []
            devices = await plugin.collect_telemetry(client, _snapshot(), errors)

    assert errors == []
    encoder = next(item for item in devices if item["device_id"] == DEVICE_ID)
    other = next(item for item in devices if item["device_id"] == SWITCHER_ID)
    assert encoder["identifier"] == "ser123"
    assert encoder["transport"] == "play"
    assert encoder["stream_status"] == "Live"
    assert encoder["bitrate_kbps"] == 6000
    assert encoder["dropped_frames"] == 3
    assert encoder["remaining_seconds"] == 42
    assert encoder["observed_at"].endswith("Z")
    assert len(encoder["streaming"]) == 1
    # The original string slot must come back or Stagewire sees a false change.
    assert encoder["streaming"][0]["slot"] == "primary"
    assert encoder["streaming"][0]["bitrate_kbps"] == 6000
    assert encoder["labels"] == ({"mv/1/0": "Cam 1"} if labels_status == 200 else {})
    assert other["streaming"] == [] and other["labels"] == {}
    assert sum(len(item["streaming"]) for item in devices) == 1
    _assert_secret_free(devices)


class FakeVideoClient:
    """Engine-level stand-in: records calls without touching the network."""

    instances: list["FakeVideoClient"] = []

    def __init__(self, base_url: str, token: str) -> None:
        self.base_url = base_url
        self.token = token
        self.puts: list[tuple[int, dict]] = []
        self.labels_posts: list[list[dict]] = []
        self.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        return None

    async def streaming_profiles(self) -> list[dict]:
        return [_redacted_profile()]

    async def put_streaming_profile(self, slot: int, body: dict) -> dict:
        self.puts.append((slot, body))
        return {}

    async def labels(self) -> list[dict]:
        return []

    async def sync_labels(self, labels: list[dict]) -> dict:
        self.labels_posts.append(labels)
        return {}

    async def discovery(self) -> list[dict]:
        return []

    async def state(self) -> list[dict]:
        return []


async def test_engine_assigns_applies_and_unassigns_video(
    config: Config, monkeypatch, tmp_path: Path
) -> None:
    from stagewire_link import status

    monkeypatch.chdir(tmp_path)
    FakeVideoClient.instances = []
    monkeypatch.setattr("stagewire_link.engine.VideoClient", FakeVideoClient)
    engine = SyncEngine(replace(config, video_base_url=BASE, video_token=TOKEN))
    socket = FakeSocket()

    await engine._handle(
        socket,
        {
            "type": "video.assignment",
            "payload": {
                "assignment_id": "assignment-1",
                "job_id": "job-1",
                "snapshot": _snapshot(),
            },
        },
    )
    assert engine.video_assignment_id == "assignment-1"
    assert engine.video_revision == 42
    assert engine.video_snapshot["devices"][0]["identifier"] == "ser123"
    assert engine.video_applied_keys and list(engine.video_applied_keys) == [0]
    assert engine._video_poll is not None and not engine._video_poll.done()
    assert status.snapshot()["video"] == "connected"
    status_event = socket.events()[0]
    assert status_event[0] == "video.status"
    assert status_event[1]["assignment_id"] == "assignment-1"
    assert status_event[1]["applied_revision"] == 42
    assert status_event[1]["last_error"] == ""
    client = FakeVideoClient.instances[0]
    assert client.puts[0][0] == 0  # string slot "primary" -> positional int
    assert client.puts[0][1]["primary_key"] == "KEY-ONE"
    assert client.labels_posts and client.labels_posts[0][0]["source"] == "mv/1/0"

    await engine._handle(
        socket,
        {"type": "video.unassign", "payload": {"assignment_id": "assignment-1"}},
    )
    await asyncio.sleep(0)  # let the cancelled poll task finish unwinding
    assert engine._video_poll is None
    assert engine.video_assignment_id is None
    assert engine.video_snapshot == {}
    assert engine.video_applied_keys == {}
    assert status.snapshot()["video"] == "unknown"
    assert len(socket.events()) == 1  # unassign sends no status


async def test_video_telemetry_poll_sends_on_the_socket(
    config: Config, monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    FakeVideoClient.instances = []
    monkeypatch.setattr("stagewire_link.engine.VideoClient", FakeVideoClient)
    engine = SyncEngine(
        replace(config, video_base_url=BASE, video_token=TOKEN, video_poll_seconds=1)
    )
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "video.assignment",
            "payload": {"assignment_id": "assignment-1", "snapshot": _snapshot()},
        },
    )
    await asyncio.sleep(1.1)
    telemetry = [event for event in socket.events() if event[0] == "video.telemetry"]
    assert telemetry
    payload = telemetry[0][1]
    assert payload["assignment_id"] == "assignment-1"
    assert payload["revision"] == 42
    assert isinstance(payload["devices"], list)
    engine._cancel_video_poll()


async def test_clear_stale_is_a_noop_for_video(config: Config) -> None:
    plugin = get_plugin("video")
    assert await plugin.clear_stale(PluginContext(engine=SyncEngine(config), console=None)) == 0


def test_video_config_loads_from_settings_file_and_env(monkeypatch, tmp_path: Path) -> None:
    from stagewire_link.settings_ui import load_settings, save_settings

    monkeypatch.chdir(tmp_path)
    save_settings(
        {
            "stagewire_ws_url": "ws://stagewire.test/ws",
            "utility_token": "token",
            "video_base_url": "http://hyperdeck.test:8008/",
            "video_token": "file-token",
            "video_poll_seconds": "15",
        }
    )
    loaded = Config.load()
    assert loaded.video_base_url == "http://hyperdeck.test:8008"
    assert loaded.video_token == "file-token"
    assert loaded.video_poll_seconds == 15

    monkeypatch.setenv("STAGEWIRE_WS_URL", "ws://env.test/ws")
    monkeypatch.setenv("STAGEWIRE_UTILITY_TOKEN", "env-utility-token")
    monkeypatch.setenv("VIDEO_BASE_URL", "http://env.test/")
    monkeypatch.setenv("VIDEO_TOKEN", "env-token")
    monkeypatch.setenv("VIDEO_POLL_SECONDS", "7")
    overridden = Config.load()
    assert overridden.video_base_url == "http://env.test"
    assert overridden.video_token == "env-token"
    assert overridden.video_poll_seconds == 7
    assert "video_token" in load_settings()

    from_env = Config.from_env()
    assert from_env.video_token == "env-token"
    assert from_env.video_poll_seconds == 7


async def test_sync_settings_applies_domain_video_values_but_keeps_poll_local(
    config: Config, monkeypatch, tmp_path: Path
) -> None:
    from stagewire_link.settings_ui import load_settings, save_settings

    monkeypatch.chdir(tmp_path)
    save_settings(
        {
            "stagewire_ws_url": "ws://stagewire.test/ws",
            "utility_token": "token",
            "video_base_url": "http://local.test",
            "video_token": "local-secret",
            "video_poll_seconds": 12,
        }
    )
    engine = SyncEngine(Config.load())
    socket = FakeSocket()
    await engine._handle(
        socket,
        {
            "type": "sync.settings",
            "payload": {
                "revision": 9,
                "settings": {
                    "video_base_url": "http://pushed.test",
                    "video_token": "pushed-secret",
                    "video_poll_seconds": 99,
                    "ms_base_url": "http://console.test:8080",
                },
            },
        },
    )
    saved = load_settings()
    assert saved["video_base_url"] == "http://pushed.test"
    assert saved["video_token"] == "pushed-secret"
    assert saved["video_poll_seconds"] == 12
    assert saved["ms_base_url"] == "http://console.test:8080"
    assert engine.config.video_token == "pushed-secret"


async def test_video_discover_round_trips_on_the_same_socket(
    config: Config, monkeypatch
) -> None:
    calls: list[dict] = []

    async def fake_discover(
        timeout: float = 4.0, network: str | None = None
    ) -> list[dict]:
        calls.append({"timeout": timeout, "network": network})
        return [
            {
                "identifier": "ser123",
                "ip": "10.0.0.5",
                "hostname": "switch.local",
                "model": "ATEM Mini Pro",
                "source": "udp_response",
            }
        ]

    monkeypatch.setattr("stagewire_link.engine.discover_atem", fake_discover)
    socket = FakeSocket()
    engine = SyncEngine(config)

    assert (
        await engine._handle(
            socket,
            {
                "type": "video.discover",
                "payload": {"request_id": "req-7", "kind": "atem"},
            },
        )
        is False
    )

    assert calls == [{"timeout": 4.0, "network": None}]
    assert socket.events() == [
        (
            "video.discover.result",
            {
                "request_id": "req-7",
                "kind": "atem",
                "devices": [
                    {
                        "identifier": "ser123",
                        "ip": "10.0.0.5",
                        "hostname": "switch.local",
                        "model": "ATEM Mini Pro",
                        "source": "udp_response",
                    }
                ],
            },
        )
    ]


@pytest.mark.parametrize(
    "kind,side_effect",
    [("hyperdeck", "unsupported"), ("atem", "boom")],
)
async def test_video_discover_always_answers_with_matching_request_id(
    config: Config, monkeypatch, kind: str, side_effect: str
) -> None:
    async def fake_discover(
        timeout: float = 4.0, network: str | None = None
    ) -> list[dict]:
        if side_effect == "boom":
            raise RuntimeError("discovery unavailable")
        raise AssertionError("unsupported kinds must not scan")

    monkeypatch.setattr("stagewire_link.engine.discover_atem", fake_discover)
    socket = FakeSocket()
    engine = SyncEngine(config)

    await engine._handle(
        socket,
        {"type": "video.discover", "payload": {"request_id": "req-9", "kind": kind}},
    )

    assert socket.events() == [
        ("video.discover.result", {"request_id": "req-9", "kind": kind, "devices": []})
    ]
