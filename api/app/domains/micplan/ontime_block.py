"""The tagged ``[Mic: Anna:Mic 3, Kalle:Mic 1]`` block inside Ontime's ``Ljud`` field.

``Ljud`` already holds hand-written text ("Fiol", "Banjo, Banjolele"), so the plan never
overwrites it: it appends one tagged block and, on later runs, replaces only that block. Anything
outside the block is returned byte-for-byte (apart from joining whitespace).
"""

from __future__ import annotations

import re

TAG = "Mic"
# One block, tolerant of inner text but never spanning a closing bracket.
_BLOCK = re.compile(r"\s*\[" + TAG + r":[^\]]*\]")


def format_block(pairs: list[tuple[str, str]]) -> str:
    """``[(person, mic label)]`` -> ``[Mic: Anna:Mic 3, Kalle:Mic 1]`` (empty if no pairs)."""
    if not pairs:
        return ""
    # A ']' or newline in a label would end the block early or break the line; drop them.
    safe = [
        (_clean(person), _clean(mic)) for person, mic in pairs if _clean(person) and _clean(mic)
    ]
    if not safe:
        return ""
    return f"[{TAG}: " + ", ".join(f"{person}:{mic}" for person, mic in safe) + "]"


def parse_block(text: str) -> list[tuple[str, str]]:
    """The ``(person, mic label)`` pairs in the tagged block of ``text``; [] if there is none.

    The inverse of :func:`format_block` for what the plan itself wrote. A pair without a ``:`` is
    skipped rather than guessed at.
    """
    block = current_block(text)
    if not block:
        return []
    inner = block[len(f"[{TAG}:") : -1].strip()
    pairs: list[tuple[str, str]] = []
    for item in inner.split(","):
        person, sep, mic = item.strip().rpartition(":")
        if sep and person.strip() and mic.strip():
            pairs.append((person.strip(), mic.strip()))
    return pairs


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\]\[\r\n]+", " ", value)).strip()


def current_block(text: str) -> str:
    """The existing tagged block in ``text`` (without the leading space), or ''."""
    match = _BLOCK.search(text or "")
    return match.group(0).strip() if match else ""


def replace_block(text: str, block: str) -> str:
    """Return ``text`` with its tagged block replaced by ``block`` (appended if absent).

    An empty ``block`` removes an existing one. Free text before and after is preserved.
    """
    base = _BLOCK.sub("", text or "").strip()
    if not block:
        return base
    return f"{base} {block}".strip()


def has_changed(expected: str, actual: str) -> bool:
    """True when ``Ljud`` is not what the preview saw, so the write must be skipped.

    Compared as a whole (block included): if anyone edited the field, even inside our own block,
    since the proposal was built, the safe move is to skip that song and report it.
    """
    return (expected or "").strip() != (actual or "").strip()
