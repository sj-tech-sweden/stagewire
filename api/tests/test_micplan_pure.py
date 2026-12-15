"""Pure-logic tests for the mic plan: parsing, the ``Ljud`` block and the solver.

The rundown fixture mirrors a real Ontime 4.16 export: custom-field keys keep their capitals,
cues repeat, a group sits in ``flatOrder``, and names are separated by commas and ``&``.
"""

from app.domains.micplan import ontime_block
from app.domains.micplan.live import live_songs, song_mics
from app.domains.micplan.parsing import (
    Song,
    parse_rundown,
    person_key,
    resolve_field_key,
    split_names,
)
from app.domains.micplan.solver import Mic, MicPref, solve

CUSTOM_FIELDS = {
    "Ljud": {"type": "text", "label": "Ljud"},
    "Solist": {"type": "text", "label": "Solist"},
    "Pianist": {"type": "text", "label": "Pianist"},
}


def _event(event_id, title, cue, solist=None, pianist=None, ljud=None, **extra):
    custom = {}
    if solist is not None:
        custom["Solist"] = solist
    if pianist is not None:
        custom["Pianist"] = pianist
    if ljud is not None:
        custom["Ljud"] = ljud
    return {"id": event_id, "type": "event", "title": title, "cue": cue, "custom": custom, **extra}


def _rundown(*entries):
    return {
        "entries": {e["id"]: e for e in entries},
        "order": [e["id"] for e in entries],
        "flatOrder": [e["id"] for e in entries],
        "revision": 3,
    }


# --- parsing -------------------------------------------------------------------------------


def test_split_names_is_linear_on_a_long_run_of_spaces():
    # a name field of thousands of spaces with no separator used to cost quadratic time
    import time

    text = "Anna" + " " * 50_000 + "x"
    started = time.perf_counter()
    assert [k for k, _ in split_names(text)] == ["anna x"]
    assert time.perf_counter() - started < 1.0
    keys = [k for k, _ in split_names("  Anna  and   Bo ,Cy+Di ;Ed")]
    assert keys == ["anna", "bo", "cy", "di", "ed"]


def test_split_names_handles_commas_ampersand_and_och():
    assert [k for k, _ in split_names("Julia & Karoline")] == ["julia", "karoline"]
    assert [k for k, _ in split_names("Fidde, Mikaela,  Lisa , X")] == [
        "fidde",
        "mikaela",
        "lisa",
        "x",
    ]
    assert [k for k, _ in split_names("Cissi/Inglis")] == ["cissi", "inglis"]
    assert [k for k, _ in split_names("Anna och Kalle")] == ["anna", "kalle"]


def test_names_are_exact_after_trim_and_case_so_mikael_is_not_mikaela():
    assert person_key("  LISA ") == person_key("lisa")
    assert person_key("Mikael") != person_key("Mikaela")
    # a repeat in one cell collapses to one person, keeping the first spelling
    assert split_names("Lisa, lisa") == [("lisa", "Lisa")]


def test_split_names_ignores_non_text_and_blanks():
    assert split_names(None) == []
    assert split_names(" , & ") == []


def test_resolve_field_key_is_case_insensitive_on_key_or_label():
    assert resolve_field_key(CUSTOM_FIELDS, "solist") == "Solist"
    assert resolve_field_key(CUSTOM_FIELDS, " LJUD ") == "Ljud"
    assert resolve_field_key({"abc": {"label": "Solist"}}, "solist") == "abc"
    assert resolve_field_key(CUSTOM_FIELDS, "nope") is None
    assert resolve_field_key(None, "Solist") is None


def test_parse_rundown_keeps_only_playable_events_in_order_by_event_id():
    rundown = _rundown(
        _event("a", "Intro", "1"),
        _event("b", "Song B", "7", solist="Lisa, Mikael", pianist="Cissi", ljud="Fiol"),
        {"id": "g", "type": "group", "title": "Extra"},
        _event("c", "Song C", "7", solist="Julia & Karoline"),  # same cue as B on purpose
        _event("d", "Skipped", "9", solist="Pelle", skip=True),
    )
    parsed = parse_rundown(rundown, solist_key="Solist", role_keys=["Pianist"], write_key="Ljud")
    assert [s.event_id for s in parsed.songs] == ["a", "b", "c"]
    # positions count every playable event, so gaps between songs are real
    assert [s.position for s in parsed.songs] == [0, 1, 2]
    song_b = parsed.songs[1]
    assert song_b.soloists == ["lisa", "mikael"]
    assert song_b.roles == {"Pianist": ["cissi"]}
    assert song_b.ljud == "Fiol"
    assert parsed.display["julia"] == "Julia"
    assert "pelle" not in parsed.display


# --- the Ljud block ------------------------------------------------------------------------


def test_format_block_lists_person_and_mic():
    assert ontime_block.format_block([("Lisa", "Mic 3"), ("Fidde", "Mic 1")]) == (
        "[Mic: Lisa:Mic 3, Fidde:Mic 1]"
    )
    assert ontime_block.format_block([]) == ""


