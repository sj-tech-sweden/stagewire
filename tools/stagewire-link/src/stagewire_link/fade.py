"""Fading channel presets parameter-by-parameter.

A normal preset recall is *atomic*: ``apply_channel_preset`` asks the console to
set every parameter in the blob at once. To *fade* between two presets (say when
one singer's processor settings are swapped for another's) we instead step the
individually-variable parameters from their current value to the target over a
short duration, and leave switches/enums to snap immediately (they have no
meaningful in-between state).

The actual writes happen through Mixing Station's per-parameter ``set_value``;
this module only decides *what* to write and *when*, so it can be unit-tested
without a console. Which parameters a console exposes for live setting (and under
what path) is console-specific and discovered at runtime by the caller — on a Qu
(Allen&Heath) the EQ bands are recallable only as a whole preset, so they cannot
be faded per-parameter, while GLD exposes them as ``peq`` leaves.
"""

from __future__ import annotations


def is_fadeable(value) -> bool:
    """A value we can interpolate: a real number, not a bool.

    Bools and enum codes (ints used as discrete choices) must snap rather than
    fade. ``bool`` is a subclass of ``int``, so it is excluded explicitly.
    """
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def lerp(a: float, b: float, t: float) -> float:
    """Linear interpolation between ``a`` and ``b`` at fraction ``t`` (clamped 0..1)."""
    if t <= 0.0:
        return a
    if t >= 1.0:
        return b
    return a + (b - a) * t


def quantize(value: float, *, is_int: bool):
    """Snap an interpolated value to the type the console expects.

    Int parameters must be sent as whole numbers; floats keep their value.
    Callers learn ``is_int`` from the console's own parameter definition.
    """
    return round(value) if is_int else float(value)


def split_fadeable(from_vals: dict, to_vals: dict):
    """Split two scalar maps into fadeable and snap items.

    Returns ``(fade, snap)`` where ``fade`` is a list of ``(key, a, b)`` for
    parameters present in both maps with a fadeable, differing value, and
    ``snap`` is a list of ``(key, b)`` for everything else that should change
    (bools/enums, or parameters only present in the target). Parameters that are
    equal in both, or only present in ``from_vals``, are omitted: there is
    nothing to write.
    """
    fade: list = []
    snap: list = []
    for key in sorted(set(from_vals) | set(to_vals)):
        b = to_vals.get(key)
        if b is None:
            continue  # only in 'from': leave it as-is
        a = from_vals.get(key)
        if a is not None and is_fadeable(a) and is_fadeable(b):
            # Two numbers: fade when they differ, otherwise omit (nothing to write).
            if a != b:
                fade.append((key, a, b))
        else:
            # A switch/enum, or a parameter only present in the target: snap to it.
            snap.append((key, b))
    return fade, snap


def frames(fade: list, *, duration_ms: int, step_ms: int) -> list[dict]:
    """Interpolated frames for a fade, one ``{key: value}`` dict per step.

    The first frame is the start (t=0); the last is the exact target (t=1), so a
    caller that writes every frame ends exactly on target. At least one frame is
    always produced. ``step_ms`` is the *target* cadence; the cadence the console
    can actually sustain is measured live (see ``proto_fade.py``).
    """
    if duration_ms <= 0 or step_ms <= 0:
        # No time to fade: jump straight to the target in a single frame.
        return [{key: b for (key, _a, b) in fade}]
    steps = max(1, round(duration_ms / step_ms))
    return [
        {key: lerp(a, b, i / steps) for (key, a, b) in fade} for i in range(steps + 1)
    ]
