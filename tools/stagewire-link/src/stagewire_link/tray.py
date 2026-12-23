"""OS system-tray icon for the sync utility.

The icon is the Stagewire brand favicon bundled with the package. ``run_tray``
must be called on the **main thread**: macOS/AppKit only allows NSWindow to be
created there. The asyncio sync loop therefore runs on a background thread.
"""

import io
import logging
import threading
import time
import webbrowser
from collections.abc import Callable
from importlib.resources import files
from typing import Any

from PIL import Image

from .settings_ui import settings_port
from .status import snapshot

# Kept in step with engine.DEFAULT_DOWNLOAD_URL (not imported: the tray must not pull in the engine).
DEFAULT_DOWNLOAD_URL = "https://github.com/sj-tech-sweden/stagewire/releases/latest"

logger = logging.getLogger(__name__)


def _image() -> Image.Image:
    data = files("stagewire_link").joinpath("assets/stagewire.png").read_bytes()
    return Image.open(io.BytesIO(data)).convert("RGBA")


def utility_label(_item=None) -> str:
    name = snapshot().get("utility_name") or "unnamed utility"
    return f"Utility: {name}"

def status_label(_item=None) -> str:
    current = snapshot()
    model = f" · {current['console_model']}" if current["console_model"] else ""
    return (
        f"Stagewire: {current['stagewire']} · Mixer: {current['mixing_station']}{model}"
        f" · Video: {current['video']}{update_suffix(current)}"
    )


def update_suffix(current: dict) -> str:
    return " · Update available" if current.get("update_available") else ""


def download_url(current: dict | None = None) -> str:
    current = current if current is not None else snapshot()
    return current.get("download_url") or DEFAULT_DOWNLOAD_URL



def create_icon(on_quit: Callable[[], None]) -> Any:
    """Build the tray icon. Called before starting the sync loop so a failure
    here falls back to headless mode cleanly.

    pystray is imported lazily: on headless Linux it needs a DISPLAY at import
    time, which must not break the non-tray client or its tests.
    """
    import pystray

    def open_settings(_icon=None, _item=None) -> None:
        webbrowser.open(f"http://127.0.0.1:{settings_port()}/")

    def open_download(_icon=None, _item=None) -> None:
        webbrowser.open(download_url())

    def quit(_icon, _item=None) -> None:
        on_quit()
        _icon.stop()

    # The menu label is static: pystray resolves it when the menu is built, and
    # rebuilding it from another thread crashes AppKit. The title below is live.
    display_name = snapshot().get("utility_name") or "Stagewire Sync"
    menu = pystray.Menu(
        pystray.MenuItem(f"Utility: {display_name}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Open settings", open_settings, default=True),
        # Static like the rest of the menu (see above); the title says when an update is out.
        pystray.MenuItem("Download the latest Link", open_download),
        pystray.MenuItem("Quit", quit),
    )
    icon = pystray.Icon("stagewire-sync", _image(), "Stagewire Sync", menu)
    icon.title = f"{utility_label()} — {status_label()}"

    def refresh_title() -> None:
        while True:
            time.sleep(3)
            current = snapshot()
            name = current["utility_name"] or "Stagewire Sync"
            model = f" · {current['console_model']}" if current["console_model"] else ""
            icon.title = (
                f"{name} — Stagewire: {current['stagewire']} · "
                f"Mixer: {current['mixing_station']}{model} · Video: {current['video']}"
                f"{update_suffix(current)}"
            )

    threading.Thread(target=refresh_title, daemon=True).start()
    return icon


def run_tray(icon: Any) -> None:
    """Block on the tray event loop. Must run on the main thread on macOS."""
    icon.run()