def test_format_block_strips_characters_that_would_break_the_block():
    assert ontime_block.format_block([("Lisa", "Mic ] 3\n")]) == "[Mic: Lisa:Mic 3]"


def test_replace_block_appends_after_existing_free_text():
    assert ontime_block.replace_block("Fiol", "[Mic: Lisa:Mic 3]") == "Fiol [Mic: Lisa:Mic 3]"
    assert ontime_block.replace_block("", "[Mic: Lisa:Mic 3]") == "[Mic: Lisa:Mic 3]"


def test_replace_block_replaces_only_the_block_and_can_remove_it():
    text = "Banjo, Banjolele [Mic: Lisa:Mic 3] Basen dominant"
    out = ontime_block.replace_block(text, "[Mic: Lisa:Mic 4]")
    assert out == "Banjo, Banjolele Basen dominant [Mic: Lisa:Mic 4]"
    assert ontime_block.replace_block(out, "") == "Banjo, Banjolele Basen dominant"
    # idempotent: re-applying the same block never grows the text
    assert ontime_block.replace_block(out, "[Mic: Lisa:Mic 4]") == out


def test_has_changed_detects_any_edit_since_the_preview():
    assert not ontime_block.has_changed("Fiol", " Fiol ")
    assert ontime_block.has_changed("Fiol", "Fiol, Cello")
    assert ontime_block.has_changed("Fiol [Mic: A:Mic 1]", "Fiol [Mic: A:Mic 2]")


# --- solver --------------------------------------------------------------------------------


def _songs(*lines, roles=None):
    """Build songs from solist lists; ``roles`` is {index: {role: [people]}}."""
    roles = roles or {}
    return [
        Song(
            event_id=f"s{i}",
            title=f"Song {i}",
            cue=str(i),
            position=i,
            soloists=list(names),
            roles=roles.get(i, {}),
        )
        for i, names in enumerate(lines)
    ]


def _mics(n):
    return [Mic(id=f"m{i}", label=f"Mic {i}") for i in range(1, n + 1)]


def _no_one_shares(plan, songs):
    """Hard rule: nobody sharing a mic ever sings in the same song."""
    by_song = {}
    for use in plan.uses:
        by_song.setdefault(use.song_id, []).append(use)
    for uses in by_song.values():
        mics = [u.mic_id for u in uses]
        assert len(mics) == len(set(mics)), uses


REAL_SHOW = [
    ["fidde", "mikaela", "lisa", "x"],
    ["thord"],
    ["lisa", "mikael"],
    ["julia", "karoline"],
    ["eva", "lisa", "karoline", "julia"],
    ["eva", "lisa", "karoline", "cissi"],
    ["david"],
    ["julia", "david", "mikael", "pelle"],
    ["lisa"],
    ["rikard", "mikaela"],
    ["fidde", "eva", "lisa", "karoline", "julia"],
    ["eva", "lisa", "karoline", "cissi"],
]


def test_real_show_needs_exactly_five_mics_and_nobody_shares_a_song():
    songs = _songs(*REAL_SHOW)
    plan = solve(songs, _mics(5))
    assert plan.feasible and plan.exact
    assert len(set(plan.assignments.values())) <= 5
    # every soloist got a mic and each person kept one mic across all their songs
    assert set(plan.assignments) == {p for line in REAL_SHOW for p in line}
    _no_one_shares(plan, songs)


def test_too_few_mics_is_reported_with_how_many_are_needed():
    songs = _songs(*REAL_SHOW)
    plan = solve(songs, _mics(4))
    assert not plan.feasible
    assert plan.needed_mics == 5
    assert plan.unassigned  # someone is left without a mic
    assert any(w.kind == "unassigned" for w in plan.warnings)


def test_no_mics_ticked_is_infeasible_not_a_crash():
    plan = solve(_songs(["a"]), [])
    assert not plan.feasible
    assert plan.unassigned == ["a"]


def test_a_mic_is_shared_by_people_on_different_songs():
    # two quiet songs between each solo leave a real gap, so one mic is enough and preferred
    songs = _songs(["a"], [], [], ["b"], [], [], ["c"])
    plan = solve(songs, _mics(2))
    assert plan.feasible
    assert len(set(plan.assignments.values())) == 1  # fewest mics wins when nothing else differs


def test_changeover_gap_spreads_back_to_back_people_over_two_mics():
    # a then b immediately; a spare mic exists, so the hand-over on one mic is avoided
    songs = _songs(["a"], ["b"])
    plan = solve(songs, _mics(2))
    assert plan.assignments["a"] != plan.assignments["b"]


def test_changeover_is_only_soft_so_a_single_mic_still_works_and_warns():
    songs = _songs(["a"], ["b"])
    plan = solve(songs, _mics(1))
    assert plan.feasible
    assert plan.assignments["a"] == plan.assignments["b"]
    assert any(w.kind == "tight_changeover" for w in plan.warnings)


