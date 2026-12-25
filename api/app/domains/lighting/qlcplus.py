"""QLC+ fixture definitions (.qxf) as Stagewire 3D layouts (``FixtureMode.visual``).

QLC+ ships about 1,800 fixture definitions under Apache-2.0 (resources/fixtures in the QLC+ source).
``scripts/make_qlcplus_visuals.py`` runs ``parse_qxf`` over all of them once and writes the result,
gzipped, to ``data/qlcplus_visuals.json.gz``; the API only reads that file (``library``), so a
self-hosted Stagewire needs no QLC+ checkout and no network to fill a layout.

What is read, per mode:

- ``channels``: the channels the 3D view understands (schemas.VisualAttribute). A channel's meaning
  comes from its ``Preset`` (IntensityRed, PositionPan, ...) or, without one, its ``Group``
  (Intensity with a ``Colour``, Pan/Tilt with ``Byte`` 1 for fine, Colour = colour wheel, Gobo =
  gobo wheel, Shutter). The first channel of each attribute wins.
- ``ranges``: what a shutter, colour wheel or gobo wheel value means, from the channel's
  capabilities. Shutter: open / closed / strobe (with a rate in Hz where QLC+ gives one, else a
  slow-to-fast guess of 1-20 Hz). Colour wheel: the slot colour (``Res1``). Gobo wheel: open, or a
  gobo number (1 = the first distinct gobo image on the wheel) and its name.
- ``cells``: a mode with more than one ``Head`` (a pixel bar, a multi-eye wash) lists each head's
  colour and dimmer channels, so the view draws each cell on its own; channels outside every head
  (master dimmer, strobe) stay in ``channels`` and act on all cells.
- ``beam_deg``/``beam_full_deg`` from ``Lens DegreesMin/Max`` (swapped for a big-to-small zoom),
  ``pan_deg``/``tilt_deg`` from ``Focus PanMax/TiltMax``; a mode's own ``Physical`` wins.
- ``shape``: how the 3D view draws it, from ``Type`` (Moving Head -> moving_head, LED Bar -> bar,
  ...), and ``size_mm`` from ``Dimensions`` where QLC+ has them.

Unknown capability texts are left out of ``ranges``; the view treats a value in no range as
open / white / no gobo, so a gap shows light rather than hide it.
"""

from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

NS = "{http://www.qlcplus.org/FixtureDefinition}"
DATA = Path(__file__).resolve().parent / "data" / "qlcplus_visuals.json.gz"

