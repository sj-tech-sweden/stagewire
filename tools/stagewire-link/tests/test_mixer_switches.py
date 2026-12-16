"""Following the console's PAFL (issue #339) and mutes (issue #346) live from Mixing Station.

Mixing Station exposes no selected channel, but each strip's PAFL (``ch.N.solo``) can be
subscribed to. Link reports the one input channel in PAFL; it never guesses when none, several, or
not yet known.
"""

import json

from stagewire_link.config import Config
from stagewire_link.console_caps import ConsoleCaps
from stagewire_link.engine import SyncEngine
from stagewire_link.mixer_switches import MixerSwitches, parse_solo, parse_switch

GLD80 = ConsoleCaps(mono_inputs=44, stereo_inputs=(44, 45), probed=True)


def _solo(strip: int, value) -> str:
    return json.dumps(
        {"path": f"/console/data/get/ch.{strip}.solo/val", "body": {"value": value}}
    )


def _on(strip: int, value) -> dict:
    return {
        "path": f"/console/data/get/ch.{strip}.mix.on/val",
        "body": {"value": value},
    }


def _pafl(numbers, caps: ConsoleCaps | None = None) -> MixerSwitches:
    pafl = MixerSwitches("http://127.0.0.1:8080")
    pafl.watch(numbers, (caps or ConsoleCaps()).input_strip)
    pafl._connected = True
    return pafl


def test_parse_solo_reads_only_pafl_values():
    assert parse_solo(json.loads(_solo(3, True))) == (3, True)
    assert parse_solo(json.loads(_solo(3, 0))) == (3, False)
    # other paths and odd values are not PAFL
    assert parse_solo(_on(3, True)) is None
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
    # PAFL and mute of each strip, on the same socket (issue #346)
    assert [(m["method"], m["path"], m["body"]) for m in ws.sent] == [
        ("POST", "/console/data/subscribe", {"path": "ch.0.solo", "format": "val"}),
        ("GET", "/console/data/get/ch.0.solo/val", None),
        ("POST", "/console/data/subscribe", {"path": "ch.0.mix.on", "format": "val"}),
        ("GET", "/console/data/get/ch.0.mix.on/val", None),
        ("POST", "/console/data/subscribe", {"path": "ch.1.solo", "format": "val"}),
        ("GET", "/console/data/get/ch.1.solo/val", None),
        ("POST", "/console/data/subscribe", {"path": "ch.1.mix.on", "format": "val"}),
        ("GET", "/console/data/get/ch.1.mix.on/val", None),
    ]
    pafl._take(_solo(0, True), subscribed)
    pafl.watch([2, 3])
    ws.sent.clear()
    subscribed = await pafl._resubscribe(ws, subscribed)
    assert subscribed == {1, 2}
    assert [m["path"] for m in ws.sent] == [
        "/console/data/unsubscribe",
        "/console/data/unsubscribe",
        "/console/data/subscribe",
        "/console/data/get/ch.2.solo/val",
        "/console/data/subscribe",
        "/console/data/get/ch.2.mix.on/val",
    ]
    assert [m["body"]["path"] for m in ws.sent if m["method"] == "POST"] == [
        "ch.0.solo",
        "ch.0.mix.on",
        "ch.2.solo",
        "ch.2.mix.on",
    ]
    # the dropped strip's old PAFL state is forgotten
    assert ("solo", 0) not in pafl._values and ("mix.on", 0) not in pafl._values


def _engine(pafl: MixerSwitches) -> tuple[SyncEngine, FakeWS]:
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    ws = FakeWS()
    engine._ws = ws
    engine._switches = pafl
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


def test_mutes_follow_mix_on_and_an_unreadable_strip_stays_unknown():
    assert parse_switch(_on(2, False)) == ("mix.on", 2, False)
    # an error on a mute path is unknown, never "muted" (unlike PAFL, where it is "not in PAFL")
    error = {"path": "/console/data/get/ch.2.mix.on/val", "body": None, "error": "x"}
    assert parse_switch(error) == ("mix.on", 2, None)
    pafl = _pafl([1, 2, 45, 46], GLD80)
    subscribed = {0, 1, 44}
    assert pafl.mutes() == {}
    version = pafl.mute_version
    pafl._take(json.dumps(_on(0, True)), subscribed)  # open
    pafl._take(json.dumps(_on(1, False)), subscribed)  # muted
    pafl._take(json.dumps(_on(44, 0)), subscribed)  # ST 1 muted: both legs
    assert pafl.mutes() == {1: False, 2: True, 45: True, 46: True}
    assert pafl.mute_version == version + 3
    # the same value again is no change; PAFL values never bump the mute version
    pafl._take(json.dumps(_on(0, True)), subscribed)
    pafl._take(_solo(0, True), subscribed)
    assert pafl.mute_version == version + 3
    # an error answer forgets that strip's mute rather than guessing
    pafl._take(
        json.dumps(error | {"path": "/console/data/get/ch.1.mix.on/val"}), subscribed
    )
    assert pafl.mutes() == {1: False, 45: True, 46: True}
    # not connected: None, so the engine polls instead
    pafl._connected = False
    assert pafl.mutes() is None