def test_ignored_names_take_no_mic():
    songs = _songs(["a", "x"])
    plan = solve(songs, _mics(1), ignored={"x"})
    assert plan.feasible and "x" not in plan.assignments


def test_permanent_pin_is_exclusive_and_does_not_need_the_mic_to_be_ticked():
    songs = _songs(["pelle", "a"], ["b"])
    plan = solve(songs, _mics(1), pins={"pelle": "guitar"})
    assert plan.feasible
    pelle_uses = [u for u in plan.uses if u.person == "pelle"]
    assert [u.mic_id for u in pelle_uses] == ["guitar"] and pelle_uses[0].via == "pin"
    # the pinned mic is never lent to anyone else
    assert all(u.mic_id != "guitar" for u in plan.uses if u.person != "pelle")


def test_pinned_mic_that_is_ticked_is_removed_from_the_shared_pool():
    songs = _songs(["a"], ["b"])
    plan = solve(songs, _mics(1), pins={"pelle": "m1"})
    assert not plan.feasible  # the only ticked mic belongs to Pelle


def test_two_pinned_people_in_one_song_on_one_mic_is_flagged():
    songs = _songs(["a", "b"])
    plan = solve(songs, _mics(2), pins={"a": "m1", "b": "m1"})
    assert any(w.kind == "mic_double_booked" for w in plan.warnings)


def test_role_mic_is_used_only_in_songs_where_the_person_is_that_songs_pianist():
    # cissi plays in song 0 (piano mic) but only sings in song 1 (shared mic).
    songs = _songs(
        ["cissi", "a"],
        ["cissi", "a"],
        roles={0: {"Pianist": ["cissi"]}, 1: {"Pianist": ["julia"]}},
    )
    plan = solve(songs, _mics(2), role_mics={"Pianist": "piano"})
    assert plan.feasible
    by = {(u.song_id, u.person): u for u in plan.uses}
    assert by[("s0", "cissi")].mic_id == "piano" and by[("s0", "cissi")].via == "role"
    assert by[("s1", "cissi")].via == "shared" and by[("s1", "cissi")].mic_id != "piano"
    _no_one_shares(plan, songs)


def test_role_person_does_not_count_against_shared_mics_in_that_song():
    # three singers but one is at the piano: two shared mics are enough
    songs = _songs(["a", "b", "c"], roles={0: {"Pianist": ["c"]}})
    plan = solve(songs, _mics(2), role_mics={"Pianist": "piano"})
    assert plan.feasible


def test_two_pianists_in_one_song_double_book_the_piano_mic_without_failing():
    songs = _songs(["a", "b"], roles={0: {"Pianist": ["a", "b"]}})
    plan = solve(songs, _mics(2), role_mics={"Pianist": "piano"})
    assert plan.feasible
    assert any(w.kind == "mic_double_booked" for w in plan.warnings)
    _no_one_shares(plan, songs)


def test_previous_assignment_is_kept_when_still_valid():
    songs = _songs(["a", "b"], ["c"])
    previous = {"a": "m2", "b": "m1", "c": "m3"}
    plan = solve(songs, _mics(3), previous=previous)
    assert plan.assignments == previous


def test_previous_assignment_yields_only_where_a_new_song_forces_a_conflict():
    # a and c shared m1 earlier; a new song now has them singing together
    songs = _songs(["a"], ["c"], ["a", "c"])
    previous = {"a": "m1", "c": "m1"}
    plan = solve(songs, _mics(2), previous=previous)
    assert plan.feasible
    assert plan.assignments["a"] != plan.assignments["c"]
    _no_one_shares(plan, songs)


def test_search_budget_degrades_to_best_found_instead_of_hanging():
    songs = _songs(*([[f"p{n}" for n in range(6)]] + [[f"q{n}"] for n in range(30)]))
    plan = solve(songs, _mics(8), node_budget=5)
    assert any(w.kind == "search_budget" for w in plan.warnings) or plan.exact


# --- live names ----------------------------------------------------------------------------


def _live(songs, **kw):
    kw.setdefault("pins", {})
    kw.setdefault("role_mics", {})
    kw.setdefault("assignments", {})
    kw.setdefault("ignored", set())
    return live_songs(
        songs,
        display=kw.pop("display", {"anna": "Anna", "bo": "Bo", "cia": "Cia"}),
        number_of=kw.pop("number_of", {"m1": 1, "m2": 2, "piano": 9}),
        **kw,
    )


