"""Lighting network check (lighting_net.py): packet parsing, the collector and the engine wiring.

No real network: packets are built here byte by byte (the layouts follow the Art-Net 4 and
ANSI E1.31 specs) and fed through ``Collector.feed`` or fake endpoints.
"""

from __future__ import annotations

import asyncio
import json
import struct

from stagewire_link import lighting_net
from stagewire_link.config import Config
from stagewire_link.lighting_net import (
    ARTNET_ID,
    OP_DMX,
    OP_POLL_REPLY,
    Collector,
    build_artpoll,
    parse_sacn,
    sacn_group,
    scan,
)


def poll_reply(
    ip: str,
    short: str,
    net: int = 0,
    sub: int = 0,
    outs: tuple[int, ...] = (0, 1),
    bind_index: int = 1,
    transmitting: tuple[bool, ...] = (True, False),
) -> bytes:
    data = bytearray(239)
    data[0:8] = ARTNET_ID
    struct.pack_into("<H", data, 8, OP_POLL_REPLY)
    data[10:14] = bytes(int(p) for p in ip.split("."))
    struct.pack_into("<H", data, 14, 6454)
    data[18] = net
    data[19] = sub
    name = short.encode()
    data[26 : 26 + len(name)] = name
    data[44 : 44 + len(name) + 5] = name + b" long"
    struct.pack_into(">H", data, 172, len(outs))
    for i, universe in enumerate(outs):
        data[174 + i] = 0x80  # can output DMX
        data[182 + i] = 0x80 if transmitting[i] else 0
        data[190 + i] = universe
    data[201:207] = bytes([0, 1, 2, 3, 4, bind_index])
    data[211] = bind_index
    return bytes(data)


def artdmx(net: int, subuni: int, levels: bytes) -> bytes:
    data = bytearray(18)
    data[0:8] = ARTNET_ID
    struct.pack_into("<H", data, 8, OP_DMX)
    data[14] = subuni
    data[15] = net
    struct.pack_into(">H", data, 16, len(levels))
    return bytes(data) + levels


def sacn_data(
    universe: int,
    levels: bytes,
    name: str = "MA3",
    priority: int = 100,
    cid: bytes = b"\x11" * 16,
    start_code: int = 0,
    options: int = 0,
) -> bytes:
    data = bytearray(126 + len(levels))
    struct.pack_into(">HH", data, 0, 0x0010, 0)
    data[4:16] = b"ASC-E1.17\x00\x00\x00"
    struct.pack_into(">I", data, 18, 0x00000004)
    data[22:38] = cid
    struct.pack_into(">I", data, 40, 0x00000002)
    raw = name.encode()
    data[44 : 44 + len(raw)] = raw
    data[108] = priority
    data[112] = options
    struct.pack_into(">H", data, 113, universe)
    struct.pack_into(">H", data, 123, len(levels) + 1)
    data[125] = start_code
    data[126:] = levels
    return bytes(data)


def sacn_discovery(universes: list[int], name: str = "Eos") -> bytes:
    data = bytearray(120)
    data[4:16] = b"ASC-E1.17\x00\x00\x00"
    struct.pack_into(">I", data, 18, 0x00000008)
    data[22:38] = b"\x22" * 16
    struct.pack_into(">I", data, 40, 0x00000002)
    raw = name.encode()
    data[44 : 44 + len(raw)] = raw
    struct.pack_into(">I", data, 114, 0x00000001)
    return bytes(data) + b"".join(struct.pack(">H", u) for u in universes)


def test_artpoll_and_group_addresses() -> None:
    poll = build_artpoll()
    assert poll.startswith(ARTNET_ID) and struct.unpack_from("<H", poll, 8)[0] == 0x2000
    assert poll[10:12] == b"\x00\x0e"  # protocol 14, big-endian
    assert sacn_group(1) == "239.255.0.1"
    assert sacn_group(258) == "239.255.1.2"


