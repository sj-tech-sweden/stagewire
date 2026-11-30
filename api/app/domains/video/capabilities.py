"""Translate Stockwire ``specs.video`` into Stagewire's device video config.

The rental endpoint is optional: a missing spec, an older rental instance or a
manually added device must all produce a usable (empty) config that the UI can
extend. This mirrors the graceful fallbacks used for mixer/stagebox specs.
"""

from typing import Any

from app.domains.video.schemas import (
    DEVICE_ROLES,
    DeviceVideoConfig,
    MultiViewConfig,
    MultiViewWindow,
    VideoPort,
    VideoSwitcherBus,
)

LAYOUT_WINDOWS = {
    "1+7": 8,
    "1+15": 16,
    "2x2": 4,
    "3x3": 9,
}


def _count(value: Any, cap: int = 128) -> int:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, min(number, cap))


def from_rental(payload: dict | None) -> DeviceVideoConfig | None:
    """Build a config from a rental video-spec response; None if unusable."""
    if not isinstance(payload, dict):
        return None
    video = payload.get("video") if "video" in payload else payload
    if not isinstance(video, dict):
        return None
    role = str(video.get("role") or "switcher").lower()
    if role not in DEVICE_ROLES:
        role = "other"
    standards = video.get("system_standards") or []
    if isinstance(standards, str):
        standards = [standards]
    standard = str(standards[0]) if standards else None

    ports: list[VideoPort] = []
    for index, connector in enumerate(video.get("physical_connectors") or []):
        if not isinstance(connector, dict):
            continue
        ports.append(
            VideoPort(
                id=str(connector.get("id") or f"port-{index + 1}"),
                connector=str(connector.get("connector") or "sdi"),
                direction=str(connector.get("direction") or "both"),
                formats=[str(value) for value in connector.get("formats") or []],
                label=str(connector.get("name") or ""),
            )
        )

    buses: list[VideoSwitcherBus] = []
    bus_index = 0
    for kind, key, cap in (
        ("me", "me_count", 8),
        ("aux", "aux_count", 64),
        ("media", "media_players", 16),
    ):
        for number in range(1, _count(video.get(key), cap) + 1):
            bus_index += 1
            buses.append(
                VideoSwitcherBus(
                    id=f"{kind}-{number}", kind=kind, index=number, name=f"{kind.upper()} {number}"
                )
            )
    for number in range(1, _count(video.get("dsk_count"), 8) + 1):
        bus_index += 1
        buses.append(
            VideoSwitcherBus(id=f"dsk-{number}", kind="dsk", index=number, name=f"DSK {number}")
        )
    usk_per_me = _count(video.get("usk_per_me"), 8)
    for me in range(1, _count(video.get("me_count"), 8) + 1):
        for number in range(1, usk_per_me + 1):
            bus_index += 1
            buses.append(
                VideoSwitcherBus(
                    id=f"usk-{me}-{number}",
                    kind="usk",
                    index=number,
                    name=f"ME {me} USK {number}",
                )
            )

    multiviews: list[MultiViewConfig] = []
    for index, raw in enumerate(video.get("multiviews") or []):
        if not isinstance(raw, dict):
            continue
        identifier = str(raw.get("id") or index + 1)
        window_count = _count(raw.get("windows"), 64)
        layout = str(raw.get("layout") or "2x2")
        if window_count == 0:
            window_count = LAYOUT_WINDOWS.get(layout, 4)
        multiviews.append(
            MultiViewConfig(
                id=identifier,
                name=str(raw.get("name") or f"MultiView {identifier}"),
                layout=layout,
                windows=[
                    MultiViewWindow(index=number, source=None, label="")
                    for number in range(window_count)
                ],
                configurable_layout=bool(raw.get("configurable_layout")),
            )
        )

    spec_source = str(video.get("sync_driver") or "") or "stockwire"
    return DeviceVideoConfig(
        role=role,
        system_standard=standard,
        per_input_scalers=bool(video.get("per_input_scalers")),
        ports=ports,
        buses=buses,
        multiviews=multiviews,
        tally_protocol=video.get("tally_protocol"),
        sync_driver=video.get("sync_driver"),
        spec_source=spec_source,
    )