# Channel presets -> attribute (schemas.VisualAttribute)
PRESET_ATTRIBUTES = {
    "IntensityMasterDimmer": "dimmer",
    "IntensityDimmer": "dimmer",
    "IntensityMasterDimmerFine": "dimmer_fine",
    "IntensityDimmerFine": "dimmer_fine",
    "IntensityRed": "red",
    "IntensityGreen": "green",
    "IntensityBlue": "blue",
    "IntensityWhite": "white",
    "IntensityAmber": "amber",
    "IntensityLime": "lime",
    "IntensityUV": "uv",
    "IntensityCyan": "cyan",
    "IntensityMagenta": "magenta",
    "IntensityYellow": "yellow",
    "PositionPan": "pan",
    "PositionPanFine": "pan_fine",
    "PositionTilt": "tilt",
    "PositionTiltFine": "tilt_fine",
    "BeamZoomSmallBig": "zoom",
    "BeamZoomBigSmall": "zoom",
    # CTO / CTC mixers: DMX 0 = cold, full = warm (the 3D view's 6500 K -> 2700 K by default)
    "ColorCTOMixer": "color_temp",
    "ColorCTCMixer": "color_temp",
    "ShutterStrobeSlowFast": "shutter",
    "ShutterStrobeFastSlow": "shutter",
}
# Intensity group <Colour> -> attribute
COLOUR_ATTRIBUTES = {
    "Red": "red",
    "Green": "green",
    "Blue": "blue",
    "White": "white",
    "Amber": "amber",
    "UV": "uv",
    "Lime": "lime",
    "Cyan": "cyan",
    "Magenta": "magenta",
    "Yellow": "yellow",
    "Generic": "dimmer",
}
CELL_ATTRIBUTES = {
    "dimmer",
    "dimmer_fine",
    "red",
    "green",
    "blue",
    "white",
    "amber",
    "lime",
    "uv",
    "cyan",
    "magenta",
    "yellow",
}
SHAPES = {
    "Moving Head": "moving_head",
    "Scanner": "moving_head",
    "LED Bar (Beams)": "bar",
    "LED Bar (Pixels)": "bar",
    "Strobe": "strobe",
    "Color Changer": "par",
    "Dimmer": "par",
    "Flower": "par",
    "Effect": "par",
}
STROBE_PRESETS = {
    "StrobeSlowToFast": (1.0, 20.0),
    "StrobeFastToSlow": (20.0, 1.0),
    "StrobeRandom": (8.0, 8.0),
    "StrobeRandomSlowToFast": (1.0, 20.0),
    "StrobeRandomFastToSlow": (20.0, 1.0),
    "PulseSlowToFast": (1.0, 15.0),
    "PulseFastToSlow": (15.0, 1.0),
    "RampUpSlowToFast": (1.0, 15.0),
    "RampUpFastToSlow": (15.0, 1.0),
    "RampDownSlowToFast": (1.0, 15.0),
    "RampDownFastToSlow": (15.0, 1.0),
}
FREQUENCY_PRESETS = {
    "StrobeFrequency",
    "StrobeFreqRange",
    "PulseFrequency",
    "PulseFreqRange",
    "RampUpFrequency",
    "RampUpFreqRange",
    "RampDownFrequency",
    "RampDownFreqRange",
}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _int(value: str | None, default: int = 0) -> int:
    try:
        return int(value or default)
    except ValueError:
        return default


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def _shutter_range(cap: ElementTree.Element) -> dict | None:
    """One shutter capability as {from, to, kind, hz_from, hz_to}; None when its meaning is not
    clear enough to draw."""
    low, high = _int(cap.get("Min")), _int(cap.get("Max"), 255)
    preset = cap.get("Preset") or ""
    text = (cap.text or "").lower()
    base = {"from": low, "to": high}
    if preset == "ShutterOpen":
        return {**base, "kind": "open"}
    if preset == "ShutterClose":
        return {**base, "kind": "closed"}
    if preset in STROBE_PRESETS:
        a, b = STROBE_PRESETS[preset]
        return {**base, "kind": "strobe", "hz_from": a, "hz_to": b}
    if preset in FREQUENCY_PRESETS:
        a = _float(cap.get("Res1")) or _float(cap.get("Res")) or 5.0
        b = _float(cap.get("Res2")) or a
        return {**base, "kind": "strobe", "hz_from": a, "hz_to": b}
    if "open" in text or "on" == text.strip():
        return {**base, "kind": "open"}
    if "close" in text or "blackout" in text or text.strip() in ("off", "shutter off"):
        return {**base, "kind": "closed"}
    if "strobe" in text or "flash" in text or "pulse" in text:
        return {**base, "kind": "strobe", "hz_from": 1.0, "hz_to": 20.0}
    return None


def _colour_range(cap: ElementTree.Element) -> dict | None:
    colour = cap.get("Res1") or cap.get("Res") or ""
    text = (cap.text or "").lower()
    base = {"from": _int(cap.get("Min")), "to": _int(cap.get("Max"), 255)}
    if HEX.match(colour):
        out = {**base, "colour": colour.lower()}
        second = cap.get("Res2") or ""
        if HEX.match(second):
            out["colour2"] = second.lower()
        return out
    if "open" in text or text.strip() == "white":
        return {**base, "colour": "#ffffff"}
    return None


def _gobo_ranges(caps: list[ElementTree.Element]) -> list[dict]:
    """Gobo slots in wheel order: the same image twice (a static slot and its shake) is one gobo."""
    numbers: dict[str, int] = {}
    out = []
    for cap in caps:
        image = cap.get("Res1") or cap.get("Res") or ""
        text = (cap.text or "").strip()
        base = {"from": _int(cap.get("Min")), "to": _int(cap.get("Max"), 255)}
        if image.lower().endswith("open.png") or text.lower() in ("open", "open gobo", "no gobo"):
            out.append({**base, "gobo": 0})
            continue
        if not image:
            continue
        number = numbers.setdefault(image, len(numbers) + 1)
        out.append({**base, "gobo": number, "name": text[:60] or Path(image).stem})
    return out


