"""Identify (lighting_identify.py): sACN packets, repeating the console, flashing, stopping."""

from __future__ import annotations

import asyncio
import json
import struct
import time

from stagewire_link import lighting_identify
from stagewire_link.config import Config
from stagewire_link.lighting_identify import (
    PRIORITY,
    Identify,
    Mirror,
    apply_levels,
    build_sacn,
)
from stagewire_link.lighting_net import parse_sacn

CONSOLE_CID = bytes(range(16))


def artdmx(port_address: int, slots: bytes) -> bytes:
    return (
        b"Art-Net\x00"
        + struct.pack("<H", 0x5000)
        + struct.pack(">H", 14)
        + bytes([0, 0, port_address & 0xFF, (port_address >> 8) & 0x7F])
        + struct.pack(">H", len(slots))
        + slots
    )


def console_sacn(universe: int, slots: bytes, priority: int = 100) -> bytes:
    packet = bytearray(build_sacn(CONSOLE_CID, universe, 1, slots))
    packet[108] = priority
    return bytes(packet)


def test_sacn_packet_round_trips_and_terminates() -> None:
    packet = build_sacn(b"\x01" * 16, 7, 42, b"\x10\x20")
    parsed = parse_sacn(packet)
    assert parsed["kind"] == "data" and parsed["universe"] == 7
    assert parsed["priority"] == PRIORITY and parsed["name"] == "Stagewire Link identify"
    assert parsed["slots"][:3] == b"\x10\x20\x00" and len(parsed["slots"]) == 512
    assert not parsed["terminated"]
    assert parse_sacn(build_sacn(b"\x01" * 16, 7, 43, b"", terminated=True))["terminated"]


def test_only_the_identify_channels_change() -> None:
    base = bytes([9] * 512)
    levels = [{"offset": 1, "value": 255}, {"offset": 3, "value": 128}]
    on = apply_levels(base, 101, levels, True)
    off = apply_levels(base, 101, levels, False)
    assert (on[100], on[101], on[102]) == (255, 9, 128)
    assert (off[100], off[102]) == (0, 0)
    assert on[:100] == base[:100] and on[103:] == base[103:]
    # A channel past 512 is dropped, not wrapped
    assert apply_levels(base, 512, [{"offset": 2, "value": 1}], True) == base


def test_mirror_follows_the_console_not_itself() -> None:
    """sACN beats Art-Net, the highest sACN priority wins, Link's own CID is ignored, and Art-Net
    takes over once the sACN source has been silent for 2.5 s."""
    own = b"\xaa" * 16
    mirror = Mirror(3, 2, own)
    mirror.feed(artdmx(2, b"\x05" * 4), 0.0)
    assert mirror.source == "artnet" and mirror.frame[:4] == b"\x05" * 4
    mirror.feed(artdmx(5, b"\x07" * 4), 0.1)  # another port-address
    assert mirror.frame[:1] == b"\x05"
    mirror.feed(console_sacn(3, b"\x11" * 4), 0.2)
    assert mirror.source == "sacn" and mirror.frame[:1] == b"\x11"
    mirror.feed(build_sacn(own, 3, 1, b"\xff" * 4), 0.3)  # Link's own output
    assert mirror.frame[:1] == b"\x11"
    mirror.feed(console_sacn(3, b"\x22" * 4, priority=50), 0.4)  # lower priority
    assert mirror.frame[:1] == b"\x11"
    mirror.feed(artdmx(2, b"\x06" * 4), 1.0)  # sACN still fresh
    assert mirror.source == "sacn"
    mirror.feed(artdmx(2, b"\x06" * 4), 3.0)
    assert mirror.source == "artnet" and mirror.frame[:1] == b"\x06"


class FakeSender:
    def __init__(self, interfaces) -> None:
        self.packets: list[bytes] = []
        self.closed = False

    async def send(self, packet: bytes, universe: int) -> None:
        self.packets.append(packet)

    def close(self) -> None:
        self.closed = True


