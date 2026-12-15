"""Assign singers to microphones.

The model, in plain words:

* Every singer keeps **one** shared mic for the whole show; a mic may serve several singers as long
  as they never sing in the same song (that is the hard constraint - a graph colouring).
* **Permanent pins** (a name typed on a channel) are fixed and *exclusive*: the mic is never lent.
* **Role mics** are tied to an Ontime field such as ``Pianist``: in a song, a soloist who is also
  that song's pianist sings on the piano mic and needs no shared mic *for that song*. In any other
  song they use their normal shared mic.
* Among valid answers we prefer (soft costs): a gap between different people on the same mic,
  keeping the previously accepted assignment, using fewer mics, and the user's **mic preferences**
  (a singer who should get a particular mic if possible, and mics that are the best ones to use
  first - see ``MicPref``).

The search is an exact backtracking with branch-and-bound, capped by a node budget so a very large
show degrades to "best found" (``exact=False``) instead of hanging the API.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from app.domains.micplan.parsing import Song

# Soft-cost weights. Changing a previously accepted mic is expensive on purpose: people rehearse
# with "their" mic, so the planner only moves someone when a hard conflict forces it or the gain
# clearly outweighs it. Adjacent songs on one mic leave no time to hand it over.
COST_CHANGED_MIC = 20
COST_ADJACENT = 10  # different people on the same mic in back-to-back songs
COST_ONE_BETWEEN = 3  # ... with a single song in between
COST_NEW_MIC = 1  # opening another mic: prefer fewer when nothing else differs
# Mic preferences (see MicPref). A singer who is not on the mic that is preferred for them pays
# COST_NOT_PREFERRED per priority point; any singer on a mic ranked below the best general mic pays
# COST_RANK per point of the difference. Both are costs (never bonuses): the branch-and-bound below
# prunes on "cost so far >= best", which is only exact while no step can lower the total.
# A priority-1 preference (5) is worth less than a gap in the show (10) and than moving someone off
# their accepted mic (20), while priority 5 (25) is worth more than both: strong means strong.
COST_NOT_PREFERRED = 5
COST_RANK = 2

NODE_BUDGET = 300_000


@dataclass(frozen=True)
class Mic:
    id: str  # channel id
    label: str  # the channel's source label (or "Mic <n>")


@dataclass(frozen=True)
class MicPref:
    """A soft preference on one mic, made of two independent parts:

    * **Rank** (``priority``, 0-5): how good this mic is, so use it first. Only the *difference*
      in rank between mics matters; 0 means "no particular rank".
    * **Wish** (``person_keys`` or the older single ``person_key``, with ``strength`` 1-5): those
      singers should get this mic if it is possible. Several people may be named for one mic (they
      share it when they never sing together); ``strength`` is how much each wish matters against
      the other soft costs (a 0 counts as 1).

    ``strength=None`` is the older single-field form, where one ``priority`` was the rank of a mic
    with nobody named and the strength of the wish when someone was named: it is read that way so
    stored preferences and callers from before the split keep their meaning.

    Neither kind overrides a hard rule: two co-singers never share a mic, a pinned (own) mic is
    never lent, and a remembered mic still costs ``COST_CHANGED_MIC`` to leave.
    """

    person_key: str | None = None
    priority: int = 0
    person_keys: tuple[str, ...] = ()
    strength: int | None = None

    @property
    def people(self) -> tuple[str, ...]:
        """Everyone this mic is preferred for (``person_key`` is the older single form)."""
        keys = [*self.person_keys, *([self.person_key] if self.person_key else [])]
        return tuple(dict.fromkeys(keys))

    @property
    def rank(self) -> int:
        """How good the mic is in general (0 = no rank)."""
        if self.people and self.strength is None:
            return 0  # older form: with people named the single priority was the wish's strength
        return self.priority

    @property
    def weight(self) -> int:
        """How much each named person's wish matters (0 when nobody is named)."""
        if not self.people:
            return 0
        return max(1, self.priority if self.strength is None else self.strength)


@dataclass
class Use:
    """One singer on one mic in one song. ``via`` says why that mic."""

    song_id: str
    person: str
    mic_id: str
    via: str  # "shared" | "pin" | "role" | "manual"


@dataclass
class PlanWarning:
    kind: str  # mic_double_booked | tight_changeover | unassigned | search_budget
    detail: dict


