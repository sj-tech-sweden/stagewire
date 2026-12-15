"""Live meter levels for the display screens (issue #341).

A list without a mic plan is served while Stagewire demands it (issue #343).

Levels come from the same metering subscription as the signal flag. Link only sends them while
Stagewire holds a ``mixer.meters`` lease for the list, so nothing extra flows when no screen with a
meter widget is online.
"""

import json

from stagewire_link.config import Config
from stagewire_link.console_caps import ConsoleCaps
from stagewire_link.engine import (
    LEVELS_FLOOR_DB,
    LEVELS_RESYNC_SECONDS,
    METER_LEASE_MAX_SECONDS,
    MIXER_DEMAND_MAX_SECONDS,
    SyncEngine,
)
from stagewire_link.mixer_meters import FRESH_SECONDS, MixerMeters, parse_frame


def _frame(values) -> str:
    return json.dumps({"path": "/console/metering2/7", "body": {"v": values}})


def test_a_stereo_strip_frame_keeps_both_sides():
    # As an offline CQ-18 answers for two mono inputs and Aux 1 (a stereo strip).
    assert parse_frame({"v": [[-90.0], [-12.0], [-20.0, -30.0]]}) == [[-90.0], [-12.0], [-20.0, -30.0]]
    assert parse_frame({"v": [-5.0]}) == [[-5.0]]
    assert parse_frame({"v": [[]]}) is None
    assert parse_frame({"v": [[-5.0, "loud"]]}) is None


def test_both_legs_of_a_native_stereo_input_get_their_own_side():
    caps = ConsoleCaps(mono_inputs=44, stereo_inputs=(44, 45))
    meters = MixerMeters("http://127.0.0.1:8080")
    meters.watch([45, 46], caps.input_strip)
    meters._take(_frame([[-10.0, -40.0]]), [44], now=5.0)
    assert meters.levels([45, 46], now=5.0) == {45: (-10.0, -10.0), 46: (-40.0, -40.0)}


def test_a_stereo_strip_shown_as_one_channel_reads_the_louder_side():
    meters = MixerMeters("http://127.0.0.1:8080")
    meters.watch([17])  # CQ: one Stagewire channel per stereo input, strip 16
    meters._take(_frame([[-30.0, -8.0]]), [16], now=5.0)
    assert meters.levels([17], now=5.0) == {17: (-8.0, -8.0)}


def test_the_peak_since_the_last_read_is_kept_once_and_stale_reads_as_none():
    meters = MixerMeters("http://127.0.0.1:8080")
    meters.watch([1])
    meters._take(_frame([[-6.0]]), [0], now=1.0)
    meters._take(_frame([[-30.0]]), [0], now=1.2)
    assert meters.levels([1], now=1.2) == {1: (-30.0, -6.0)}
    # the peak was reported: the next read starts again from the current level
    meters._take(_frame([[-31.0]]), [0], now=1.4)
    assert meters.levels([1], now=1.4) == {1: (-31.0, -31.0)}
    assert meters.levels([1], now=1.4 + FRESH_SECONDS + 1) == {1: None}
    assert meters.levels([2], now=1.4) == {2: None}  # never watched


class FakeWS:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(json.loads(text))


def _engine() -> tuple[SyncEngine, FakeWS, MixerMeters]:
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    ws = FakeWS()
    engine._ws = ws
    meters = MixerMeters("http://127.0.0.1:8080")
    meters.watch([1, 2])
    engine._meters = meters
    engine.live_plans = {
        "L1": {
            "enabled": True,
            "names": True,
            "job_id": "job-1",
            "list_id": "L1",
            "songs": {"e1": [{"channel_number": 1}, {"channel_number": 2}]},
        }
    }
    return engine, ws, meters


def _levels(ws: FakeWS) -> list[dict]:
    return [m["payload"] for m in ws.sent if m["type"] == "mixer.levels"]


async def test_no_levels_are_sent_without_a_lease():
    engine, ws, meters = _engine()
    meters._take(_frame([[-10.0], [-90.0]]), [0, 1], now=10.0)
    await engine._report_levels(now=10.0)
    assert _levels(ws) == []


async def test_a_lease_sends_whole_db_levels_until_it_runs_out():
    engine, ws, meters = _engine()
    engine._handle_meter_lease({"list_id": "L1", "want": True, "ttl_seconds": 15}, now=10.0)
    meters._take(_frame([[-10.4], [-90.0]]), [0, 1], now=10.0)
    await engine._report_levels(now=10.0)
    assert _levels(ws) == [
        {
            "job_id": "job-1",
            "list_id": "L1",
            "channels": [
                {"number": 1, "level": -10, "peak": -10},
                {"number": 2, "level": LEVELS_FLOOR_DB, "peak": LEVELS_FLOOR_DB},  # silence
            ],
        }
    ]
    # nothing changed and the resync time has not passed: nothing is sent
    await engine._report_levels(now=10.2)
    assert len(_levels(ws)) == 1
    # a steady level is still repeated now and then, so the screen can tell it from a lost feed
    meters._take(_frame([[-10.4], [-90.0]]), [0, 1], now=10.0 + LEVELS_RESYNC_SECONDS)
    await engine._report_levels(now=10.0 + LEVELS_RESYNC_SECONDS)
    assert len(_levels(ws)) == 2
    # the lease was not renewed: it ends by itself and nothing more is sent
    meters._take(_frame([[-3.0], [-90.0]]), [0, 1], now=26.0)
    await engine._report_levels(now=26.0)
    assert len(_levels(ws)) == 2
    assert engine._meter_leases == {}


