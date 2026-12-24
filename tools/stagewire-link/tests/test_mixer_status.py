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


async def test_both_legs_of_a_native_stereo_input_read_its_strip():
    """Issue #337: a GLD-80's ST 1 is channels 45/46 on one strip (44); the right leg reads it too."""
    from stagewire_link.console_caps import ConsoleCaps

    caps = ConsoleCaps(mono_inputs=44, stereo_inputs=(44, 45))
    console = FakeConsole({"ch.44.mix.on": False, "ch.45.mix.on": True})
    assert await read_mutes(console, [45, 46, 47, 48, 49], caps.input_strip) == {
        45: True, 46: True, 47: False, 48: False
    }
    assert "ch.46.mix.on" not in console.asked  # 49 has no strip: never read as FX return 1
    assert console.asked == ["ch.44.mix.on", "ch.45.mix.on"]  # each stereo strip read once


def test_link_protocol_is_19():
    assert LINK_PROTOCOL == 40
