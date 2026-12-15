"""The channel badge and the list under a plot item (issue #325); mirrors web channelBadge.js."""

from app.domains.graph.channel_badge import badge_text, list_lines, number_ranges, shows_list


def test_numbers_run_into_ranges_and_scatter_into_a_list():
    assert number_ranges([1, 2, 3, 4, 5]) == "1–5"
    assert number_ranges([9, 1, 4]) == "1, 4, 9"
    assert number_ranges([5, 6, 1, 3, None, 3]) == "1, 3, 5–6"
    # a long scatter is cut, so the badge stays short
    assert number_ranges([1, 3, 5, 7, 9, 11]) == "1, 3, 5, …"
    assert number_ranges([]) == ""


def test_badge_names_the_main_channel_and_the_list_keeps_the_item_order():
    kit = [(1, "Kick"), (2, "Snare"), (3, "Hi-Hat"), (4, "OH L"), (5, "OH R")]
    assert badge_text(kit) == "1–5 Kick"
    assert badge_text([(4, "Vox"), (1, "Vox 2"), (9, "Vox 3")]) == "1, 4, 9 Vox"
    assert badge_text([]) == ""
    assert list_lines([(4, "Vox"), (1, "Spare")]) == ["4 Vox", "1 Spare"]


def test_the_list_is_on_by_default_from_two_channels_unless_set():
    assert shows_list(None, 1) is False
    assert shows_list(None, 2) is True
    assert shows_list(False, 5) is False
    assert shows_list(True, 1) is True
