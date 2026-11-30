"""Patch channel names and colours into a user-supplied Mixing Station scene.

Mixing Station stores a scene as a ``.msz`` ZIP containing ``preset_meta_info.json``
and one ``<type>-<name>.json`` preset. The preset schema is undocumented and large
(~250 KB for a GLD scene), so Stagewire patches a base the user exported from their
own app rather than constructing one. Only the two fields we understand are
written; scopes, routing, EQ and every other field are copied verbatim.
"""

import io
import json
import zipfile

# GLD colour IDs read from a real Mixing Station scene: 1 red, 3 yellow,
# 4 blue, 7 white, and 2 the factory default (treated as black here). Other
# IDs exist but are not mapped yet, so a far-away Stagewire colour is skipped
# rather than silently becoming the wrong colour on the desk.
_GLD_COLOURS = (
    (1, (0xE5, 0x39, 0x35)),
    (3, (0xF9, 0xA8, 0x25)),
    (4, (0x03, 0x9B, 0xE5)),
    (7, (0xFF, 0xFF, 0xFF)),
)
# Keep the threshold tight: a green or purple channel must not silently become
# "black" or "blue" just because those are the nearest known IDs.
_MAX_COLOUR_DISTANCE = 120

_NAMES = {
    "red": "#ff0000",
    "orange": "#ffa500",
    "yellow": "#ffff00",
    "green": "#008000",
    "lime": "#00ff00",
    "blue": "#0000ff",
    "navy": "#000080",
    "purple": "#800080",
    "pink": "#ffc0cb",
    "magenta": "#ff00ff",
    "cyan": "#00ffff",
    "white": "#ffffff",
    "black": "#000000",
    "grey": "#808080",
    "gray": "#808080",
    "brown": "#a52a2a",
    "silver": "#c0c0c0",
}


def _hex_to_rgb(value: str | None) -> tuple[int, int, int] | None:
    if not value:
        return None
    text = str(value).strip().lower()
    text = _NAMES.get(text, text)
    text = text.removeprefix("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    if len(text) != 6:
        return None
    try:
        return tuple(int(text[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return None


def map_gld_colour(value: str | None) -> int | None:
    """Nearest known GLD colour ID for a Stagewire hex/name, or None if unmapped."""
    rgb = _hex_to_rgb(value)
    if rgb is None:
        return None
    best_id, best_distance = None, None
    for color_id, reference in _GLD_COLOURS:
        distance = sum((a - b) ** 2 for a, b in zip(rgb, reference, strict=True)) ** 0.5
        if best_distance is None or distance < best_distance:
            best_id, best_distance = color_id, distance
    return best_id if best_distance is not None and best_distance <= _MAX_COLOUR_DISTANCE else None


def patch_mixing_station_scene(content: bytes, channels) -> bytes:
    """Return a new ``.msz`` with Stagewire names/colours patched onto inputs.

    ``channels`` items need ``channel_number``, ``source_label`` and ``color_code``.
    Raises ValueError when the base is not a Mixing Station scene ZIP.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = archive.namelist()
            scene_name = None
            scene = None
            for name in names:
                if not name.endswith(".json"):
                    continue
                try:
                    candidate = json.loads(archive.read(name))
                except (ValueError, UnicodeDecodeError):
                    continue
                is_scene = isinstance(candidate, dict) and (
                    (candidate.get("meta") or {}).get("type") == "scene"
                )
                if is_scene:
                    scene_name, scene = name, candidate
                    break
            if scene is None or scene_name is None:
                raise ValueError("No Mixing Station scene found in the base file")
            entries = [(name, archive.read(name)) for name in names]

            inputs = {
                item["ref"]["offset"]: item
                for item in scene.get("ch", [])
                if isinstance(item, dict)
                and isinstance(item.get("ref"), dict)
                and item["ref"].get("type") == 0
            }
            for channel in channels:
                number = getattr(channel, "channel_number", None) or 0
                item = inputs.get(number - 1)
                if item is None:
                    continue
                data = item.setdefault("data", {})
                name_data = data.setdefault("name", {})
                generic = name_data.setdefault("generic", {})
                label = getattr(channel, "source_label", None)
                if label:
                    generic["name"] = str(label)
                color_id = map_gld_colour(getattr(channel, "color_code", None))
                if color_id is not None:
                    generic["color"] = color_id

            patched_scene = json.dumps(scene, separators=(",", ":"), ensure_ascii=False).encode(
                "utf-8"
            )
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
                for name, raw in entries:
                    # Fixed timestamps keep the export byte-identical between the
                    # graph and legacy endpoints (their parity test compares bytes).
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    target.writestr(info, patched_scene if name == scene_name else raw)
            return output.getvalue()
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Not a Mixing Station .msz file: {exc}") from exc
