"""Built-in screen presets and the widget vocabulary they are built from (issue #199).

Built-ins ship in code and are shared by every job, like the Shure model catalogue. Operators add
their own per job as ``ScreenPreset`` rows, and both kinds use the same grid shape.

Each widget names its data source. ``planning`` widgets read stagewire's own plan (channel lists,
performer-to-mic assignments) and work today. ``link`` widgets need live telemetry from the Link
plugins (Ontime, Shure, Mixing Station, FreeShow). They render a "waiting for Link" state until
that telemetry lands in phase 2, so the layout is already usable.
"""

from typing import Any

WIDGET_SOURCES: dict[str, str] = {
    "mic_board": "planning",
    # The time of day. Needs neither the plan nor Link: each screen reads its own device clock.
    "clock": "local",
    "ontime_clock": "link",
    "ontime_rundown": "link",
    "custom_fields": "link",
    "shure_health": "link",
    "mixer_status": "link",
    "freeshow_context": "link",
    "link_health": "link",
    "line_check": "link",
    "changeover": "link",
    # The mic plan by song: the planned mics are planning data; the running song is live.
    "mic_plan": "planning",
}

# Widgets that draw live meter levels (issue #341). Link only sends levels while an online screen
# shows one of them.
METER_WIDGETS = frozenset({"mixer_status", "line_check"})

MAX_SPAN = 4
MAX_WIDGETS = 12


def _widgets(*pairs: tuple[str, int]) -> dict[str, Any]:
    return {"widgets": [{"type": kind, "span": span} for kind, span in pairs]}


BUILTIN_PRESETS: list[dict[str, Any]] = [
    {
        "id": "stage_tech",
        "name": "Stage tech · Mic & RF board",
        "grid": _widgets(
            ("ontime_clock", 1),
            ("changeover", 1),
            ("mic_board", 2),
            ("shure_health", 1),
            ("mixer_status", 2),
        ),
    },
    {
        "id": "foh_overview",
        "name": "FOH / booth overview",
        "grid": _widgets(
            ("ontime_clock", 1), ("ontime_rundown", 2), ("freeshow_context", 1), ("link_health", 2)
        ),
    },
    {
        "id": "green_room",
        "name": "Green room countdown",
        "grid": _widgets(("ontime_clock", 2), ("mic_board", 2)),
    },
    {
        "id": "line_check",
        "name": "Line-check matrix",
        "grid": _widgets(("line_check", 2), ("mixer_status", 2)),
    },
]

BUILTIN_BY_ID: dict[str, dict[str, Any]] = {p["id"]: p for p in BUILTIN_PRESETS}
DEFAULT_PRESET_ID = "stage_tech"


def validate_grid(grid: Any) -> dict[str, Any]:
    """Return the canonical grid, or raise ``ValueError`` naming what is wrong with it."""
    if not isinstance(grid, dict) or not isinstance(grid.get("widgets"), list):
        raise ValueError("a grid has a 'widgets' list")
    widgets = grid["widgets"]
    if not widgets or len(widgets) > MAX_WIDGETS:
        raise ValueError(f"a grid has 1 to {MAX_WIDGETS} widgets")
    clean = []
    for widget in widgets:
        if not isinstance(widget, dict):
            raise ValueError("each widget is an object")
        kind = widget.get("type")
        if kind not in WIDGET_SOURCES:
            raise ValueError(f"unknown widget type {kind!r}")
        span = widget.get("span", 1)
        if not isinstance(span, int) or not 1 <= span <= MAX_SPAN:
            raise ValueError(f"a widget span is 1 to {MAX_SPAN}")
        item: dict[str, Any] = {"type": kind, "span": span}
        if kind == "custom_fields":
            # The custom fields to show, in the order given. Empty means every field of the event.
            item["fields"] = _field_keys(widget.get("fields"))
        if kind == "mic_plan":
            # "all" lists every song; "current_next" only the song running and the one after it.
            scope = widget.get("scope") or "all"
            if scope not in ("all", "current_next"):
                raise ValueError("a mic plan scope is 'all' or 'current_next'")
            item["scope"] = scope
            # "follow" scrolls the running song into view on the screen as the show moves on. Strict
            # bool so a stray string such as "false" is not silently truthy.
            follow = widget.get("follow", False)
            if not isinstance(follow, bool):
                raise ValueError("a mic plan follow option is true or false")
            item["follow"] = follow
            # "max_songs" caps the card to the running song plus the ones after it (N in total).
            # The screen only applies it with follow on; the API still stores it either way so
            # toggling follow does not lose the number. None/"" means no limit. bool is an int
            # subclass, so it is rejected explicitly.
            max_songs = widget.get("max_songs")
            if max_songs == "":
                max_songs = None
            if max_songs is not None and (
                isinstance(max_songs, bool)
                or not isinstance(max_songs, int)
                or not 1 <= max_songs <= MAX_SONGS
            ):
                raise ValueError(f"a mic plan max_songs is a whole number from 1 to {MAX_SONGS}")
            item["max_songs"] = max_songs
            item["fields"] = _field_keys(widget.get("fields"))
        clean.append(item)
    return {"widgets": clean}


MAX_FIELDS = 20
MAX_SONGS = 50


def _field_keys(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if not isinstance(value, list) or len(value) > MAX_FIELDS:
        raise ValueError(f"a custom fields widget lists up to {MAX_FIELDS} field names")
    keys: list[str] = []
    for key in value:
        if not isinstance(key, str) or len(key) > 64:
            raise ValueError("a custom field name is text of up to 64 characters")
        name = key.strip()
        # A blank entry (an empty field left in the editor) is dropped rather than rejected.
        if name and name not in keys:
            keys.append(name)
    return keys
