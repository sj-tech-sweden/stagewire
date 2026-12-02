"""Person presets on the console: rules, verification and the full apply / restore flow.

The console is a fake that behaves like the real Mixing Station recall measured on a GLD: apply is
asynchronous and silent, values are clamped to the console's range, and a blob without a target
channel is refused. No test opens a socket.
"""

import asyncio
import copy
import json
import time

import httpx
import pytest
from test_live_names import BASE, FakeConsole, FakeOntimeNow, _snapshot, _ticks

from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine
from stagewire_link.ms_client import MixingStationClient
from stagewire_link.presets import Action, classify, differences, plan_actions, retarget

SCOPE = 24  # EQ + Dyn


def blob(attack=0.03, gain=0.0, scope=SCOPE):
    return {
        "data": {
            "eq": {"generic": {"bands.1.gain": gain}},
            "dyn": {"generic": {"attack": attack, "thr": -23.0}},
        },
        "scope": scope,
        "channel": {"offset": 0, "type": 0},
    }


A, C = blob(gain=4.0), blob(gain=-3.0)  # Anna's and Cia's presets
B1, B2, COMMON = blob(gain=0.1), blob(gain=0.2), blob(gain=0.5)

PLAN = {
    "job_id": "j1",
    "list_id": "l1",
    "enabled": True,
    "songs": {
        "s1": [
            {"channel_number": 1, "name": "Anna", "persons": ["anna"]},
            {"channel_number": 2, "name": "Bo", "persons": ["bo"]},
        ],
        "s2": [{"channel_number": 1, "name": "Cia", "persons": ["cia"]}],
        "s3": [{"channel_number": 2, "name": "Bo", "persons": ["bo"]}],
        "s4": [{"channel_number": 1, "name": "Anna", "persons": ["anna"]}],
        "dbl": [{"channel_number": 1, "name": "Anna / Cia", "persons": ["anna", "cia"]}],
        "move": [{"channel_number": 2, "name": "Anna", "persons": ["anna"]}],
    },
}


def table(**over):
    base = {
        "job_id": "j1",
        "list_id": "l1",
        "enabled": True,
        "scope": SCOPE,
        "reapply_same": False,
        "people": {"anna": A, "cia": C},
        "baselines": {"1": B1, "2": B2},
        "common": None,
    }
    base.update(over)
    return base


# --- pure rules ----------------------------------------------------------------------------


def acts(**kw):
    args = {
        "enabled": True,
        "desired": {},
        "applied": {},
        "people": {"anna", "cia"},
        "baselines": {1, 2},
        "reapply_same": False,
    }
    args.update(kw)
    return plan_actions(**args)


def test_a_person_with_a_preset_on_a_mic_with_a_baseline_gets_it_applied():
    assert acts(desired={1: ["anna"]}) == [Action("apply", 1, "anna")]


def test_no_baseline_means_no_preset_because_it_could_not_be_undone():
    assert acts(desired={1: ["anna"]}, baselines=set()) == []


def test_a_person_without_a_preset_gets_nothing_and_a_mic_with_two_people_gets_nothing():
    assert acts(desired={1: ["bo"]}) == []
    assert acts(desired={1: ["anna", "cia"]}) == []


def test_a_mic_whose_person_left_is_restored_before_the_new_applies_happen():
    result = acts(desired={1: ["cia"], 2: []}, applied={1: "anna", 2: "anna"})
    assert result == [Action("restore", 2), Action("apply", 1, "cia")]  # restores first


def test_the_same_person_staying_on_a_mic_is_left_alone_unless_reapply_is_on():
    assert acts(desired={1: ["anna"]}, applied={1: "anna"}) == []
    assert acts(desired={1: ["anna"]}, applied={1: "anna"}, reapply_same=True) == [
        Action("apply", 1, "anna")
    ]


def test_switching_presets_off_restores_everything_that_carries_one():
    assert acts(enabled=False, desired={1: ["anna"]}, applied={1: "anna", 2: "cia"}) == [
        Action("restore", 1),
        Action("restore", 2),
    ]


def test_a_mic_whose_baseline_vanished_is_only_forgotten_not_restored():
    assert acts(desired={}, applied={1: "anna"}, baselines=set()) == [Action("forget", 1)]


def test_retarget_aims_a_copy_at_the_channel_and_always_sets_it():
    moved = retarget(A, 7)
    assert moved["channel"] == {"offset": 7, "type": 0} and A["channel"]["offset"] == 0
    bare = copy.deepcopy(A)
    del bare["channel"]
    assert retarget(bare, 3)["channel"] == {"offset": 3, "type": 0}  # mandatory: no channel hangs


def test_differences_use_a_tolerance_and_classify_tells_clamped_from_failed():
    assert differences(A["data"], copy.deepcopy(A["data"])) == []
    nearly = copy.deepcopy(A["data"])
    nearly["eq"]["generic"]["bands.1.gain"] = 4.0001
    assert differences(A["data"], nearly) == []  # float noise is not a difference
    clamped = copy.deepcopy(A["data"])
    clamped["dyn"]["generic"]["attack"] = 0.5
    assert classify(differences(A["data"], clamped)) == "adjusted"
    missing = copy.deepcopy(A["data"])
    del missing["dyn"]
    assert classify(differences(A["data"], missing)) == "failed"
    assert classify([]) == "ok"


