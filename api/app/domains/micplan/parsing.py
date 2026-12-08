"""Read an Ontime v4 rundown into songs with normalised soloist / role names.

Ontime stores user-defined columns ("custom fields") on every event under ``event["custom"]``,
keyed by the field's *key*. In practice the key keeps the label's capitals (``Solist``, ``Ljud``),
unlike the docs example, so every lookup here is case-insensitive and the exact stored key is what
gets written back.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# People are listed as free text. Real shows mix commas, "&", "och" ("and") and slashes
# ("Cissi/Inglis"), so all of those separate names. Matching is exact after trim + casefold:
# fuzzy matching would merge distinct people such as "Mikael" and "Mikaela".
#
# The separator carries no surrounding ``\s*``: with it, a long run of spaces that never reaches a
# separator is retried from every start position (quadratic time on text a user can type, which
# CodeQL flags). Without it the split is linear, and the blanks around a name are stripped by the
# caller (``split_names`` trims every part), so the result is the same.
_SEPARATORS = re.compile(r"[,&/;+]|\boch\b|\band\b", re.IGNORECASE)
_SPACES = re.compile(r"\s+")


def person_key(name: str) -> str:
    """Identity of a person: trimmed, whitespace-collapsed, case-insensitive."""
    return _SPACES.sub(" ", name.strip()).casefold()


def split_names(text: Any) -> list[tuple[str, str]]:
    """Split a free-text field into ``(key, display)`` pairs, dropping blanks and repeats.

    The display spelling is the first occurrence; the key is what people are compared by.
    """
    if not isinstance(text, str):
        return []
    seen: set[str] = set()
    people: list[tuple[str, str]] = []
    for part in _SEPARATORS.split(text):
        display = _SPACES.sub(" ", part.strip())
        key = person_key(display)
        if key and key not in seen:
            seen.add(key)
            people.append((key, display))
    return people


def resolve_field_key(custom_fields: dict[str, Any] | None, wanted: str) -> str | None:
    """Find the stored key of a custom field by key *or* label, ignoring case.

    ``custom_fields`` is the JSON of ``GET /data/custom-fields`` (a map of key -> definition).
    """
    target = wanted.strip().casefold()
    if not target or not isinstance(custom_fields, dict):
        return None
    for key, definition in custom_fields.items():
        label = definition.get("label") if isinstance(definition, dict) else None
        if key.casefold() == target or (isinstance(label, str) and label.casefold() == target):
            return key
    return None


@dataclass
class Song:
    """One playable Ontime event, reduced to what the planner needs."""

    event_id: str
    title: str
    cue: str
    # Index among *all* playable events (not just those with soloists), so the changeover gap
    # between two songs counts the songs in between.
    position: int
    soloists: list[str] = field(default_factory=list)  # person keys, in written order
    roles: dict[str, list[str]] = field(default_factory=dict)  # role field key -> person keys
    ljud: str = ""  # current text of the write-back field
    changes: str = ""  # current text of the mic-changes field (Mikbyten), "" if not configured


@dataclass
class ParsedRundown:
    songs: list[Song]
    # key -> first-seen display spelling, for everyone named in a soloist or role field.
    display: dict[str, str]
    # event id -> that event's custom fields as text, for the display screens. Kept apart from the
    # songs so a changed note does not count as a changed rundown under an accepted plan.
    customs: dict[str, dict[str, str]] = field(default_factory=dict)


def parse_rundown(
    rundown: dict[str, Any],
    *,
    solist_key: str,
    role_keys: list[str],
    write_key: str,
    changes_key: str = "",
) -> ParsedRundown:
    """Walk ``flatOrder`` and keep real, non-skipped events.

    Groups, delays and milestones appear in ``flatOrder`` too and are not songs. ``cue`` is *not*
    unique in Ontime, so songs are identified by event id only.
    """
    entries = rundown.get("entries") or {}
    order = rundown.get("flatOrder") or rundown.get("order") or list(entries)
    customs: dict[str, dict[str, str]] = {}
    songs: list[Song] = []
    display: dict[str, str] = {}
    position = 0
    for entry_id in order:
        entry = entries.get(entry_id)
        if not isinstance(entry, dict) or entry.get("type") != "event" or entry.get("skip"):
            continue
        custom = entry.get("custom") or {}
        soloists: list[str] = []
        for key, shown in split_names(custom.get(solist_key)):
            display.setdefault(key, shown)
            soloists.append(key)
        roles: dict[str, list[str]] = {}
        for role in role_keys:
            people = split_names(custom.get(role))
            for key, shown in people:
                display.setdefault(key, shown)
            roles[role] = [key for key, _ in people]
        event_id = str(entry.get("id") or entry_id)
        # The Ontime custom columns as text, capped: they are notes for a screen, not planning data.
        customs[event_id] = {
            str(key): str(value)[:300]
            for key, value in list(custom.items())[:20]
            if value not in (None, "")
        }
        songs.append(
            Song(
                event_id=str(entry.get("id") or entry_id),
                title=str(entry.get("title") or ""),
                cue=str(entry.get("cue") or ""),
                position=position,
                soloists=soloists,
                roles=roles,
                ljud=str(custom.get(write_key) or ""),
                changes=str(custom.get(changes_key) or "") if changes_key else "",
            )
        )
        position += 1
    return ParsedRundown(songs=songs, display=display, customs=customs)
