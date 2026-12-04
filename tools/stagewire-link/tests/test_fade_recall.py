"""Fading presets: ramp the chosen sections, snap the rest, interruptible per mic.

These run without a console. ``FadeConsole`` is a fake that supports exactly the methods the
ramp needs (read definitions/values, apply a snap blob, write ramped values). The math itself is
covered in ``test_fade.py``; here we check the wiring: which leaves ramp vs snap, that a newer cue
for the same mic cancels the in-flight ramp (option 1: always converging, never stuck between two),
and that a console that cannot set a chosen section live degrades it to a snap.
"""

import asyncio

from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine
from stagewire_link.presets import FadePlan, build_snap_blob, flatten_blob


def make_blob(index, *, eq_gain=0.0, dyn_attack=0.0, headamp_gain=5.0, gate_thr=-30.0):
    """A GLD-shaped person preset blob with a few scalar leaves in a few sections.

    ``eq``/``dyn``/``gate`` nest under ``generic`` (matching the console); ``headamp`` sits at the top
    level of its node, matching ``presets.EDITABLE``'s path for it.
    """
    return {
        "data": {
            "eq": {"generic": {"bands.1.gain": eq_gain}},
            "dyn": {"generic": {"attack": dyn_attack}},
            "gate": {"generic": {"thr": gate_thr}},
            "headamp": {"gain": headamp_gain},
        },
        "scope": 24,
        "channel": {"offset": index, "type": 0},
    }


class FadeConsole:
    """Minimal console for the fade path: remembers written values, returns definitions on request."""

    def __init__(self, index, current, settable):
        self.index = index
        self.state = dict(current)
        self.defs = {p: {"type": "float"} for p in settable}
        self.applied_snap = None
        self.writes = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def check(self):
        return {}

    async def parameter_definition(self, path):
        return self.defs.get(path)

    async def get_value(self, path):
        return self.state.get(path)

    async def set_value(self, path, value, value_format):
        self.state[path] = value
        self.writes.append((path, value))

    async def create_channel_preset(self, index, scope):
        return {"data": {}, "scope": scope, "channel": {"offset": index, "type": 0}}

    async def apply_channel_preset(self, blob):
        self.applied_snap = blob

    async def get_channel(self, index):
        return {"name": "", "color": None}

    async def console_layout(self):
        return []

    async def routing_enums(self):
        return {}


def make_engine():
    return SyncEngine(Config("ws://x/y", "t", ms_base_url="http://x"))


def patch_client(monkeypatch, console):
    monkeypatch.setattr(
        "stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console
    )


# --- pure helpers ------------------------------------------------------------------------------


def test_flatten_blob_maps_each_scalar_leaf_to_a_console_path():
    leaves = flatten_blob(0, make_blob(0)["data"])
    by_path = {l["console_path"]: l for l in leaves}
    assert by_path["ch.0.peq.bands.1.gain"]["section"] == "eq"
    assert by_path["ch.0.dyn.attack"]["section"] == "dyn"
    assert by_path["ch.0.headamp.gain"]["section"] == "headamp"
    # the blob value is carried through
    assert by_path["ch.0.peq.bands.1.gain"]["value"] == 0.0


def test_build_snap_blob_drops_only_the_named_leaves():
    data = make_blob(0, eq_gain=3.0, headamp_gain=7.0)["data"]
    leaves = flatten_blob(0, data)
    eq_paths = [l["blob_path"] for l in leaves if l["section"] == "eq"]
    snap = build_snap_blob(
        {"data": data, "scope": 24, "channel": {"offset": 0, "type": 0}}, eq_paths
    )
    assert "eq" not in snap["data"], (
        "eq leaves should be removed so they are ramped, not snapped"
    )
    assert "headamp" in snap["data"], "everything else stays for the atomic recall"


# --- orchestration -----------------------------------------------------------------------------


