"""Moving channels to other numbers in a channel list (issue #322).

A move takes one or more channels and puts them, as one consecutive block in the order they had,
at a target number. Every other channel *shifts*: the ones from the target onwards move down to
make room and the ones after the moved channels' old places move up to close the gap. Only the
numbers between the old and the new place change; nothing is swapped.

This module is pure (no database): ``plan_move`` takes the list as plain ``Strip`` rows and
returns the new number of every channel that changes, or raises ``MoveError`` with a reason a
person can read. ``channel_move_service`` (in ``console_service``) applies it.

How it works. The list is walked as a run of *units* over the numbers that may hold a movable
channel:

- a mono channel is one slot, an empty number is one slot (a gap the engineer left stays a gap,
  it just shifts along with everything else);
- a stereo pair (two channels pointing at each other with ``stereo_channel``, adjacent numbers)
  is one unit of two slots and always moves together. Selecting one leg moves both;
- **fixed numbers are skipped entirely**: a console's built-in stereo inputs (GLD-80: 45-48, from
  the profile's ``dsp_inputs``) and any native stereo row (``stereo`` with no partner) plus its
  right leg (the number after it). Nothing moves onto them and they never move. A move that would
  put a selected channel onto one is refused, as is moving a built-in stereo input itself.

The moved units are taken out, the rest keep their order, and the moved block is put back in so
that it starts at the target. Then the units are laid out again from the first number involved.
On a console that pairs odd/even a pair must start on an odd number: when it would land on an
even one, an empty slot is put in front of it and the next empty slot further down the list (if
there is one) is used up, so the rest of the list is not pushed along. The same happens when a
pair would straddle a fixed number. That is the "one-channel gap" the plan reports in ``gaps`` so
the UI can say so before the move is applied.

A gap with no empty slot after it pushes the end of the list one number further, so the plan is
checked against the console's last input (``input_limit``): a move that would push any channel
past it is refused rather than put on an input the console does not have.

Two channels on one number cannot be ordered, so such a list is refused until one is renumbered.
A ``stereo_channel`` that is not a real pair (one-sided or not adjacent, from older data) moves as
a mono channel, but its pointer is still rewritten to its partner's new number so it stays true.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class MoveError(ValueError):
    """A move that cannot be made; the message is shown to the user."""


@dataclass(frozen=True)
class Strip:
    """One channel of the list, as the planner needs it."""

    id: str
    number: int
    name: str = ""
    # ``stereo`` + ``stereo_channel`` = the partner's number (a linked pair); ``stereo`` with no
    # partner is a native stereo input (one row, two numbers since #315)
    stereo: bool = False
    stereo_channel: int | None = None


@dataclass
class MovePlan:
    # channel id -> its new number, only for channels whose number changes
    numbers: dict[str, int] = field(default_factory=dict)
    # channel id -> its partner's new number, for the pairs that moved (``stereo_channel``)
    partners: dict[str, int] = field(default_factory=dict)
    # where the moved block starts after the move (the target, or one later after a gap)
    start: int = 0
    # names of the pairs that needed an empty slot in front of them (to stay on odd/even, or not
    # to straddle a console's built-in stereo input)
    gaps: list[str] = field(default_factory=list)
    # the ids of the moved block, in their new order (the selection plus the pairs' other legs),
    # so the UI can tell the moved channels from the ones that only shift
    moved: list[str] = field(default_factory=list)


@dataclass
class _Unit:
    strips: tuple[Strip, ...]  # empty for an empty slot

    @property
    def size(self) -> int:
        return max(1, len(self.strips))

    @property
    def pair(self) -> bool:
        return len(self.strips) == 2


def _label(strip: Strip) -> str:
    return strip.name or f"Ch {strip.number}"


def fixed_numbers(
    strips: list[Strip], mono: int | None = None, native_stereo: int | None = None
) -> set[int]:
    """The numbers nothing may be moved onto or off: built-in stereo inputs and their legs.

    ``mono`` / ``native_stereo`` are the console profile's ``dsp_inputs`` (0 or None = unknown).
    Each built-in stereo input takes two numbers after the mono strips (GLD-80: 45/46, 47/48).
    """
    fixed: set[int] = set()
    if mono and native_stereo:
        fixed.update(range(mono + 1, mono + 2 * native_stereo + 1))
    for strip in strips:
        if strip.stereo and not strip.stereo_channel:
            fixed.update((strip.number, strip.number + 1))
    return fixed


def _pairs(strips: list[Strip]) -> dict[str, Strip]:
    """Channel id -> its partner, for reciprocal adjacent pairs only.

    A one-sided or non-adjacent ``stereo_channel`` (data from before the console rules) is not a
    pair the planner can keep together, so those channels move as single channels.
    """
    by_number = {s.number: s for s in strips}
    partners: dict[str, Strip] = {}
    for strip in strips:
        if not (strip.stereo and strip.stereo_channel):
            continue
        other = by_number.get(strip.stereo_channel)
        if (
            other is not None
            and other.stereo_channel == strip.number
            and abs(other.number - strip.number) == 1
        ):
            partners[strip.id] = other
    return partners


def plan_move(
    strips: list[Strip],
    selected: list[str],
    target: int,
    *,
    fixed: set[int] | None = None,
    odd_even: bool = True,
    input_limit: int | None = None,
) -> MovePlan:
    """Plan moving the ``selected`` channels (ids) so their block starts at ``target``.

    ``fixed`` comes from ``fixed_numbers``; ``odd_even`` is whether pairs must start on an odd
    number (the console's ``input_pairing``); ``input_limit`` is the console's last mono input, or
    None for no limit: a pair must fit at or below it, and no channel may be pushed past it (the
    numbers after it are the built-in stereo inputs, then nothing).
    """
    fixed = set(fixed or ())
    by_id = {s.id: s for s in strips}
    if not selected:
        raise MoveError("Pick the channels to move")
    missing = [i for i in selected if i not in by_id]
    if missing:
        raise MoveError("Some of those channels are no longer in this list")
    if target < 1:
        raise MoveError("Channel numbers start at 1")
    numbered = [s for s in strips if s.number > 0]
    seen: dict[int, Strip] = {}
    for strip in numbered:
        if strip.number in seen:
            raise MoveError(
                f"Ch {strip.number} is used by both {_label(seen[strip.number])} and "
                f"{_label(strip)}: give one of them another number first"
            )
        seen[strip.number] = strip
    for ident in selected:
        strip = by_id[ident]
        if strip.number <= 0:
            raise MoveError(f"{_label(strip)} has no channel number to move from")
        if strip.number in fixed:
            raise MoveError(
                f"{_label(strip)} is a built-in stereo input of the console and keeps its place"
            )
    if target in fixed:
        raise MoveError(
            f"Ch {target} is one of the console's built-in stereo inputs: pick another number"
        )

    partners = _pairs(numbered)
    chosen = set(selected) | {partners[i].id for i in selected if i in partners}
    by_number = {s.number: s for s in numbered}

    def unit_at(number: int) -> _Unit:
        strip = by_number.get(number)
        if strip is None:
            return _Unit(())
        partner = partners.get(strip.id)
        if partner is None:
            return _Unit((strip,))
        return _Unit(tuple(sorted((strip, partner), key=lambda s: s.number)))

    def movable(number: int) -> int:
        """The first number at or after ``number`` that is not fixed."""
        while number in fixed:
            number += 1
        return number

    moved_numbers = sorted(by_id[i].number for i in chosen)
    start = movable(min(moved_numbers[0], target))
    # Starting on the right leg of a pair would skip that pair in the walk below (its left leg is
    # before ``start``) and then lay the block on top of the leg that never moved. Start at its
    # left leg instead: dropping onto a pair's right leg then means "after that pair".
    first = unit_at(start)
    if first.strips and first.strips[0].number != start:
        start = first.strips[0].number
    end = max(max(by_number), target + len(chosen))

    # The units from ``start`` on, in order, split into the moved block and the rest.
    block: list[_Unit] = []
    rest: list[_Unit] = []
    number = start
    while number <= end:
        if number in fixed:
            number += 1
            continue
        unit = unit_at(number)
        if unit.strips and unit.strips[0].number != number:
            number += 1  # the right leg of a pair already taken with its left leg
            continue
        (block if unit.strips and unit.strips[0].id in chosen else rest).append(unit)
        number += unit.size

    # Where the block goes: after as many of the other units as fill the slots before the target.
    slots_before = sum(1 for n in range(start, target) if n not in fixed)
    taken, k = 0, 0
    while k < len(rest) and taken < slots_before:
        taken += rest[k].size
        k += 1
    sequence = rest[:k] + block + rest[k:]
    block_ids = {s.id for u in block for s in u.strips}

    plan = MovePlan()
    position = start
    index = 0
    while index < len(sequence):
        unit = sequence[index]
        position = movable(position)
        if unit.pair:
            if (odd_even and position % 2 == 0) or (position + 1) in fixed:
                # keep the pair on odd/even: leave this slot empty and use up the next empty
                # slot further down instead, so the rest of the list does not shift along
                label = f"{_label(unit.strips[0])}/{_label(unit.strips[1])}"
                plan.gaps.append(label)
                later = next(
                    (j for j in range(index + 1, len(sequence)) if not sequence[j].strips), None
                )
                if later is not None:
                    del sequence[later]
                position += 1
                continue
            if input_limit is not None and position + 1 > input_limit:
                label = f"{_label(unit.strips[0])}/{_label(unit.strips[1])}"
                raise MoveError(
                    f"{label} would land on Ch {position}-{position + 1}, beyond the console's "
                    f"{input_limit} mono inputs a stereo pair can use"
                )
        if unit.strips and unit.strips[0].id in block_ids and not plan.start:
            plan.start = position
        for offset, strip in enumerate(unit.strips):
            new = position + offset
            if new != strip.number:
                plan.numbers[strip.id] = new
        if unit.pair:
            left, right = unit.strips
            if position != left.number:
                plan.partners[left.id] = position + 1
                plan.partners[right.id] = position
        position += unit.size
        index += 1
    plan.moved = [s.id for u in sequence for s in u.strips if s.id in block_ids]

    if input_limit is not None:
        # Only a channel pushed *up* past the limit is refused: a list that already runs past it
        # (made before the console was picked) can still be reordered below that point.
        for strip in numbered:
            new = plan.numbers.get(strip.id)
            if new is not None and new > input_limit and new > strip.number:
                raise MoveError(
                    f"{_label(strip)} would be pushed to Ch {new}, past the console's last "
                    f"input (Ch {input_limit}). Free a number further down the list first"
                )

    # A loose stereo pointer (not a pair the planner keeps together) follows its partner's number.
    for strip in numbered:
        if not (strip.stereo and strip.stereo_channel) or strip.id in plan.partners:
            continue
        other = by_number.get(strip.stereo_channel)
        if other is None or other.id == strip.id:
            continue
        now = plan.numbers.get(other.id, other.number)
        if now != strip.stereo_channel:
            plan.partners[strip.id] = now
    return plan
