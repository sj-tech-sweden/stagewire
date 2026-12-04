"""How many microphones does the show need?

The mic plan (``solver.py``) assigns singers to the mics you have ticked. This module answers the
question one step earlier: given who sings in which song, how many shared mics are needed, and what
would a different set of house rules change? It never touches channels or the stored plan; it is a
pure calculation shown in the tab (and re-run whenever the rundown or a setting changes).

The rules, all per channel list (``NeedParams``):

* **Handover gap** - two people may share a mic only if at least ``gap_songs`` songs lie between
  the last song of one and the first of the other (0 = just never in the same song). Handing a mic
  over takes time.
* **People per mic** - at most this many different people on one mic (``None`` = no limit, 1 = one
  mic per person).
* **Mic changes** - by default everyone keeps one mic for the whole show (the same rule the solver
  uses). With changes allowed, a person may pick up whichever mic is free in each song, which
  needs only as many mics as are in use at once (more with a gap), at the price of people moving
  between mics.
* **Spares** - a fixed number plus a percentage of the need, reported separately.

People are grouped by **mic type** (handheld, headset, lavalier, instrument). A mic is only shared
inside one type, so each type is counted on its own.

Who needs a *shared* mic follows the solver exactly: ignored names need none, a person pinned to a
channel has their own mic, and a soloist who plays a role instrument that has a mic sings on it
in that song. Those own mics are counted, but separately, since they already exist as channels.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

from app.domains.micplan.parsing import Song
from app.domains.micplan.solver import _role_mic_for

MIC_TYPES = ("handheld", "headset", "lavalier", "instrument")
DEFAULT_TYPE = "handheld"

# Same idea as the solver's budget: a huge show degrades to "best found" instead of hanging the API.
NODE_BUDGET = 200_000


@dataclass(frozen=True)
class NeedParams:
    gap_songs: int = 1
    max_people_per_mic: int | None = None
    allow_change: bool = False
    spare_mics: int = 0
    spare_percent: int = 0


@dataclass
class TypeNeed:
    type: str
    people: list[str]  # person keys that need a shared mic of this type
    needed: int  # mics of this type
    lower_bound: int  # fewest mics any plan could use under the gap rule
    spares: int
    mics: list[list[str]] = field(default_factory=list)  # people on each mic (keys)
    exact: bool = True


@dataclass
class Need:
    params: NeedParams
    types: list[TypeNeed]
    own_mics: int  # pinned + role mics: they exist as channels, not part of the shared count
    one_per_person: int  # what you would need with no sharing at all
    needed: int  # shared mics, all types
    spares: int  # per-type percentage spares + the fixed spares
    total: int  # needed + spares
    exact: bool


def shared_use(
    songs: list[Song],
    *,
    pins: dict[str, str],
    role_mics: dict[str, str],
    ignored: set[str],
) -> tuple[dict[str, list[int]], set[str]]:
    """``person -> song positions needing a shared mic`` and the ids of the own (pin / role) mics.

    Positions are ``Song.position`` (the index among *all* playable events), so songs without a
    soloist in between still count towards the handover gap.

    Mirrors the first loop of ``solver.solve`` on purpose: the count must agree with the plan about
    who is on a shared mic when.
    """
    use: dict[str, list[int]] = {}
    own: set[str] = set()
    for song in songs:
        role_taken: set[str] = set()
        for person in song.soloists:
            if person in ignored:
                continue
            if person in pins:
                own.add(pins[person])
                continue
            role_mic = _role_mic_for(person, song, role_mics)
            if role_mic is not None and role_mic not in role_taken:
                role_taken.add(role_mic)
                own.add(role_mic)
                continue
            use.setdefault(person, []).append(song.position)
    return use, own


def _conflict(a: list[int], b: list[int], gap: int) -> bool:
    """True if some song of ``a`` and some song of ``b`` are at most ``gap`` songs apart."""
    return any(abs(x - y) <= gap for x, y in itertools.product(a, b))


def _window_bound(use: dict[str, list[int]], gap: int, song_count: int) -> int:
    """Everyone who sings inside any ``gap + 1`` consecutive songs is pairwise in conflict, so that
    many people need a mic each: the best possible answer can never be lower."""
    best = 0
    for start in range(max(song_count, 1)):
        window = range(start, start + gap + 1)
        best = max(best, sum(1 for songs in use.values() if any(s in window for s in songs)))
    return best


def _share(
    use: dict[str, list[int]], params: NeedParams, lower: int, budget: int
) -> tuple[list[list[str]], bool]:
    """Fewest mics when everyone keeps one mic all show: a graph colouring (exact backtracking
    capped by ``budget``), with an optional cap on people per mic."""
    people = sorted(use, key=lambda p: (-len(use[p]), p))
    adjacent = {
        p: {q for q in people if q != p and _conflict(use[p], use[q], params.gap_songs)}
        for p in people
    }
    # most-constrained first keeps the search short
    people.sort(key=lambda p: (-len(adjacent[p]), p))
    cap = params.max_people_per_mic
    best: list[list[str]] | None = None
    nodes = 0
    exhausted = False

    def go(index: int, groups: list[list[str]]) -> None:
        nonlocal best, nodes, exhausted
        if exhausted or (best is not None and len(best) <= lower):
            return
        nodes += 1
        if nodes > budget:
            exhausted = True
            return
        if index == len(people):
            if best is None or len(groups) < len(best):
                best = [list(g) for g in groups]
            return
        person = people[index]
        for group in groups:
            if (cap is None or len(group) < cap) and not any(q in adjacent[person] for q in group):
                group.append(person)
                go(index + 1, groups)
                group.pop()
        # a new mic only when it can still beat the best answer found so far
        if best is None or len(groups) + 1 < len(best):
            groups.append([person])
            go(index + 1, groups)
            groups.pop()

    go(0, [])
    assert best is not None  # one mic per person is always a valid colouring
    return best, not exhausted or len(best) <= lower


def free_for(
    mics: list[dict],
    person: str,
    index: int,
    song: int,
    busy: set[int],
    gap: int,
    cap: int | None,
) -> bool:
    """Can ``person`` sing on mic ``index`` in ``song``? The same person always can (unless it is
    already taken this song); anyone else needs the gap and, with a cap, room among its people."""
    mic = mics[index]
    if index in busy:
        return False
    if mic["person"] == person:
        return True
    if song - mic["last"] <= gap:
        return False
    return cap is None or person in mic["people"] or len(mic["people"]) < cap


def _change(
    use: dict[str, list[int]], params: NeedParams, song_count: int, lower: int
) -> tuple[list[list[str]], bool]:
    """Mics when people may move between mics: song by song, hand each singer a free mic.

    A mic is free for a *different* person only ``gap_songs`` songs after its last use. A person
    keeps the mic they had when it is still free (no needless moves); otherwise the most recently
    used free mic is taken (packing keeps the count down), and a new one only when none is free.
    A greedy pass: exact when it reaches the lower bound, otherwise a good answer.
    """
    gap = params.gap_songs
    cap = params.max_people_per_mic
    mics: list[dict] = []  # {"last": song index, "person": last user, "people": set}
    holding: dict[str, int] = {}  # person -> index of the mic they sang on last
    for song in range(song_count):
        singers = sorted(p for p, songs in use.items() if song in songs)
        busy: set[int] = set()

        # people who can stay on their own mic first, so nobody steals it
        order = sorted(
            singers,
            key=lambda p: (
                not (p in holding and free_for(mics, p, holding[p], song, busy, gap, cap)),
                p,
            ),
        )
        for person in order:
            choice = None
            if person in holding and free_for(mics, person, holding[person], song, busy, gap, cap):
                choice = holding[person]
            else:
                candidates = [
                    i for i in range(len(mics)) if free_for(mics, person, i, song, busy, gap, cap)
                ]
                if candidates:
                    choice = max(candidates, key=lambda i: mics[i]["last"])
            if choice is None:
                mics.append({"last": -(10**9), "person": None, "people": set()})
                choice = len(mics) - 1
            mic = mics[choice]
            mic.update(last=song, person=person)
            mic["people"].add(person)
            holding[person] = choice
            busy.add(choice)
    groups = [sorted(m["people"]) for m in mics]
    return groups, len(groups) <= lower


def calculate(
    songs: list[Song],
    *,
    pins: dict[str, str],
    role_mics: dict[str, str],
    ignored: set[str],
    types: dict[str, str],
    params: NeedParams,
) -> Need:
    """The number of shared mics per type, with the spares and the own-mic count."""
    use, own = shared_use(songs, pins=pins, role_mics=role_mics, ignored=ignored)
    span = max((s.position for s in songs), default=-1) + 1
    by_type: dict[str, dict[str, list[int]]] = {}
    for person, positions in use.items():
        kind = types.get(person)
        kind = kind if kind in MIC_TYPES else DEFAULT_TYPE
        by_type.setdefault(kind, {})[person] = positions

    results: list[TypeNeed] = []
    for kind in MIC_TYPES:
        group_use = by_type.get(kind)
        if not group_use:
            continue
        lower = _window_bound(group_use, params.gap_songs, span)
        if params.allow_change:
            groups, exact = _change(group_use, params, span, lower)
        else:
            if params.max_people_per_mic:
                # N people per mic can force more mics than the gap rule alone would
                lower = max(lower, math.ceil(len(group_use) / params.max_people_per_mic))
            groups, exact = _share(group_use, params, lower, NODE_BUDGET)
        results.append(
            TypeNeed(
                type=kind,
                people=sorted(group_use),
                needed=len(groups),
                lower_bound=lower,
                spares=math.ceil(len(groups) * params.spare_percent / 100),
                mics=groups,
                exact=exact,
            )
        )
    needed = sum(t.needed for t in results)
    spares = sum(t.spares for t in results) + params.spare_mics
    return Need(
        params=params,
        types=results,
        own_mics=len(own),
        one_per_person=len(use),
        needed=needed,
        spares=spares,
        total=needed + spares,
        exact=all(t.exact for t in results),
    )
