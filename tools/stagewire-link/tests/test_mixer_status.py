"""Channel mute state read from the console (issue #199, phase 2d).

The console is faked: ``get_value`` answers from a dict keyed by the console path, the way
Mixing Station does. An error reply (a dict) and a failing read must never count as a reading.
"""

from stagewire_link.mixer_status import MUTE_PATH, read_mutes
from stagewire_link.engine import LINK_PROTOCOL


class FakeConsole:
    def __init__(self, values: dict):
        self.values = values
        self.asked: list[str] = []

    async def get_value(self, path: str):
        self.asked.append(path)
        if path in self.values and isinstance(self.values[path], Exception):
            raise self.values[path]
        return self.values.get(path, {"errorMsg": "Path exists has no value assigned"})


async def test_mute_is_the_inverse_of_the_main_mix_on_flag_on_the_strip_index():
    console = FakeConsole(
        {
            "ch.0.mix.on": True,   # channel 1: open
            "ch.1.mix.on": False,  # channel 2: muted
        }
    )
    assert await read_mutes(console, [1, 2]) == {1: False, 2: True}
    # channel numbers are 1-based, Mixing Station strips are 0-based
    assert console.asked == [MUTE_PATH.format(index=0), MUTE_PATH.format(index=1)]


async def test_an_error_reply_or_a_failing_read_is_not_a_reading():
    console = FakeConsole(
        {
            "ch.0.mix.on": True,
            "ch.1.mix.on": {"errorMsg": "no data"},
            "ch.2.mix.on": RuntimeError("console went away"),
        }
    )
    # channel 2 answered with an error object, channel 3 raised: neither is reported as muted
    assert await read_mutes(console, [1, 2, 3]) == {1: False}


async def test_duplicates_are_read_once_and_the_order_is_by_number():
    console = FakeConsole({"ch.4.mix.on": False, "ch.0.mix.on": True})
    assert await read_mutes(console, [5, 1, 5]) == {1: False, 5: True}
    assert console.asked == [MUTE_PATH.format(index=0), MUTE_PATH.format(index=4)]


def test_link_protocol_is_16():
    assert LINK_PROTOCOL == 16
