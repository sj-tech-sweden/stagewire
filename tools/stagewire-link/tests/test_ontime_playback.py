"""The timer Link reports to the display screens (issue #199, ontime.playback).

``poll()`` reads one ``/api/poll``: the running event's id and title, and the documented runtime
timer (``playback`` / ``current`` / ``duration``, in ms). Anything missing or malformed reads as
"stopped" or ``None``, so a surprising reply costs the clock and never the live names.
"""

import json

import httpx

from stagewire_link.ontime_client import OntimeClient

BASE = "http://ontime:4001"


def _client(payload: dict) -> OntimeClient:
    def handler(request):
        return httpx.Response(200, json={"payload": payload})

    return OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_a_playing_event_reports_its_timer_and_title():
    client = _client(
        {
            "eventNow": {"id": "e1", "title": "Opening"},
            "timer": {"playback": "play", "current": 90000, "duration": 120000},
        }
    )
    assert await client.poll() == {
        "event_id": "e1",
        "event_title": "Opening",
        "playback": "play",
        "current_ms": 90000,
        "duration_ms": 120000,
    }


async def test_a_stopped_show_reads_as_stop_with_no_count():
    snapshot = await _client({"eventNow": None, "timer": {"playback": "stop"}}).poll()
    assert snapshot["event_id"] is None
    assert snapshot["playback"] == "stop"
    assert snapshot["current_ms"] is None


async def test_an_unknown_playback_word_reads_as_stop():
    snapshot = await _client({"timer": {"playback": "wobble", "current": 5}}).poll()
    assert snapshot["playback"] == "stop"


async def test_a_non_numeric_timer_value_is_not_a_count():
    snapshot = await _client({"timer": {"playback": "play", "current": True}}).poll()
    assert snapshot["current_ms"] is None


async def test_a_reply_without_a_timer_still_gives_the_running_event():
    snapshot = await _client({"eventNow": {"id": "e9"}}).poll()
    assert snapshot["event_id"] == "e9"
    assert snapshot["playback"] == "stop"


async def test_running_event_keeps_its_answer():
    assert await _client({"eventNow": {"id": "abc"}}).running_event() == "abc"


async def test_the_running_order_keeps_real_events_in_order_with_their_custom_fields():
    rundown = {
        "entries": {
            "g1": {"id": "g1", "type": "group", "title": "Act 1"},
            "e1": {"id": "e1", "type": "event", "title": "Opening", "cue": "1", "custom": {"Vem": "Lisa", "Pianist": ""}},
            "e2": {"id": "e2", "type": "event", "title": "Skipped", "cue": "2", "skip": True},
            "e3": {"id": "e3", "type": "event", "title": "Closing", "cue": "3", "custom": {"Typ": "Sång"}},
        },
        "flatOrder": ["g1", "e1", "e2", "e3"],
    }
    fields = {"Vem": {"label": "Who", "type": "text"}, "Typ": {"label": "Type", "type": "text"}}

    def handler(request):
        if request.url.path == "/data/rundowns/current":
            return httpx.Response(200, json=rundown)
        return httpx.Response(200, json=fields)

    client = OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    schedule = await client.schedule()
    assert [e["id"] for e in schedule["events"]] == ["e1", "e3"]
    assert schedule["events"][0]["custom"] == {"Vem": "Lisa"}  # blank values are not sent
    assert schedule["events"][0]["title"] == "Opening"
    assert schedule["custom_labels"] == {"Vem": "Who", "Typ": "Type"}


async def test_a_failed_label_read_keeps_the_running_order():
    rundown = {"entries": {"e1": {"id": "e1", "type": "event", "title": "Only"}}, "flatOrder": ["e1"]}

    def handler(request):
        if request.url.path == "/data/custom-fields":
            return httpx.Response(500, text="x")
        return httpx.Response(200, json=rundown)

    client = OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    schedule = await client.schedule()
    assert [e["title"] for e in schedule["events"]] == ["Only"]
    assert schedule["custom_labels"] == {}


async def test_a_watched_plan_is_followed_even_when_the_assigned_list_does_not_match():
    """Regression: the timer stopped when the assigned list did not match the watched plan.

    The live tick used to decide whether to follow Ontime from the assigned list's plan alone, so a
    mismatch stopped ontime.playback while the mute and signal reports (which use every watched
    plan) went on. The timer must follow any watched plan.
    """
    from stagewire_link.config import Config
    from stagewire_link.engine import SyncEngine

    class FakeOntime:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def poll(self):
            return {"event_id": "e1", "event_title": "Opening", "playback": "play",
                    "current_ms": 90000, "duration_ms": 120000}

        async def schedule(self):
            return {"events": [], "custom_labels": {}}

    class FakeWS:
        def __init__(self):
            self.sent = []

        async def send(self, text):
            self.sent.append(json.loads(text))

    config = Config(stagewire_ws_url="ws://x", utility_token="t", ontime_base_url="http://ontime:4001")
    engine = SyncEngine(config)
    ws = FakeWS()
    engine._ws = ws
    engine._ontime_client = lambda: FakeOntime()
    engine.live_plans = {
        "L1": {
            "enabled": True,
            "names": True,
            "job_id": "job-1",
            "list_id": "L1",
            "songs": {"e1": [{"channel_number": 1, "name": "Drums", "person": "x"}]},
        }
    }
    engine.assignment_list_id = None  # the assigned list does not match the watched plan
    await engine._live_tick({"client": None, "url": ""})
    playback = [m for m in ws.sent if m.get("type") == "ontime.playback"]
    assert playback and playback[0]["payload"]["list_id"] == "L1"
    assert playback[0]["payload"]["current_ms"] == 90000