# --- a console that behaves like the real one ----------------------------------------------


class PresetConsole(FakeConsole):
    """Recall is asynchronous (visible after ``delay`` reads), silent, and clamped."""

    def __init__(self, channels=None, delay=0, clamp_attack=None, ignore=False, down=False):
        super().__init__()
        self.data = {i: copy.deepcopy(d["data"]) for i, d in (channels or {}).items()}
        self.delay, self.clamp_attack, self.ignore, self.down = delay, clamp_attack, ignore, down
        self.applies: list[tuple[int, dict]] = []
        self.creates: list[int] = []
        self._queue: list[list] = []

    async def check(self):
        if self.down:
            raise ConnectionError("Mixing Station is off")
        return {}

    def _settle(self):
        for item in list(self._queue):
            item[0] -= 1
            if item[0] <= 0:
                _, index, data = item
                if self.clamp_attack is not None:
                    data["dyn"]["generic"]["attack"] = max(
                        data["dyn"]["generic"]["attack"], self.clamp_attack
                    )
                self.data[index] = data
                self._queue.remove(item)

    async def create_channel_preset(self, index, scope):
        self.creates.append(index)
        self._settle()
        return {
            "data": copy.deepcopy(self.data.get(index, blob()["data"])),
            "scope": scope,
            "channel": {"offset": index, "type": 0},
        }

    async def apply_channel_preset(self, payload):
        if "channel" not in payload:
            raise ValueError("a channel preset needs the channel it applies to")
        index = payload["channel"]["offset"]
        self.applies.append((index, copy.deepcopy(payload["data"])))
        if not self.ignore:
            self._queue.append([self.delay, index, copy.deepcopy(payload["data"])])

    async def preset_scopes(self):
        return [{"name": "EQ", "bit": 16}, {"name": "Dyn", "bit": 8}]


def gain(console, index):
    return console.data[index]["eq"]["generic"]["bands.1.gain"]


@pytest.fixture
def ps(monkeypatch):
    config = Config(
        "ws://x", "t", ontime_base_url=BASE, ontime_now_poll_seconds=1, plugins=["mixing_station"]
    )
    engine = SyncEngine(config)
    console = PresetConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    monkeypatch.setattr("stagewire_link.engine.PRESET_VERIFY_SECONDS", 0.05)
    real_sleep = asyncio.sleep

    async def fast(_seconds):
        await real_sleep(0)

    monkeypatch.setattr("stagewire_link.engine.asyncio.sleep", fast)
    engine._ingest_assignment(_snapshot())
    engine.live_plans["l1"] = PLAN
    return engine, console


async def go(engine, event, **table_over):
    """Run the presets pass for ``event`` with the table (as Stagewire would have pushed it)."""
    if table_over or "l1" not in engine.presets_tables:
        engine.presets_tables["l1"] = table(**table_over)
    engine.live_event_id = event
    return await engine._apply_presets()


# --- apply, replace, restore ---------------------------------------------------------------


async def test_a_song_start_applies_each_singers_preset_to_their_own_mic_only(ps):
    engine, console = ps
    assert await go(engine, "s1") is True
    assert gain(console, 0) == 4.0  # Anna's EQ landed on mic 1 (channel index 0)
    assert 1 not in console.data  # Bo has no preset: mic 2 was never written
    assert engine.preset_applied == {1: "anna"}
    assert [index for index, _ in console.applies] == [0]


async def test_the_next_cue_replaces_the_preset_and_the_end_restores_the_baseline(ps):
    engine, console = ps
    await go(engine, "s1")
    await go(engine, "s2")  # Cia takes Anna's mic: her preset replaces Anna's
    assert gain(console, 0) == -3.0 and engine.preset_applied == {1: "cia"}
    await go(engine, None)  # nothing is running: the mic goes back to its own baseline
    assert gain(console, 0) == 0.1 and engine.preset_applied == {}


async def test_a_mic_nobody_is_on_any_more_is_restored_at_the_next_cue(ps):
    engine, console = ps
    await go(engine, "s1")
    await go(engine, "s3")  # only Bo, who has no preset: mic 1 is idle
    assert gain(console, 0) == 0.1 and engine.preset_applied == {}


async def test_the_same_person_on_the_same_mic_in_the_next_song_changes_nothing(ps):
    engine, console = ps
    await go(engine, "s1")
    console.applies.clear()
    await go(engine, "s4")  # Anna again on mic 1
    assert console.applies == []
    await go(engine, "s4", reapply_same=True)
    assert console.applies == []  # already exactly what the console holds: nothing to write
    # the option matters when the engineer has tweaked the mic meanwhile: the cue puts it back
    console.data[0]["eq"]["generic"]["bands.1.gain"] = 9.0
    await go(engine, "s4", reapply_same=True)
    assert len(console.applies) == 1 and gain(console, 0) == 4.0


