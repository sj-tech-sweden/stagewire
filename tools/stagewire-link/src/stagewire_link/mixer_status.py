"""Channel mute state read from the console, for the display screens (issue #199, phase 2d).

Mute is the channel's Main mix ``on`` flag, read per strip. ``ch.N.grp.mute.*`` is mute-group
membership instead, so it is not used. Verified against a running Mixing Station: ``ch.0.mix.on``
is a boolean and reads ``true`` for an open channel. Only real booleans count as readings: a missing
path makes the console answer with an error object, which is skipped rather than read as "muted".
"""

from collections.abc import Iterable

MUTE_PATH = "ch.{index}.mix.on"


async def read_mutes(console, numbers: Iterable[int]) -> dict[int, bool]:
    """``{channel number: muted}`` for the channel numbers that could be read."""
    muted: dict[int, bool] = {}
    for number in sorted(set(numbers)):
        try:
            value = await console.get_value(MUTE_PATH.format(index=number - 1))
        except Exception:  # noqa: BLE001 - one unreadable strip must not hide the others
            continue
        if isinstance(value, bool):
            muted[number] = not value
    return muted