def test_a_singer_is_named_on_their_accepted_mic_only_in_their_own_songs():
    songs = _songs(["anna", "bo"], ["cia"])
    table = _live(songs, assignments={"anna": "m1", "bo": "m2", "cia": "m1"})
    assert table["s0"] == [
        {"channel_number": 1, "name": "Anna", "persons": ["anna"]},
        {"channel_number": 2, "name": "Bo", "persons": ["bo"]},
    ]
    # Cia shares Anna's mic but sings later: in song 1 the mic carries Cia, Bo's mic is idle.
    assert table["s1"] == [{"channel_number": 1, "name": "Cia", "persons": ["cia"]}]


def test_a_song_with_no_one_on_a_mic_has_no_entry_so_every_strip_keeps_its_default_name():
    songs = _songs(["anna"], [])
    assert "s1" not in _live(songs, assignments={"anna": "m1"})


def test_a_singer_without_an_accepted_mic_gets_no_name_instead_of_a_guess():
    assert _live(_songs(["anna"]), assignments={}) == {}


def test_ignored_people_are_never_named():
    songs = _songs(["anna", "x"])
    table = _live(songs, assignments={"anna": "m1", "x": "m2"}, ignored={"x"})
    assert table["s0"] == [{"channel_number": 1, "name": "Anna", "persons": ["anna"]}]


def test_a_pin_wins_over_the_accepted_mic_and_a_role_mic_over_both():
    songs = _songs(
        ["anna", "bo"],
        ["anna", "bo"],
        roles={0: {"Pianist": ["bo"]}},
    )
    table = _live(
        songs,
        pins={"anna": "m2"},
        role_mics={"Pianist": "piano"},
        assignments={"anna": "m1", "bo": "m1"},
    )
    # song 0: Anna on her pin, Bo plays piano so he is on the piano mic
    assert {e["channel_number"]: e["name"] for e in table["s0"]} == {2: "Anna", 9: "Bo"}
    # song 1: Bo is not the pianist any more, so his shared mic applies
    assert {e["channel_number"]: e["name"] for e in table["s1"]} == {2: "Anna", 1: "Bo"}


def test_a_pianist_who_never_sings_is_still_who_sits_at_the_piano_mic():
    # the sound crew and the console both need to know who is at the piano, singing or not
    songs = _songs(["anna"], roles={0: {"Pianist": ["cia"]}})
    table = _live(songs, role_mics={"Pianist": "piano"}, assignments={"anna": "m1"})
    assert table["s0"] == [
        {"channel_number": 1, "name": "Anna", "persons": ["anna"]},
        {"channel_number": 9, "name": "Cia", "persons": ["cia"]},
    ]


def test_a_non_singing_player_is_flagged_plays_only_and_never_displaces_a_soloist():
    from app.domains.micplan.live import live_tables

    kw = {
        "pins": {},
        "role_mics": {"Pianist": "piano"},
        "assignments": {"anna": "m1"},
        "ignored": set(),
        "display": {"anna": "Anna", "cia": "Cia"},
        "number_of": {"m1": 1, "piano": 9},
    }
    # Cia only plays: on the piano mic, flagged plays-only, and own (no hand-over)
    songs = _songs(["anna"], roles={0: {"Pianist": ["cia"]}})
    _table, own, plays_only = live_tables(songs, **kw)
    assert plays_only["s0"] == {9} and own["s0"] == {9}
    # Anna sings AND plays the piano: she takes the mic, Cia (also listed) does not displace her
    songs = _songs(["anna"], roles={0: {"Pianist": ["anna", "cia"]}})
    table, _own, plays_only = live_tables(songs, **kw)
    assert [e["name"] for e in table["s0"]] == ["Anna"] and plays_only["s0"] == set()
    # an ignored person is never placed
    songs = _songs([], roles={0: {"Pianist": ["cia"]}})
    table, _own, _po = live_tables(songs, **{**kw, "ignored": {"cia"}})
    assert table == {}


def test_a_soloist_who_also_plays_is_named_on_the_role_mic():
    songs = _songs(["anna"], roles={0: {"Pianist": ["anna"]}})
    table = _live(songs, role_mics={"Pianist": "piano"}, assignments={"anna": "m1"})
    assert table["s0"] == [{"channel_number": 9, "name": "Anna", "persons": ["anna"]}]


def test_two_people_on_one_mic_in_one_song_are_both_shown():
    songs = _songs(["anna", "bo"])
    table = _live(songs, pins={"anna": "m1", "bo": "m1"})
    # both people are named, and both keys are reported so a preset is withheld (not exactly one)
    assert table["s0"] == [{"channel_number": 1, "name": "Anna / Bo", "persons": ["anna", "bo"]}]


def test_a_mic_that_is_no_longer_a_channel_of_the_list_is_dropped():
    songs = _songs(["anna"])
    assert _live(songs, assignments={"anna": "gone"}) == {}


def test_each_person_appears_once_per_song_even_if_listed_twice():
    songs = _songs(["anna"], roles={0: {"Pianist": ["anna"]}})
    assert song_mics(
        songs[0],
        pins={},
        role_mics={"Pianist": "piano"},
        assignments={"anna": "m1"},
        ignored=set(),
    ) == [("anna", "piano")]


