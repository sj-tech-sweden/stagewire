"""Rename selected rows from a pattern and set one column on all of them (issue #334).

Works on a channel list's inputs (channels) and outputs (buses). The rules live here so they
have unit tests; the route in ``router`` loads the rows, writes them in one commit and publishes.

**Names from a pattern** (``pattern_names``): ``prefix``, then a number (``start``, ``step``,
zero padded to ``pad`` digits) unless ``number`` is off, then a suffix that cycles through
``alternate``. With an alternation the number moves on once per full cycle, so a kit's toms read
``Tom 1 L``, ``Tom 1 R``, ``Tom 2 L``, ... and overheads without a number read ``OH L``, ``OH R``.

**Stereo pairs.** A linked pair is two rows, but the secondary leg's name, colour, group and 48V
follow its primary (``console.SHARED_FIELDS``). A secondary in the selection is therefore left out
of the numbering and of a shared column (its primary's change is mirrored onto it); one chosen
without its primary is refused, as editing it by hand is.

**One column** (``set``): only the columns listed in ``CHANNEL_FIELDS`` / ``BUS_FIELDS``. A bus's
mode and role are left out on purpose: they change the console's bus budget, which is checked per
bus where they are edited.
"""

from __future__ import annotations

CHANNEL_FIELDS = (
    "instrument_group",
    "phantom_power",
    "stand_type",
    "device",
    "input_type",
    "color_code",
    "tap_point",
)
BUS_FIELDS = ("color_code", "tap_point", "connector")

MAX_ROWS = 256


def pattern_names(
    count: int,
    prefix: str = "",
    *,
    start: int = 1,
    step: int = 1,
    pad: int = 0,
    number: bool = True,
    alternate: list[str] | None = None,
) -> list[str]:
    """``count`` names from the pattern, in row order (see the module doc)."""
    cycle = [a.strip() for a in alternate or [] if a and a.strip()]
    names = []
    for i in range(count):
        parts = [prefix.strip()] if prefix.strip() else []
        if number:
            value = start + (i // len(cycle) if cycle else i) * step
            text = str(abs(value)).zfill(max(pad, 0))
            parts.append(f"-{text}" if value < 0 else text)
        if cycle:
            parts.append(cycle[i % len(cycle)])
        names.append(" ".join(parts))
    return names
