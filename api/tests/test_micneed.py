"""Pure tests for the mic-need calculation (``micplan/micneed.py``)."""

from app.domains.micplan.micneed import NeedParams, calculate
from app.domains.micplan.parsing import Song


def _songs(*lineups: list[str]) -> list[Song]:
    return [
        Song(event_id=f"s{i}", title=f"Song {i}", cue=str(i), position=i, soloists=list(lineup))
        for i, lineup in enumerate(lineups)
    ]


def _calc(songs, *, params=None, pins=None, role_mics=None, ignored=None, types=None):
    return calculate(
        songs,
        pins=pins or {},
        role_mics=role_mics or {},
        ignored=ignored or set(),
        types=types or {},
        params=params or NeedParams(gap_songs=0),
    )


def test_people_who_never_sing_together_share_a_mic():
    need = _calc(_songs(["a"], ["b"], ["c"], ["a", "b"]))
    # a and b sing together in song 3, c never meets either: 2 mics, not 3
    assert need.one_per_person == 3
    assert need.needed == 2
    assert sorted(len(m) for m in need.types[0].mics) == [1, 2]


def test_handover_gap_needs_more_mics():
    songs = _songs(["a"], ["b"], ["c"])
    assert _calc(songs, params=NeedParams(gap_songs=0)).needed == 1
    # back-to-back songs leave no time to hand a mic over: one song between is required
    assert _calc(songs, params=NeedParams(gap_songs=1)).needed == 2


def test_songs_without_soloists_count_towards_the_gap():
    # position 1 has no soloist: a (0) and b (2) have one song between them
    songs = [
        Song("s0", "0", "0", 0, ["a"]),
        Song("s1", "1", "1", 1, []),
        Song("s2", "2", "2", 2, ["b"]),
    ]
    assert _calc(songs, params=NeedParams(gap_songs=1)).needed == 1


def test_people_per_mic_cap():
    songs = _songs(["a"], ["b"], ["c"], ["d"])
    assert _calc(songs, params=NeedParams(gap_songs=0)).needed == 1
    assert _calc(songs, params=NeedParams(gap_songs=0, max_people_per_mic=2)).needed == 2
    # a cap of one is "a mic per person"
    assert _calc(songs, params=NeedParams(gap_songs=0, max_people_per_mic=1)).needed == 4


def test_mic_changes_can_save_mics():
    # a+b, b+c and c+a each sing together: an odd cycle, so three mics when everyone keeps one,
    # but never more than two people at once, so two mics when people may move between them.
    songs = _songs(["a", "b"], ["b", "c"], ["c", "a"])
    fixed = _calc(songs, params=NeedParams(gap_songs=0))
    moving = _calc(songs, params=NeedParams(gap_songs=0, allow_change=True))
    assert fixed.needed == 3
    assert moving.needed == 2
    assert moving.types[0].exact  # reached the peak, so it cannot be lower


def test_types_are_counted_separately():
    songs = _songs(["a"], ["b"])
    mixed = _calc(songs, types={"a": "headset", "b": "handheld"})
    # a and b could share, but a headset is not a handheld
    assert mixed.needed == 2
    assert [t.type for t in mixed.types] == ["handheld", "headset"]
    assert _calc(songs, types={"a": "handheld", "b": "handheld"}).needed == 1
    # an unknown type falls back to handheld
    assert _calc(songs, types={"a": "banjo"}).needed == 1


def test_pinned_ignored_and_role_people_need_no_shared_mic():
    songs = [
        Song("s0", "0", "0", 0, ["a", "x", "p"], roles={"pianist": ["p"]}),
        Song("s1", "1", "1", 1, ["b"]),
    ]
    need = _calc(
        songs,
        pins={"a": "chan-a"},
        ignored={"x"},
        role_mics={"pianist": "chan-piano"},
        params=NeedParams(gap_songs=0),
    )
    # a has an own mic, x gets none, p sings on the piano mic: only b needs a shared one
    assert need.needed == 1
    assert need.own_mics == 2
    assert need.one_per_person == 1


def test_spares_are_added_per_type_and_in_total():
    songs = _songs(["a", "b", "c", "d"])  # four at once: four mics
    need = _calc(songs, params=NeedParams(gap_songs=0, spare_mics=1, spare_percent=25))
    assert need.needed == 4
    assert need.spares == 2  # ceil(25% of 4) = 1, plus one fixed spare
    assert need.total == 6


def test_empty_show():
    need = _calc([])
    assert need.needed == 0 and need.total == 0 and need.types == []