class FakeListener:
    def __init__(self, packets: list[bytes]) -> None:
        self.queue: asyncio.Queue = asyncio.Queue()
        for p in packets:
            self.queue.put_nowait((p, ("10.0.0.9", 5568)))
        self.closed = False

    async def recvfrom(self):
        return await self.queue.get()

    async def sendto(self, data, address) -> None:  # pragma: no cover - not used
        pass

    def close(self) -> None:
        self.closed = True


async def test_run_repeats_the_console_flashes_and_terminates(monkeypatch) -> None:
    monkeypatch.setattr(lighting_identify, "FRAME_SECONDS", 0.01)
    monkeypatch.setattr(lighting_identify, "FLASH_SECONDS", 0.05)
    senders: list[FakeSender] = []
    listener = FakeListener([console_sacn(2, bytes([40] * 512))])
    statuses: list[dict] = []

    def sender_factory(interfaces):
        senders.append(FakeSender(interfaces))
        return senders[-1]

    async def on_status(update: dict) -> None:
        statuses.append(update)

    identify = Identify(
        sender_factory=sender_factory,
        listen_factory=lambda universe, interfaces: [listener],
        interfaces=lambda: ["10.0.0.2"],
    )
    target = {
        "universe": 2,
        "address": 10,
        "artnet_port_address": 1,
        "levels": [{"offset": 1, "value": 255}],
        "until": time.time() + 0.5,
    }
    await identify.run(target, on_status)

    sender = senders[0]
    frames = [parse_sacn(p) for p in sender.packets]
    assert sender.closed and listener.closed and identify.target is None
    data = [f for f in frames if not f["terminated"]]
    # The console's 40 everywhere else, the fixture's channel flashing 255 / 0
    assert all(f["slots"][0] == 40 and f["slots"][10] == 40 for f in data)
    assert {f["slots"][9] for f in data} == {255, 0}
    assert [f["terminated"] for f in frames[-3:]] == [True, True, True]
    assert statuses[0] == {"active": True, "mirrored": "sacn", "error": ""}


async def test_engine_start_replace_and_stop(monkeypatch) -> None:
    """A start runs until stopped; a second start replaces it (the first reports it ended); a stop
    ends the run; every status echoes its request's context."""
    from stagewire_link.engine import SyncEngine

    sent: list[dict] = []
    started: list[dict] = []

    class Socket:
        async def send(self, text: str) -> None:
            sent.append(json.loads(text))

    async def fake_identify(self, target, on_status):
        started.append(target)
        await on_status({"active": True, "mirrored": "", "error": ""})
        await asyncio.sleep(3600)

    monkeypatch.setattr(SyncEngine, "lighting_identify", fake_identify)
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    start = {
        "action": "start",
        "request_id": "a",
        "job_id": "j",
        "universe": 2,
        "address": 10,
        "artnet_port_address": 1,
        "levels": [{"offset": 1, "value": 255}],
        "minutes": 5,
        "context": {"sig": "a"},
    }
    socket = Socket()
    await engine._handle(socket, {"type": "lighting.identify", "payload": start})
    await asyncio.sleep(0.01)
    await engine._handle(
        socket,
        {"type": "lighting.identify", "payload": {**start, "request_id": "b", "context": {"sig": "b"}}},
    )
    await asyncio.sleep(0.01)
    await engine._handle(
        socket,
        {"type": "lighting.identify", "payload": {"action": "stop", "request_id": "c", "context": {"sig": "c"}}},
    )
    await asyncio.sleep(0.01)
    seen = [(m["payload"]["request_id"], m["payload"]["active"]) for m in sent]
    assert seen == [("a", True), ("a", False), ("b", True), ("b", False), ("c", False)]
    assert sent[0]["payload"]["context"] == {"sig": "a"} and sent[0]["payload"]["universe"] == 2
    assert started[0]["until"] - time.time() > 4 * 60
    bad = {**start, "request_id": "d", "levels": []}
    await engine._handle(socket, {"type": "lighting.identify", "payload": bad})
    await asyncio.sleep(0.01)
    assert sent[-1]["payload"]["request_id"] == "d" and "bad request" in sent[-1]["payload"]["error"]
    assert engine._hello_payload("")["capabilities"]["lighting_identify"] is True