@dataclass
class Plan:
    feasible: bool
    assignments: dict[str, str] = field(default_factory=dict)  # person -> shared mic id
    uses: list[Use] = field(default_factory=list)
    needed_mics: int | None = None  # set when infeasible: how many shared mics would suffice
    unassigned: list[str] = field(default_factory=list)
    warnings: list[PlanWarning] = field(default_factory=list)
    cost: int = 0
    exact: bool = True  # False when the node budget ran out before the search finished


def solve(
    songs: list[Song],
    mics: list[Mic],
    *,
    pins: dict[str, str] | None = None,
    role_mics: dict[str, str] | None = None,
    ignored: set[str] | None = None,
    previous: dict[str, str] | None = None,
    mic_prefs: dict[str, MicPref] | None = None,
    forced: dict[str, str] | None = None,
    lock_previous: bool = False,
    node_budget: int = NODE_BUDGET,
) -> Plan:
    """Build a plan. ``pins`` maps person key -> mic id, ``role_mics`` role field -> mic id.

    Pinned and role mics need not be in ``mics`` (a pinned channel counts even when it is not
    ticked) but are always removed from the shared pool.

    ``mic_prefs`` maps mic id -> :class:`MicPref` (soft: it never makes a plan infeasible).

    ``forced`` is the manual plan: person key -> mic id, set by hand. Several persons may name
    the same mic (a group that shares it). Like a pin the mic leaves the shared pool, so nobody
    else is put on it, but unlike a pin the plan owns the names it writes (``via`` is
    ``manual``). Two members singing in the same song are reported as ``mic_double_booked``,
    never silently resolved. A pin (a name typed on a channel) wins over a forced entry.

    ``lock_previous`` makes ``previous`` hard: anyone who already has an accepted shared mic
    keeps it (no plan moves them), so a changed rundown can only add people. The lock holds
    only while that mic is still in the shared pool: one that was unticked, or that a manual
    group now reserves, cannot be kept, so its people are placed again. A deliberate change
    therefore never blocks itself; a lock that cannot be kept for any other reason (a new song
    puts two locked people on one mic) makes the plan infeasible, shown for information only.
    """
    pins = pins or {}
    role_mics = role_mics or {}
    ignored = ignored or set()
    previous = previous or {}
    mic_prefs = mic_prefs or {}
    forced = {p: m for p, m in (forced or {}).items() if p not in pins}

    uses: list[Use] = []
    warnings: list[PlanWarning] = []
    # person -> positions of the songs where they still need a *shared* mic.
    need: dict[str, set[int]] = {}
    # Songs' co-singers that need shared mics - the hard conflict edges.
    cliques: list[list[str]] = []

    for song in songs:
        shared_here: list[str] = []
        role_taken: dict[str, str] = {}  # role mic id -> person already on it this song
        for person in song.soloists:
            if person in ignored:
                continue
            if person in pins:
                uses.append(Use(song.event_id, person, pins[person], "pin"))
                continue
            if person in forced:
                uses.append(Use(song.event_id, person, forced[person], "manual"))
                continue
            role_mic = _role_mic_for(person, song, role_mics)
            if role_mic is not None and role_mic not in role_taken:
                role_taken[role_mic] = person
                uses.append(Use(song.event_id, person, role_mic, "role"))
                continue
            # Either not on a role, or the role mic is already taken this song (two people
            # at one piano): fall back to a shared mic; the double booking is not silent.
            if role_mic is not None:
                warnings.append(
                    PlanWarning(
                        "mic_double_booked",
                        {"song_id": song.event_id, "mic_id": role_mic, "persons": [person]},
                    )
                )
            need.setdefault(person, set()).add(song.position)
            shared_here.append(person)
        if len(shared_here) > 1:
            cliques.append(shared_here)

    warnings.extend(_double_booked(uses))

    pooled_out = set(pins.values()) | set(role_mics.values()) | set(forced.values())
    pool = [mic for mic in mics if mic.id not in pooled_out]
    people = list(need)
    adjacency: dict[str, set[str]] = {person: set() for person in people}
    for group in cliques:
        for a, b in itertools.combinations(group, 2):
            adjacency[a].add(b)
            adjacency[b].add(a)

    pool_ids = {m.id for m in pool}
    locked = {p: m for p, m in previous.items() if m in pool_ids} if lock_previous else {}
    assignment, cost, exact = _search(
        people,
        adjacency,
        need,
        [m.id for m in pool],
        previous,
        mic_prefs,
        node_budget,
        locked,
    )
    if assignment is None:
        return _infeasible(
            songs,
            uses,
            warnings,
            people,
            adjacency,
            need,
            pool,
            previous,
            mic_prefs,
            exact=exact,
            locked=locked,
        )

    for song in songs:
        for person in song.soloists:
            if person in assignment and song.position in need.get(person, ()):
                uses.append(Use(song.event_id, person, assignment[person], "shared"))
    plan = Plan(
        feasible=True,
        assignments=assignment,
        uses=uses,
        warnings=warnings,
        cost=cost,
        exact=exact,
    )
    if not exact:
        plan.warnings.append(PlanWarning("search_budget", {}))
    plan.warnings.extend(_tight_changeovers(songs, uses))
    return plan


