"""The local settings page must not take orders from other web sites (review 2026-12-23, S1).

Any page the operator opens can send requests to 127.0.0.1. Without these guards a page could post
a new Stagewire URL and token, press Restart and have Link obey another server.
"""

import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from stagewire_link import settings_ui


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "settings.json"))
    settings_ui.save_settings(
        {"stagewire_ws_url": "wss://stagewire.example/ws", "utility_token": "secret-token"}
    )
    restarted: list[int] = []
    srv = settings_ui.build_server(port=0, on_restart=lambda: restarted.append(1))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    yield base, restarted
    srv.shutdown()


def _get(base, path="/", headers=None):
    return urllib.request.urlopen(urllib.request.Request(base + path, headers=headers or {}))


def _post(base, path, fields, headers=None):
    data = urllib.parse.urlencode(fields).encode()
    return urllib.request.urlopen(
        urllib.request.Request(base + path, data=data, headers=headers or {}, method="POST")
    )


def _token(base):
    page = _get(base).read().decode()
    return page.split('name="form_token" value="', 1)[1].split('"', 1)[0]


def _status(call) -> int:
    try:
        return call().status
    except urllib.error.HTTPError as exc:
        return exc.code


def test_post_without_the_form_token_changes_nothing(server):
    base, restarted = server
    evil = {"stagewire_ws_url": "wss://attacker.example/ws", "utility_token": "x"}
    assert _status(lambda: _post(base, "/settings", evil)) == 403
    assert _status(lambda: _post(base, "/restart", {})) == 403
    assert settings_ui.load_settings()["stagewire_ws_url"] == "wss://stagewire.example/ws"
    assert restarted == []


def test_post_from_another_site_is_refused_even_with_a_token(server):
    base, _ = server
    fields = {"stagewire_ws_url": "wss://attacker.example/ws", "utility_token": "x"}
    fields["form_token"] = _token(base)
    headers = {"Origin": "https://evil.example"}
    assert _status(lambda: _post(base, "/settings", fields, headers)) == 403
    assert settings_ui.load_settings()["stagewire_ws_url"] == "wss://stagewire.example/ws"


def test_the_page_itself_can_still_save(server):
    base, _ = server
    origin = {"Origin": base}
    fields = {"stagewire_ws_url": "wss://new.example/ws", "utility_token": "t2"}
    fields["form_token"] = _token(base)
    assert _post(base, "/settings", fields, origin).status == 200
    assert settings_ui.load_settings()["stagewire_ws_url"] == "wss://new.example/ws"


def test_a_rebinding_host_name_cannot_read_the_token(server):
    base, _ = server
    port = base.rsplit(":", 1)[1]
    for path in ("/", "/status"):
        call = lambda path=path: _get(base, path, {"Host": f"rebind.evil.example:{port}"})  # noqa: E731
        assert _status(call) == 403
    assert "secret-token" in _get(base, "/", {"Host": f"localhost:{port}"}).read().decode()


def test_saved_values_are_escaped_in_the_page(server):
    base, _ = server
    settings_ui.save_settings(
        {"stagewire_ws_url": 'ws://x"><script>alert(1)</script>', "utility_token": "t"}
    )
    page = _get(base).read().decode()
    assert "<script>alert(1)</script>" not in page
    assert "&quot;&gt;&lt;script&gt;" in page
