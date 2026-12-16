from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine
from stagewire_link.settings_ui import (
    REPORTED_SETTINGS,
    load_settings,
    reported_settings,
    save_settings,
)

SECRETS = {
    "utility_token",
    "ms_api_password",
    "video_token",
    "stagewire_ws_url",
}


def test_reported_settings_are_the_saved_values_and_never_a_secret(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "settings.json"))
    save_settings(
        {
            "utility_token": "secret-token",
            "ms_api_password": "secret",
            "video_token": "video-secret",
            "sync_stereo": True,
            "routing_prefix": "Local",
            "ms_base_url": "http://mixer:8080",
        }
    )
    reported = reported_settings()
    assert reported["sync_stereo"] is True
    assert reported["routing_prefix"] == "Local"
    assert reported["ms_base_url"] == "http://mixer:8080"
    # a key never saved reports its default, not a missing value
    assert reported["sync_buses"] is True
    assert set(reported) == set(REPORTED_SETTINGS)
    assert not SECRETS & set(REPORTED_SETTINGS)


def test_hello_carries_the_reported_settings(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "settings.json"))
    save_settings({"sync_dca": True})
    config = Config(stagewire_ws_url="ws://stagewire.test/ws", utility_token="token")
    caps = SyncEngine(config)._hello_payload("GLD")["capabilities"]
    assert caps["settings"]["sync_dca"] is True
    assert not SECRETS & set(caps["settings"])


def test_an_older_settings_file_loses_the_freeshow_settings(monkeypatch, tmp_path) -> None:
    """#385 removed the FreeShow bridge: its keys (one an API key) and plugin are dropped on load,
    so the next save writes a file without them, and Config still loads."""
    path = tmp_path / "settings.json"
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(path))
    save_settings(
        {
            "stagewire_ws_url": "wss://stagewire.test/api/v1/ws/sync-utilities",
            "utility_token": "tok",
            "plugins": ["mixing_station", "freeshow", "shure"],
            "freeshow_api_key": "fs-secret",
            "freeshow_enabled": True,
            "freeshow_field_map": {"a": "b"},
        }
    )
    loaded = load_settings()
    assert not [key for key in loaded if key.startswith("freeshow")]
    assert loaded["plugins"] == ["mixing_station", "shure"]
    # the file itself is cleaned on load, without waiting for a save
    assert "fs-secret" not in path.read_text(encoding="utf-8")
    config = Config.load()
    assert config.plugins == ["mixing_station", "shure"]
    monkeypatch.setenv("PLUGINS", "mixing_station,freeshow")
    assert Config.load().plugins == ["mixing_station"]
    assert not hasattr(config, "freeshow_enabled")
