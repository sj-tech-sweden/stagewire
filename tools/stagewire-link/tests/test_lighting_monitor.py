"""Live DMX monitor (protocol 39, #399): what Link reports per universe, and the engine's echo."""

from __future__ import annotations

import asyncio
import json

from stagewire_link.config import Config
from stagewire_link.lighting_identify import build_sacn
from stagewire_link.lighting_monitor import (
    DEFAULT_RATE,
    KEYFRAME_SECONDS,
    MAX_RATE,
    MAX_UNIVERSES,
    Monitor,
    Watch,
)

from tests.test_lighting_identify import artdmx


def sacn(universe: int, slots: bytes, priority: int = 100, cid: bytes = b"\x01" * 16, *, terminated=False):
    packet = bytearray(build_sacn(cid, universe, 1, slots, terminated=terminated))
    packet[108] = priority
    return bytes(packet)


def test_watch_reports_the_winner_then_only_changes_and_flags_fights() -> None:
    """Covers: first update is the whole universe with its source; then only changed channels;
    nothing when nothing changed; a keyframe after KEYFRAME_SECONDS; the higher sACN priority
    wins; two sources on the top priority, or sACN with Art-Net, are a fight; a terminated or
    stale source drops out; Art-Net only counts on the universe's port-address."""
    w = Watch(3, port_address=2)
    w.feed(sacn(3, bytes([10, 20])), "10.0.0.5", 0.0)
    first = w.tick(0.0)
    assert first["levels"][:3] == [10, 20, 0] and len(first["levels"]) == 512
    assert first["sources"] == [{"kind": "sacn", "name": "Stagewire Link identify", "ip": "10.0.0.5", "priority": 100}]
    assert first["fight"] is False
    assert w.tick(0.1) is None

    w.feed(sacn(3, bytes([10, 99])), "10.0.0.5", 0.2)
    assert w.tick(0.2) == {"universe": 3, "sources": first["sources"], "fight": False, "changes": [[2, 99]]}
    # another universe and another port-address are ignored
    w.feed(sacn(4, bytes([255])), "10.0.0.5", 0.3)
    w.feed(artdmx(7, bytes([255])), "10.0.0.9", 0.3)
    assert w.tick(0.3) is None
    # the whole universe again after KEYFRAME_SECONDS, for viewers who opened late
    w.feed(sacn(3, bytes([10, 99])), "10.0.0.5", KEYFRAME_SECONDS + 1)
    assert "levels" in w.tick(KEYFRAME_SECONDS + 1)

    # a higher priority wins; a second source at the top priority is a fight
    t = KEYFRAME_SECONDS + 1.5
    w.feed(sacn(3, bytes([1]), priority=150, cid=b"\x02" * 16), "10.0.0.6", t)
    update = w.tick(t)
    assert update["levels"][0] == 1 and update["fight"] is False
    w.feed(sacn(3, bytes([2]), priority=150, cid=b"\x03" * 16), "10.0.0.7", t + 0.1)
    assert w.tick(t + 0.1)["fight"] is True
    # terminated sources leave; then Art-Net alongside sACN is a fight
    w.feed(sacn(3, b"", priority=150, cid=b"\x03" * 16, terminated=True), "10.0.0.7", t + 0.2)
    w.feed(artdmx(2, bytes([5])), "10.0.0.9", t + 0.2)
    update = w.tick(t + 0.2)
    assert [s["kind"] for s in update["sources"]] == ["sacn", "sacn", "artnet"]
    assert update["fight"] is True
    # all stale: no source, a dark universe
    update = w.tick(t + 10)
    assert update["sources"] == [] and update["levels"] == [0] * 512 and update["fight"] is False


