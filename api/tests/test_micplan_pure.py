"""Pure-logic tests for the mic plan: parsing, the ``Ljud`` block and the solver.

The rundown fixture mirrors a real Ontime 4.16 export: custom-field keys keep their capitals,
cues repeat, a group sits in ``flatOrder``, and names are separated by commas and ``&``.
"""

from app.domains.micplan import ontime_block
from app.domains.micplan.parsing import (
    Song,
    parse_rundown,
    person_key,
    resolve_field_key,
    split_names,
)
from app.domains.micplan.solver import Mic, solve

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
