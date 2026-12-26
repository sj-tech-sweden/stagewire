"""What a GDTF mode says beyond its plain channels, for the 3D view's layout (FixtureVisual):
the shutter's open, closed and strobe ranges, the colour and gobo wheels' slots by DMX range, and
pixel cells (the same colour channels repeated per geometry, as on an LED bar).

GDTF writes these as ChannelFunctions and ChannelSets with a ``DMXFrom`` each; a range runs from
its ``DMXFrom`` to the next one's, minus one. Wheel slots carry a CIE xyY colour, turned into sRGB
here. Anything that is not clear (a wheel spin, a function with no slot) is left out, and the 3D
view then draws the fixture as if that channel were not there, rather than guess.
"""

from __future__ import annotations

from xml.etree import ElementTree

SHUTTER_ATTRIBUTES = {"Shutter1"}
COLOUR_WHEEL_ATTRIBUTES = {"Color1"}
GOBO_WHEEL_ATTRIBUTES = {"Gobo1"}
# per-cell attributes (schemas.CellAttribute), by GDTF name
CELL_ATTRIBUTES = {
    "Dimmer": "dimmer",
    "ColorAdd_R": "red",
    "ColorRGB_Red": "red",
    "ColorAdd_G": "green",
    "ColorRGB_Green": "green",
    "ColorAdd_B": "blue",
    "ColorRGB_Blue": "blue",
    "ColorAdd_W": "white",
    "ColorAdd_WW": "white",
    "ColorAdd_CW": "white",
    "ColorAdd_A": "amber",
    "ColorAdd_RY": "amber",
    "ColorAdd_GY": "lime",
    "ColorAdd_UV": "uv",
}
MAX_CELLS = 128
# the fastest strobe the 3D view draws (schemas.ShutterRange.hz_to)
MAX_STROBE_HZ = 60.0


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _children(node: ElementTree.Element, name: str) -> list[ElementTree.Element]:
    return [n for n in node if _local(n.tag) == name]


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def dmx_value(text: str | None) -> int:
    """A GDTF DMXValue ("128/1", "32768/2") as its coarse byte 0..255."""
    if not text:
        return 0
    value, _, size = text.partition("/")
    try:
        number = int(float(value))
        bytes_ = int(size) if size else 1
    except ValueError:
        return 0
    if bytes_ > 1:
        number >>= 8 * (bytes_ - 1)
    return max(0, min(255, number))


def xyy_to_hex(text: str | None) -> str | None:
    """A GDTF ColorCIE ("x,y,Y") as #rrggbb, brightest component full; None when unreadable."""
    parts = [_float(p) for p in (text or "").split(",")]
    if len(parts) < 2 or parts[0] is None or not parts[1]:
        return None
    x, y = parts[0], parts[1]
    big_y = 1.0
    big_x = x * big_y / y
    big_z = (1 - x - y) * big_y / y
    linear = [
        3.2406 * big_x - 1.5372 * big_y - 0.4986 * big_z,
        -0.9689 * big_x + 1.8758 * big_y + 0.0415 * big_z,
        0.0557 * big_x - 0.2040 * big_y + 1.0570 * big_z,
    ]
    linear = [max(0.0, c) for c in linear]
    peak = max(linear)
    if peak <= 0:
        return None
    out = []
    for c in linear:
        c /= peak
        c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        out.append(round(max(0.0, min(1.0, c)) * 255))
    return "#{:02x}{:02x}{:02x}".format(*out)


def _wheels(root: ElementTree.Element) -> dict[str, list[ElementTree.Element]]:
    """Wheel name -> its slots, in order (WheelSlotIndex 1 is the first)."""
    out = {}
    for node in root.iter():
        if _local(node.tag) == "Wheel" and node.get("Name"):
            out[node.get("Name")] = _children(node, "Slot")
    return out


def _ranges(points: list[tuple[int, dict]]) -> list[dict]:
    """(from, value) points in channel order -> [{from, to, **value}], each to the next's from."""
    points = sorted(points, key=lambda p: p[0])
    out = []
    for i, (start, value) in enumerate(points):
        end = points[i + 1][0] - 1 if i + 1 < len(points) else 255
        if end < start or value is None:
            continue
        out.append({"from": start, "to": end, **value})
    return out


def _sets_or_function(function: ElementTree.Element) -> list[tuple[int, ElementTree.Element]]:
    """A function's channel sets with their start values; the function itself when it has none."""
    sets = _children(function, "ChannelSet")
    if sets:
        return [(dmx_value(s.get("DMXFrom")), s) for s in sets]
    return [(dmx_value(function.get("DMXFrom")), function)]


