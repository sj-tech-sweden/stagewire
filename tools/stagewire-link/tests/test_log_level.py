from stagewire_link.config import resolve_log_level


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
    import logging

    from stagewire_link.config import Config
    from stagewire_link.engine import SyncEngine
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
        async def send(self, text: str) -> None:
            pass

    engine = SyncEngine(Config.load())

    async def push_settings(settings: dict) -> None:
        await engine._handle(
            FakeSocket(),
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
    finally:
        root.setLevel(before)
