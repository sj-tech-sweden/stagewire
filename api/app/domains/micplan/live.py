"""Who is on which mic in each song of an *accepted* plan: the table Link follows during a show.

Link applies live names **locally**: it watches Ontime's running cue itself and writes the name
for that cue to Mixing Station, so a show keeps working when the venue's internet drops. The API
therefore does not decide "what is playing now"; it only precomputes, per song, which channel
carries which name, and pushes that small table to Link (``ontime.live``). Link caches it on disk.

The per-song rule mirrors ``solver.solve`` (same precedence: pin, then role mic, then the accepted
shared mic) but works from the *accepted* assignment instead of searching, so a name change in
Ontime never moves a singer to another mic behind the user's back.
"""

from __future__ import annotations

from app.domains.micplan.parsing import Song


def song_mics(
    song: Song,
    *,
    pins: dict[str, str],
    role_mics: dict[str, str],
    assignments: dict[str, str],
    ignored: set[str],
) -> list[tuple[str, str]]:
    """``[(person key, mic id)]`` for one song (see ``_placed``; this drops the own-mic flag)."""
    return [
        (person, mic_id)
        for person, mic_id, _own, _sings in _placed(
            song, pins=pins, role_mics=role_mics, assignments=assignments, ignored=ignored
        )
    ]


def _placed(
    song: Song,
    *,
    pins: dict[str, str],
    role_mics: dict[str, str],
    assignments: dict[str, str],
    ignored: set[str],
) -> list[tuple[str, str, bool, bool]]:
    """``[(person key, mic id, own, sings)]`` for one song, in written order, each person once.

    ``own`` is True when the person is on a mic that is theirs for good (pinned, or playing a role
    that has its own mic, like the piano) as opposed to a shared mic the plan hands around.
    ``sings`` is False for someone who only plays (see the last rule below).

    - A pinned person is on their own mic.
    - A soloist who is also this song's player of a role is on the role mic (once per role mic;
      a second person at the same piano falls through to their shared mic, like the solver).
    - Other soloists are on the mic the user accepted for them; with no accepted mic they get
      none (the default channel name stays).
    - Someone a role field lists who is not one of the song's soloists (a pianist who never sings)
      is still who sits at that role's mic, so they are placed there with ``sings`` False, unless a
      soloist already took that mic. Sound crew and the console both need to know who is there;
      the flag lets the crew's plan say they do not sing. Shared mics are only ever for soloists.
    """
    out: list[tuple[str, str, bool, bool]] = []
    seen: set[str] = set()
    role_taken: set[str] = set()

    def add(person: str, mic_id: str, own: bool, sings: bool = True) -> None:
        if person not in seen:
            seen.add(person)
            out.append((person, mic_id, own, sings))

    for person in song.soloists:
        if person in ignored:
            continue
        if person in pins:
            add(person, pins[person], True)
            continue
        role_mic = next(
            (mic for role, mic in role_mics.items() if person in song.roles.get(role, ())), None
        )
        if role_mic is not None and role_mic not in role_taken:
            role_taken.add(role_mic)
            add(person, role_mic, True)
            continue
        shared = assignments.get(person)
        if shared:
            add(person, shared, False)
    for role, mic_id in role_mics.items():
        if mic_id in role_taken:
            continue
        player = next(
            (p for p in song.roles.get(role, ()) if p not in seen and p not in ignored), None
        )
        if player is not None:
            role_taken.add(mic_id)
            add(player, mic_id, True, sings=False)
    return out


def live_songs(
    songs: list[Song],
    *,
    pins: dict[str, str],
    role_mics: dict[str, str],
    assignments: dict[str, str],
    ignored: set[str],
    display: dict[str, str],
    number_of: dict[str, int],
) -> dict[str, list[dict]]:
    """The per-song table Link follows (see ``live_tables``, which also says which mics are own)."""
    return live_tables(
        songs,
        pins=pins,
        role_mics=role_mics,
        assignments=assignments,
        ignored=ignored,
        display=display,
        number_of=number_of,
    )[0]