# --- the crew's "next mic switch" ----------------------------------------------------------

from app.domains.micplan.live import next_switch  # noqa: E402

ORDER = ["s1", "s2", "s3"]
TABLE = {
    "s1": [{"channel_number": 1, "name": "Anna"}, {"channel_number": 2, "name": "Bo"}],
    "s2": [{"channel_number": 1, "name": "Cia"}, {"channel_number": 2, "name": "Bo"}],
    "s3": [{"channel_number": 1, "name": "Dan"}],
}
LABELS = {1: "Mic 1", 2: "Mic 2"}


def test_only_mics_whose_person_changes_are_listed_for_the_next_song():
    switch = next_switch(ORDER, TABLE, "s1", LABELS)
    assert switch["now"] == "s1" and switch["next"] == "s2"
    # Bo keeps mic 2, so only mic 1 changes hands
    assert switch["changes"] == [{"number": 1, "label": "Mic 1", "from": "Anna", "to": "Cia"}]


def test_a_mic_that_is_idle_now_shows_no_from_and_a_mic_that_goes_idle_is_not_listed():
    switch = next_switch(ORDER, TABLE, "s2", LABELS)
    assert switch["next"] == "s3"
    assert switch["changes"] == [{"number": 1, "label": "Mic 1", "from": "Cia", "to": "Dan"}]
    idle = next_switch(ORDER, {**TABLE, "s2": [TABLE["s2"][1]]}, "s3", LABELS)
    assert idle["next"] is None and idle["changes"] == []


def test_with_nothing_running_the_next_song_is_the_first_and_every_mic_is_new():
    switch = next_switch(ORDER, TABLE, None, LABELS)
    assert switch["now"] is None and switch["next"] == "s1"
    assert [c["from"] for c in switch["changes"]] == [None, None]


def test_a_running_song_the_plan_does_not_know_has_no_known_next():
    switch = next_switch(ORDER, TABLE, "zzz", LABELS)
    assert switch["next"] is None and switch["changes"] == []


from app.domains.micplan.live import format_changes, handovers, song_changes  # noqa: E402


def test_song_changes_compare_each_song_with_the_previous_one():
    changes = song_changes(ORDER, TABLE, LABELS)
    # first song: everything is new; then only the mic that changed hands; then Dan replaces Cia
    assert [c["to"] for c in changes["s1"]] == ["Anna", "Bo"] and all(
        c["from"] is None for c in changes["s1"]
    )
    assert changes["s2"] == [{"number": 1, "label": "Mic 1", "from": "Anna", "to": "Cia"}]
    assert changes["s3"] == [{"number": 1, "label": "Mic 1", "from": "Cia", "to": "Dan"}]


def test_handovers_are_person_to_person_on_the_same_mic_between_consecutive_songs():
    found = handovers(ORDER, TABLE, LABELS)
    # first-song pickups are not handovers; Bo keeps mic 2; mic 1 goes Anna -> Cia -> Dan
    assert [(h["event_id"], h["label"], h["from"], h["to"]) for h in found] == [
        ("s2", "Mic 1", "Anna", "Cia"),
        ("s3", "Mic 1", "Cia", "Dan"),
    ]
    # an own/role mic is never handed over, and an idle song in between breaks the chain
    assert handovers(ORDER, TABLE, LABELS, {"s2": {1}})[0]["event_id"] == "s3"
    gap = {"s1": TABLE["s1"], "s3": TABLE["s3"]}
    assert handovers(ORDER, gap, LABELS) == []


def test_a_song_with_nobody_has_no_changes_and_the_next_one_starts_fresh():
    table = {"s1": TABLE["s1"], "s3": TABLE["s3"]}  # s2 has no singers
    changes = song_changes(ORDER, table, LABELS)
    assert changes["s2"] == []
    # s3 is compared with the empty s2, so its mic counts as new
    assert changes["s3"] == [{"number": 1, "label": "Mic 1", "from": None, "to": "Dan"}]


def test_changes_are_formatted_as_one_readable_line():
    changes = song_changes(ORDER, TABLE, LABELS)
    assert format_changes(changes["s1"]) == "Mic 1: Anna; Mic 2: Bo"
    assert format_changes(changes["s2"]) == "Mic 1: Anna → Cia"
    assert format_changes([]) == ""
    messy = [{"number": 4, "label": " Mic   4 ", "from": None, "to": "Eva"}]
    assert format_changes(messy) == "Mic 4: Eva"


def test_two_different_people_with_the_same_display_name_on_one_mic_are_two_persons():
    """Regression: persons was only appended when the *shown name* was new, so two people called
    Anna on one mic looked like one person and got a preset on a double-booked mic."""
    songs = _songs(["a1", "a2"])
    table = _live(
        songs,
        pins={"a1": "m1", "a2": "m1"},
        display={"a1": "Anna", "a2": "Anna"},
    )
    (entry,) = table["s0"]
    assert entry["name"] == "Anna" and entry["persons"] == ["a1", "a2"]


