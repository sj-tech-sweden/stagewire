"""A tiny local settings UI served by the utility itself.

The binary has no native GUI and no developer account for signing one, so it
serves a one-page form on 127.0.0.1. Settings are saved as JSON next to the
config file and read by ``Config.load()``; environment variables still override.

Any web page the operator opens can send requests to 127.0.0.1, so the page guards itself: it
answers only when the Host header names this machine (a DNS-rebinding page has its own name there),
every POST must carry the form token that only this page knows, and every value drawn into the page
is HTML-escaped. Without that, a page opened on the venue laptop could repoint Link at another
server, restart it and have it take orders from there.
"""

import hmac
import html
import json
import os
import secrets
import threading
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .config import LOG_LEVELS, log_level_locked, running_log_level

# The checkbox settings: an unticked box is absent from the submitted form, so each is read as
# "present or not" (see do_POST) and drawn as "checked" (see the page template).
SYNC_FLAGS = (
    "sync_48v",
    "sync_dca",
    "sync_patch",
    "sync_buses",
    "sync_sends",
    "sync_stereo",
    "sync_stereo_copy",
)

DEFAULTS = {
    "stagewire_ws_url": "wss://your-stagewire-host/api/v1/ws/sync-utilities",
    "utility_token": "",
    "ms_base_url": "http://127.0.0.1:8080",
    "ms_api_password": "",
    "ms_api_user": "admin",
    "sync_48v": False,
    "sync_dca": False,
    "sync_patch": False,
    "sync_buses": True,
    "sync_sends": False,
    "sync_stereo": False,
    "sync_stereo_copy": False,
    "plugins": ["mixing_station"],
    "routing_prefix": "dSnake",
    "routing_local_offset": 40,
    "video_base_url": "",
    "video_token": "",
    "video_poll_seconds": 10,
    "ontime_base_url": "",
    "ontime_poll_seconds": 10,
    "log_level": "INFO",
}

