"""Which console name each mic should show while Ontime runs a given song.

Pure and offline on purpose: Stagewire precomputes, per song, which channel carries which name
(``ontime.live``) and Link only looks the running song up. Nothing here needs the internet, so a
show keeps its names when the venue connection drops.
"""

from __future__ import annotations


def renames(plan: dict | None) -> bool:
    """Whether Link may rename strips from this table.

    ``enabled`` only means a plan was accepted (the table says who is on which mic, which presets
    need). ``names`` is the per-list live-names switch; a Link talking to an older Stagewire sends no
    flag, and then every enabled table renames, as before.
    """
    return bool(plan and plan.get("enabled") and plan.get("names", True))


def managed_channels(plan: dict | None, *, any_names: bool = False) -> set[int]:
    """Every channel number the plan ever names in any song (the strips Link may touch).

    ``any_names=True`` ignores the live-names switch: the mics the plan uses at all, which is what
    presets need to know about even when strips are not renamed.
    """
    if not plan or not plan.get("enabled") or not (any_names or renames(plan)):
        return set()
    return {
        int(entry["channel_number"])
        for entries in (plan.get("songs") or {}).values()
        for entry in entries
        if str(entry.get("channel_number", "")).isdigit()
    }


def effective_names(
    defaults: dict[int, str], plan: dict | None, event_id: str | None, touched: set[int]
) -> dict[int, str]:
    """``{channel number: name}`` for every strip Link manages, for the running ``event_id``.

    A strip the running song names shows that name; every other managed strip (including ones the
    plan used to manage, ``touched``) shows its default channel-list name. A strip with no known
    default is left out rather than blanked: Link never invents a name it was not given.
    """
    live: dict[int, str] = {}
    if renames(plan) and event_id:
        for entry in (plan.get("songs") or {}).get(event_id) or []:
            if str(entry.get("channel_number", "")).isdigit() and entry.get("name"):
                live[int(entry["channel_number"])] = str(entry["name"])
    names: dict[int, str] = {}
    for number in managed_channels(plan) | touched:
        name = live.get(number) or defaults.get(number)
        if name:
            names[number] = name
    return names
