from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine
from stagewire_link.settings_ui import (
    REPORTED_SETTINGS,
    reported_settings,
    save_settings,
)

SECRETS = {
    "utility_token",
    "ms_api_password",
    "video_token",
    "freeshow_api_key",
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
