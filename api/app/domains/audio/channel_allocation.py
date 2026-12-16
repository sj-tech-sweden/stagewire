"""Where a placed item's channels go in a channel list (issue #323). Pure: no database.

An item placed on the stage plot asks for a run of channels (its template variant: "Kick",
"Snare", "OH" stereo, ...). ``plan_allocation`` says, for each one, which existing *empty* channel
it takes over or which new number it gets. ``place_service`` applies the plan.

The rules, in order, for every requested channel:

- **Mono** takes the lowest *empty* mono channel (one that is not half of a stereo pair or a
  native stereo strip). With none left it gets a new number.
- **Stereo** takes, in this order: the lowest empty *native* stereo strip of the console (one row,
  ST 1 = 45/46 on a GLD, which only stereo sources may use), else the lowest empty *linked pair*,
  else the lowest two adjacent empty mono channels that can form a pair (on a console that pairs
  odd/even, starting on an odd number; never across a fixed number), else a new pair.
- **New numbers** go after the highest number in the list (empty or not), so the new channels
  come after everything already there. A new pair starts on an odd number on an odd/even console,
  so it may leave one number free in front of it. Numbers the console reserves (its built-in
  stereo inputs, see ``channel_move.fixed_numbers``) are skipped.

What "empty" means is decided by the caller (``place_service.is_empty``): not on a plot item, no
name of its own (or still the mixer import's default name), no patch and no mic.

A number past the console's last mono input is not refused (a list can outgrow its console) but
is reported in ``beyond`` so the dialog can say so before the item is placed.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Slot:
    """One existing channel of the list, as the planner needs it."""

    id: str
    number: int
    empty: bool
    # a console's native stereo strip: one row on two numbers (``number`` and ``number + 1``)
    native: bool = False
    # the number of its partner when it is one leg of a linked stereo pair
    partner: int | None = None


@dataclass(frozen=True)
class Want:
    """One channel the item asks for."""

    stereo: bool = False


@dataclass
class Assignment:
    # ``mono``: one channel; ``pair``: two linked channels (L, R); ``native``: one stereo strip
    kind: str
    # the number of each channel it uses (one, or L and R for a pair; a native strip has one)
    numbers: list[int]
    # the existing channel ids it takes over, by position in ``numbers`` (None = a new channel)
    reuse: list[str | None]


@dataclass
class AllocationPlan:
    assignments: list[Assignment] = field(default_factory=list)
    # new numbers that lie past the console's last input (a warning, not a refusal)
    beyond: list[int] = field(default_factory=list)

    @property
    def reused(self) -> int:
        return sum(1 for a in self.assignments for r in a.reuse if r)

    @property
    def created(self) -> int:
        return sum(1 for a in self.assignments for r in a.reuse if not r)


def plan_allocation(
    slots: list[Slot],
    wants: list[Want],
    *,
    fixed: set[int] | None = None,
    odd_even: bool = True,
    limit: int | None = None,
) -> AllocationPlan:
    """Plan where ``wants`` go in a list holding ``slots``.

    ``fixed`` are the numbers the console reserves (nothing new lands on them); ``odd_even`` is
    whether a pair must start on an odd number; ``limit`` is the console's last mono input (or
    None), only used to fill ``beyond``.
    """
    fixed = set(fixed or ())
    by_number = {s.number: s for s in slots if s.number > 0}
    taken: set[int] = set()  # numbers this plan has used up (reused or new)

    def free_mono(slot: Slot) -> bool:
        return slot.empty and not slot.native and slot.partner is None and slot.number not in taken

    mono_pool = sorted((s for s in by_number.values() if free_mono(s)), key=lambda s: s.number)
    native_pool = sorted(
        (s for s in by_number.values() if s.empty and s.native), key=lambda s: s.number
    )
    pair_pool = sorted(
        (
            (s, by_number[s.partner])
            for s in by_number.values()
            if s.empty
            and s.partner == s.number + 1
            and s.partner in by_number
            and by_number[s.partner].empty
            and by_number[s.partner].partner == s.number
            # An old pair the console cannot link (an even start, a reserved number) was left
            # unlinked on purpose; reusing it would fail at apply after the dry run said yes.
            and not (odd_even and s.number % 2 == 0)
            and s.number not in fixed
            and s.partner not in fixed
        ),
        key=lambda p: p[0].number,
    )

    occupied = set(by_number) | {s.number + 1 for s in by_number.values() if s.native}
    cursor = max(occupied | {0}) + 1  # where new numbers start: after everything in the list

    def next_new(pair: bool) -> int:
        nonlocal cursor
        n = cursor
        while True:
            if n in fixed or n in occupied:
                n += 1
                continue
            if pair and ((odd_even and n % 2 == 0) or (n + 1) in fixed or (n + 1) in occupied):
                n += 1
                continue
            break
        cursor = n + (2 if pair else 1)
        return n

    plan = AllocationPlan()
    for want in wants:
        if not want.stereo:
            slot = next((s for s in mono_pool if s.number not in taken), None)
            if slot is not None:
                taken.add(slot.number)
                plan.assignments.append(Assignment("mono", [slot.number], [slot.id]))
                continue
            n = next_new(False)
            taken.add(n)
            plan.assignments.append(Assignment("mono", [n], [None]))
            continue

        native = next((s for s in native_pool if s.number not in taken), None)
        if native is not None:
            taken.add(native.number)
            plan.assignments.append(Assignment("native", [native.number], [native.id]))
            continue
        pair = next(((left, right) for left, right in pair_pool if left.number not in taken), None)
        if pair is not None:
            left, right = pair
            taken.update((left.number, right.number))
            plan.assignments.append(
                Assignment("pair", [left.number, right.number], [left.id, right.id])
            )
            continue
        two = _adjacent(mono_pool, taken, fixed, odd_even)
        if two is not None:
            left, right = two
            taken.update((left.number, right.number))
            plan.assignments.append(
                Assignment("pair", [left.number, right.number], [left.id, right.id])
            )
            continue
        n = next_new(True)
        taken.update((n, n + 1))
        plan.assignments.append(Assignment("pair", [n, n + 1], [None, None]))

    if limit:
        plan.beyond = sorted(
            n
            for a in plan.assignments
            if a.kind != "native"
            for n, r in zip(a.numbers, a.reuse, strict=True)
            if r is None and n > limit
        )
    return plan


def _adjacent(
    pool: list[Slot], taken: set[int], fixed: set[int], odd_even: bool
) -> tuple[Slot, Slot] | None:
    """The lowest two empty mono channels next to each other that may form a pair."""
    free = {s.number: s for s in pool if s.number not in taken}
    for n in sorted(free):
        if odd_even and n % 2 == 0:
            continue
        if (n + 1) in free and n not in fixed and (n + 1) not in fixed:
            return free[n], free[n + 1]
    return None
