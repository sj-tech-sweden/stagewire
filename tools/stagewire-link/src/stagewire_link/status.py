"""Shared connection status for the tray icon and the local settings page.

The WebSocket loop runs on its own thread; the HTTP server and tray run on
others. A small locked singleton keeps them in sync without extra deps.
"""

import threading
from dataclasses import asdict, dataclass, replace


@dataclass
class UtilityStatus:
    utility_name: str = ""
    stagewire: str = "disconnected"
    mixing_station: str = "unknown"
    video: str = "unknown"
    ontime: str = "unknown"
    shure: str = "unknown"  # issue #198: Shure wireless receiver reachability
    console_model: str = ""
    last_error: str = ""
    # Told by Stagewire on connect (sync.ready): a newer Link exists for this server. No signing or
    # self-update; the tray and the settings page only say so and link to the download page.
    update_available: bool = False
    latest_protocol: int = 0
    download_url: str = ""


_status = UtilityStatus()
_lock = threading.Lock()


def update(**changes) -> None:
    global _status
    with _lock:
        _status = replace(_status, **changes)


def snapshot() -> dict:
    with _lock:
        return asdict(_status)
