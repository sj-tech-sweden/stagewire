"""Small on-disk cache so live mic names survive a restart with no internet.

Stagewire pushes the channel snapshot and the per-song live-name tables; Link keeps the last ones
here. On startup Link can therefore keep naming mics from Ontime's running song even when it
cannot reach Stagewire at all. Whatever Stagewire sends on the next connect replaces the cache.
The file holds channel names and song ids only: no tokens or passwords.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def state_path() -> Path:
    override = os.getenv("STAGEWIRE_LINK_STATE")
    return Path(override) if override else Path("stagewire-link-state.json")


def load_state(path: Path | None = None) -> dict:
    path = path or state_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(values: dict, path: Path | None = None) -> None:
    """Write atomically: a crash mid-write must not leave a half file that loses the cache."""
    path = path or state_path()
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(values), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass  # a read-only folder only costs the offline cache, never the live path
