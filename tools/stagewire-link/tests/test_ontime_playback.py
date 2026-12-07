"""The timer Link reports to the display screens (issue #199, ontime.playback).

``poll()`` reads one ``/api/poll``: the running event's id and title, and the documented runtime
timer (``playback`` / ``current`` / ``duration``, in ms). Anything missing or malformed reads as
"stopped" or ``None``, so a surprising reply costs the clock and never the live names.
"""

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