def test_collector_merges_nodes_and_records_universes() -> None:
    """Covers: node replies merged by IP across bind indexes (ports 5+ numbered on), port-addresses
    from Net/Sub-Net/switch, Art-Net DMX per port-address with the active slot runs, sACN data with
    name/priority/slot count, a preview stream not counting as levels, a 0xDD start code and a
    terminated stream ignored, sACN universe discovery, and our own ArtDmx echo ignored."""
    c = Collector()
    c.own_ips = {"10.0.0.2"}
    c.feed(
        poll_reply("10.0.0.50", "Node A", net=0, sub=1, outs=(0, 1)),
        ("10.0.0.50", 6454),
    )
    c.feed(
        poll_reply("10.0.0.50", "Node A", net=0, sub=1, outs=(2, 3), bind_index=2),
        ("10.0.0.50", 6454),
    )
    c.feed(artdmx(0, 0x10, bytes([0, 255, 255, 0, 0, 10])), ("10.0.0.9", 6454))
    c.feed(artdmx(0, 0x10, bytes([0, 0, 0, 0, 0, 0])), ("10.0.0.9", 6454))
    c.feed(artdmx(0, 0x11, bytes([255])), ("10.0.0.2", 6454))  # our own echo
    c.feed(sacn_data(3, bytes([0] * 9 + [200]), priority=120), ("10.0.0.9", 5568))
    c.feed(
        sacn_data(3, bytes([255] * 10), name="Viz", cid=b"\x33" * 16, options=0x80),
        ("10.0.0.7", 5568),
    )
    c.feed(sacn_data(3, bytes([255] * 10), start_code=0xDD), ("10.0.0.9", 5568))
    c.feed(sacn_data(4, bytes([255] * 10), options=0x40), ("10.0.0.9", 5568))
    c.feed(sacn_discovery([3, 4, 9]), ("10.0.0.9", 5568))
    c.feed(b"garbage", ("10.0.0.1", 1))

    result = c.result(seconds=2.0)
    [node] = result["nodes"]
    assert node["short_name"] == "Node A"
    assert [(p["index"], p["out_address"]) for p in node["ports"]] == [
        (1, 0x10),
        (2, 0x11),
        (5, 0x12),
        (6, 0x13),
    ]
    assert (
        node["ports"][0]["transmitting"] is True
        and node["ports"][1]["transmitting"] is False
    )

    [art] = result["artnet"]
    assert art["port_address"] == 0x10 and art["slots"] == 6
    assert art["active"] == [[2, 3], [6, 6]]
    assert art["sources"] == [
        {"ip": "10.0.0.9", "name": "", "priority": None, "fps": 1.0, "preview": False}
    ]

    [acn] = result["sacn"]
    assert acn["universe"] == 3 and acn["slots"] == 10
    assert acn["active"] == [[10, 10]]  # the preview stream's 255s are not levels
    assert [(s["name"], s["priority"], s["preview"]) for s in acn["sources"]] == [
        ("MA3", 120, False),
        ("Viz", 100, True),
    ]
    assert result["sacn_sources"][0]["universes"] == [3, 4, 9]


def test_parse_sacn_rejects_other_packets() -> None:
    assert parse_sacn(b"\x00" * 40) is None
    assert parse_sacn(artdmx(0, 0, b"\x01")) is None


class FakeEndpoint:
    def __init__(self, packets: list[tuple[bytes, tuple[str, int]]]) -> None:
        self.packets = list(packets)
        self.sent: list[tuple[bytes, tuple[str, int]]] = []
        self.closed = False

    async def recvfrom(self):
        if self.packets:
            return self.packets.pop(0)
        await asyncio.sleep(3600)

    async def sendto(self, data, address) -> None:
        self.sent.append((data, address))

    def close(self) -> None:
        self.closed = True