# --- own mics are active but not mic changes -----------------------------------------------

from app.domains.micplan.live import live_tables  # noqa: E402


def _tables(songs, **kw):
    kw.setdefault("pins", {})
    kw.setdefault("role_mics", {})
    kw.setdefault("assignments", {})
    kw.setdefault("ignored", set())
    return live_tables(
        songs,
        display={"anna": "Anna", "bo": "Bo", "pelle": "Pelle", "pia": "Pia"},
        number_of={"m1": 1, "m2": 2, "guitar": 8, "piano": 9},
        **kw,
    )


def test_pinned_and_role_mics_are_own_and_shared_mics_are_not():
    songs = _songs(["anna", "pelle", "pia"], roles={0: {"piano": ["pia"]}})
    table, own, _plays_only = _tables(
        songs,
        pins={"pelle": "guitar"},
        role_mics={"piano": "piano"},
        assignments={"anna": "m1"},
    )
    # all three are active mics in the table Link follows
    assert sorted(e["channel_number"] for e in table["s0"]) == [1, 8, 9]
    # but only the shared one is something that has to be handed over
    assert own["s0"] == {8, 9}


def test_a_shared_mic_with_a_pin_on_it_is_not_own():
    # two people on one mic where one of them is pinned there: it is still a hand-over question
    songs = _songs(["anna", "pelle"])
    table, own, _plays_only = _tables(songs, pins={"pelle": "m1"}, assignments={"anna": "m1"})
    assert [e["name"] for e in table["s0"]] == ["Anna / Pelle"]
    assert own["s0"] == set()


def test_own_mics_are_left_out_of_the_change_lists_even_when_the_player_changes():
    order = ["s0", "s1"]
    table = {
        "s0": [{"channel_number": 1, "name": "Anna", "persons": ["anna"]}],
        "s1": [
            {"channel_number": 1, "name": "Bo", "persons": ["bo"]},
            {"channel_number": 8, "name": "Pelle", "persons": ["pelle"]},
        ],
    }
    labels = {1: "Mic 1", 8: "Guitar"}
    own = {"s1": {8}}
    # Pelle's own mic was idle: not a change. Bo takes Anna's shared mic: a change.
    switch = next_switch(order, table, "s0", labels, own)
    assert [c["to"] for c in switch["changes"]] == ["Bo"]
    assert [c["to"] for c in song_changes(order, table, labels, own)["s1"]] == ["Bo"]
    # without the own information (an older caller) nothing is hidden
    assert [c["to"] for c in song_changes(order, table, labels)["s1"]] == ["Bo", "Pelle"]
    # a role mic like the piano stays put even when a different player sits there song by song:
    # still no hand-over, whoever was on it before
    cia = {"channel_number": 8, "name": "Cia", "persons": ["cia"]}
    taken = {**table, "s0": [*table["s0"], cia]}
    assert [c["to"] for c in song_changes(order, taken, labels, own)["s1"]] == ["Bo"]


def test_shared_mics_compare_as_sets_and_only_report_who_moves():
    """Anna / Bo -> Anna is Bo leaving (no change); Anna -> Anna / Bo is Bo picking up; a partial
    swap reports only the people who actually move."""

    def one(before: str, after: str):
        order = ["a", "b"]
        table = {
            "a": [{"channel_number": 1, "name": before}],
            "b": [{"channel_number": 1, "name": after}],
        }
        return song_changes(order, table, LABELS)["b"], handovers(order, table, LABELS)

    assert one("Anna / Bo", "Anna") == ([], [])
    changes, hand = one("Anna", "Anna / Bo")
    assert changes == [{"number": 1, "label": "Mic 1", "from": None, "to": "Bo"}]
    assert hand == []  # nobody gave the mic away: Bo picked it up
    changes, hand = one("Anna / Bo", "Bo / Cia")
    assert changes == [{"number": 1, "label": "Mic 1", "from": "Anna", "to": "Cia"}]
    assert [(h["from"], h["to"]) for h in hand] == [("Anna", "Cia")]
    # an unchanged shared mic, even written in another order, is no change
    assert one("Anna / Bo", "Bo / Anna") == ([], [])


def test_an_idle_pickup_counts_but_an_own_mic_never_does_in_any_change_list():
    order = ["s0", "s1", "s2"]
    # mic 1 idle in s1 then picked up in s2 (a pickup); mic 8 is a role mic played by Pia, then Cia
    table = {
        "s0": [
            {"channel_number": 1, "name": "Anna"},
            {"channel_number": 8, "name": "Pia"},
        ],
        "s1": [{"channel_number": 8, "name": "Cia"}],
        "s2": [{"channel_number": 1, "name": "Bo"}, {"channel_number": 8, "name": "Pia"}],
    }
    own = {"s0": {8}, "s1": {8}, "s2": {8}}
    labels = {1: "Mic 1", 8: "Piano"}
    changes = song_changes(order, table, labels, own)
    assert changes["s1"] == []  # piano changes player: still not a change; Anna's mic just idles
    assert changes["s2"] == [{"number": 1, "label": "Mic 1", "from": None, "to": "Bo"}]
    assert handovers(order, table, labels, own) == []