async def test_a_mute_change_is_sent_at_once_from_the_fast_loop():
    pafl = _pafl([1, 2])
    engine, ws = _engine(pafl)
    engine._meters = type(
        "Meters", (), {"signal": lambda self, n, now: False, "clip": lambda self, n, now: None}
    )()
    subscribed = {0, 1}
    await engine._report_mutes()
    assert [
        m for m in ws.sent if m["type"] == "mixer.status"
    ] == []  # nothing known yet
    pafl._take(json.dumps(_on(0, True)), subscribed)
    pafl._take(json.dumps(_on(1, True)), subscribed)
    await engine._report_mutes()
    status = [m["payload"] for m in ws.sent if m["type"] == "mixer.status"]
    assert status[-1]["channels"] == [
        {"number": 1, "muted": False, "signal": False, "clip": None},
        {"number": 2, "muted": False, "signal": False, "clip": None},
    ]
    await engine._report_mutes()  # no change: nothing more
    assert len([m for m in ws.sent if m["type"] == "mixer.status"]) == 1
    pafl._take(json.dumps(_on(1, False)), subscribed)
    await engine._report_mutes()
    status = [m["payload"] for m in ws.sent if m["type"] == "mixer.status"]
    assert len(status) == 2 and status[-1]["channels"][1]["muted"] is True


async def test_the_1s_round_uses_live_mutes_and_polls_only_while_the_socket_is_down(
    monkeypatch,
):
    pafl = _pafl([1, 2])
    engine, ws = _engine(pafl)

    class Meters:
        def watch(self, *args):
            pass

        def signal(self, number, now):
            return False

        def clip(self, number, now):
            return None

    engine._meters, engine._meters_url = Meters(), engine.config.ms_base_url
    engine._switches_url = engine.config.ms_base_url
    opened: list[str] = []

    class Console:
        def __init__(self, *args, **kwargs):
            opened.append("open")

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get_value(self, path):
            return {"ch.0.mix.on": False, "ch.1.mix.on": True}.get(path)

    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", Console)
    subscribed = {0, 1}
    pafl._take(json.dumps(_on(0, True)), subscribed)
    pafl._take(json.dumps(_on(1, True)), subscribed)
    await engine._report_mixer()
    assert opened == []  # live: Mixing Station is not polled
    assert engine._mutes == {1: False, 2: False}
    # the socket dropped: the round falls back to the 2 s poll at once
    pafl._connected = False
    await engine._report_mixer()
    assert opened == ["open"]
    assert engine._mutes == {1: True, 2: False}
    # back, but the console never answers channel 2's mute subscription: channel 1 is live, 2 is
    # still polled (once the poll is due again), and the fast loop keeps the polled value
    pafl._connected = True
    pafl._values.pop(("mix.on", 1))
    engine._mixer_polled_at = 0.0
    await engine._report_mixer()
    assert opened == ["open", "open"]
    assert engine._mutes == {1: False, 2: False}
    pafl._take(json.dumps(_on(0, False)), subscribed)
    await engine._report_mutes()
    assert engine._mutes == {1: True, 2: False}
    status = [m["payload"] for m in ws.sent if m["type"] == "mixer.status"]
    assert status[-1]["channels"][0] == {
        "number": 1,
        "muted": True,
        "signal": False,
        "clip": None,
    }


def test_a_pafl_change_is_logged_once_at_info(caplog):
    """PAFL presses show in Link's log (the DEBUG-level diagnosis of issue #339 depends on it)."""
    pafl = _pafl([1, 2])
    subscribed = {0, 1}
    with caplog.at_level("INFO", logger="stagewire_link.mixer_switches"):
        pafl._take(_solo(1, True), subscribed)
        pafl._take(_solo(1, True), subscribed)  # same value again: not a change
        pafl._take(_solo(1, False), subscribed)
    messages = [r.getMessage() for r in caplog.records]
    assert messages == ["mixer switches: ch.1.solo in PAFL", "mixer switches: ch.1.solo off"]


def test_live_solo_and_mute_messages_without_val_are_read():
    """Regression: a GLD answers the live value on ``/console/data/get/ch.6.solo`` (no ``/val``),
    and the parser dropped it, so PAFL never reached the channel list (protocol 27 debug log)."""
    live_solo = {
        "path": "/console/data/get/ch.6.solo",
        "method": "GET",
        "body": {"format": "val", "value": True},
    }
    live_mute = {
        "path": "/console/data/get/ch.6.mix.on",
        "method": "GET",
        "body": {"format": "val", "value": False},
    }
    assert parse_switch(live_solo) == ("solo", 6, True)
    assert parse_switch(live_mute) == ("mix.on", 6, False)
    assert parse_solo(live_solo) == (6, True)