def live_tables(
    songs: list[Song],
    *,
    pins: dict[str, str],
    role_mics: dict[str, str],
    assignments: dict[str, str],
    ignored: set[str],
    display: dict[str, str],
    number_of: dict[str, int],
) -> tuple[dict[str, list[dict]], dict[str, set[int]], dict[str, set[int]]]:
    """``(table, own, plays_only)``.

    ``table`` is ``{event_id: [{"channel_number": n, "name": "Anna / Bo", "persons": [keys]}]}``.
    Songs with no mics are omitted. Two people on one mic in one song (a double-booked piano) are
    joined with " / " so the strip shows both instead of one silently winning. ``persons`` carries
    their keys (what person presets are looked up by; Link applies a preset only when exactly one
    person is on the mic). A mic id that is no longer a channel of the list is dropped: there is no
    strip to name. The table is what Link gets, unchanged by anything below.

    ``own`` is ``{event_id: {channel numbers}}``: mics where **everyone** on them in that song is
    on their own mic (pinned, or a role like the piano). They are active mics like any other, named
    on the console as usual, but nobody has to be handed them, so the crew's mic-change lists
    leave them out.

    ``plays_only`` is ``{event_id: {channel numbers}}``: mics where nobody on them sings in that
    song (the pianist at the piano). They are in ``table`` like everyone, so the console names
    them; the crew's plan uses this to say they do not sing.
    """
    table: dict[str, list[dict]] = {}
    own: dict[str, set[int]] = {}
    plays_only: dict[str, set[int]] = {}
    for song in songs:
        by_number: dict[int, list[str]] = {}
        keys_by_number: dict[int, list[str]] = {}
        shared_numbers: set[int] = set()
        singing_numbers: set[int] = set()
        for person, mic_id, is_own, sings in _placed(
            song, pins=pins, role_mics=role_mics, assignments=assignments, ignored=ignored
        ):
            number = number_of.get(mic_id)
            if not number:
                continue
            names = by_number.setdefault(number, [])
            shown = display.get(person) or person
            if shown not in names:
                names.append(shown)
            # Keyed by person, not by shown name: two different people who share a display name on
            # one mic are still two people (a preset must not be applied to a double-booked mic).
            keys = keys_by_number.setdefault(number, [])
            if person not in keys:
                keys.append(person)
            if not is_own:
                shared_numbers.add(number)
            if sings:
                singing_numbers.add(number)
        if by_number:
            table[song.event_id] = [
                {
                    "channel_number": number,
                    "name": " / ".join(names),
                    "persons": keys_by_number.get(number, []),
                }
                for number, names in sorted(by_number.items())
            ]
            own[song.event_id] = set(by_number) - shared_numbers
            plays_only[song.event_id] = set(by_number) - singing_numbers
    return table, own, plays_only


def people_of(name: str | None) -> list[str]:
    """The people a table name stands for: ``"Anna / Bo"`` is Anna and Bo (``""``/None is nobody).

    ``live_tables`` joins everyone on one mic with " / ", so splitting on it recovers the set. The
    same split is mirrored in ``web/src/utils/micPlanOverview.js`` and the display changeover.
    """
    return [p.strip() for p in (name or "").split(" / ") if p.strip()]


def moved_people(before: str | None, after: str | None) -> tuple[list[str], list[str]]:
    """``(arriving, leaving)`` between two names of one mic, compared as SETS of people.

    This is the one definition of "a mic change" shared by every view (crew lists, Ontime's
    ``Mikbyten``, handovers, Overview, report, display): a change exists only when someone
    **arrives** on the mic (a handover from the leaving person(s), or a pickup from idle). People
    who merely leave a shared mic (``Anna / Bo`` -> ``Anna``) are not a change, because the mic
    stays where it is; and ``Anna`` -> ``Anna / Bo`` is only Bo picking it up, not Anna handing
    anything over.
    """
    old, new = people_of(before), people_of(after)
    return [p for p in new if p not in old], [p for p in old if p not in new]