async def test_scan_polls_listens_and_reports_what_it_listened_to() -> None:
    """One ArtPoll per broadcast target, packets from both sockets, both closed, and the joined
    universes echoed (capped to valid sACN numbers)."""
    art = FakeEndpoint([(poll_reply("10.0.0.50", "Node A"), ("10.0.0.50", 6454))])
    acn = FakeEndpoint([(sacn_data(1, b"\xff"), ("10.0.0.9", 5568))])
    joined: list[list[int]] = []

    def sacn_factory(universes, interfaces):
        joined.append(universes)
        return acn

    result = await scan(
        [2, 1, 1, 0, 70000],
        seconds=1.0,
        artnet_factory=lambda: art,
        sacn_factory=sacn_factory,
        interfaces=lambda: ["10.0.0.2"],
    )
    assert joined == [[1, 2]]
    assert sorted(a for _, (a, _p) in art.sent) == ["10.0.0.255", "255.255.255.255"]
    assert all(d == build_artpoll() for d, _ in art.sent)
    assert art.closed and acn.closed
    assert [n["ip"] for n in result["nodes"]] == ["10.0.0.50"]
    assert [u["universe"] for u in result["sacn"]] == [1]
    assert result["listened"] == {
        "seconds": 1.0,
        "artnet": True,
        "sacn": True,
        "sacn_universes": [1, 2],
        "interfaces": ["10.0.0.2"],
    }
    assert result["warnings"] == []


async def test_scan_reports_a_port_it_could_not_open() -> None:
    def busy():
        raise OSError("Address already in use")

    result = await scan(
        [1],
        seconds=1.0,
        artnet_factory=busy,
        sacn_factory=lambda u, i: FakeEndpoint([]),
        interfaces=list,
    )
    assert result["listened"]["artnet"] is False and result["listened"]["sacn"] is True
    assert (
        "Art-Net" in result["warnings"][0] and "already in use" in result["warnings"][0]
    )


async def test_engine_answers_lighting_scan_with_one_result(monkeypatch) -> None:
    """`lighting.scan` returns at once, the result echoes request_id and job_id, the universes and
    seconds reach the scan, and a newer request cancels one still running."""
    from stagewire_link.engine import SyncEngine

    sent: list[dict] = []

    class Socket:
        async def send(self, text: str) -> None:
            sent.append(json.loads(text))

    calls: list[tuple[list[int], float]] = []
    never = asyncio.Event()

    async def fake_scan(self, universes, seconds):
        calls.append((universes, seconds))
        if not calls[1:]:
            await never.wait()
        return {
            "nodes": [],
            "artnet": [],
            "sacn": [],
            "sacn_sources": [],
            "listened": {},
            "warnings": [],
        }

    monkeypatch.setattr(SyncEngine, "lighting_scan", fake_scan)
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    sock = Socket()
    await engine._handle(
        sock,
        {"type": "lighting.scan", "payload": {"request_id": "a", "universes": [1]}},
    )
    await asyncio.sleep(0)
    first = engine._lighting_scan_task
    await engine._handle(
        sock,
        {
            "type": "lighting.scan",
            "payload": {
                "request_id": "b",
                "job_id": "j1",
                "universes": [1, "2", "x"],
                "seconds": 4,
                "context": {"sig": "abc"},
            },
        },
    )
    await engine._lighting_scan_task
    assert first is not None and first.cancelled()
    assert calls[1] == ([1, 2], 4.0)
    results = [m for m in sent if m["type"] == "lighting.scan.result"]
    assert len(results) == 1
    assert (
        results[0]["payload"]["request_id"] == "b"
        and results[0]["payload"]["job_id"] == "j1"
    )
    assert results[0]["payload"]["error"] == ""
    assert results[0]["payload"]["context"] == {"sig": "abc"}
    assert engine._hello_payload("")["capabilities"]["lighting_scan"] is True


def test_module_has_no_dmx_output() -> None:
    """The check is read-only: the only packet the module can build is the ArtPoll."""
    builders = [name for name in dir(lighting_net) if name.startswith("build_")]
    assert builders == ["build_artpoll"]
