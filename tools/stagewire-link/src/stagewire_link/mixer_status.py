"""Channel mute state read from the console, for the display screens (issue #199, phase 2d).

Mute is the channel's Main mix ``on`` flag, read per strip. ``ch.N.grp.mute.*`` is mute-group
membership instead, so it is not used. Verified against a running Mixing Station: ``ch.0.mix.on``
is a boolean and reads ``true`` for an open channel. Only real booleans count as readings: a missing
path makes the console answer with an error object, which is skipped rather than read as "muted".
"""

from collections.abc import Callable, Iterable

MUTE_PATH = "ch.{index}.mix.on"


async def read_mutes(
    console,
    numbers: Iterable[int],
    strip_index: Callable[[int], int | None] = lambda number: number - 1,
) -> dict[int, bool]:
    """``{channel number: muted}`` for the channel numbers that could be read.

    ``strip_index`` maps a Stagewire channel to its console strip (``ConsoleCaps.input_strip``:
    both legs of a native stereo input read its one strip); a channel with no strip is skipped.
    """
    muted: dict[int, bool] = {}
    read: dict[int, object] = {}  # strip -> its reply, so both legs of a stereo strip read once
    for number in sorted(set(numbers)):
        index = strip_index(number)
        if index is None:
            continue
        if index not in read:
            try:
                read[index] = await console.get_value(MUTE_PATH.format(index=index))
            except Exception:  # noqa: BLE001 - one unreadable strip must not hide the others
                read[index] = None
        value = read[index]
        if isinstance(value, bool):
            muted[number] = not value
    return muted