def _changes(
    now_names: dict[int, str],
    upcoming: list[dict],
    label_of: dict[int, str],
    own: set[int] | None = None,
) -> list[dict]:
    """Mics in ``upcoming`` where someone new takes over (``from`` None = nobody left, a pickup).

    The rule, the same in every view: a handover (A -> B) and an idle pickup (nobody -> B) both
    count, because the right person must fetch the right mic. A mic in ``own`` never counts: it
    belongs to its place, not to a person (a pinned person's mic, or a role mic like the piano,
    which stays where it is even when a different player sits there song by song). The console and
    the crew's plan still say who is on it; only the hand-over lists leave it out. Shared mics are
    compared as sets of people (see ``moved_people``): ``to`` holds only who arrives and ``from``
    only who left, so ``Anna / Bo`` -> ``Bo / Cia`` is ``Anna`` -> ``Cia``.
    """
    own = own or set()
    out: list[dict] = []
    for e in upcoming:
        number = e["channel_number"]
        if number in own:
            continue
        arriving, leaving = moved_people(now_names.get(number), e["name"])
        if not arriving:
            continue
        out.append(
            {
                "number": number,
                "label": label_of.get(number, f"Ch {number}"),
                "from": " / ".join(leaving) or None,
                "to": " / ".join(arriving),
            }
        )
    return out


def song_changes(
    order: list[str],
    table: dict[str, list[dict]],
    label_of: dict[int, str],
    own: dict[str, set[int]] | None = None,
) -> dict[str, list[dict]]:
    """For every song, the mics that change hands compared with the **previous** song.

    The first song compares with nothing, so all its (non-own) mics are pickups from idle. Mics
    that merely go idle are not listed: the crew needs to know whom to hand a mic to. This is what
    the ``Mikbyten`` field in Ontime holds, so the sound crew sees the handovers on Ontime's own
    screens.
    """
    out: dict[str, list[dict]] = {}
    previous: dict[int, str] = {}
    for song_id in order:
        entries = table.get(song_id, [])
        out[song_id] = _changes(previous, entries, label_of, (own or {}).get(song_id))
        previous = {e["channel_number"]: e["name"] for e in entries}
    return out


def handovers(
    order: list[str],
    table: dict[str, list[dict]],
    label_of: dict[int, str],
    own: dict[str, set[int]] | None = None,
) -> list[dict]:
    """Who gives a mic to whom: the same mic moving from one person to another between songs.

    Derived from ``song_changes`` (same "own/role mics are never handed over" rule) keeping only
    the changes where the mic **was held** by someone in the previous song (``from`` is set), so a
    mic that was idle and is simply picked up is not a handover. Compared with the *immediately*
    preceding song: a mic that sits idle for a song in between starts a fresh pickup, not a
    handover. Each item is ``{event_id, number, label, from, to}`` in running order; a shared mic
    is named as the plan names it (``"Anna / Bo"``). Nothing is stored: it is recomputed from the
    accepted table, so it follows every existing ``micplan.upsert`` for free.
    """
    out: list[dict] = []
    for song_id, changes in song_changes(order, table, label_of, own).items():
        out.extend({"event_id": song_id, **c} for c in changes if c["from"])
    return out


def format_changes(changes: list[dict]) -> str:
    """``Mic 1: Anna → Cia; Mic 3: Dan`` (a mic that was idle shows only the new person)."""
    parts = []
    for change in changes:
        label = " ".join(str(change["label"]).split()) or f"Ch {change['number']}"
        who = f"{change['from']} → {change['to']}" if change["from"] else str(change["to"])
        parts.append(f"{label}: {who}")
    return "; ".join(parts)


def next_switch(
    order: list[str],
    table: dict[str, list[dict]],
    current_id: str | None,
    label_of: dict[int, str],
    own: dict[str, set[int]] | None = None,
) -> dict:
    """What the crew must change for the **next** song, given the running one.

    ``order`` is every playable song id in running order and ``table`` the ``live_songs`` result.
    Returns ``{"now": id|None, "next": id|None, "changes": [...]}`` where each change is a mic whose
    person differs from the running song's: ``{number, label, from, to}`` (``from`` is None when the
    mic was idle). Mics that merely go idle are not listed: the crew only needs to know whom to
    hand a mic to, and an own or role mic is never handed over (see ``_changes``). With
    nothing running, "next" is the first song; a running song the plan does not know has no known
    next.
    """
    if current_id is None:
        upcoming = order[0] if order else None
    elif current_id in order:
        position = order.index(current_id) + 1
        upcoming = order[position] if position < len(order) else None
    else:
        upcoming = None
    now_names = {e["channel_number"]: e["name"] for e in table.get(current_id or "", [])}
    changes = _changes(
        now_names, table.get(upcoming or "", []), label_of, (own or {}).get(upcoming or "")
    )
    return {"now": current_id, "next": upcoming, "changes": changes}