async def test_a_mic_with_no_baseline_never_gets_a_preset(ps):
    engine, console = ps
    await go(engine, "s1", baselines={})
    assert console.applies == [] and engine.preset_applied == {}


async def test_two_people_on_one_mic_get_no_preset(ps):
    engine, console = ps
    await go(engine, "dbl")
    assert console.applies == []


async def test_switching_presets_off_restores_every_mic_that_carries_one(ps):
    engine, console = ps
    await go(engine, "s1")
    await go(engine, "s1", enabled=False)
    assert gain(console, 0) == 0.1 and engine.preset_applied == {}


async def test_a_blob_captured_under_another_scope_is_never_used(ps):
    engine, console = ps
    await go(engine, "s1", people={"anna": blob(gain=4.0, scope=16)})  # list scope is 24
    assert console.applies == []


# --- one common baseline -------------------------------------------------------------------


async def test_a_common_baseline_restores_every_mic_that_has_no_baseline_of_its_own(ps):
    engine, console = ps
    only_common = {"baselines": {}, "common": {"blob": COMMON, "numbers": None}}
    await go(engine, "s1", **only_common)
    assert gain(console, 0) == 4.0  # applicable without a per-mic baseline
    await go(engine, None)
    # restored from the ONE shared blob, retargeted onto mic 1 (not onto the channel it came from)
    assert gain(console, 0) == 0.5
    assert console.applies[-1][0] == 0


async def test_a_common_baseline_can_cover_only_a_selection_of_mics(ps):
    engine, console = ps
    await go(engine, "s1", baselines={}, common={"blob": COMMON, "numbers": [2]})
    assert console.applies == []  # mic 1 is outside the selection: no baseline, so no preset
    await go(engine, "s1", baselines={}, common={"blob": COMMON, "numbers": [1, 2]})
    assert gain(console, 0) == 4.0


async def test_a_mics_own_baseline_wins_over_the_common_one(ps):
    engine, console = ps
    await go(engine, "s1", common={"blob": COMMON, "numbers": None})  # mic 1 also has B1
    await go(engine, None)
    assert gain(console, 0) == 0.1  # its own baseline, not the common 0.5


# --- verification --------------------------------------------------------------------------


async def test_a_recall_that_shows_up_a_few_reads_late_is_still_ok(ps):
    engine, console = ps
    console.delay = 3  # asynchronous: not visible on the first reads
    await go(engine, "s1")
    assert gain(console, 0) == 4.0 and engine.preset_applied == {1: "anna"}


async def test_a_clamped_value_counts_as_applied_but_is_reported_as_adjusted(ps):
    engine, console = ps
    console.clamp_attack = 0.05  # the console will not take attack 0.03
    sent = []

    class Socket:
        async def send(self, text):
            sent.append(json.loads(text))

    engine._ws = Socket()
    await go(engine, "s1", people={"anna": blob(attack=0.001, gain=4.0)})
    assert engine.preset_applied == {1: "anna"}
    report = next(m["payload"] for m in sent if m["type"] == "preset.report")
    assert report["applied"] == [{"mic": 1, "person": "anna", "status": "adjusted"}]
    assert report["event_id"] == "s1" and report["list_id"] == "l1"


async def test_a_recall_the_console_silently_ignores_is_failed_retried_once_and_not_marked(ps):
    engine, console = ps
    console.ignore = True
    sent = []

    class Socket:
        async def send(self, text):
            sent.append(json.loads(text))

    engine._ws = Socket()
    assert await go(engine, "s1") is True  # a failed apply is not retried in a loop
    assert engine.preset_applied == {}  # never claimed to be applied
    assert len(console.applies) == 2  # tried, then once more
    report = next(m["payload"] for m in sent if m["type"] == "preset.report")
    assert report["problems"] == [{"mic": 1, "person": "anna", "what": "apply failed"}]


async def test_a_restore_that_fails_is_kept_for_retry_so_a_mic_is_not_left_on_someones_preset(ps):
    engine, console = ps
    await go(engine, "s1")
    console.ignore = True  # the console stops taking recalls
    assert await go(engine, None) is False  # asks to be retried
    assert engine.preset_applied == {1: "anna"}  # still known to carry Anna's preset
    console.ignore = False
    assert await go(engine, None) is True
    assert gain(console, 0) == 0.1 and engine.preset_applied == {}


async def test_an_unreachable_console_is_retried_and_nothing_is_marked_applied(ps):
    engine, console = ps
    console.down = True
    assert await go(engine, "s1") is False
    assert engine.preset_applied == {}


async def test_nothing_is_written_in_dry_run_or_when_the_console_refuses_writes(ps):
    engine, console = ps
    engine.dry_run = True
    await go(engine, "s1")
    assert console.applies == []
    engine.dry_run, engine.write_blocked = False, "Access denied"
    await go(engine, "s1")
    assert console.applies == []


# --- the live loop, restart and unassign ---------------------------------------------------