async def test_fade_ramps_chosen_sections_and_snaps_the_rest(monkeypatch):
    # EQ is chosen to fade; headamp is not, so it must be applied atomically (snap), not ramped.
    console = FadeConsole(
        0,
        {"ch.0.peq.bands.1.gain": 0.0, "ch.0.headamp.gain": 5.0},
        {"ch.0.peq.bands.1.gain"},
    )
    patch_client(monkeypatch, console)
    engine = make_engine()
    blob = make_blob(0, eq_gain=12.0, headamp_gain=20.0)
    fade = FadePlan(sections=("eq",), duration_ms=10)
    result = await engine._recall(console, 1, blob, fade=fade)
    assert result == "ok"
    await engine._fades[1]  # let the ramp finish
    # EQ ramped to its exact target
    assert console.state["ch.0.peq.bands.1.gain"] == 12.0
    # headamp went through the atomic recall, never a per-parameter set_value
    assert all("headamp" not in p for p, _ in console.writes)
    assert console.applied_snap["data"]["headamp"]["gain"] == 20.0


async def test_non_settable_section_degrades_to_a_snap(monkeypatch):
    # Both eq and dyn are chosen, but only eq is live-settable here (Qu cannot set EQ per-parameter:
    # invert the situation by making dyn the settable one). dyn ramps, eq snaps.
    console = FadeConsole(
        0,
        {"ch.0.peq.bands.1.gain": 0.0, "ch.0.dyn.attack": 0.0},
        {"ch.0.dyn.attack"},
    )
    patch_client(monkeypatch, console)
    engine = make_engine()
    blob = make_blob(0, eq_gain=9.0, dyn_attack=80.0)
    fade = FadePlan(sections=("eq", "dyn"), duration_ms=10)
    await engine._recall(console, 1, blob, fade=fade)
    await engine._fades[1]
    assert console.state["ch.0.dyn.attack"] == 80.0
    # eq was not settable: no per-parameter write, but it is present in the snapped blob
    assert all("peq" not in p for p, _ in console.writes)
    assert console.applied_snap["data"]["eq"]["generic"]["bands.1.gain"] == 9.0


async def test_prepare_fade_reads_the_live_value_as_the_ramp_start(monkeypatch):
    # option 1 continuity: if the channel is already mid-fade, the next ramp starts from there.
    console = FadeConsole(0, {"ch.0.peq.bands.1.gain": 5.0}, {"ch.0.peq.bands.1.gain"})
    patch_client(monkeypatch, console)
    engine = make_engine()
    blob = make_blob(0, eq_gain=10.0)
    fade = FadePlan(sections=("eq",), duration_ms=400)
    plan = await engine._prepare_fade(console, 1, blob, fade)
    assert plan is not None
    # start == the live value (5.0), target == the blob's 10.0
    assert plan["fade_pairs"] == [("ch.0.peq.bands.1.gain", 5.0, 10.0)]


async def test_recall_falls_back_to_atomic_when_no_fade_sections(monkeypatch):
    console = FadeConsole(0, {}, set())
    patch_client(monkeypatch, console)
    engine = make_engine()
    blob = make_blob(0, eq_gain=9.0)
    # empty sections -> no ramp; the whole blob is recalled atomically
    result = await engine._recall(
        console, 1, blob, fade=FadePlan(sections=(), duration_ms=400)
    )
    assert result in ("ok", "adjusted", "failed")  # atomic path ran
    assert engine._fades == {}  # nothing launched in the background
    assert console.applied_snap is not None  # full blob applied


async def test_a_newer_cue_cancels_the_in_flight_fade_for_the_same_mic(monkeypatch):
    # A very long first fade (so it is clearly still running) is interrupted by a shorter one.
    console = FadeConsole(
        0,
        {"ch.0.peq.bands.1.gain": 0.0},
        {"ch.0.peq.bands.1.gain"},
    )
    patch_client(monkeypatch, console)
    engine = make_engine()
    fade = FadePlan(
        sections=("eq",), duration_ms=400000
    )  # will not finish on its own in time
    await engine._recall(console, 1, make_blob(0, eq_gain=-10.0), fade=fade)
    first = engine._fades[1]
    assert not first.done()
    await asyncio.sleep(0)  # let the first ramp start and write its opening frame

    # New cue for the same mic, a different (short) target.
    short = FadePlan(sections=("eq",), duration_ms=10)
    await engine._recall(console, 1, make_blob(0, eq_gain=10.0), fade=short)
    second = engine._fades[1]
    assert second is not first
    await second  # let the replacement finish; the event loop delivers the first's cancellation here
    assert first.cancelled() or first.done()  # the in-flight fade was stopped
    # The mic ends on the new person's value, not stuck between the two.
    assert console.state["ch.0.peq.bands.1.gain"] == 10.0