async def test_a_lost_feed_is_sent_as_no_reading_not_as_silence():
    engine, ws, meters = _engine()
    engine._handle_meter_lease({"list_id": "L1", "want": True}, now=10.0)
    meters._take(_frame([[-10.0], [-90.0]]), [0, 1], now=10.0)
    await engine._report_levels(now=10.0 + FRESH_SECONDS + 1)
    assert _levels(ws)[0]["channels"][0] == {"number": 1, "level": None, "peak": None}


def test_the_lease_can_be_ended_and_its_length_is_bounded():
    engine, _ws, _meters = _engine()
    engine._handle_meter_lease({"list_id": "L1", "want": True, "ttl_seconds": 10_000}, now=0.0)
    assert engine._meter_leases["L1"] == METER_LEASE_MAX_SECONDS
    engine._handle_meter_lease({"list_id": "L1", "want": False}, now=1.0)
    assert engine._meter_leases == {}
    engine._handle_meter_lease({"want": True}, now=1.0)  # no list: ignored
    assert engine._meter_leases == {}


async def test_a_list_without_a_live_plan_sends_nothing():
    engine, ws, meters = _engine()
    engine._handle_meter_lease({"list_id": "other", "want": True}, now=10.0)
    meters._take(_frame([[-10.0], [-90.0]]), [0, 1], now=10.0)
    await engine._report_levels(now=10.0)
    assert _levels(ws) == []


def _assign(engine: SyncEngine, list_id: str = "A1") -> None:
    engine._ingest_assignment(
        {
            "assignment_id": "as-1",
            "job_id": "job-2",
            "list_id": list_id,
            "snapshot": {"channels": [{"channel_number": 1}, {"channel_number": 2}]},
        }
    )


async def test_a_list_without_a_plan_is_served_only_while_stagewire_demands_it():
    """Issue #343: the assigned list has no mic plan. Its mixer data is wanted only while a
    ``mixer.demand`` holds (a screen with a mixer widget is online and the switch is on)."""
    engine, ws, meters = _engine()
    engine.live_plans = {}
    _assign(engine)
    assert engine._mixer_lists(now=10.0) == {}  # no demand: nothing is read or sent
    engine._handle_mixer_demand({"list_id": "A1", "want": True, "ttl_seconds": 40}, now=10.0)
    assert engine._mixer_lists(now=10.0) == {"A1": ("job-2", {1, 2})}
    # levels flow once Stagewire also grants the usual meter lease
    engine._handle_meter_lease({"list_id": "A1", "want": True}, now=10.0)
    meters._take(_frame([[-10.0], [-90.0]]), [0, 1], now=10.0)
    await engine._report_levels(now=10.0)
    assert _levels(ws)[0]["job_id"] == "job-2"
    assert _levels(ws)[0]["list_id"] == "A1"
    assert [c["number"] for c in _levels(ws)[0]["channels"]] == [1, 2]
    # the demand runs out by itself, or is ended at once when the switch is turned off
    assert engine._mixer_lists(now=51.0) == {}
    engine._handle_mixer_demand({"list_id": "A1", "want": True, "ttl_seconds": 10_000}, now=60.0)
    assert engine._mixer_demand["A1"] == 60.0 + MIXER_DEMAND_MAX_SECONDS
    engine._handle_mixer_demand({"list_id": "A1", "want": False}, now=61.0)
    assert engine._mixer_lists(now=61.0) == {}


def test_a_demand_never_serves_a_list_other_than_the_assigned_one_and_adds_to_a_plan():
    engine, _ws, _meters = _engine()  # list L1 has a live plan using channels 1 and 2
    engine.live_plans["L1"]["songs"] = {"e1": [{"channel_number": 1}]}  # the plan uses only 1
    _assign(engine, "L1")  # the list itself has 1 and 2
    assert engine._mixer_lists(now=0.0) == {"L1": ("job-1", {1})}
    engine._handle_mixer_demand({"list_id": "L1", "want": True}, now=0.0)
    engine._handle_mixer_demand({"list_id": "elsewhere", "want": True}, now=0.0)
    # demanded, every channel of the list is read (a line check must hear the ones no song uses),
    # under the plan's job; a list Link is not assigned gets nothing
    assert engine._mixer_lists(now=1.0) == {"L1": ("job-1", {1, 2})}


def test_a_line_check_demand_lasts_and_a_screen_demand_never_cuts_it():
    """Issue #344: a running line check asks for up to 2 hours; a screen's 40 s renewal must not
    shorten it, and ending the check ends it."""
    engine, _ws, _meters = _engine()
    engine.live_plans = {}
    _assign(engine)
    engine._handle_mixer_demand({"list_id": "A1", "want": True, "ttl_seconds": 7200}, now=0.0)
    engine._handle_mixer_demand({"list_id": "A1", "want": True, "ttl_seconds": 40}, now=10.0)
    assert engine._mixer_lists(now=3600.0) == {"A1": ("job-2", {1, 2})}
    engine._handle_mixer_demand({"list_id": "A1", "want": False}, now=3601.0)
    assert engine._mixer_lists(now=3601.0) == {}