async def test_the_live_loop_applies_on_the_cue_and_restores_when_the_show_stops(ps, monkeypatch):
    engine, console = ps
    ontime = FakeOntimeNow()
    monkeypatch.setattr(engine, "_ontime_client", ontime.client)
    await engine._handle_ontime_presets(table())
    await engine._handle_ontime_live(PLAN)

    async def run(event):
        ontime.event = event
        task = asyncio.create_task(engine._live_loop())
        try:
            await _ticks(60)
        finally:
            task.cancel()

    await run("s1")
    assert gain(console, 0) == 4.0 and engine.preset_applied == {1: "anna"}
    await run(None)
    assert gain(console, 0) == 0.1 and engine.preset_applied == {}


async def test_a_restart_mid_show_puts_a_mic_back_when_its_person_is_no_longer_on_it(ps, monkeypatch):
    engine, console = ps
    ontime = FakeOntimeNow()
    monkeypatch.setattr(engine, "_ontime_client", ontime.client)
    await engine._handle_ontime_presets(table())
    await engine._handle_ontime_live(PLAN)
    await go(engine, "s1")
    engine._save_cache()
    # a new process: only the cache survives; the show has moved on to a song without Anna
    again = SyncEngine(engine.config)
    monkeypatch.setattr(again, "_ontime_client", ontime.client)
    again._load_cache()
    assert again.preset_applied == {1: "anna"} and again._preset_dirty is True
    ontime.event = "s3"
    task = asyncio.create_task(again._live_loop())
    try:
        await _ticks(60)
    finally:
        task.cancel()
    assert gain(console, 0) == 0.1 and again.preset_applied == {}


async def test_unassigning_the_list_restores_the_mics_before_the_baselines_are_dropped(ps):
    engine, console = ps
    await go(engine, "s1")

    class Socket:
        async def send(self, text):
            pass

    await engine._handle(Socket(), {"type": "sync.unassign", "payload": {}})
    assert gain(console, 0) == 0.1
    assert engine.preset_applied == {} and engine.presets_tables == {}


# --- capture -------------------------------------------------------------------------------


class Out:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(json.loads(text))


async def test_a_capture_only_reads_the_channel_and_sends_the_blob_back(ps):
    engine, console = ps
    console.data[2] = copy.deepcopy(A["data"])  # mic 3 (index 2) is set up as Anna likes it
    out = Out()
    await engine._handle(
        out,
        {
            "type": "preset.capture",
            "payload": {
                "request_id": "r1",
                "job_id": "j1",
                "list_id": "l1",
                "kind": "person",
                "key": "anna",
                "channel_number": 3,
                "scope": SCOPE,
            },
        },
    )
    (reply,) = out.sent
    assert reply["type"] == "preset.captured" and reply["payload"]["request_id"] == "r1"
    assert reply["payload"]["ok"] is True and reply["payload"]["blob"]["data"] == A["data"]
    assert console.creates == [2] and console.applies == []  # read only: nothing was written


async def test_a_capture_that_cannot_reach_the_console_still_answers(ps):
    engine, console = ps
    out = Out()

    async def boom(*_a):
        raise ConnectionError("no console")

    console.create_channel_preset = boom
    await engine._handle(
        out,
        {
            "type": "preset.capture",
            "payload": {"request_id": "r2", "job_id": "j1", "list_id": "l1", "channel_number": 1, "scope": 24},
        },
    )
    assert out.sent[0]["payload"]["ok"] is False and "no console" in out.sent[0]["payload"]["error"]


async def test_a_presets_table_is_cached_and_survives_a_restart(ps):
    engine, _ = ps
    await engine._handle_ontime_presets(table())
    again = SyncEngine(engine.config)
    again._load_cache()
    assert again.presets_tables["l1"]["people"]["anna"] == A


# --- the Mixing Station client -------------------------------------------------------------


async def test_the_client_refuses_to_apply_a_blob_without_a_target_channel():
    def handler(request):
        raise AssertionError("must not reach the console")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://console.test"
    ) as http:
        client = MixingStationClient("http://console.test", http)
        with pytest.raises(ValueError):
            await client.apply_channel_preset({"data": {}, "scope": 24})


async def test_the_client_sends_create_and_apply_in_the_shape_mixing_station_expects():
    seen = []

    def handler(request):
        seen.append((request.url.path, json.loads(request.content) if request.content else None))
        if request.url.path == "/app/presets/scopes":
            return httpx.Response(
                200, json={"channel": [{"name": "EQ", "bitPos": 4}, {"name": "Dyn", "bitPos": 3}]}
            )
        return httpx.Response(200, json={"data": {}, "scope": 24, "channel": {"offset": 5, "type": 0}})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://console.test"
    ) as http:
        client = MixingStationClient("http://console.test", http)
        await client.create_channel_preset(5, 24)
        await client.apply_channel_preset({"data": {}, "scope": 24, "channel": {"offset": 5, "type": 0}})
        scopes = await client.preset_scopes()
    assert seen[0] == ("/app/presets/channel/create", {"src": {"offset": 5, "type": 0}, "scope": 24})
    assert seen[1][0] == "/app/presets/channel/apply" and seen[1][1]["channel"]["offset"] == 5
    assert scopes == [{"name": "EQ", "bit": 16}, {"name": "Dyn", "bit": 8}]  # masks, ready to OR