# --- mic preferences (docs/ontime-mic-plan.md): soft, never beat a hard rule ------------------


def test_a_person_gets_the_mic_that_is_preferred_for_them():
    songs = _songs(["anna"], ["bob"])
    assert solve(songs, _mics(3)).assignments["bob"] == "m2"  # the default, for comparison
    plan = solve(songs, _mics(3), mic_prefs={"m3": MicPref(person_key="bob", priority=3)})
    assert plan.feasible and plan.assignments["bob"] == "m3"


def test_a_person_named_on_two_mics_gets_the_stronger_wish():
    songs = _songs(["anna"], ["bob"])
    prefs = {"m1": MicPref(person_key="anna", priority=2), "m2": MicPref("anna", 4)}
    assert solve(songs, _mics(2), mic_prefs=prefs).assignments["anna"] == "m2"


def test_a_wish_gives_way_to_the_hard_rule_and_to_a_costlier_move():
    """Anna and Bob sing together, so they cannot share. Bob is already on m1 (moving him costs
    20); a priority-1 wish (5) is not worth that, so Anna takes the other mic."""
    songs = _songs(["anna", "bob"])
    plan = solve(
        songs,
        _mics(2),
        previous={"bob": "m1"},
        mic_prefs={"m1": MicPref(person_key="anna", priority=1)},
    )
    _no_one_shares(plan, songs)
    assert (plan.assignments["bob"], plan.assignments["anna"]) == ("m1", "m2")


def test_a_general_priority_makes_that_mic_the_one_to_use():
    songs = _songs(["anna"], ["bob"])
    assert solve(songs, _mics(2)).assignments["anna"] == "m1"  # default
    plan = solve(songs, _mics(2), mic_prefs={"m2": MicPref(priority=4)})
    # the best mic is used first, and (one mic, a gap song-to-song) the other singer takes m1
    assert plan.assignments["anna"] == "m2"
    assert plan.assignments["bob"] == "m1"


def test_general_ranks_only_matter_relative_to_each_other():
    songs = _songs(["anna"], ["bob"], ["cia"])
    prefs = {"m1": MicPref(priority=1), "m2": MicPref(priority=5), "m3": MicPref(priority=3)}
    plan = solve(songs, _mics(3), mic_prefs=prefs)
    used = set(plan.assignments.values())
    assert "m2" in used  # the best mic is always in use
    # priorities set to the same value on every mic change nothing
    same = {m.id: MicPref(priority=4) for m in _mics(3)}
    assert solve(songs, _mics(3), mic_prefs=same).assignments == solve(songs, _mics(3)).assignments


def test_a_weak_wish_does_not_move_someone_off_their_accepted_mic_but_a_strong_one_does():
    songs = _songs(["anna"], ["anna"])
    previous = {"anna": "m1"}
    weak = {"m2": MicPref(person_key="anna", priority=1)}
    strong = {"m2": MicPref(person_key="anna", priority=5)}
    assert solve(songs, _mics(2), previous=previous, mic_prefs=weak).assignments["anna"] == "m1"
    assert solve(songs, _mics(2), previous=previous, mic_prefs=strong).assignments["anna"] == "m2"


def test_preferences_never_make_a_plan_infeasible_or_unlock_a_pinned_mic():
    songs = _songs(["anna", "bob"], ["bob", "cia"])
    prefs = {"m1": MicPref(person_key="anna", priority=5), "m9": MicPref(person_key="bob")}
    plan = solve(songs, _mics(3), pins={"cia": "m1"}, mic_prefs=prefs)
    _no_one_shares(plan, songs)
    assert plan.feasible
    # m1 is cia's own mic and stays exclusive, so anna's wish for it cannot be met; m9 is not a
    # mic of this plan at all and is ignored
    assert plan.assignments["anna"] != "m1" and "m9" not in plan.assignments.values()
    # and with too few mics the answer is still "infeasible", not something that bends a rule
    tight = solve(songs, _mics(1), mic_prefs={"m1": MicPref(person_key="anna", priority=5)})
    assert not tight.feasible and tight.needed_mics == 2


def test_the_search_stays_exact_with_preferences():
    """Preferences are costs, so pruning on 'cost so far >= best' still finds the cheapest plan."""
    songs = _songs(*[[f"p{i}", f"p{i + 1}"] for i in range(6)])
    prefs = {
        "m1": MicPref(person_key="p3", priority=4),
        "m2": MicPref(priority=2),
        "m3": MicPref(person_key="p0", priority=3),
    }
    plan = solve(songs, _mics(4), mic_prefs=prefs)
    assert plan.exact and plan.feasible
    _no_one_shares(plan, songs)
    assert plan.assignments["p3"] == "m1" and plan.assignments["p0"] == "m3"


