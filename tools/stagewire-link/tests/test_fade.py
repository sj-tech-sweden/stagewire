"""Pure logic for fading presets, tested without a console."""

from stagewire_link.fade import (
    frames,
    is_fadeable,
    lerp,
    quantize,
    split_fadeable,
)


def test_is_fadeable_distinguishes_numbers_from_switches():
    assert is_fadeable(0.0)
    assert is_fadeable(-46)
    assert is_fadeable(3.5)
    # A bool is a subclass of int but must not be faded.
    assert not is_fadeable(True)
    assert not is_fadeable(False)
    # Enum codes and strings snap.
    assert not is_fadeable("peak")
    assert not is_fadeable(None)


def test_lerp_endpoints_and_midpoint():
    assert lerp(0.0, 10.0, 0.0) == 0.0
    assert lerp(0.0, 10.0, 1.0) == 10.0
    assert lerp(0.0, 10.0, 0.5) == 5.0
    # out-of-range t is clamped
    assert lerp(0.0, 10.0, -1.0) == 0.0
    assert lerp(0.0, 10.0, 2.0) == 10.0


def test_quantize_rounds_ints_keeps_floats():
    assert quantize(3.6, is_int=True) == 4
    assert quantize(3.2, is_int=True) == 3
    assert quantize(3.2, is_int=False) == 3.2


def test_split_fadeable_separates_numeric_from_switch():
    frm = {
        "ch.0.dyn.thr": -14.0,
        "ch.0.dyn.on": True,
        "ch.0.gate.thr": -40.0,
        "ch.0.headamp.gain": 20.0,
    }
    to = {
        "ch.0.dyn.thr": -20.0,  # numeric, differs -> fade
        "ch.0.dyn.on": False,  # bool -> snap
        "ch.0.gate.thr": -40.0,  # equal -> omitted
        "ch.0.headamp.gain": 20.0,  # equal -> omitted
        "ch.0.delay.time": 5.0,  # only in target -> snap
    }
    fade, snap = split_fadeable(frm, to)
    assert fade == [("ch.0.dyn.thr", -14.0, -20.0)]
    assert ("ch.0.dyn.on", False) in snap
    assert ("ch.0.delay.time", 5.0) in snap
    keys = {k for k, _ in snap}
    assert "ch.0.gate.thr" not in keys
    assert "ch.0.headamp.gain" not in keys


def test_split_fadeable_omits_keys_only_in_from():
    frm = {"ch.0.extra": 1.0}
    to = {"ch.0.dyn.thr": -20.0}
    fade, snap = split_fadeable(frm, to)
    assert fade == []
    # extra is not in target, so nothing to write for it
    assert all(k != "ch.0.extra" for k, _ in snap)


def test_frames_start_end_and_count():
    fade = [("ch.0.dyn.thr", 0.0, 10.0)]
    out = frames(fade, duration_ms=2000, step_ms=50)
    # round(2000/50)=40 steps -> 41 frames
    assert len(out) == 41
    assert out[0]["ch.0.dyn.thr"] == 0.0
    assert out[-1]["ch.0.dyn.thr"] == 10.0
    # monotonically increasing
    vals = [f["ch.0.dyn.thr"] for f in out]
    assert vals == sorted(vals)


def test_frames_zero_duration_yields_single_target_frame():
    fade = [("a", 1.0, 9.0)]
    out = frames(fade, duration_ms=0, step_ms=50)
    assert len(out) == 1
    assert out[0]["a"] == 9.0


def test_frames_interpolates_multiple_keys():
    fade = [("a", 0.0, 4.0), ("b", 10.0, 20.0)]
    out = frames(fade, duration_ms=100, step_ms=100)
    # 1 step -> 2 frames: start and end
    assert len(out) == 2
    assert out[0] == {"a": 0.0, "b": 10.0}
    assert out[1] == {"a": 4.0, "b": 20.0}