async def test_a_clamped_recall_is_done_as_soon_as_the_channel_stops_moving(ps, monkeypatch):
    """Measured on a GLD: waiting out the whole verify window for a clamped value cost 3 s a cue."""
    import time

    engine, console = ps
    monkeypatch.setattr("stagewire_link.engine.PRESET_VERIFY_SECONDS", 5.0)  # a long window
    monkeypatch.setattr("stagewire_link.engine.PRESET_SETTLE_SECONDS", 0.05)
    console.clamp_attack = 0.05
    started = time.monotonic()
    await go(engine, "s1", people={"anna": blob(attack=0.001, gain=4.0)})
    assert engine.preset_applied == {1: "anna"}
    assert time.monotonic() - started < 1.0  # not the 5 s window


async def test_a_slow_recall_is_still_waited_for_while_it_has_not_started_changing(ps, monkeypatch):
    engine, console = ps
    monkeypatch.setattr("stagewire_link.engine.PRESET_VERIFY_SECONDS", 2.0)
    monkeypatch.setattr("stagewire_link.engine.PRESET_SETTLE_SECONDS", 0.05)
    console.delay = 15  # nothing visible for 15 reads: unchanged is "not yet", never "settled"
    await go(engine, "s1")
    assert gain(console, 0) == 4.0 and engine.preset_applied == {1: "anna"}


# --- the preset editor: describing the editable parameters -----------------------------------


class DescribingConsole(PresetConsole):
    """Knows a few parameters, like the real console: ``peq`` / ``dyn`` / ``gate`` paths."""

    DEFS = {
        "ch.0.gate.thr": {"title": "Thr", "type": "float", "unit": " dB", "min": -72.0, "max": 18.0, "delta": 0.1},
        "ch.0.dyn.thr": {"title": "Thr", "type": "float", "unit": " dB", "min": -60.0, "max": 0.0, "delta": 0.1},
        "ch.0.peq.bands.1.gain": {"title": "Gain", "type": "float", "unit": " dB", "min": -15.0, "max": 15.0, "delta": 0.5, "junk": 1},
    }

    def __init__(self, **kw):
        super().__init__(**kw)
        self.asked: list[str] = []
        self.data[0] = {
            "eq": {"generic": {"bands.1.gain": 0.0, "processingType": 1, "bands": [{"filterType": 0}]}},
            "dyn": {"generic": {"thr": -23.0, "on": False}},
            "gate": {"generic": {"thr": -23.0}},
            "eqMisc": {"generic": {"preamp.filter.0.on": False}},
        }

    async def parameter_definition(self, path):
        self.asked.append(path)
        return self.DEFS.get(path)


async def test_describe_asks_the_console_about_each_editable_setting_and_answers(ps, monkeypatch):
    engine, _ = ps
    console = DescribingConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    out = Out()
    await engine._handle(
        out,
        {"type": "preset.describe", "payload": {"request_id": "d1", "job_id": "j1", "list_id": "l1", "channel_number": 1, "scope": 24}},
    )
    (reply,) = out.sent
    assert reply["type"] == "preset.described" and reply["payload"]["ok"] is True
    sections = reply["payload"]["sections"]
    # only what the console describes, only the useful fields of each description
    assert sections["gate"] == {"thr": {"title": "Thr", "type": "float", "unit": " dB", "min": -72.0, "max": 18.0, "delta": 0.1}}
    assert sections["dyn"]["thr"]["max"] == 0.0 and "on" not in sections["dyn"]  # unknown: not editable
    assert "junk" not in sections["eq"]["bands.1.gain"]
    # the high-pass filter section is not offered, and nothing was written
    assert "eqMisc" not in sections and not any("preamp" in p for p in console.asked)
    assert console.applies == []


async def test_describe_that_cannot_reach_the_console_still_answers(ps, monkeypatch):
    engine, console = ps
    out = Out()

    async def boom(*_a):
        raise ConnectionError("no console")

    console.create_channel_preset = boom
    await engine._handle(
        out,
        {"type": "preset.describe", "payload": {"request_id": "d2", "job_id": "j1", "list_id": "l1", "channel_number": 1, "scope": 24}},
    )
    assert out.sent[0]["payload"]["ok"] is False


# --- learning from the show: tweaks on a mic update the person on it ---------------------------


def tweak(console, index=0, value=9.0):
    """The engineer turns a knob on the desk while the song is running."""
    console.data[index]["eq"]["generic"]["bands.1.gain"] = value


@pytest.fixture
def learn(ps, monkeypatch):
    engine, console = ps
    monkeypatch.setattr("stagewire_link.engine.LEARN_SETTLE_SECONDS", 0.0)  # settled at once
    for index in (0, 1):  # two mics the engineer can reach for
        console.data[index] = copy.deepcopy(blob()["data"])
    engine._ws = Out()
    return engine, console