def _role_mic_for(person: str, song: Song, role_mics: dict[str, str]) -> str | None:
    """The role mic this person plays at in this song (first matching role), if any."""
    for role, mic_id in role_mics.items():
        if person in song.roles.get(role, ()):
            return mic_id
    return None


def _double_booked(uses: list[Use]) -> list[PlanWarning]:
    """Two people on one pinned / role mic in the same song cannot both sing into it."""
    seen: dict[tuple[str, str], list[str]] = {}
    for use in uses:
        seen.setdefault((use.song_id, use.mic_id), []).append(use.person)
    return [
        PlanWarning("mic_double_booked", {"song_id": song, "mic_id": mic, "persons": persons})
        for (song, mic), persons in seen.items()
        if len(persons) > 1
    ]


def _tight_changeovers(songs: list[Song], uses: list[Use]) -> list[PlanWarning]:
    """Report back-to-back hand-overs on one mic (informational; they are only a soft cost)."""
    position = {song.event_id: song.position for song in songs}
    by_mic: dict[str, list[tuple[int, str]]] = {}
    for use in uses:
        by_mic.setdefault(use.mic_id, []).append((position[use.song_id], use.person))
    out: list[PlanWarning] = []
    for mic_id, entries in by_mic.items():
        entries.sort()
        for (pos_a, who_a), (pos_b, who_b) in itertools.pairwise(entries):
            if who_a != who_b and pos_b - pos_a <= 1:
                out.append(
                    PlanWarning(
                        "tight_changeover",
                        {"mic_id": mic_id, "from": who_a, "to": who_b, "position": pos_b},
                    )
                )
    return out


def _gap_cost(a: set[int], b: set[int]) -> int:
    """Soft cost of two people sharing a mic, from how close their songs get."""
    closest = min(abs(i - j) for i in a for j in b)
    if closest == 1:
        return COST_ADJACENT
    if closest == 2:
        return COST_ONE_BETWEEN
    return 0


