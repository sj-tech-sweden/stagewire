import json
import logging

from stagewire_link.config import Config, resolve_log_level
from stagewire_link.engine import SyncEngine


def test_defaults_to_info(monkeypatch) -> None:
    monkeypatch.delenv("STAGEWIRE_LOG_LEVEL", raising=False)
    assert resolve_log_level({}) == "INFO"
    assert resolve_log_level(None) == "INFO"


def test_saved_setting_is_used_when_no_env(monkeypatch) -> None:
    monkeypatch.delenv("STAGEWIRE_LOG_LEVEL", raising=False)
    assert resolve_log_level({"log_level": "debug"}) == "DEBUG"


def test_env_overrides_the_saved_setting(monkeypatch) -> None:
    monkeypatch.setenv("STAGEWIRE_LOG_LEVEL", "WARNING")
    assert resolve_log_level({"log_level": "DEBUG"}) == "WARNING"


def test_unknown_names_are_skipped_not_fatal(monkeypatch) -> None:
    monkeypatch.setenv("STAGEWIRE_LOG_LEVEL", "VERBOSE")
    assert resolve_log_level({"log_level": "bogus"}) == "INFO"
    monkeypatch.setenv("STAGEWIRE_LOG_LEVEL", "")
    assert resolve_log_level({"log_level": "ERROR"}) == "ERROR"


async def test_pushed_level_applies_and_an_unset_one_keeps_the_local_choice(
    monkeypatch, tmp_path
) -> None:
    from stagewire_link.settings_ui import load_settings, save_settings

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("STAGEWIRE_LOG_LEVEL", raising=False)
    save_settings(
        {
            "stagewire_ws_url": "ws://stagewire.test/ws",
            "utility_token": "token",
            "log_level": "DEBUG",
        }
    )

    class FakeSocket:
        def __init__(self) -> None:
            self.sent: list[dict] = []

        async def send(self, text: str) -> None:
            self.sent.append(json.loads(text))

    socket = FakeSocket()
    engine = SyncEngine(Config.load())

    async def push_settings(settings: dict) -> None:
        await engine._handle(
            socket,
            {"type": "sync.settings", "payload": {"revision": 1, "settings": settings}},
        )

    root = logging.getLogger()
    before = root.level
    try:
        await push_settings({"log_level": None})  # Stagewire: "not set"
        assert load_settings()["log_level"] == "DEBUG"
        assert root.level == logging.DEBUG

        await push_settings({"log_level": "WARNING"})
        assert load_settings()["log_level"] == "WARNING"
        assert root.level == logging.WARNING
        # the ack reports the level now running, so Stagewire's dialog shows it
        ack = socket.sent[-1]
        assert ack["type"] == "sync.settings.ack" and ack["payload"]["log_level"] == "WARNING"
    finally:
        root.setLevel(before)


def _config() -> Config:
    return Config(stagewire_ws_url="ws://stagewire.test/ws", utility_token="token")


def test_hello_reports_the_running_level(monkeypatch) -> None:
    monkeypatch.delenv("STAGEWIRE_LOG_LEVEL", raising=False)
    root = logging.getLogger()
    before = root.level
    try:
        root.setLevel(logging.DEBUG)
        assert SyncEngine(_config())._hello_payload("GLD")["capabilities"]["log_level"] == "DEBUG"
    finally:
        root.setLevel(before)


def test_hello_reports_whether_the_environment_locks_the_level(monkeypatch) -> None:
    monkeypatch.setenv("STAGEWIRE_LOG_LEVEL", "WARNING")
    root = logging.getLogger()
    before = root.level
    try:
        root.setLevel(logging.WARNING)
        caps = SyncEngine(_config())._hello_payload("GLD")["capabilities"]
        assert caps["log_level"] == "WARNING" and caps["log_level_locked"] is True
        monkeypatch.delenv("STAGEWIRE_LOG_LEVEL")
        assert SyncEngine(_config())._hello_payload("GLD")["capabilities"]["log_level_locked"] is False
    finally:
        root.setLevel(before)


def test_settings_page_keeps_the_saved_level_when_the_locked_dropdown_is_not_sent(
    monkeypatch, tmp_path
) -> None:
    import threading
    import urllib.parse
    import urllib.request

    from stagewire_link import settings_ui

    monkeypatch.delenv("STAGEWIRE_LOG_LEVEL", raising=False)
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "settings.json"))
    settings_ui.save_settings({"stagewire_ws_url": "ws://x", "utility_token": "t", "log_level": "DEBUG"})
    saved_calls: list[int] = []
    server = settings_ui.build_server(port=0, on_saved=lambda: saved_calls.append(1))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/settings"
    try:
        # the form as a browser sends it while the dropdown is disabled: no log_level field
        page = urllib.request.urlopen(url.replace("/settings", "/")).read().decode()
        token = page.split('name="form_token" value="', 1)[1].split('"', 1)[0]
        body = urllib.parse.urlencode(
            {"stagewire_ws_url": "ws://x", "utility_token": "t", "form_token": token}
        ).encode()
        urllib.request.urlopen(url, data=body).read()
    finally:
        server.shutdown()
    assert settings_ui.load_settings()["log_level"] == "DEBUG"
    assert saved_calls == [1]
