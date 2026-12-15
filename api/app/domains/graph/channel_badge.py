"""What a plot item shows of its channels (issue #325): a badge and an optional list under it.

The canvas draws the same thing from ``web/src/utils/channelBadge.js``; keep the two in step (the
rules are pinned by ``tests/test_channel_badge.py`` and ``web/e2e/unit/channelBadge.spec.ts``).

- The **badge** is the item's channel numbers, as ranges where they run on (``1–5``) and a list
  where they do not (``1, 4, 9``), then the name of its main (first) channel: ``1–5 Kick``. A long
  scatter is cut after ``MAX_PARTS`` parts with an ellipsis, so a badge stays one short line.
- The **list under the item** is one ``<number> <name>`` line per channel, in the item's own order.
  The item's ``channel_list`` attribute says whether it shows: True / False when someone set it in
  the inspector, absent (None) for the default, which is on for an item with two or more channels.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

MAX_PARTS = 4
DASH = "–"  # en dash, as in "1–5"


def number_ranges(numbers: Iterable[int | None]) -> str:
    """``[1, 2, 3, 5, 9, 10]`` -> ``"1–3, 5, 9–10"`` (sorted, repeats and None dropped)."""
    nums = sorted({int(n) for n in numbers if n is not None})
    parts: list[str] = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        parts.append(str(nums[i]) if i == j else f"{nums[i]}{DASH}{nums[j]}")
        i = j + 1
    if len(parts) > MAX_PARTS:
        parts = [*parts[: MAX_PARTS - 1], "…"]
    return ", ".join(parts)


def badge_text(channels: Sequence[tuple[int | None, str]]) -> str:
    """The badge for an item's channels, given as ``(number, name)`` in the item's order."""
    if not channels:
        return ""
    numbers = number_ranges(n for n, _ in channels)
    name = (channels[0][1] or "").strip()
    return f"{numbers} {name}".strip()


def shows_list(setting: object, count: int) -> bool:
    """Whether the list under the item is drawn: its own choice, else two or more channels."""
    if isinstance(setting, bool):
        return setting
    return count >= 2


def list_lines(channels: Sequence[tuple[int | None, str]]) -> list[str]:
    return [f"{'' if n is None else n} {name or ''}".strip() for n, name in channels]
