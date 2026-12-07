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
    "ontime_clock": "link",
    "ontime_rundown": "link",
    "custom_fields": "link",
    "shure_health": "link",
    "mixer_status": "link",
    "freeshow_context": "link",
    "link_health": "link",
    "line_check": "link",
    "changeover": "link",
}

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
        clean.append({"type": kind, "span": span})
    return {"widgets": clean}
