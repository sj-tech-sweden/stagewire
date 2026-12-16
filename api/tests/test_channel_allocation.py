"""The pure rules for where a placed item's channels go (issue #323, ``channel_allocation``)."""

from app.domains.audio.channel_allocation import Slot, Want, plan_allocation

M = Want()
ST = Want(stereo=True)


def _plan(slots, wants, **kw):
    plan = plan_allocation(slots, wants, **kw)
    return [(a.kind, a.numbers, a.reuse) for a in plan.assignments], plan


def test_mono_takes_the_lowest_empty_channels_then_new_numbers_after_the_list():
    slots = [
        Slot("a", 1, empty=False),
        Slot("b", 2, empty=True),
        Slot("c", 3, empty=False),
        Slot("d", 4, empty=True),
    ]
    got, plan = _plan(slots, [M, M, M])
    # 2 and 4 are reused; the third goes after the highest number (4), not into a gap
    assert got == [("mono", [2], ["b"]), ("mono", [4], ["d"]), ("mono", [5], [None])]
    assert (plan.reused, plan.created) == (2, 1)


def test_stereo_prefers_native_strip_then_linked_pair_then_adjacent_odd_then_new_pair():
    """Covers each stereo rule in order, and that mono never takes a pair leg or a native strip."""
    native = Slot("st1", 45, empty=True, native=True)
    left = Slot("l", 5, empty=True, partner=6)
    right = Slot("r", 6, empty=True, partner=5)
    monos = [Slot(f"m{n}", n, empty=True) for n in (2, 3, 4)]
    slots = [*monos, left, right, native]

    got, _ = _plan(slots, [ST, ST, ST, ST, M])
    assert got[0] == ("native", [45], ["st1"])
    assert got[1] == ("pair", [5, 6], ["l", "r"])
    # 2+3 would start on an even number: the adjacent pair is 3+4
    assert got[2] == ("pair", [3, 4], ["m3", "m4"])
    # nothing empty left for a pair: a new one after ST 1's two numbers (45/46), on an odd start
    assert got[3] == ("pair", [47, 48], [None, None])
    # the mono takes the one left (2), not a pair leg or the native strip
    assert got[4] == ("mono", [2], ["m2"])

    # an empty old pair on an even start (2/3) can never be linked on an odd/even console: it is
    # not reused, so a place that previewed fine cannot fail when it is applied (release review)
    odd = [Slot("e2", 2, empty=True, partner=3), Slot("e3", 3, empty=True, partner=2)]
    got, _ = _plan(odd, [ST])
    assert got == [("pair", [5, 6], [None, None])]
    got, _ = _plan(odd, [ST], odd_even=False)
    assert got == [("pair", [2, 3], ["e2", "e3"])]

    # without odd/even pairing, 2+3 is a pair
    got, _ = _plan(monos, [ST], odd_even=False)
    assert got == [("pair", [2, 3], ["m2", "m3"])]


def test_new_numbers_skip_fixed_and_odd_starts_and_report_what_is_beyond_the_console():
    slots = [Slot("a", 1, empty=False), Slot("b", 2, empty=False)]
    got, plan = _plan(slots, [M, ST, ST], fixed={3, 4}, limit=6)
    # 3/4 are reserved: the mono gets 5; the next pair needs an odd start so 6 stays free
    assert got == [
        ("mono", [5], [None]),
        ("pair", [7, 8], [None, None]),
        ("pair", [9, 10], [None, None]),
    ]
    assert plan.beyond == [7, 8, 9, 10]
    # a fixed number is never used to make a pair out of empty channels either
    slots = [Slot("x", 3, empty=True), Slot("y", 4, empty=True)]
    got, _ = _plan(slots, [ST], fixed={4})
    assert got == [("pair", [5, 6], [None, None])]


def test_occupied_and_half_empty_pairs_are_left_alone():
    slots = [
        Slot("l", 1, empty=True, partner=2),
        Slot("r", 2, empty=False, partner=1),  # one leg in use: the pair is not empty
        Slot("st", 3, empty=False, native=True),
    ]
    got, _ = _plan(slots, [ST, M])
    assert got == [("pair", [5, 6], [None, None]), ("mono", [7], [None])]