def _search(
    people: list[str],
    adjacency: dict[str, set[str]],
    need: dict[str, set[int]],
    pool: list[str],
    previous: dict[str, str],
    mic_prefs: dict[str, MicPref],
    node_budget: int,
    locked: dict[str, str] | None = None,
) -> tuple[dict[str, str] | None, int, bool]:
    """Exact DFS + branch-and-bound. Returns ``(assignment | None, cost, exact)``."""
    locked = locked or {}
    if not people:
        return {}, 0, True
    if not pool:
        return None, 0, True

    # People with a remembered mic go first so they get it back before anyone else could take it;
    # then the most constrained (highest degree, most songs) - the classic DSATUR-style order that
    # makes dead ends show up early.
    ordered = sorted(
        people,
        key=lambda p: (p not in previous, -len(adjacency[p]), -len(need[p]), p),
    )
    pair_cost: dict[tuple[str, str], int] = {}

    def pair(a: str, b: str) -> int:
        key = (a, b) if a < b else (b, a)
        if key not in pair_cost:
            pair_cost[key] = _gap_cost(need[a], need[b])
        return pair_cost[key]

    # What each person wants (their strongest request wins if several mics name them) and how good
    # each mic is in general. Built once: the search calls ``pref_cost`` for every branch.
    wants: dict[str, tuple[str, int]] = {}
    general: dict[str, int] = {}
    for mic_id, pref in mic_prefs.items():
        for key in pref.people:
            if key not in wants or pref.weight > wants[key][1]:
                wants[key] = (mic_id, pref.weight)
        if pref.rank > 0:
            general[mic_id] = pref.rank
    best_rank = max((general.get(mic, 0) for mic in pool), default=0)

    def pref_cost(person: str, mic: str) -> int:
        """Soft cost of putting ``person`` on ``mic`` from the preferences (always >= 0)."""
        cost = (best_rank - general.get(mic, 0)) * COST_RANK
        want = wants.get(person)
        if want is not None and want[0] != mic:
            cost += want[1] * COST_NOT_PREFERRED
        return cost

    def mic_signature(mic: str) -> tuple:
        """Everything that can make one unused mic differ from another (besides its id)."""
        named = tuple(sorted((p, w) for p, (m, w) in wants.items() if m == mic))
        return (general.get(mic, 0), named)

    best: dict[str, str] | None = None
    best_cost = 10**9
    nodes = 0
    exhausted = False
    assigned: dict[str, str] = {}
    members: dict[str, list[str]] = {mic: [] for mic in pool}

    def go(index: int, cost: int) -> None:
        nonlocal best, best_cost, nodes, exhausted
        if exhausted or cost >= best_cost:
            return
        if index == len(ordered):
            best, best_cost = dict(assigned), cost
            return
        nodes += 1
        if nodes > node_budget:
            exhausted = True
            return
        person = ordered[index]
        options: list[tuple[int, int, str]] = []
        unused_seen: set[tuple] = set()
        for rank, mic in enumerate(pool):
            holders = members[mic]
            if any(other in adjacency[person] for other in holders):
                continue  # a co-singer already holds this mic: hard conflict
            if person in locked and locked[person] != mic:
                continue  # locked plan: someone with an accepted mic is never moved
            if not holders:
                # Unused mics are interchangeable unless a remembered mic or a preference tells
                # them apart, so try only one of each kind (plus the person's own previous mic) -
                # this prunes the symmetric branches that would otherwise explode the search.
                kind = mic_signature(mic)
                if kind in unused_seen and previous.get(person) != mic:
                    continue
                unused_seen.add(kind)
            step = sum(pair(person, other) for other in holders)
            if not holders:
                step += COST_NEW_MIC
            if person in previous and previous[person] != mic:
                step += COST_CHANGED_MIC
            step += pref_cost(person, mic)
            options.append((step, rank, mic))
        options.sort()
        for step, _rank, mic in options:
            assigned[person] = mic
            members[mic].append(person)
            go(index + 1, cost + step)
            members[mic].pop()
            del assigned[person]
            if exhausted:
                return

    go(0, 0)
    if best is None:
        # Proven infeasible when the search finished; otherwise merely "none found in budget".
        return None, 0, not exhausted
    return best, best_cost, not exhausted


def _infeasible(
    songs: list[Song],
    uses: list[Use],
    warnings: list[PlanWarning],
    people: list[str],
    adjacency: dict[str, set[str]],
    need: dict[str, set[int]],
    pool: list[Mic],
    previous: dict[str, str],
    mic_prefs: dict[str, MicPref],
    *,
    exact: bool,
    locked: dict[str, str] | None = None,
) -> Plan:
    """No full assignment fits the ticked mics: say how many would, and assign who we can."""
    locked = locked or {}
    # Smallest number of shared mics that works (ignoring costs), found by growing the pool.
    needed: int | None = None
    synthetic = [mic.id for mic in pool]
    for extra in range(1, len(people) + 1):
        synthetic = [mic.id for mic in pool] + [f"__extra{n}" for n in range(extra)]
        found, _cost, _ex = _search(people, adjacency, need, synthetic, {}, mic_prefs, 50_000)
        if found is not None:
            needed = len(pool) + extra
            break

    # Greedy partial plan so the UI can still show what *would* work and who is left over.
    assignment: dict[str, str] = {}
    unassigned: list[str] = []
    members: dict[str, list[str]] = {mic.id: [] for mic in pool}
    for person in sorted(people, key=lambda p: (-len(adjacency[p]), p)):
        for mic in pool:
            if person in locked and locked[person] != mic.id:
                continue
            if all(other not in adjacency[person] for other in members[mic.id]):
                assignment[person] = mic.id
                members[mic.id].append(person)
                break
        else:
            unassigned.append(person)
    if exact:
        # Only a *proven* shortfall is reported as one; a spent budget is its own warning.
        warnings.append(PlanWarning("unassigned", {"persons": unassigned, "needed_mics": needed}))
    else:
        warnings.append(PlanWarning("search_budget", {}))
    for song in songs:
        for person in song.soloists:
            if person in assignment and song.position in need.get(person, ()):
                uses.append(Use(song.event_id, person, assignment[person], "shared"))
    return Plan(
        feasible=False,
        assignments=assignment,
        uses=uses,
        needed_mics=needed,
        unassigned=unassigned,
        warnings=warnings,
        exact=exact,
    )