def learned(engine):
    return [m["payload"] for m in engine._ws.sent if m["type"] == "preset.learned"]


async def run_learn(engine, console):
    # the real entry point (it checks that learning is on): one look sees the tweak, the next sees
    # that it has stayed
    await engine._learn_tick()
    await engine._learn_tick()


async def test_a_tweak_that_stays_put_becomes_that_persons_preset(learn):
    engine, console = learn
    await go(engine, "s1", learn=True)
    assert engine.preset_applied == {1: "anna"}
    tweak(console)  # Anna's mic is turned up by hand
    await run_learn(engine, console)
    anna = engine.presets_tables["l1"]["people"]["anna"]
    assert anna["data"]["eq"]["generic"]["bands.1.gain"] == 9.0  # used from the next cue on
    (message,) = learned(engine)
    assert message["key"] == "anna" and message["channel_number"] == 1
    assert message["blob"]["data"]["eq"]["generic"]["bands.1.gain"] == 9.0
    assert engine.preset_applied == {1: "anna"} and "anna" in engine._learn_unsent


async def test_a_tweak_still_moving_is_not_learned_halfway(learn, monkeypatch):
    engine, console = learn
    monkeypatch.setattr("stagewire_link.engine.LEARN_SETTLE_SECONDS", 60.0)
    await go(engine, "s1", learn=True)
    tweak(console, value=5.0)
    await engine._learn_pass(console, SCOPE, immediate=False)
    tweak(console, value=6.0)  # still being turned: the clock starts again
    await engine._learn_pass(console, SCOPE, immediate=False)
    assert learned(engine) == []
    assert engine.presets_tables["l1"]["people"]["anna"] == A  # unchanged


async def test_our_own_recall_is_never_mistaken_for_a_tweak(learn):
    engine, console = learn
    await go(engine, "s1", learn=True)
    await run_learn(engine, console)
    assert learned(engine) == []


async def test_a_tweak_not_yet_settled_is_learned_at_the_cue_that_ends_the_song(learn, monkeypatch):
    engine, console = learn
    monkeypatch.setattr("stagewire_link.engine.LEARN_SETTLE_SECONDS", 60.0)  # would never settle
    await go(engine, "s1", learn=True)
    tweak(console)
    await go(engine, "s3")  # the next cue: nobody on mic 1, so its baseline comes back
    assert engine.presets_tables["l1"]["people"]["anna"]["data"]["eq"]["generic"]["bands.1.gain"] == 9.0
    assert gain(console, 0) == 0.1  # ...but only after the tweak was taken: the mic is on its baseline
    assert engine.preset_applied == {}
    # and Anna's next song uses what was learned
    await go(engine, "s4")
    assert gain(console, 0) == 9.0


async def test_a_person_without_a_preset_gets_one_from_the_first_tweak(learn):
    engine, console = learn
    await go(engine, "s1", learn=True)  # Bo has no preset but mic 2 has a baseline
    assert engine._learn_adopt == {2: "bo"} and 2 not in engine.preset_applied
    tweak(console, index=1, value=7.0)
    await run_learn(engine, console)
    bo = engine.presets_tables["l1"]["people"]["bo"]
    assert bo["data"]["eq"]["generic"]["bands.1.gain"] == 7.0
    assert engine.preset_applied[2] == "bo"  # carries Bo's settings now: restored at the end
    await go(engine, None)
    assert gain(console, 1) == 0.2 and engine.preset_applied == {}  # mic 2's baseline is back
    await go(engine, "s1")
    assert gain(console, 1) == 7.0  # Bo's learned preset is applied from now on


async def test_a_mic_without_a_baseline_is_never_adopted(learn):
    engine, console = learn
    await go(engine, "s1", learn=True, baselines={}, common=None)
    assert engine._learn_adopt == {} and engine.preset_applied == {}


async def test_the_show_never_changes_a_baseline(learn):
    engine, console = learn
    await go(engine, "s1", learn=True, common={"blob": COMMON, "numbers": None})
    before = copy.deepcopy(engine.presets_tables["l1"])
    tweak(console)
    tweak(console, index=1)
    await run_learn(engine, console)
    after = engine.presets_tables["l1"]
    assert after["baselines"] == before["baselines"] and after["common"] == before["common"]
    assert set(after["people"]) >= {"anna"}  # only persons are updated


async def test_learning_is_off_unless_switched_on(learn):
    engine, console = learn
    await go(engine, "s1")  # learn defaults to off in the table
    tweak(console)
    await run_learn(engine, console)
    assert learned(engine) == [] and engine.presets_tables["l1"]["people"]["anna"] == A
    assert engine._learn_adopt == {}


