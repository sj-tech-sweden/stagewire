"""Person presets on the console: what to apply or restore, and how to check it took.

Pure helpers, no I/O, so the rules can be tested without a console. The engine owns the I/O.
See docs/person-presets.md for the design and for what Mixing Station's channel-preset API does
(observed against its offline GLD model): recall is asynchronous and silent, the console clamps out-of-range values, and
a blob must always carry the ``channel`` it applies to.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from urllib.parse import quote

# How close two numbers must be to count as equal after a recall (the console stores floats).
REL_TOL = 1e-3

# The sections of a blob the preset editor may change: where their values live inside ``blob["data"]``
# and the console path prefix their parameters are described under (a GLD names the EQ node ``peq``;
# sections with an empty prefix use the keys as paths: ``delay.time``, ``mix.lvl``, ``grp.mute.3``).
# Left out on purpose: ``routing`` (the input's source socket, i.e. the physical patch) and ``name``.
EDITABLE: dict[str, tuple[tuple[str, ...], str]] = {
    "eq": (("eq", "generic"), "peq"),
    "dyn": (("dyn", "generic"), "dyn"),
    "gate": (("gate", "generic"), "gate"),
    "headamp": (("headamp",), "headamp"),
    "cfg": (("cfg", "generic"), ""),
    "delay": (("delay", "generic"), ""),
    "main": (("main", "generic"), ""),
    "sends": (("sends", "generic"), ""),
}
# Older name, still used by callers that only need the path prefix.
EDITABLE_PATHS = {section: prefix for section, (_loc, prefix) in EDITABLE.items()}


def values_of(blob_data: dict, section: str) -> dict | None:
    """The dict holding a section's values inside a blob's ``data``, or ``None``."""
    node = blob_data
    for step in EDITABLE[section][0]:
        node = node.get(step) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else None


def describable(blob_data: dict) -> dict[str, list[str]]:
    """``{section: [keys]}``: the scalar settings of the editable sections of a captured blob."""
    out: dict[str, list[str]] = {}
    for section in EDITABLE:
        values = values_of(blob_data, section)
        if values is not None:
            out[section] = [
                key
                for key, value in values.items()
                if isinstance(value, (bool, int, float))
            ]
    return out


_SEND = re.compile(r"^mix\.sends\.(\d+)_(\d+)\.(.+)$")
_GROUP = re.compile(r"^(grp\.(?:mute|dca))\.\d+$")


def plan_definitions(
    index: int, wanted: dict[str, list[str]]
) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """Which console paths to ask about, with one request per *kind* of parameter.

    Returns ``(paths, assignments)``: ``paths`` maps a cache key to the path to query, and each
    assignment ``(section, key, cache_key)`` says which description a setting takes. The 18 sends
    and the 32 group switches share their ranges, so they cost one request each (not 72 + 32).
    A send's blob key names its destination ``<type>_<n>``; the console addresses it by its position
    among all destinations, in order.
    """
    slots: dict[tuple[int, int], int] = {}
    for key in wanted.get("sends", []):
        match = _SEND.match(key)
        if match:
            slots.setdefault((int(match[1]), int(match[2])), 0)
    for position, dest in enumerate(sorted(slots)):
        slots[dest] = position
    paths: dict[str, str] = {}
    assignments: list[tuple[str, str, str]] = []
    for section, keys in wanted.items():
        prefix = EDITABLE[section][1]
        for key in keys:
            if section == "sends" and (match := _SEND.match(key)):
                cache = f"sends.{match[3]}"
                paths.setdefault(cache, f"ch.{index}.mix.sends.0.{match[3]}")
            elif section == "cfg" and (match := _GROUP.match(key)):
                cache = match[1]
                paths.setdefault(cache, f"ch.{index}.{match[1]}.0")
            elif section == "headamp":
                cache = f"headamp.{key}"
                paths[cache] = f"ch.{index}.headamp.{quote(key, safe='')}"
            else:
                cache = f"{section}.{key}"
                paths[cache] = f"ch.{index}.{prefix + '.' if prefix else ''}{key}"
            assignments.append((section, key, cache))
    return paths, assignments


@dataclass(frozen=True)
class Action:
    kind: str  # "apply" | "restore" | "forget"
    number: int  # 1-based mic (channel) number
    person: str | None = None


def plan_actions(
    *,
    enabled: bool,
    desired: dict[int, list[str]],
    applied: dict[int, str],
    people: set[str],
    baselines: set[int],
    reapply_same: bool,
) -> list[Action]:
    """What to do on a song change, restores first.

    ``desired`` is who is on each mic in the song now (a list: two people on one mic means no preset
    for that mic). ``applied`` is who each mic currently carries the preset of.

    - A mic gets a person's preset only when presets are on, exactly one person is on it, that
      person has a preset **and the mic has a baseline** (so it can always be put back).
    - A mic carrying a preset whose person is no longer on it (or with presets switched off) is
      **restored** to its baseline. If the baseline is gone it cannot be, so it is only
      ``forget``-ten (dropped from the bookkeeping) and the caller says so.
    - The same person staying on a mic is left alone unless ``reapply_same``.
    - A different person simply replaces the preset: an apply overwrites every parameter in scope,
      so restoring in between would be a second write for nothing.
    """
    restores: list[Action] = []
    applies: list[Action] = []
    for number in sorted(set(desired) | set(applied)):
        persons = desired.get(number, [])
        person = persons[0] if len(persons) == 1 else None
        wanted = (
            person if enabled and person in people and number in baselines else None
        )
        current = applied.get(number)
        if wanted is None:
            if current is not None:
                restores.append(
                    Action("restore" if number in baselines else "forget", number)
                )
        elif current == wanted:
            if reapply_same:
                applies.append(Action("apply", number, wanted))
        else:
            applies.append(Action("apply", number, wanted))
    return restores + applies


def retarget(blob: dict, index: int) -> dict:
    """A copy of ``blob`` aimed at the 0-based input channel ``index``.

    The ``channel`` key is mandatory: without it Mixing Station's request hangs until it times out.
    """
    out = copy.deepcopy(blob)
    out["channel"] = {"offset": int(index), "type": 0}
    return out


def differences(expected, actual, path: str = "") -> list[str]:
    """Paths where ``actual`` differs from ``expected`` (numbers compared with a tolerance)."""
    found: list[str] = []
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in expected or key not in actual:
                found.append(f"{path}/{key} (missing)")
            else:
                found += differences(expected[key], actual[key], f"{path}/{key}")
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            found.append(f"{path} (length)")
        else:
            for i, (a, b) in enumerate(zip(expected, actual, strict=True)):
                found += differences(a, b, f"{path}[{i}]")
    elif (
        isinstance(expected, (int, float))
        and isinstance(actual, (int, float))
        and not isinstance(expected, bool)
        and not isinstance(actual, bool)
    ):
        if abs(expected - actual) > REL_TOL * max(1.0, abs(expected)):
            found.append(f"{path}: {expected} != {actual}")
    elif expected != actual:
        found.append(f"{path}: {expected} != {actual}")
    return found


def classify(diffs: list[str]) -> str:
    """``ok`` when nothing differs; ``adjusted`` when only numbers differ (the console clamped a
    value to its range); ``failed`` for anything structural (a section did not apply at all)."""
    if not diffs:
        return "ok"
    structural = [
        d for d in diffs if "(missing)" in d or "(length)" in d or ": " not in d
    ]
    return "failed" if structural else "adjusted"


@dataclass(frozen=True)
class FadePlan:
    """The operator's intent for fading a preset swap: which sections to ramp, and for how long."""

    sections: tuple[str, ...]
    duration_ms: int