class _Channel:
    def __init__(self, node: ElementTree.Element) -> None:
        self.name = node.get("Name") or ""
        self.preset = node.get("Preset") or ""
        group = node.find(f"{NS}Group")
        self.group = (group.text or "").strip() if group is not None else ""
        self.byte = _int(group.get("Byte")) if group is not None else 0
        colour = node.find(f"{NS}Colour")
        self.colour = (colour.text or "").strip() if colour is not None else ""
        self.caps = node.findall(f"{NS}Capability")

    def attribute(self) -> str | None:
        if self.preset in PRESET_ATTRIBUTES:
            return PRESET_ATTRIBUTES[self.preset]
        if self.group == "Intensity":
            base = COLOUR_ATTRIBUTES.get(self.colour or "Generic")
            if base == "dimmer" and self.byte == 1:
                return "dimmer_fine"
            return base
        if self.group in ("Pan", "Tilt"):
            return f"{self.group.lower()}{'_fine' if self.byte == 1 else ''}"
        if self.group == "Colour" and self.byte == 0:
            return "color_wheel" if any(_colour_range(c) for c in self.caps) else None
        if self.group == "Gobo" and self.byte == 0:
            return "gobo_wheel" if _gobo_ranges(self.caps) else None
        if self.group == "Shutter" and self.byte == 0:
            return "shutter" if any(_shutter_range(c) for c in self.caps) else None
        return None

    def ranges(self, attribute: str) -> list[dict]:
        if attribute == "shutter":
            if not self.caps:
                # a preset strobe channel: open at the bottom, then slow to fast
                fast = self.preset == "ShutterStrobeFastSlow"
                return [
                    {"from": 0, "to": 9, "kind": "open"},
                    {
                        "from": 10,
                        "to": 255,
                        "kind": "strobe",
                        "hz_from": 20.0 if fast else 1.0,
                        "hz_to": 1.0 if fast else 20.0,
                    },
                ]
            return [r for r in (_shutter_range(c) for c in self.caps) if r]
        if attribute == "color_wheel":
            return [r for r in (_colour_range(c) for c in self.caps) if r]
        if attribute == "gobo_wheel":
            return _gobo_ranges(self.caps)
        return []


def _physical(node: ElementTree.Element | None, into: dict) -> None:
    if node is None:
        return
    lens = node.find(f"{NS}Lens")
    if lens is not None:
        low, high = _float(lens.get("DegreesMin")), _float(lens.get("DegreesMax"))
        if low and low > 0:
            into["beam_deg"] = min(low, 180.0)
            into["beam_full_deg"] = min(high, 180.0) if high and high > 0 else None
    focus = node.find(f"{NS}Focus")
    if focus is not None:
        pan, tilt = _int(focus.get("PanMax")), _int(focus.get("TiltMax"))
        if 10 <= pan <= 720:
            into["pan_deg"] = float(pan)
        if 10 <= tilt <= 720:
            into["tilt_deg"] = float(tilt)
    dims = node.find(f"{NS}Dimensions")
    if dims is not None:
        size = [_int(dims.get(k)) for k in ("Width", "Height", "Depth")]
        if all(s > 0 for s in size):
            into["size_mm"] = size