async def test_a_learned_preset_is_kept_until_stagewire_has_it_and_survives_a_restart(learn):
    engine, console = learn
    await go(engine, "s1", learn=True)
    tweak(console)
    await run_learn(engine, console)
    mine = engine._learn_unsent["anna"]["blob"]
    # Stagewire's table still has the OLD preset (we were offline): ours must win, not be undone
    await engine._handle_ontime_presets(table(learn=True))
    assert engine.presets_tables["l1"]["people"]["anna"] == mine
    assert "anna" in engine._learn_unsent
    # after a restart the unsent preset is still there
    again = SyncEngine(engine.config)
    again._load_cache()
    assert again._learn_unsent["anna"]["blob"] == mine
    # once Stagewire's table carries the same settings, there is nothing left to send
    await engine._handle_ontime_presets(table(learn=True, people={"anna": mine, "cia": C}))
    assert engine._learn_unsent == {}


async def test_a_table_that_says_learning_is_off_drops_what_could_not_be_sent(learn):
    engine, console = learn
    await go(engine, "s1", learn=True)
    tweak(console)
    await run_learn(engine, console)
    await engine._handle_ontime_presets(table(learn=False))
    assert engine._learn_unsent == {}


async def test_a_learned_preset_is_not_sent_again_each_time_another_is_learned(learn):
    engine, console = learn
    await go(engine, "s1", learn=True)
    tweak(console, index=0, value=9.0)
    await run_learn(engine, console)  # Anna learned and sent
    tweak(console, index=1, value=7.0)
    await run_learn(engine, console)  # Bo learned and sent
    assert [m["key"] for m in learned(engine)] == ["anna", "bo"]  # not anna, anna, bo


# --- more editable sections: headamp, config, sends, main, delay ----------------------------------

from stagewire_link.presets import describable, plan_definitions, values_of  # noqa: E402

FULL = {
    "eq": {"generic": {"bands.1.gain": 0.0}},
    "headamp": {"pad": False, "+48v": False, "gain": 5.0},
    "cfg": {"generic": {"preamp.inv": False, "preamp.trim": 0.0, "grp.mute.0": False, "grp.mute.1": False, "grp.dca.3": True}},
    "delay": {"generic": {"delay.time": 0.0, "delay.on": False}},
    "main": {"generic": {"mix.lvl": -90.0, "mix.pan": 0.0, "mix.stOn": True, "mix.rawOn": True}},
    "sends": {"generic": {"mix.sends.2_0.lvl": -90.0, "mix.sends.2_0.on": False, "mix.sends.4_1.lvl": -90.0, "mix.sends.4_1.tap": 5, "mix.sends.2_7.pan": 0.0, "mix.sends.6_0.lvl": -90.0}},
    "routing": {"mixer": {"cfg.in.0.sink.0.src": 43}},
    "name": {"generic": {"name": "", "color": 2}},
}


def test_the_values_of_each_section_are_found_where_they_live_and_routing_and_name_are_left_out():
    assert values_of(FULL, "headamp") == {"pad": False, "+48v": False, "gain": 5.0}  # no "generic"
    assert values_of(FULL, "delay")["delay.time"] == 0.0
    assert values_of({}, "main") is None
    found = describable(FULL)
    assert set(found) == {"eq", "headamp", "cfg", "delay", "main", "sends"}
    assert "routing" not in found and "name" not in found  # the patch and the name are never edited


def test_definitions_are_asked_once_per_kind_of_setting_not_once_per_value():
    paths, assignments = plan_definitions(34, describable(FULL))
    # six sends and three group switches cost one request per kind, not one per value
    assert sum(1 for c in paths if c.startswith("sends.")) == 4  # lvl, on, tap, pan
    assert sum(1 for c in paths if c.startswith("grp.")) == 2  # mute, dca
    assert paths["sends.lvl"] == "ch.34.mix.sends.0.lvl"
    assert paths["grp.mute"] == "ch.34.grp.mute.0"
    # the "+48v" setting is URL-encoded in its path, as the console expects
    assert paths["headamp.+48v"] == "ch.34.headamp.%2B48v"
    assert paths["delay.delay.time"] == "ch.34.delay.time"
    assert paths["main.mix.lvl"] == "ch.34.mix.lvl"
    assert paths["eq.bands.1.gain"] == "ch.34.peq.bands.1.gain"  # the EQ node is called peq
    # every setting still gets its own assignment to a description
    assert {(s, k) for s, k, _ in assignments} >= {("sends", "mix.sends.6_0.lvl"), ("cfg", "grp.dca.3")}


class WideConsole(DescribingConsole):
    DEFS = {
        "ch.0.headamp.gain": {"title": "dGain", "type": "float", "unit": " dB", "min": 5.0, "max": 60.0, "delta": 1.09},
        "ch.0.headamp.%2B48v": {"type": "boolean"},
        "ch.0.delay.time": {"title": "Delay", "type": "float", "min": 0.0, "max": 85.0},
        "ch.0.mix.lvl": {"title": "Level", "type": "float", "unit": " dB", "min": -90.0, "max": 10.0},
        "ch.0.mix.sends.0.lvl": {"title": "Level", "type": "float", "unit": " dB", "min": -90.0, "max": 10.0},
        "ch.0.grp.mute.0": {"type": "boolean"},
    }

    def __init__(self, **kw):
        super().__init__(**kw)
        self.data[0] = copy.deepcopy(FULL)


