"""Live channel signal from Mixing Station's metering subscription (issue #199, phase 2d).

A small websocket server stands in for the console: it answers the subscription the way the live
Mixing Station does (a flat ``{"v": [...]}`` frame per request), so the real reader runs end to end.
"""

import asyncio
import json

import websockets

from stagewire_link.mixer_meters import (
    CLIP_HOLD_SECONDS,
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
    meters.watch([1])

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


def test_a_peak_near_full_scale_is_flagged_and_held_but_never_guessed():
    meters = MixerMeters("http://127.0.0.1:8080")
    meters.watch([1])

    def frame(level: float, at: float) -> None:
        meters._take(
            json.dumps({"path": "/console/metering2/7", "body": {"v": [level]}}),
            [0],
            now=at,
        )

    frame(17.0, 100.0)
    assert meters.clip(1, now=100.0) is None  # full scale unknown: no warning at all
    meters.full_scale_db = 18.0  # dbfsOffset of an A&H desk: 0 dBFS
    frame(14.0, 100.2)  # 4 dB below full scale: fine
    assert meters.clip(1, now=100.2) is False
    frame(15.0, 100.4)  # within CLIP_MARGIN_DB: flagged
    assert meters.clip(1, now=100.4) is True
    frame(-20.0, 100.4 + CLIP_HOLD_SECONDS)  # back down, but the warning holds for a while
    assert meters.clip(1, now=100.4 + CLIP_HOLD_SECONDS) is True
    frame(-20.0, 100.4 + CLIP_HOLD_SECONDS + 0.1)
    assert meters.clip(1, now=100.4 + CLIP_HOLD_SECONDS + 0.1) is False
    # no fresh reading: unknown, not "fine"
    assert meters.clip(1, now=200.0) is None


def test_a_frame_for_another_subscription_or_a_wrong_count_is_ignored():
    meters = MixerMeters("http://127.0.0.1:8080")
    meters.watch([1])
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


def _gld80_caps():
    from pathlib import Path

    from stagewire_link.console_caps import ConsoleCaps, _parse_inputs

    layout = json.loads((Path(__file__).parent / "fixtures" / "gld80_console_information.json").read_text())
    return ConsoleCaps(**_parse_inputs(layout["channelTypes"]))


def test_native_stereo_inputs_meter_their_own_strip_on_both_legs():
    """Issue #337: on a GLD-80, 46 used to read ST 2's strip and 47/48 the first FX returns."""
    caps = _gld80_caps()
    meters = MixerMeters("http://127.0.0.1:8080")
    meters.watch([1, 45, 46, 47, 48, 49], caps.input_strip)
    # 49 is past the last stereo input: no strip, so it is not watched (strip 46 is FX return 1)
    indices = sorted({strip for _n, strip in meters._wanted})
    assert indices == [0, 44, 45]
    # ST 1 silent, ST 2 loud: both legs of each follow their own stereo strip
    meters._take(
        json.dumps({"path": "/console/metering2/7", "body": {"v": [-90.0, -90.0, -10.0]}}),
        indices,
        now=10.0,
    )
    assert [meters.signal(n, now=10.0) for n in (1, 45, 46, 47, 48, 49)] == [
        False, False, False, True, True, None
    ]


def test_a_frame_for_a_strip_no_longer_watched_is_dropped():
    meters = MixerMeters("http://127.0.0.1:8080")
    meters.watch([2])
    # a frame still answering the old subscription (strip 0) must not light channel 1 or 2
    meters._take(json.dumps({"path": "/console/metering2/7", "body": {"v": [-10.0]}}), [0], now=1.0)
    assert meters.signal(1, now=1.0) is None
    assert meters.signal(2, now=1.0) is None