def parse_qxf(data: bytes) -> dict | None:
    """One fixture definition: {manufacturer, model, type, modes: {name: visual}}; each visual
    also carries its ``footprint``. None for a file that is not a QLC+ fixture definition."""
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError:
        return None
    if root.tag != f"{NS}FixtureDefinition":
        return None
    maker = (root.findtext(f"{NS}Manufacturer") or "").strip()
    model = (root.findtext(f"{NS}Model") or "").strip()
    kind = (root.findtext(f"{NS}Type") or "").strip()
    if not maker or not model:
        return None
    channels = {ch.name: ch for ch in (_Channel(c) for c in root.findall(f"{NS}Channel"))}
    fixture_physical: dict = {}
    _physical(root.find(f"{NS}Physical"), fixture_physical)
    modes: dict[str, dict] = {}
    for mode in root.findall(f"{NS}Mode"):
        name = mode.get("Name")
        order = [
            (_int(c.get("Number")), (c.text or "").strip()) for c in mode.findall(f"{NS}Channel")
        ]
        if not name or not order:
            continue
        by_number = {n: channels.get(ch_name) for n, ch_name in order}
        heads = [
            [_int(h.text) for h in head.findall(f"{NS}Channel")]
            for head in mode.findall(f"{NS}Head")
        ]
        in_heads = {n for head in heads for n in head} if len(heads) > 1 else set()
        visual: dict = {"footprint": len(order)}
        found: dict[str, int] = {}
        ranges: dict[str, list] = {}
        for number, channel in sorted(by_number.items()):
            if channel is None or number in in_heads:
                continue
            attribute = channel.attribute()
            if attribute is None or attribute in found:
                continue
            found[attribute] = number + 1
            if attribute in ("shutter", "color_wheel", "gobo_wheel"):
                ranges[attribute] = channel.ranges(attribute)
        cells = []
        if len(heads) > 1:
            for head in heads:
                cell: dict[str, int] = {}
                for number in head:
                    channel = by_number.get(number)
                    attribute = channel.attribute() if channel else None
                    if attribute in CELL_ATTRIBUTES and attribute not in cell:
                        cell[attribute] = number + 1
                if cell:
                    ordered = sorted(cell.items(), key=lambda kv: kv[1])
                    cells.append([{"offset": o, "attribute": a} for a, o in ordered])
        visual["channels"] = [
            {"offset": o, "attribute": a} for a, o in sorted(found.items(), key=lambda kv: kv[1])
        ]
        if ranges:
            visual["ranges"] = ranges
        if len(cells) > 1:
            visual["cells"] = cells
        physical = dict(fixture_physical)
        _physical(mode.find(f"{NS}Physical"), physical)
        if "zoom" in found and physical.get("beam_full_deg"):
            zoom_channel = by_number.get(found["zoom"] - 1)
            if zoom_channel and zoom_channel.preset == "BeamZoomBigSmall":
                physical["beam_deg"], physical["beam_full_deg"] = (
                    physical["beam_full_deg"],
                    physical["beam_deg"],
                )
        elif physical.get("beam_full_deg") is not None:
            # no zoom channel: one beam, the narrow end of the lens
            physical.pop("beam_full_deg", None)
        if not physical.get("beam_full_deg"):
            physical.pop("beam_full_deg", None)
        if "pan" not in found:
            physical.pop("pan_deg", None)
        if "tilt" not in found:
            physical.pop("tilt_deg", None)
        visual.update(physical)
        visual["shape"] = SHAPES.get(kind, "par")
        modes[name] = visual
    if not modes:
        return None
    return {"manufacturer": maker, "model": model, "type": kind, "modes": modes}


@lru_cache(maxsize=1)
def library() -> dict[str, dict]:
    """The bundled library: "Maker\\tModel" -> parse_qxf's result ({} when the file is missing)."""
    if not DATA.exists():
        return {}
    with gzip.open(DATA, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def search(query: str, limit: int = 30) -> list[dict]:
    """Fixtures whose maker and model contain every word of ``query`` (case ignored)."""
    words = [w for w in query.lower().split() if w]
    out = []
    for key, entry in library().items():
        hay = key.lower()
        if all(w in hay for w in words):
            out.append(
                {
                    "manufacturer": entry["manufacturer"],
                    "model": entry["model"],
                    "type": entry["type"],
                    "modes": [
                        {"name": n, "footprint": v["footprint"]} for n, v in entry["modes"].items()
                    ],
                }
            )
            if len(out) >= limit:
                break
    return out


def find(manufacturer: str, model: str) -> dict | None:
    """The library fixture with exactly this maker and model (case and outer spaces ignored)."""
    return _folded().get(f"{manufacturer.strip()}\t{model.strip()}".casefold())


@lru_cache(maxsize=1)
def _folded() -> dict[str, dict]:
    return {key.casefold(): entry for key, entry in library().items()}


def mode_visual(visual: dict) -> dict:
    """A library mode's layout as FixtureMode.visual (the footprint is the mode's own)."""
    return {k: v for k, v in visual.items() if k != "footprint"}
