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
without its primary is refused, as editing it by hand is. A pair is numbered once, as one row: its
primary is named as the L leg (``Keys 1`` -> ``Keys 1 L``, ``pair_name``) and the secondary
follows as ``Keys 1 R``. An alternation is refused when the selection holds a pair, since a pair
already has its L and R.

A pattern that gives an empty name (no name, no number, no alternation) is refused. Clearing a
text column stores ``""``; a group or 48V must be given a value.

**One column** (``set``): only the columns listed in ``CHANNEL_FIELDS`` / ``BUS_FIELDS``, plus
``stand`` for channels: a Stockwire stand product (``{id, name}``, or a typed name with no id), set
the way the stand picker sets one row (``stand_columns``), so the bulk dialog offers the same
choices as editing one channel. A bus's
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
# cleared to "" rather than null (a row's update skips null for these)
TEXT_FIELDS = ("stand_type", "input_type", "color_code")

MAX_ROWS = 256


def stand_columns(value: object) -> dict:
    """The stand picker's write for one row (``setStand`` in the channel editor): the product id
    and name, and ``stand_type`` keeping the name for lists and exports. None clears all three."""
    pick = value if isinstance(value, dict) else {}
    name = str(pick.get("name") or "").strip() if pick else ""
    product = pick.get("id") if pick else None
    return {
        "stand_product_id": str(product) if product and name else None,
        "stand_product_name": name or None,
        "stand_type": name,
    }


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
    suffixes = cycle(alternate)
    names = []
    for i in range(count):
        parts = [prefix.strip()] if prefix.strip() else []
        if number:
            value = start + (i // len(suffixes) if suffixes else i) * step
            text = str(abs(value)).zfill(max(pad, 0))
            parts.append(f"-{text}" if value < 0 else text)
        if suffixes:
            parts.append(suffixes[i % len(suffixes)])
        names.append(" ".join(parts))
    return names


def cycle(alternate: list[str] | None) -> list[str]:
    """The alternation's suffixes, blanks dropped."""
    return [a.strip() for a in alternate or [] if a and a.strip()]


def pair_name(name: str) -> str:
    """A linked pair's primary is the L leg: ``Keys 1`` -> ``Keys 1 L`` (its secondary then reads
    ``Keys 1 R``, ``console.leg_label``). A name that already ends in `` L`` is kept."""
    return name if name.endswith(" L") or name == "L" else f"{name} L"