# --- manual plan and lock ----------------------------------------------------------------------


def test_forced_persons_share_their_mic_and_it_leaves_the_pool():
    # a and c never sing together, so a group of them on m1 is fine; b must not be put on m1
    songs = _songs(["a", "b"], ["c"])
    plan = solve(songs, _mics(2), forced={"a": "m1", "c": "m1"})
    assert plan.feasible
    by = {(u.song_id, u.person): u for u in plan.uses}
    assert by[("s0", "a")].mic_id == "m1" and by[("s0", "a")].via == "manual"
    assert by[("s1", "c")].mic_id == "m1" and by[("s1", "c")].via == "manual"
    assert plan.assignments == {"b": "m2"}  # b gets the only mic left, never the group's


def test_a_forced_group_that_sings_together_is_reported_not_hidden():
    songs = _songs(["a", "c"])
    plan = solve(songs, _mics(2), forced={"a": "m1", "c": "m1"})
    assert any(w.kind == "mic_double_booked" for w in plan.warnings)


def test_a_typed_name_wins_over_a_forced_entry():
    songs = _songs(["a"])
    plan = solve(songs, _mics(2), pins={"a": "m2"}, forced={"a": "m1"})
    assert plan.uses[0].mic_id == "m2" and plan.uses[0].via == "pin"


def test_lock_previous_never_moves_someone_but_an_unlocked_plan_may():
    # a and c shared m1 earlier; a new song has them together. Unlocked, c moves; locked, nobody
    # moves, so the plan cannot be made and is reported as such instead of changing a mic.
    songs = _songs(["a"], ["c"], ["a", "c"])
    previous = {"a": "m1", "c": "m1"}
    assert solve(songs, _mics(2), previous=previous).feasible
    locked = solve(songs, _mics(2), previous=previous, lock_previous=True)
    assert not locked.feasible
    assert all(mic == "m1" for mic in locked.assignments.values())


def test_lock_previous_still_places_someone_new():
    songs = _songs(["a"], ["b"])
    plan = solve(songs, _mics(2), previous={"a": "m2"}, lock_previous=True)
    assert plan.feasible and plan.assignments["a"] == "m2" and "b" in plan.assignments


def test_a_lock_does_not_block_a_manual_group_that_takes_someones_mic():
    # b holds m1 from an accepted plan; the user now puts a group on m1 by hand. The lock must not
    # make that impossible: b's mic is no longer in the shared pool, so b is placed again.
    songs = _songs(["a"], ["b"])
    plan = solve(
        songs,
        _mics(2),
        previous={"b": "m1"},
        forced={"a": "m1"},
        lock_previous=True,
    )
    assert plan.feasible and plan.assignments == {"b": "m2"}


def test_a_mic_can_be_preferred_for_several_people_who_then_share_it():
    # a and c never sing together, so both can have m3 as they wish; b is not named
    songs = _songs(["a", "b"], ["c"])
    prefs = {"m3": MicPref(person_keys=("a", "c"), priority=5)}
    plan = solve(songs, _mics(3), mic_prefs=prefs)
    assert plan.feasible
    assert plan.assignments["a"] == plan.assignments["c"] == "m3"
    assert plan.assignments["b"] != "m3"


def test_a_preference_for_several_people_yields_where_they_sing_together():
    # a and c do sing together: soft means they cannot both have m3, and the plan stays feasible
    songs = _songs(["a", "c"])
    plan = solve(songs, _mics(3), mic_prefs={"m3": MicPref(person_keys=("a", "c"), priority=5)})
    assert plan.feasible and plan.assignments["a"] != plan.assignments["c"]


def test_a_mics_rank_and_a_wish_for_people_both_count():
    # a wants m1 (strength 5); m3 is the best mic in general (rank 5). They no longer exclude each
    # other: a gets the mic named for them, and b, who is named nowhere, gets the best one.
    songs = _songs(["a", "b"])
    prefs = {
        "m1": MicPref(person_keys=("a",), strength=5),
        "m3": MicPref(priority=5, strength=0),
    }
    plan = solve(songs, _mics(3), mic_prefs=prefs)
    assert plan.assignments["a"] == "m1" and plan.assignments["b"] == "m3"


def test_the_rank_of_a_mic_with_people_named_is_kept_apart_from_the_wish():
    # the same mic is both named for a (strength 1) and the best in general (rank 5): b, who is not
    # named, is still drawn to it by its rank, a is simply not pushed off it
    songs = _songs(["a"], ["b"])
    prefs = {"m2": MicPref(person_keys=("a",), strength=1, priority=5)}
    plan = solve(songs, _mics(3), mic_prefs=prefs)
    assert plan.assignments["a"] == "m2" and plan.assignments["b"] == "m2"
