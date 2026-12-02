"""Person presets on the console: what to apply or restore, and how to check it took.

Pure helpers, no I/O, so the rules can be tested without a console. The engine owns the I/O.
See docs/person-presets.md for the design and for what Mixing Station's channel-preset API does
(verified on a GLD): recall is asynchronous and silent, the console clamps out-of-range values, and
a blob must always carry the ``channel`` it applies to.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

# How close two numbers must be to count as equal after a recall (the console stores floats).
REL_TOL = 1e-3

# The sections of a blob the preset editor may change, and the console path each one lives under
# (a GLD names the EQ node ``peq``). Parameters are described by
# ``GET /console/data/definitions2/ch.N.<path>.<key>``.
EDITABLE_PATHS = {"eq": "peq", "dyn": "dyn", "gate": "gate"}


def describable(blob_data: dict) -> dict[str, list[str]]:
    """``{section: [keys]}``: the scalar settings of the editable sections of a captured blob."""
    out: dict[str, list[str]] = {}
    for section in EDITABLE_PATHS:
        generic = (blob_data.get(section) or {}).get("generic")
        if isinstance(generic, dict):
            out[section] = [
                key
                for key, value in generic.items()
                if isinstance(value, bool) or (isinstance(value, (int, float)))
            ]
    return out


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
        wanted = person if enabled and person in people and number in baselines else None
        current = applied.get(number)
        if wanted is None:
            if current is not None:
                restores.append(Action("restore" if number in baselines else "forget", number))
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
    structural = [d for d in diffs if "(missing)" in d or "(length)" in d or ": " not in d]
    return "failed" if structural else "adjusted"
