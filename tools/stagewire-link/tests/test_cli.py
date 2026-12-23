"""A bare launch (double-clicking the macOS .app) must pick a sensible command."""

import re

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


def _server(on_restart=None):
    import threading
    import urllib.request

    from stagewire_link import settings_ui

    server = settings_ui.build_server(port=0, on_restart=on_restart)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    return server, base, urllib.request


def test_restart_button_and_route_exist_only_when_link_is_running(monkeypatch, tmp_path):
    import urllib.error

    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "s.json"))
    called = []
    server, base, request = _server(on_restart=lambda: called.append(1))
    try:
        page = request.urlopen(base + "/").read().decode()
        assert "Restart Link" in page
        token = re.search(r'name="form_token" value="([^"]+)"', page).group(1)
        reply = request.urlopen(
            request.Request(base + "/restart", data=f"form_token={token}".encode(), method="POST")
        )
        body = reply.read().decode()
        assert "Restarting" in body
        # the page must know which process it is leaving, or it cannot tell the new copy apart
        import json
        import os

        assert f"const oldPid = {os.getpid()};" in body
        status = json.loads(request.urlopen(base + "/status").read())
        assert status["pid"] == os.getpid()
        import time

        time.sleep(0.8)  # the restart fires after the response, on a short timer
        assert called == [1]
    finally:
        server.shutdown()
    server, base, request = _server(on_restart=None)
    try:
        page = request.urlopen(base + "/").read().decode()
        assert "Restart Link" not in page
        token = re.search(r'name="form_token" value="([^"]+)"', page).group(1)
        try:
            request.urlopen(
                request.Request(base + "/restart", data=f"form_token={token}".encode(), method="POST")
            )
            raise AssertionError("expected 404")
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
    finally:
        server.shutdown()


def test_restart_starts_a_detached_child_with_the_same_arguments_then_exits(monkeypatch):
    started = {}
    monkeypatch.setattr(cli.sys, "frozen", True, raising=False)
    monkeypatch.setattr(cli.sys, "executable", "/App/stagewire-link")
    monkeypatch.setattr(cli.sys, "argv", ["stagewire-link", "run", "--dry-run"])
    import subprocess

    monkeypatch.setattr(
        subprocess, "Popen", lambda cmd, **kw: started.update(cmd=cmd, **kw)
    )
    monkeypatch.setattr(cli.os, "_exit", lambda code: started.update(exit=code))
    cli.restart_link()
    assert started["cmd"] == ["/App/stagewire-link", "run", "--dry-run"]
    assert started["start_new_session"] and started["env"]["STAGEWIRE_RESTARTING"] == "1"
    assert started["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"  # own one-file extraction
    assert started["exit"] == 0


def test_mixing_station_url_falls_back_and_gets_a_scheme(monkeypatch, tmp_path):
    """Regression: an empty ms_base_url (pushed by Stagewire) broke every request."""
    from stagewire_link.config import Config

    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "s.json"))
    monkeypatch.setenv("STAGEWIRE_WS_URL", "wss://stagewire.example/x")
    monkeypatch.setenv("STAGEWIRE_UTILITY_TOKEN", "t")
    for value, expected in (
        ("", "http://127.0.0.1:8080"),
        ("  ", "http://127.0.0.1:8080"),
        ("192.168.1.5:8080/", "http://192.168.1.5:8080"),
        ("https://mixer.local:9000", "https://mixer.local:9000"),
    ):
        monkeypatch.setenv("MS_BASE_URL", value)
        if not value.strip():
            # empty env vars are ignored by Config.load; put the empty value in the settings file
            monkeypatch.delenv("MS_BASE_URL")
            (tmp_path / "s.json").write_text('{"ms_base_url": "%s"}' % value)
        assert Config.load().ms_base_url == expected
