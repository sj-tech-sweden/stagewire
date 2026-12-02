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


def test_windows_exe_keeps_a_settings_file_next_to_it_else_uses_appdata(monkeypatch, tmp_path):
    monkeypatch.setattr(cli.sys, "frozen", True, raising=False)
    monkeypatch.setattr(cli.sys, "platform", "win32")
    monkeypatch.setattr(cli.sys, "executable", r"C:\\Users\\x\\Downloads\\stagewire-link.exe")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.chdir(tmp_path)
    assert cli.app_data_dir() == tmp_path / "roaming" / "Stagewire Link"
    (tmp_path / "stagewire-sync-settings.json").write_text("{}")
    assert cli.app_data_dir() is None  # existing install: do not lose its configuration


def test_unfrozen_runs_keep_the_working_directory(monkeypatch):
    monkeypatch.setattr(cli.sys, "frozen", False, raising=False)
    assert cli.app_data_dir() is None


def test_serve_opens_the_resolved_port_not_none(monkeypatch):
    """Regression: serve() opened http://127.0.0.1:None/ when no port was passed."""
    from stagewire_link import settings_ui

    opened = []
    monkeypatch.setenv("STAGEWIRE_SETTINGS_PORT", "8799")
    monkeypatch.setattr(settings_ui, "open_settings_page", opened.append)

    class FakeServer:
        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            pass

    monkeypatch.setattr(settings_ui, "build_server", lambda port=None: FakeServer())
    settings_ui.serve()
    assert opened == ["http://127.0.0.1:8799/"]


def test_serve_with_the_port_taken_opens_the_existing_page_instead_of_crashing(monkeypatch):
    from stagewire_link import settings_ui

    opened = []
    monkeypatch.setenv("STAGEWIRE_SETTINGS_PORT", "8799")
    monkeypatch.setattr(settings_ui, "open_settings_page", opened.append)

    def taken(port=None):
        raise OSError(48, "Address already in use")

    monkeypatch.setattr(settings_ui, "build_server", taken)
    settings_ui.serve()
    assert opened == ["http://127.0.0.1:8799/"]