RESTARTING_PAGE = """<!doctype html><meta charset="utf-8"><title>Restarting Link</title>
<body style="font-family:system-ui,sans-serif;background:#0c1114;color:#e6efea;max-width:560px;margin:3rem auto;padding:0 1rem">
<h1>Restarting Link…</h1><p id="note">This page reloads when Link is back.</p>
<script>
// /status carries the answering process's id. The old copy keeps answering until it exits and the
// new one can bind the port within a single poll, so "saw it go down, then up" is not reliable:
// a different pid is. A failed fetch (down in between) simply waits for the next poll.
const oldPid = @@pid@@;
const started = Date.now();
setInterval(async () => {
  try {
    const status = await (await fetch('/status', {cache: 'no-store'})).json();
    if (status.pid !== oldPid) location.href = '/';
  } catch (e) { /* between copies */ }
  if (Date.now() - started > 30000)
    document.getElementById('note').textContent =
      'Link has not come back. Open it again from the Applications folder or the tray icon.';
}, 400);
</script></body>"""

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Stagewire sync utility settings</title>
<style>
body{font-family:system-ui,sans-serif;max-width:560px;margin:3rem auto;padding:0 1rem;background:#0c1114;color:#e6efea}
h1{font-size:1.4rem}label{display:block;margin:1rem 0 .3rem;font-size:.9rem}
input{width:100%;box-sizing:border-box;padding:.6rem;border-radius:6px;border:1px solid #355;background:#14201c;color:inherit}
button{margin-top:1.4rem;padding:.7rem 1.2rem;border:0;border-radius:6px;background:#3f873f;color:#fff;cursor:pointer}
.save{background:#26a69a}.msg{padding:.7rem;border-radius:6px;background:#1c3229;margin-bottom:1rem}
small{color:#9ab}
.status{padding:.7rem;border-radius:6px;background:#14201c;margin-bottom:1rem;line-height:1.6}
.dot{display:inline-block;width:.6rem;height:.6rem;border-radius:50%;margin-right:.35rem}
.up{background:#3f873f}.down{background:#c0392b}.unknown{background:#888}
</style></head>
<body>
<h1>Stagewire → Mixing Station &amp; video settings</h1>
<div id="status">@@status@@</div>
<p><small>Saved locally as <code>@@path@@</code>. Keep the token secret.</small></p>
@@msg@@
@@restart@@
<form method="post" action="/settings">
<input type="hidden" name="form_token" value="@@form_token@@">
<label>Stagewire WebSocket URL</label>
<input name="stagewire_ws_url" value="@@stagewire_ws_url@@" required>
<label>Utility token (from Stagewire → Sync utilities)</label>
<input name="utility_token" value="@@utility_token@@" required>
<label>Mixing Station REST URL</label>
<input name="ms_base_url" value="@@ms_base_url@@" required>
<label><input type="checkbox" name="sync_48v" value="true" @@sync_48v_checked@@> Sync 48V phantom power (opt-in)</label>
<label><input type="checkbox" name="sync_dca" value="true" @@sync_dca_checked@@> Sync DCA assignments</label>
<label><input type="checkbox" name="sync_patch" value="true" @@sync_patch_checked@@> Sync soft patch / input routing</label>
<label><input type="checkbox" name="sync_buses" value="true" @@sync_buses_checked@@> Sync bus / DCA / FX names and colours</label>
<label><input type="checkbox" name="sync_sends" value="true" @@sync_sends_checked@@> Sync send tap points (pre/post fader)</label>
<label><input type="checkbox" name="sync_stereo" value="true" @@sync_stereo_checked@@> Sync stereo linking (link / unlink pairs)</label>
<label><input type="checkbox" name="sync_stereo_copy" value="true" @@sync_stereo_copy_checked@@> When unlinking, first copy the primary's EQ / dynamics / gate / delay to the secondary so it keeps its sound</label>
<label>Enabled plugins (comma-separated)</label>
<input name="plugins" value="@@plugins@@">
<label>Log level <small>(STAGEWIRE_LOG_LEVEL overrides this; Stagewire can also set it)</small></label>
<select name="log_level" @@log_level_disabled@@>@@log_level_options@@</select>
<small>@@log_level_note@@</small>
<label>Routing socket family (dSnake, Local, I/O)</label>
<input name="routing_prefix" value="@@routing_prefix@@">
<label>Local socket number offset (fallback; Link normally detects it from the console)</label>
<input name="routing_local_offset" value="@@routing_local_offset@@">
<label>API write password (optional, from Global Settings → Permissions)</label>
<input name="ms_api_password" type="password" value="@@ms_api_password@@">
<label>API user (for Basic auth)</label>
<input name="ms_api_user" value="@@ms_api_user@@">
<label>hyperdeck-tools REST URL (e.g. http://127.0.0.1:8008)</label>
<input name="video_base_url" value="@@video_base_url@@">
<label>hyperdeck-tools Stagewire integration token</label>
<input name="video_token" type="password" value="@@video_token@@">
<label>Video telemetry poll interval (seconds)</label>
<input name="video_poll_seconds" type="number" min="1" value="@@video_poll_seconds@@">
<label>Ontime URL (e.g. http://127.0.0.1:4001)</label>
<input name="ontime_base_url" value="@@ontime_base_url@@">
<label>Ontime rundown poll interval (seconds)</label>
<input name="ontime_poll_seconds" type="number" min="1" value="@@ontime_poll_seconds@@">
<button class="save" type="submit">Save settings</button>
</form>
<script>
const esc=(t)=>String(t).replace(/[&<>"]/g,(c)=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function render(s){
  const badge=(name,v)=>`<span class="dot ${v==='connected'?'up':v==='unknown'?'unknown':'down'}"></span>${name}: ${esc(v)}`;
  document.getElementById('status').innerHTML =
    '<div class="status">' + (s.utility_name ? 'Utility: <b>' + esc(s.utility_name) + '</b><br>' : '') +
    badge('Stagewire', s.stagewire) + '<br>' +
    badge('Mixing Station', s.mixing_station) + '<br>' +
    badge('Video', s.video) + '<br>' +
    badge('Ontime', s.ontime) +
    (s.console_model ? '<br>Console: ' + esc(s.console_model) : '') +
    (s.last_error ? '<br><span style="color:#ff9d90">' + esc(s.last_error) + '</span>' : '') +
    (s.update_available ? '<br><span style="color:#ffd27a">A newer Link is available. <a href="' +
      esc(s.download_url) + '" target="_blank" rel="noopener">Download it</a>, then quit and start the new one.</span>' : '') +
    '</div>';
}
async function poll(){ try { const r=await fetch('/status'); render(await r.json()); } catch(e){} }
poll(); setInterval(poll, 3000);
</script>
</body></html>"""


def settings_port() -> int:
    try:
        return int(os.getenv("STAGEWIRE_SETTINGS_PORT", "8787"))
    except ValueError:
        return 8787


def settings_path() -> Path:
    import os

    override = os.getenv("STAGEWIRE_SYNC_SETTINGS")
    return Path(override) if override else Path("stagewire-sync-settings.json")


# The settings Link reports to Stagewire on connect and after a save (protocol 30), so the Stagewire
# dialog shows the values Link actually has. Only these: never a secret (passwords, tokens) and never a connection detail that is local to this machine. log_level is reported apart
# (the running level, see config.running_log_level).
REPORTED_SETTINGS = (
    "ms_base_url",
    "ms_api_user",
    "sync_48v",
    "sync_dca",
    "sync_patch",
    "sync_buses",
    "sync_sends",
    "sync_stereo",
    "sync_stereo_copy",
    "routing_prefix",
    "routing_local_offset",
    "video_base_url",
    "ontime_base_url",
)


_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


def _esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def reported_settings(path: Path | None = None) -> dict:
    """The saved values of REPORTED_SETTINGS, with the defaults where a key was never saved."""
    saved = load_settings(path)
    return {key: saved.get(key, DEFAULTS[key]) for key in REPORTED_SETTINGS}


def load_settings(path: Path | None = None) -> dict:
    path = path or settings_path()
    data = dict(DEFAULTS)
    if path.exists():
        try:
            data.update(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, OSError):
            pass
    clean = _without_removed(data)
    if clean != data:
        # Write the cleaned file now, not at the next save: an operator may never save again,
        # and the old FreeShow API key must not stay on disk.
        try:
            save_settings(clean, path)
        except OSError:
            pass
    return clean


def _without_removed(data: dict) -> dict:
    """Drop the settings of the FreeShow bridge, removed in #385.

    A settings file saved by an older Link still has its ``freeshow_*`` keys (one of them an API
    key) and may list ``freeshow`` in ``plugins``. ``load_settings`` drops them and rewrites the
    file, so a removed feature leaves no secret behind.
    """
    clean = {key: value for key, value in data.items() if not key.startswith("freeshow_")}
    if isinstance(clean.get("plugins"), list):
        clean["plugins"] = [p for p in clean["plugins"] if p != "freeshow"]
    return clean


def save_settings(values: dict, path: Path | None = None) -> None:
    path = path or settings_path()
    path.write_text(json.dumps(values, indent=2), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def build_server(
    port: int | None = None,
    on_restart: Callable[[], None] | None = None,
    on_saved: Callable[[], None] | None = None,
) -> ThreadingHTTPServer:
    """Create the local settings server without starting it (used by the tray app).

    ``on_restart`` is only given by the long-running ``run`` mode. It enables the page's Restart
    button and ``POST /restart``: the standalone ``settings`` command has no running sync to
    restart, so there the button is absent and the route answers 404.

    ``on_saved`` is also only given by ``run``: after a save the running Link applies the level and
    tells Stagewire what it runs at now. Without it the saved values apply on the next start.
    """
    if port is None:
        port = settings_port()
    path = settings_path()
    state = {"message": ""}
    # Known only to pages this server drew: a page on another site cannot read it, so it cannot post.
    form_token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            return

        def _host_ok(self) -> bool:
            """Only requests addressed to this machine by name or loopback address.

            A DNS-rebinding page reaches 127.0.0.1 under its own host name, which it cannot hide.
            """
            host = (self.headers.get("Host") or "").strip().lower()
            if host.startswith("["):
                name = host[: host.find("]") + 1]
            else:
                name = host.rsplit(":", 1)[0] if ":" in host else host
            if name in _LOCAL_HOSTS:
                return True
            self._send("Open this page as http://127.0.0.1 on this computer.", 403)
            return False

        def _origin_ok(self) -> bool:
            """A browser names the page a POST comes from; it must be this page."""
            origin = self.headers.get("Origin")
            if origin is None or origin == "null":
                return origin is None
            name = origin.split("://", 1)[-1].rsplit(":", 1)[0].lower()
            return name in _LOCAL_HOSTS

        def _send(self, body: str, status: int = 200) -> None:
            payload = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _page(self) -> str:
            values = load_settings(path)
            from .status import snapshot

            current = snapshot()
            initial = (
                '<div class="status">'
                + (
                    f'Utility: <b>{_esc(current["utility_name"])}</b><br>'
                    if current["utility_name"]
                    else ""
                )
                + f'Stagewire: {_esc(current["stagewire"])}<br>'
                + f'Mixing Station: {_esc(current["mixing_station"])}<br>'
                + f'Video: {_esc(current["video"])}<br>'
                + f'Ontime: {_esc(current["ontime"])}'
                + (f'<br>Console: {_esc(current["console_model"])}' if current["console_model"] else "")
                + (
                    f'<br><span style="color:#ff9d90">{html.escape(current["last_error"])}</span>'
                    if current["last_error"]
                    else ""
                )
                + (
                    '<br><span style="color:#ffd27a">A newer Link is available. '
                    f'<a href="{html.escape(current["download_url"])}" target="_blank" '
                    'rel="noopener">Download it</a>, then quit and start the new one.</span>'
                    if current["update_available"]
                    else ""
                )
                + "</div>"
            )
            restart = (
                '<form method="post" action="/restart">'
                f'<input type="hidden" name="form_token" value="{form_token}">'
                '<button type="submit">Restart Link</button>'
                " <small>Applies new connection details.</small></form>"
                if on_restart
                else ""
            )
            page = (
                PAGE.replace("@@restart@@", restart)
                .replace("@@path@@", _esc(path))
                .replace("@@form_token@@", form_token)
                .replace("@@msg@@", state["message"])
                .replace("@@status@@", initial)
            )
            # With STAGEWIRE_LOG_LEVEL set, the dropdown shows that level and is locked: it is what
            # Link runs at, whatever is saved here or pushed from Stagewire.
            if log_level_locked():
                selected_level = running_log_level()
                page = page.replace("@@log_level_disabled@@", "disabled").replace(
                    "@@log_level_note@@",
                    "Set by the STAGEWIRE_LOG_LEVEL environment variable on this machine; "
                    "remove it to choose a level here.",
                )
            else:
                saved_level = str(values.get("log_level") or "").upper()
                selected_level = saved_level if saved_level in LOG_LEVELS else "INFO"
                page = page.replace("@@log_level_disabled@@", "").replace(
                    "@@log_level_note@@",
                    "Applies at once in a running Link, otherwise on the next start.",
                )
            page = page.replace(
                "@@log_level_options@@",
                "".join(
                    f'<option value="{level}"'
                    + (" selected" if level == selected_level else "")
                    + f">{level}</option>"
                    for level in LOG_LEVELS
                ),
            )
            page_values = dict(values)
            if isinstance(page_values.get("plugins"), list):
                page_values["plugins"] = ", ".join(page_values["plugins"])
            for key, value in page_values.items():
                page = page.replace(f"@@{key}@@", _esc(value))
            for key in SYNC_FLAGS:
                page = page.replace(
                    f"@@{key}_checked@@", "checked" if values.get(key) else ""
                )
            return page

        def do_GET(self) -> None:
            if not self._host_ok():
                return
            if self.path == "/status":
                from .status import snapshot

                # pid tells the restart page which copy of Link it is talking to
                payload = json.dumps({**snapshot(), "pid": os.getpid()}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            self._send(self._page())

        def do_POST(self) -> None:
            if not self._host_ok():
                return
            length = int(self.headers.get("Content-Length", "0") or 0)
            fields = parse_qs(self.rfile.read(length).decode("utf-8"))
            sent = fields.get("form_token", [""])[0]
            if not self._origin_ok() or not hmac.compare_digest(sent, form_token):
                self._send("This form has expired. Reload the settings page and try again.", 403)
                return
            if self.path == "/restart":
                if on_restart is None:
                    self._send("Restart is only available while Link is running.", 404)
                    return
                self._send(RESTARTING_PAGE.replace("@@pid@@", str(os.getpid())))
                # after the response is out, so the browser gets its page before we go away
                threading.Timer(0.5, on_restart).start()
                return
            values = {key: fields.get(key, [""])[0].strip() for key in DEFAULTS}
            values["plugins"] = [
                p.strip() for p in str(values.get("plugins") or "").split(",") if p.strip()
            ]
            for key in SYNC_FLAGS:
                values[key] = key in fields
            # Keep the poll interval an int in the settings file; a bad value
            # falls back to the default rather than breaking the telemetry loop.
            try:
                values["video_poll_seconds"] = max(1, int(values["video_poll_seconds"] or 10))
            except ValueError:
                values["video_poll_seconds"] = 10
            values["video_base_url"] = values["video_base_url"].rstrip("/")
            try:
                values["ontime_poll_seconds"] = max(1, int(values["ontime_poll_seconds"] or 10))
            except ValueError:
                values["ontime_poll_seconds"] = 10
            values["ontime_base_url"] = values["ontime_base_url"].rstrip("/")
            # A disabled dropdown (STAGEWIRE_LOG_LEVEL set) is not submitted: keep the saved level.
            if "log_level" in fields:
                values["log_level"] = str(values["log_level"] or "").upper()
                if values["log_level"] not in LOG_LEVELS:
                    values["log_level"] = "INFO"
            else:
                values["log_level"] = load_settings(path).get("log_level", "INFO")
            if not values["stagewire_ws_url"] or not values["utility_token"]:
                state["message"] = '<div class="msg">URL and token are required.</div>'
                self._send(self._page(), 400)
                return
            save_settings(values, path)
            if on_saved is not None:
                on_saved()
            state["message"] = (
                '<div class="msg">Settings saved. '
                + (
                    "Restart Link below to apply them."
                    if on_restart
                    else "You can close this page and run <code>run</code>."
                )
                + "</div>"
            )
            self._send(self._page())

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def open_settings_page(url: str) -> None:
    """Open the page in the default browser; never raise (headless machines have no browser)."""
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass


def serve(open_browser: bool = True, port: int | None = None) -> None:
    # build_server() falls back to settings_port() for None; the URL must use the same resolved
    # port. Formatting the raw None produced "http://127.0.0.1:None/", so the browser never
    # opened for a normal launch, which is fatal for a double-clicked app with no console.
    port = port or settings_port()
    url = f"http://127.0.0.1:{port}/"
    try:
        server = build_server(port)
    except OSError:
        # Port taken: almost always another Link already serving this page (the tray build keeps
        # it up while running). Show that one instead of exiting with a traceback nobody can see.
        print(f"{url} is already in use; opening the page that is serving it.")
        if open_browser:
            open_settings_page(url)
        return
    print(f"Open {url} to edit the utility settings (Ctrl-C to stop).")
    if open_browser:
        open_settings_page(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