def shutter_ranges(logical: ElementTree.Element) -> list[dict]:
    points: list[tuple[int, dict | None]] = []
    for function in _children(logical, "ChannelFunction"):
        attribute = function.get("Attribute") or ""
        name = (function.get("Name") or "").lower()
        if "Strobe" in attribute or "Pulse" in attribute or "strobe" in name:
            low = _float(function.get("PhysicalFrom"))
            high = _float(function.get("PhysicalTo"))
            # a real rate in Hz, or the usual slow to fast when the GDTF leaves the default 0..1
            if low is None or high is None or max(low, high) < 1.5 or max(low, high) > 100:
                low, high = 1.0, 20.0
            # the 3D view draws up to MAX_STROBE_HZ (schemas.ShutterRange); a faster strobe is
            # drawn at that rate rather than refused
            low, high = min(low, MAX_STROBE_HZ), min(high, MAX_STROBE_HZ)
            points.append(
                (
                    dmx_value(function.get("DMXFrom")),
                    {"kind": "strobe", "hz_from": max(0.1, low), "hz_to": max(0.1, high)},
                )
            )
            continue
        for start, node in _sets_or_function(function):
            label = f"{node.get('Name') or ''} {function.get('Name') or ''}".lower()
            kind = "closed" if ("close" in label or "off" in label.split()) else "open"
            points.append((start, {"kind": kind}))
    return _ranges(points)


def wheel_ranges(logical: ElementTree.Element, wheels: dict, *, gobo: bool) -> list[dict]:
    points: list[tuple[int, dict | None]] = []
    numbers: dict[str, int] = {}
    for function in _children(logical, "ChannelFunction"):
        slots = wheels.get(function.get("Wheel") or "")
        sets = _children(function, "ChannelSet")
        if not slots or not sets:
            # a spin or a wheel we can't read: nothing known over this function's range
            points.append((dmx_value(function.get("DMXFrom")), None))
            continue
        for node in sets:
            index = int(_float(node.get("WheelSlotIndex")) or 0)
            start = dmx_value(node.get("DMXFrom"))
            if not 1 <= index <= len(slots):
                points.append((start, None))
                continue
            slot = slots[index - 1]
            if gobo:
                name = slot.get("Name") or ""
                media = slot.get("MediaFileName") or ""
                if not media and "open" in name.lower():
                    points.append((start, {"gobo": 0}))
                else:
                    number = numbers.setdefault(media or name or str(index), len(numbers) + 1)
                    points.append((start, {"gobo": min(number, 64), "name": name[:60] or None}))
            else:
                colour = xyy_to_hex(slot.get("Color"))
                points.append((start, {"colour": colour} if colour else None))
    out = _ranges(points)
    for r in out:
        if r.get("name") is None:
            r.pop("name", None)
    return out


def mode_extras(
    root: ElementTree.Element, channels: list[ElementTree.Element], first_offset
) -> dict:
    """For one DMX mode: {"ranges": {...}, "channels": {attribute: offset}, "cells": [...],
    "cell_offsets": set}. ``channels`` are the mode's DMXChannels of its first DMX break and
    ``first_offset(channel)`` gives a channel's first slot (None for a virtual one)."""
    wheels = _wheels(root)
    ranges: dict[str, list] = {}
    found: dict[str, int] = {}
    by_geometry: dict[str, dict[str, int]] = {}
    for channel in channels:
        offset = first_offset(channel)
        if offset is None:
            continue
        logical = next((n for n in channel if _local(n.tag) == "LogicalChannel"), None)
        if logical is None:
            continue
        attribute = logical.get("Attribute") or ""
        if attribute in SHUTTER_ATTRIBUTES and "shutter" not in found:
            got = shutter_ranges(logical)
            if got:
                found["shutter"], ranges["shutter"] = offset, got
        elif attribute in COLOUR_WHEEL_ATTRIBUTES and "color_wheel" not in found:
            got = wheel_ranges(logical, wheels, gobo=False)
            if any("colour" in r for r in got):
                found["color_wheel"] = offset
                ranges["color_wheel"] = [r for r in got if "colour" in r]
        elif attribute in GOBO_WHEEL_ATTRIBUTES and "gobo_wheel" not in found:
            got = wheel_ranges(logical, wheels, gobo=True)
            if got:
                found["gobo_wheel"], ranges["gobo_wheel"] = offset, got
        cell_attribute = CELL_ATTRIBUTES.get(attribute)
        geometry = channel.get("Geometry") or ""
        if cell_attribute and geometry:
            by_geometry.setdefault(geometry, {}).setdefault(cell_attribute, offset)
    # Cells: more than one geometry with a colour of its own (a dimmer alone per geometry is a
    # cell too, when there are several). The one geometry carrying only a dimmer while the others
    # carry colour is the fixture's master, not a cell.
    coloured = {g: a for g, a in by_geometry.items() if set(a) - {"dimmer"}}
    groups = (
        coloured
        if len(coloured) > 1
        else (by_geometry if len(by_geometry) > 1 and not coloured else {})
    )
    cells = [
        [{"offset": o, "attribute": a} for a, o in sorted(attrs.items(), key=lambda kv: kv[1])]
        for attrs in sorted(groups.values(), key=lambda attrs: min(attrs.values()))
    ][:MAX_CELLS]
    cell_offsets = {c["offset"] for cell in cells for c in cell}
    return {
        "ranges": ranges,
        "channels": found,
        "cells": cells if len(cells) > 1 else [],
        "cell_offsets": cell_offsets if len(cells) > 1 else set(),
    }