def _del_path(node: dict, path: tuple) -> None:
    """Remove the leaf at ``path`` from a nested dict (no-op if the path is not present)."""
    for step in path[:-1]:
        node = node.get(step)
        if not isinstance(node, dict):
            return
    node.pop(path[-1], None)


def _prune_empty(node: dict) -> None:
    """Drop dict keys whose subtree is now empty, so a faded-out section is not sent to recall."""
    for key in list(node.keys()):
        child = node[key]
        if isinstance(child, dict):
            _prune_empty(child)
            if not child:
                del node[key]


def flatten_blob(index: int, blob_data: dict) -> list[dict]:
    """Every scalar leaf of a captured preset, as a console leaf.

    Returns a list of ``{"section", "key", "console_path", "blob_path", "value"}``. ``console_path``
    is what ``set_value`` expects (``ch.N.<prefix>.<key>``); ``blob_path`` is the tuple into
    ``blob_data`` for removing just that leaf (so a non-ramped section can be recalled atomically).
    Sections Mixing Station does not expose as leaves (``routing``, ``name``) are absent from
    ``EDITABLE`` and therefore never appear here.
    """
    wanted = describable(blob_data)
    paths, assignments = plan_definitions(index, wanted)
    leaves: list[dict] = []
    for section, key, cache in assignments:
        console_path = paths.get(cache)
        if not console_path:
            continue
        node = blob_data
        for step in EDITABLE[section][0]:
            node = node.get(step) if isinstance(node, dict) else None
        if not isinstance(node, dict) or key not in node:
            continue
        leaves.append(
            {
                "section": section,
                "key": key,
                "console_path": console_path,
                "blob_path": EDITABLE[section][0] + (key,),
                "value": node[key],
            }
        )
    return leaves


def build_snap_blob(blob: dict, fade_blob_paths: list[tuple]) -> dict:
    """A copy of ``blob`` with the given leaf paths removed, for atomic recall of everything else.

    The chosen fade leaves are taken out so ``apply_channel_preset`` on the result sets every *other*
    parameter instantly, and the fade leaves are ramped separately. ``channel`` is kept so the recall
    still aims at the right mic.
    """
    data = copy.deepcopy(blob.get("data") or {})
    for path in fade_blob_paths:
        _del_path(data, path)
    _prune_empty(data)
    return {
        "data": data,
        "scope": blob.get("scope"),
        "channel": blob.get("channel"),
    }