async def test_describe_covers_every_editable_section_with_few_requests(ps, monkeypatch):
    engine, _ = ps
    console = WideConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    out = Out()
    await engine._handle(
        out,
        {"type": "preset.describe", "payload": {"request_id": "d", "job_id": "j1", "list_id": "l1", "channel_number": 1, "scope": 0xFFFF}},
    )
    sections = out.sent[0]["payload"]["sections"]
    assert out.sent[0]["payload"]["ok"] is True
    assert sections["headamp"]["gain"]["max"] == 60.0 and sections["headamp"]["+48v"]["type"] == "boolean"
    assert sections["sends"]["mix.sends.6_0.lvl"]["min"] == -90.0  # every send shares one description
    assert sections["sends"]["mix.sends.2_0.lvl"] == sections["sends"]["mix.sends.4_1.lvl"]
    assert sections["cfg"]["grp.mute.1"] == {"type": "boolean"}
    assert len(console.asked) < 25  # ~18 sends x 4 + 32 groups would have been 100+ requests
    assert not any("routing" in p or "name" in p for p in console.asked)


# --- review fixes ---------------------------------------------------------------------------------


async def test_presets_work_with_live_names_switched_off_and_no_strip_is_renamed(ps, monkeypatch):
    """Regression: presets were gated on the live-names flag, so with names off the UI said presets
    were on, Link applied nothing and even restored mics to their baselines."""
    engine, console = ps
    ontime = FakeOntimeNow()
    monkeypatch.setattr(engine, "_ontime_client", ontime.client)
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live({**PLAN, "names": False})  # a plan is accepted, names are off
    await engine._handle_ontime_presets(table())
    ontime.event = "s1"
    task = asyncio.create_task(engine._live_loop())
    try:
        await _ticks(60)
    finally:
        task.cancel()
    assert gain(console, 0) == 4.0 and engine.preset_applied == {1: "anna"}  # the preset was applied
    assert not any(path.endswith("cfg.name") for path, _ in console.writes)  # and nothing renamed


async def test_a_learned_tweak_is_what_the_same_person_gets_on_the_mic_they_move_to(learn):
    """Regression: the cue-change pass learned the tweak but the apply used the blob from before it,
    so Anna moved to another mic with her OLD settings (the tweak only arrived a cue later)."""
    engine, console = learn
    await go(engine, "s1", learn=True)  # Anna on mic 1
    tweak(console, value=9.0)  # turned up by hand during the song
    await go(engine, "move")  # next song: Anna is on mic 2
    assert gain(console, 1) == 9.0  # mic 2 got the tweaked settings
    assert gain(console, 0) == 0.1  # mic 1 is back on its baseline
    assert engine.presets_tables["l1"]["people"]["anna"]["data"]["eq"]["generic"]["bands.1.gain"] == 9.0
    assert engine.preset_applied == {2: "anna"}


async def test_a_restore_that_fails_when_the_list_is_unassigned_is_kept_and_retried(ps, monkeypatch):
    """Regression: unassign restored once, ignored the result and dropped the baselines, so a console
    that was briefly unreachable left a singer's settings on the mic for good."""
    engine, console = ps
    ontime = FakeOntimeNow()
    monkeypatch.setattr(engine, "_ontime_client", ontime.client)
    await go(engine, "s1")
    console.down = True  # Mixing Station is unreachable at the moment of the unassign
    await engine._handle(Out(), {"type": "sync.unassign", "payload": {}})
    assert engine._restore_list_id == "l1"  # still owed
    assert engine.preset_applied == {1: "anna"} and "l1" in engine.presets_tables  # nothing forgotten
    assert gain(console, 0) == 4.0
    console.down = False  # it comes back: the live loop finishes the job by itself
    task = asyncio.create_task(engine._live_loop())
    try:
        await _ticks(60)
    finally:
        task.cancel()
    assert gain(console, 0) == 0.1 and engine.preset_applied == {}
    assert engine._restore_list_id is None and "l1" not in engine.presets_tables


async def test_a_pending_restore_survives_a_restart(ps):
    engine, console = ps
    await go(engine, "s1")
    console.down = True
    await engine._handle(Out(), {"type": "sync.unassign", "payload": {}})
    again = SyncEngine(engine.config)
    again._load_cache()
    assert again.preset_applied == {1: "anna"} and again._restore_list_id == "l1"


async def test_learning_resumes_after_a_restart_mid_show(learn, monkeypatch):
    """Regression: what each mic held was only in memory, so after a restart learning never began for
    the mics already carrying a preset."""
    engine, console = learn
    await go(engine, "s1", learn=True)
    engine._save_cache()
    again = SyncEngine(engine.config)
    again._load_cache()
    again._ws = Out()
    again.live_event_id = "s1"
    assert again.preset_applied == {1: "anna"} and again.preset_seen == {}  # nothing remembered
    await again._learn_tick()  # first look: take the state as the point to compare with
    tweak(console)
    await again._learn_tick()
    await again._learn_tick()
    assert [m["key"] for m in learned(again)] == ["anna"]
