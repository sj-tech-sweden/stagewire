"""Stagewire hex colour → colour ID used by Mixing Station.

``map_palette_colour`` reads the connected console's own palette (any mixer). ``map_gld_colour``
is the fallback for when the palette cannot be read or has no recognisable colour names: it only
knows the four IDs confirmed from a real GLD scene. In both, a colour that is not close to any
known entry is skipped rather than guessed — the desk keeps its current colour in that case.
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

# What each palette *name* looks like. Several swatches per name because a console's "Blue" is
# rarely #0000ff (and Stagewire's own blue is a light #039be5); the nearest swatch wins. This is
# the vocabulary used to recognise a console's colours by name, so a mixer whose palette order
# differs from the GLD's (CQ: White 0, Red 1, Orange 2, Yellow 3, Green 4, Blue 5, Purple 6)
# still gets the right id.
_NAMED_SWATCHES: dict[str, tuple[tuple[int, int, int], ...]] = {
    "white": ((0xFF, 0xFF, 0xFF),),
    "red": ((0xFF, 0x00, 0x00), (0xE5, 0x39, 0x35)),
    "orange": ((0xFF, 0xA5, 0x00), (0xF9, 0xA8, 0x25), (0xFB, 0x8C, 0x00)),
    "amber": ((0xF9, 0xA8, 0x25),),
    "yellow": ((0xFF, 0xFF, 0x00), (0xFD, 0xD8, 0x35)),
    "green": ((0x00, 0xFF, 0x00), (0x00, 0x80, 0x00), (0x42, 0xA4, 0x5C)),
    "cyan": ((0x00, 0xFF, 0xFF),),
    "blue": ((0x00, 0x00, 0xFF), (0x03, 0x9B, 0xE5), (0x1E, 0x88, 0xE5)),
    "purple": ((0x80, 0x00, 0x80), (0x8E, 0x24, 0xAA)),
    "magenta": ((0xFF, 0x00, 0xFF),),
    "pink": ((0xF0, 0x62, 0x92),),
    "grey": ((0x80, 0x80, 0x80),),
    "gray": ((0x80, 0x80, 0x80),),
}


def _parse_rgb(value: str | None) -> tuple[int, int, int] | None:
    """``#rrggbb`` / ``#rgb`` / a colour name from ``_NAMES`` as an RGB triple, else None."""
    if not value:
        return None
    text = str(value).strip().lower()
    text = _NAMES.get(text, text).removeprefix("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    if len(text) != 6:
        return None
    try:
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    except ValueError:
        return None


def _nearest(rgb: tuple[int, int, int], candidates) -> int | None:
    """Id of the candidate ``(id, swatch)`` closest to ``rgb``, or None beyond ``_MAX_DISTANCE``."""
    best_id, best_distance = None, None
    for color_id, swatch in candidates:
        distance = sum((a - b) ** 2 for a, b in zip(rgb, swatch, strict=True)) ** 0.5
        if best_distance is None or distance < best_distance:
            best_id, best_distance = color_id, distance
    return best_id if best_distance is not None and best_distance <= _MAX_DISTANCE else None


def palette_is_named(palette: list[tuple[str, int]]) -> bool:
    """Whether at least one palette entry can be recognised by name."""
    return any(name.strip().lower() in _NAMED_SWATCHES for name, _ in palette)


def map_palette_colour(value: str | None, palette: list[tuple[str, int]]) -> int | None:
    """Stagewire colour -> the id of the nearest colour the connected console offers.

    ``palette`` is ``(name, id)`` pairs from Mixing Station's ``cfg.color`` definition. Entries
    whose name is not in ``_NAMED_SWATCHES`` are ignored.
    """
    rgb = _parse_rgb(value)
    if rgb is None:
        return None
    return _nearest(
        rgb,
        [
            (color_id, swatch)
            for name, color_id in palette
            for swatch in _NAMED_SWATCHES.get(name.strip().lower(), ())
        ],
    )


def map_gld_colour(value: str | None) -> int | None:
    """Legacy fixed GLD table (only the four confirmed ids)."""
    rgb = _parse_rgb(value)
    if rgb is None:
        return None
    return _nearest(rgb, _GLD_COLOURS)
