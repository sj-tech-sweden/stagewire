"""Stagewire hex colour → GLD colour ID used by Mixing Station.

Only the four IDs confirmed from a real GLD scene are mapped. A colour that is
not close to any of them is skipped rather than guessed — the desk keeps its
current colour in that case.
"""

_GLD_COLOURS = ((1, (0xE5, 0x39, 0x35)), (3, (0xF9, 0xA8, 0x25)), (4, (0x03, 0x9B, 0xE5)), (7, (0xFF, 0xFF, 0xFF)))
_NAMES = {
    "red": "#ff0000",
    "orange": "#ffa500",
    "yellow": "#ffff00",
    "blue": "#0000ff",
    "white": "#ffffff",
    "grey": "#808080",
    "gray": "#808080",
}
_MAX_DISTANCE = 120


def map_gld_colour(value: str | None) -> int | None:
    if not value:
        return None
    text = str(value).strip().lower()
    text = _NAMES.get(text, text).removeprefix("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    if len(text) != 6:
        return None
    try:
        rgb = tuple(int(text[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None
    best_id, best_distance = None, None
    for color_id, reference in _GLD_COLOURS:
        distance = sum((a - b) ** 2 for a, b in zip(rgb, reference, strict=True)) ** 0.5
        if best_distance is None or distance < best_distance:
            best_id, best_distance = color_id, distance
    return best_id if best_distance is not None and best_distance <= _MAX_DISTANCE else None
