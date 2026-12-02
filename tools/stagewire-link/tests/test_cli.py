"""A bare launch (double-clicking the macOS .app) must pick a sensible command."""

from stagewire_link import cli


def test_bare_launch_opens_settings_until_a_token_is_saved(monkeypatch, tmp_path):
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.delenv("STAGEWIRE_UTILITY_TOKEN", raising=False)
    assert cli.default_command() == "settings"


def test_bare_launch_runs_once_a_token_exists(monkeypatch, tmp_path):
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("STAGEWIRE_UTILITY_TOKEN", "abc")
    assert cli.default_command() == "run"


def test_app_bundle_detection_needs_a_frozen_app_path(monkeypatch):
    monkeypatch.setattr(cli.sys, "frozen", True, raising=False)
    monkeypatch.setattr(cli.sys, "executable", "/Applications/stagewire-link.app/Contents/MacOS/stagewire-link")
    assert cli.in_app_bundle()
    monkeypatch.setattr(cli.sys, "executable", "/usr/bin/python3")
    assert not cli.in_app_bundle()