async def test_monitor_expires_universes_and_caps_them() -> None:
    now = [0.0]
    sockets: list = []

    class Endpoint:
        def __init__(self):
            self.queue: asyncio.Queue = asyncio.Queue()
            self.closed = False
            sockets.append(self)

        async def recvfrom(self):
            return await self.queue.get()

        def close(self):
            self.closed = True

    monitor = Monitor(
        sacn_factory=lambda universes, interfaces: Endpoint(),
        artnet_factory=Endpoint,
        interfaces=lambda: ["10.0.0.2"],
        clock=lambda: now[0],
    )
    monitor.watch([{"universe": n, "artnet_port_address": n - 1} for n in range(1, MAX_UNIVERSES + 3)], 10)
    # protocol 40: up to 16 universes at once; the ones past the cap are left out
    assert MAX_UNIVERSES == 16
    assert sorted(monitor.watches) == list(range(1, MAX_UNIVERSES + 1))
    updates: list[dict] = []

    async def on_update(update):
        updates.append(update)

    task = asyncio.create_task(monitor.run(on_update))
    await asyncio.sleep(0.05)
    assert {u["universe"] for u in updates} == set(range(1, MAX_UNIVERSES + 1))
    sockets[1].queue.put_nowait((sacn(1, bytes([42])), ("10.0.0.5", 5568)))
    await asyncio.sleep(0.25)
    # a new source sends the whole universe again
    assert any(u["universe"] == 1 and (u.get("levels") or [0])[0] == 42 for u in updates)
    monitor.watch([{"universe": 1, "artnet_port_address": 0}], 30)  # renew one
    # protocol 41: updates a second follow the highest live request, 10 without one, never past 30
    assert monitor.rate() == DEFAULT_RATE == 10
    monitor.watch([{"universe": 1, "artnet_port_address": 0}], 5, rate=20)
    monitor.watch([{"universe": 1, "artnet_port_address": 0}], 30, rate=99)
    assert monitor.rate() == MAX_RATE == 30
    monitor.watch([{"universe": 1, "artnet_port_address": 0}], 30)  # a request lapses with its watch
    now[0] = 20.0
    await asyncio.sleep(0.25)
    assert sorted(monitor.watches) == [1]
    now[0] = 40.0
    await asyncio.wait_for(task, 1)
    assert all(s.closed for s in sockets)


async def test_engine_watches_and_echoes_the_latest_context(monkeypatch) -> None:
    from stagewire_link.engine import SyncEngine

    sent: list[dict] = []
    watched: list = []

    class Socket:
        async def send(self, text: str) -> None:
            sent.append(json.loads(text))

    class FakeMonitor:
        def __init__(self):
            self.stopped = None

        def watch(self, universes, seconds, rate=None):
            watched.append((universes, seconds, rate))

        def stop(self, universes=None):
            self.stopped = universes

        async def run(self, on_update):
            await on_update({"universe": 1, "sources": [], "fight": False, "levels": [0] * 512})
            await asyncio.sleep(3600)

    fake = FakeMonitor()
    monkeypatch.setattr(SyncEngine, "lighting_monitor", lambda self: fake)
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    socket = Socket()
    watch = {"action": "watch", "job_id": "j", "context": {"sig": "s"}, "universes": [{"universe": 1, "artnet_port_address": 0}], "seconds": 30}
    await engine._handle(socket, {"type": "lighting.monitor", "payload": watch})
    await engine._handle(socket, {"type": "lighting.monitor", "payload": {**watch, "rate": 30}})
    await asyncio.sleep(0.01)
    assert len(watched) == 2  # renewed, one monitor
    assert [w[2] for w in watched] == [None, 30.0]  # protocol 41: the asked rate is passed on
    frame = [m for m in sent if m["type"] == "lighting.monitor.frame"]
    assert len(frame) == 1 and frame[0]["payload"]["job_id"] == "j" and frame[0]["payload"]["context"] == {"sig": "s"}
    await engine._handle(socket, {"type": "lighting.monitor", "payload": {"action": "stop", "universes": [{"universe": 1}]}})
    assert fake.stopped == [1]
    engine._cancel_shure_poll()
