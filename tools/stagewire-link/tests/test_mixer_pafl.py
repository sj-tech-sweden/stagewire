"""Following the console's PAFL in the channel list (issue #339).

Mixing Station exposes no selected channel, but each strip's PAFL (``ch.N.solo``) can be
subscribed to. Link reports the one input channel in PAFL; it never guesses when none, several, or
not yet known.
"""

import json

from stagewire_link.config import Config
from stagewire_link.console_caps import ConsoleCaps
from stagewire_link.engine import SyncEngine
from stagewire_link.mixer_pafl import MixerPafl, parse_solo

GLD80 = ConsoleCaps(mono_inputs=44, stereo_inputs=(44, 45), probed=True)


def _solo(strip: int, value) -> str:
    return json.dumps(
        {"path": f"/console/data/get/ch.{strip}.solo/val", "body": {"value": value}}
    )


def _pafl(numbers, caps: ConsoleCaps | None = None) -> MixerPafl:
    pafl = MixerPafl("http://127.0.0.1:8080")
    pafl.watch(numbers, (caps or ConsoleCaps()).input_strip)
    pafl._connected = True
    return pafl


def test_parse_solo_reads_only_pafl_values():
    assert parse_solo(json.loads(_solo(3, True))) == (3, True)
    assert parse_solo(json.loads(_solo(3, 0))) == (3, False)
    # other paths and odd values are not PAFL
    assert (
        parse_solo(
            {"path": "/console/data/get/ch.3.mix.on/val", "body": {"value": True}}
        )
        is None
    )
    assert (
        parse_solo({"path": "/console/data/get/ch.3.solo/val", "body": {"value": 0.5}})
        is None
    )
    # a strip whose PAFL the console cannot read is not in PAFL (it never stays unknown)
    error = {"path": "/console/data/get/ch.3.solo/val", "body": None, "error": "x"}
    assert parse_solo(error) == (3, False)
    assert parse_solo({"path": "/app/state", "body": {}}) is None


def test_one_input_in_pafl_is_the_selection_and_anything_else_is_none():
    pafl = _pafl([1, 2, 3])
    subscribed = {0, 1, 2}
    # not every strip has answered yet: unknown, not "nothing in PAFL"
    pafl._take(_solo(0, False), subscribed)
    assert pafl.selection() is None
    pafl._take(_solo(1, False), subscribed)
    pafl._take(_solo(2, False), subscribed)
    assert pafl.selection() == ()
    pafl._take(_solo(1, True), subscribed)
    assert pafl.selection() == (2,)
    # two inputs in PAFL (additive mode): it never picks one of them
    pafl._take(_solo(2, True), subscribed)
    assert pafl.selection() == ()
    pafl._take(_solo(1, False), subscribed)
    assert pafl.selection() == (3,)
    # a value for a strip that is not subscribed (an FX return, a bus) is ignored
    pafl._take(_solo(40, True), subscribed)
    assert pafl.selection() == (3,)
    # disconnected: unknown again
    pafl._connected = False
    assert pafl.selection() is None


def test_a_native_stereo_input_gives_both_legs_and_strips_past_it_are_not_watched():
    # GLD-80: 45/46 are ST 1 (strip 44), 47/48 ST 2 (strip 45); 49 has no input strip (FX return)
    pafl = _pafl([1, 45, 46, 47, 48, 49], GLD80)
    assert pafl._wanted == ((1, 0), (45, 44), (46, 44), (47, 45), (48, 45))
    subscribed = {0, 44, 45}
    for strip in subscribed:
        pafl._take(_solo(strip, False), subscribed)
    pafl._take(_solo(44, True), subscribed)
    assert pafl.selection() == (45, 46)


class FakeWS:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(json.loads(text))


async def test_resubscribe_asks_for_new_strips_and_drops_old_ones():
    pafl = _pafl([1, 2])
    ws = FakeWS()
    subscribed = await pafl._resubscribe(ws, set())
    assert subscribed == {0, 1}
    # each subscription is followed by a GET, so the state is known without waiting
    assert [(m["method"], m["path"], m["body"]) for m in ws.sent] == [
        ("POST", "/console/data/subscribe", {"path": "ch.0.solo", "format": "val"}),
        ("GET", "/console/data/get/ch.0.solo/val", None),
        ("POST", "/console/data/subscribe", {"path": "ch.1.solo", "format": "val"}),
        ("GET", "/console/data/get/ch.1.solo/val", None),
    ]
    pafl._take(_solo(0, True), subscribed)
    pafl.watch([2, 3])
    ws.sent.clear()
    subscribed = await pafl._resubscribe(ws, subscribed)
    assert subscribed == {1, 2}
    assert [m["path"] for m in ws.sent] == [
        "/console/data/unsubscribe",
        "/console/data/subscribe",
        "/console/data/get/ch.2.solo/val",
    ]
    assert ws.sent[0]["body"]["path"] == "ch.0.solo"
    assert ws.sent[1]["body"]["path"] == "ch.2.solo"
    # the dropped strip's old PAFL state is forgotten
    assert 0 not in pafl._solo


def _engine(pafl: MixerPafl) -> tuple[SyncEngine, FakeWS]:
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    ws = FakeWS()
    engine._ws = ws
    engine._pafl = pafl
    engine.live_plans = {
        "L1": {
            "enabled": True,
            "names": True,
            "job_id": "job-1",
            "list_id": "L1",
            "songs": {"e1": [{"channel_number": 1}, {"channel_number": 2}]},
        }
    }
    return engine, ws


def _selections(ws: FakeWS) -> list[dict]:
    return [m["payload"] for m in ws.sent if m["type"] == "mixer.selection"]


async def test_the_selection_is_sent_on_change_only_and_never_while_unknown():
    pafl = _pafl([1, 2, 3])
    subscribed = {0, 1, 2}
    engine, ws = _engine(pafl)
    pafl._take(_solo(0, True), subscribed)
    await engine._report_selection()
    assert _selections(ws) == []  # strips 1 and 2 have not answered yet
    pafl._take(_solo(1, False), subscribed)
    pafl._take(_solo(2, False), subscribed)
    await engine._report_selection()
    assert _selections(ws) == [{"job_id": "job-1", "list_id": "L1", "numbers": [1]}]
    await engine._report_selection()
    assert len(_selections(ws)) == 1  # unchanged: nothing more
    # channel 3 is not in this list: a PAFL there is "none" for this list
    pafl._take(_solo(0, False), subscribed)
    pafl._take(_solo(2, True), subscribed)
    await engine._report_selection()
    assert _selections(ws)[-1]["numbers"] == []
    # a lost console leaves the last state alone instead of clearing everyone's selection
    pafl._connected = False
    await engine._report_selection()
    assert len(_selections(ws)) == 2
