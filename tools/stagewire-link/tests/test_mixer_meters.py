"""Live channel signal from Mixing Station's metering subscription (issue #199, phase 2d).

A small websocket server stands in for the console: it answers the subscription the way the live
Mixing Station does (a flat ``{"v": [...]}`` frame per request), so the real reader runs end to end.
"""

import asyncio
import json

import websockets

from stagewire_link.mixer_meters import (
    FRESH_SECONDS,
    MixerMeters,
    parse_levels,
    websocket_url,
)


def test_the_console_url_follows_the_http_base():
    assert websocket_url("http://127.0.0.1:8080") == "ws://127.0.0.1:8080/"
    assert websocket_url("https://desk.local:8443/") == "wss://desk.local:8443/"
    assert websocket_url("desk.local:8080") == "ws://desk.local:8080/"


def test_both_frame_shapes_are_read_and_junk_is_not():
    assert parse_levels({"v": [-90.0, -12.5]}) == [-90.0, -12.5]
    assert parse_levels({"v": [[-20], [-30]]}) == [-20.0, -30.0]
    assert parse_levels({"v": [True]}) is None
    assert parse_levels({"v": "loud"}) is None
    assert parse_levels("not a dict") is None


def test_a_channel_lights_loud_and_holds_through_quiet_gaps():
    meters = MixerMeters("http://127.0.0.1:8080")

    def frame(level: float, at: float) -> None:
        meters._take(
            json.dumps({"path": "/console/metering2/7", "body": {"v": [level]}}),
            [0],
            now=at,
        )

    frame(-40.0, 100.0)  # loud: lit
    assert meters.signal(1, now=100.0) is True
    frame(-55.0, 100.5)  # between the thresholds: still lit (no flicker on a quiet phrase)
    assert meters.signal(1, now=100.5) is True
    frame(-70.0, 101.0)  # quiet, but not for long enough yet: still lit
    assert meters.signal(1, now=101.0) is True
    frame(-70.0, 102.6)  # quiet for longer than the hold: unlit
    assert meters.signal(1, now=102.6) is False
    frame(-90.0, 102.7)
    assert meters.signal(1, now=102.7) is False
    # an old reading must not keep a channel lit after the feed stopped
    assert meters.signal(1, now=102.6 + FRESH_SECONDS + 1) is None
    assert meters.signal(9) is None  # never subscribed to


def test_a_frame_for_another_subscription_or_a_wrong_count_is_ignored():
    meters = MixerMeters("http://127.0.0.1:8080")
    meters._take(json.dumps({"path": "/console/metering2/9", "body": {"v": [-10.0]}}), [0])
    meters._take(json.dumps({"path": "/console/metering2/7", "body": {"v": [-10.0, -10.0]}}), [0])
    assert meters.signal(1) is None


async def test_the_session_subscribes_and_reads_the_levels_from_the_console():
    requests: list[dict] = []

    async def console(ws):
        async for raw in ws:
            request = json.loads(raw)
            requests.append(request)
            indices = [p["index"] for p in request["body"]["params"]]
            # channel 1 carries signal, channel 2 is silent
            values = [-12.0 if i == 0 else -90.0 for i in indices]
            await ws.send(json.dumps({"path": "/console/metering2/7", "body": {"v": values}}))

    async with websockets.serve(console, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        meters = MixerMeters(f"http://127.0.0.1:{port}")
        meters.watch([1, 2])
        meters.start()
        for _ in range(100):
            if meters.signal(1) is not None and meters.signal(2) is not None:
                break
            await asyncio.sleep(0.05)
        await meters.stop()

    assert meters.signal(1) is True
    assert meters.signal(2) is False
    subscribe = requests[0]
    assert subscribe["path"] == "/console/metering2/subscribe"
    assert subscribe["body"]["id"] == 7
    assert subscribe["body"]["binary"] is False
    # 1-based channel numbers are 0-based strips on the console
    assert [p["index"] for p in subscribe["body"]["params"]] == [0, 1]
    assert all(p["type"] == 0 for p in subscribe["body"]["params"])
