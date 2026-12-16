"""RDM patch check (lighting_rdm.py): packets, and a read against a fake Art-Net node.

The fake node answers ArtTodRequest with ArtTodData and RDM GETs (inside ArtRdm) with GET_RESPONSEs
built from a small table of devices, the way a node with fixtures on its port would.
"""

from __future__ import annotations

import asyncio
import json
import struct

from stagewire_link import lighting_rdm
from stagewire_link.config import Config
from stagewire_link.lighting_net import ARTNET_ID
from stagewire_link.lighting_rdm import (
    CC_GET,
    CC_GET_RESPONSE,
    OP_RDM,
    OP_TOD_DATA,
    OP_TOD_REQUEST,
    PID_DEVICE_INFO,
    PID_DEVICE_LABEL,
    PID_DEVICE_MODEL_DESCRIPTION,
    PID_MANUFACTURER_LABEL,
    PID_PERSONALITY_DESCRIPTION,
    _checksum,
    build_rdm_get,
    build_tod_request,
    parse_artrdm,
    parse_device_info,
    read,
    uid_text,
    wrap_artrdm,
)

SPOT = bytes.fromhex("4d5000000001")
WASH = bytes.fromhex("4d5000000002")
MUTE = bytes.fromhex("4d5000000003")  # in the table but never answers


def device_info(
    address: int, footprint: int, personality: int, count: int = 3
) -> bytes:
    return struct.pack(
        ">HHHIHBBHHB",
        0x0100,
        0x0042,
        0x0101,
        1,
        footprint,
        personality,
        count,
        address,
        0,
        0,
    )


DEVICES = {
    SPOT: {
        PID_DEVICE_INFO: device_info(101, 20, 2),
        PID_MANUFACTURER_LABEL: b"Robe",
        PID_DEVICE_MODEL_DESCRIPTION: b"MegaPointe",
        PID_DEVICE_LABEL: b"Spot 1",
        PID_PERSONALITY_DESCRIPTION: b"\x02\x00\x14Mode 2",
    },
    WASH: {
        PID_DEVICE_INFO: device_info(121, 16, 1),
        PID_MANUFACTURER_LABEL: b"Martin",
        PID_DEVICE_MODEL_DESCRIPTION: b"Aura",
        PID_DEVICE_LABEL: b"",
        PID_PERSONALITY_DESCRIPTION: b"\x01\x00\x10Basic",
    },
}


def tod_data(port_address: int, uids: list[bytes]) -> bytes:
    data = bytearray(28)
    data[0:8] = ARTNET_ID
    struct.pack_into("<H", data, 8, OP_TOD_DATA)
    data[21] = (port_address >> 8) & 0x7F
    data[23] = port_address & 0xFF
    struct.pack_into(">H", data, 24, len(uids))
    data[27] = len(uids)
    return bytes(data) + b"".join(uids)


def get_response(request: bytes) -> bytes | None:
    """Answer the RDM GET inside an ArtRdm like the addressed device would."""
    rdm = request[24:]
    dest, source, tn = rdm[2:8], rdm[8:14], rdm[14]
    pid = struct.unpack_from(">H", rdm, 20)[0]
    table = DEVICES.get(bytes(dest))
    if table is None or pid not in table:
        return None
    pd = table[pid]
    body = (
        bytes([0x01, 24 + len(pd)])
        + source
        + dest
        + bytes([tn, 0x00, 0x00])
        + b"\x00\x00"
        + bytes([CC_GET_RESPONSE])
        + struct.pack(">HB", pid, len(pd))
        + pd
    )
    rdm_reply = body + struct.pack(">H", _checksum(body))
    return request[:24] + rdm_reply


class FakeNode:
    def __init__(self) -> None:
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.sent: list[tuple[bytes, tuple[str, int]]] = []
        self.closed = False

    async def recvfrom(self):
        return await self.inbox.get()

    async def sendto(self, data: bytes, address) -> None:
        self.sent.append((data, address))
        opcode = struct.unpack_from("<H", data, 8)[0]
        if opcode == OP_TOD_REQUEST:
            self.inbox.put_nowait(
                (tod_data(0, [SPOT, WASH, MUTE]), ("10.0.0.50", 6454))
            )
            self.inbox.put_nowait(
                (tod_data(5, []), ("10.0.0.50", 6454))
            )  # not asked about
        elif opcode == OP_RDM:
            assert address == (
                "10.0.0.50",
                6454,
            )  # unicast to the node that reported the device
            assert data[24 + 19] == CC_GET  # Link only ever GETs
            reply = get_response(data)
            if reply is not None:
                self.inbox.put_nowait((reply, ("10.0.0.50", 6454)))

    def close(self) -> None:
        self.closed = True


def test_packets_round_trip() -> None:
    [request] = build_tod_request([0, 1, 0x101 & 0xFF])
    assert struct.unpack_from("<H", request, 8)[0] == OP_TOD_REQUEST
    assert (
        request[21] == 0 and request[22] == 0 and request[23] == 2
    )  # Net, TodFull, AdCount
    assert list(request[24:26]) == [0, 1]
    assert len(build_tod_request([0x0101, 0x0001])) == 2  # one packet per Net

    rdm = build_rdm_get(SPOT, b"\x7f\xf0\x00\x00\x00\x01", 7, PID_DEVICE_INFO)
    assert rdm[0] == 0x01 and rdm[1] == 24 and rdm[19] == CC_GET
    reply = get_response(wrap_artrdm(0, rdm))
    parsed = parse_artrdm(reply)
    assert (
        parsed["source"] == SPOT
        and parsed["tn"] == 7
        and parsed["pid"] == PID_DEVICE_INFO
    )
    assert parse_device_info(parsed["data"]) == {
        "model_id": 0x42,
        "footprint": 20,
        "personality": 2,
        "personality_count": 3,
        "address": 101,
    }
    broken = bytearray(reply)
    broken[-1] ^= 0xFF
    assert parse_artrdm(bytes(broken)) is None  # bad checksum
    assert uid_text(SPOT) == "4d50:00000001"


def test_only_get_is_ever_built() -> None:
    builders = sorted(name for name in dir(lighting_rdm) if name.startswith("build_"))
    assert builders == ["build_rdm_get", "build_tod_request"]


async def test_read_lists_each_device_with_its_settings(monkeypatch) -> None:
    """Covers: the ToD of an asked port is read (another port is ignored), every device is GET-read
    over the node that reported it, labels and the personality name are filled, a device that never
    answers is still listed with an error, and progress counts every device."""
    monkeypatch.setattr(lighting_rdm, "GET_TIMEOUT", 0.05)
    node = FakeNode()
    progress: list[dict] = []

    async def on_progress(update: dict) -> None:
        progress.append(update)

    result = await read(
        [0],
        artnet_factory=lambda: node,
        interfaces=lambda: ["10.0.0.2"],
        tod_wait=0.05,
        on_progress=on_progress,
    )
    assert result["error"] == "" and node.closed
    assert result["ports"] == [
        {"node_ip": "10.0.0.50", "port_address": 0, "devices": 3}
    ]
    by_uid = {d["uid"]: d for d in result["devices"]}
    spot = by_uid["4d50:00000001"]
    assert (spot["address"], spot["footprint"], spot["personality_name"]) == (
        101,
        20,
        "Mode 2",
    )
    assert (spot["manufacturer"], spot["model"], spot["label"]) == (
        "Robe",
        "MegaPointe",
        "Spot 1",
    )
    assert by_uid["4d50:00000002"]["address"] == 121
    assert by_uid["4d50:00000003"]["error"] == "no answer"
    assert progress[-1] == {"read": 3, "total": 3}


async def test_read_reports_a_port_it_cannot_open() -> None:
    def busy():
        raise OSError("in use")

    result = await read([0], artnet_factory=busy, interfaces=list)
    assert result["devices"] == [] and "in use" in result["error"]


async def test_engine_answers_lighting_rdm_once_with_the_context(monkeypatch) -> None:
    from stagewire_link.engine import SyncEngine

    sent: list[dict] = []

    class Socket:
        async def send(self, text: str) -> None:
            sent.append(json.loads(text))

    async def fake_rdm(self, port_addresses, on_progress):
        await on_progress({"read": 1, "total": 1})
        return {
            "devices": [{"uid": "x"}],
            "ports": [],
            "warnings": [],
            "error": "",
            "seen": port_addresses,
        }

    monkeypatch.setattr(SyncEngine, "lighting_rdm", fake_rdm)
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    await engine._handle(
        Socket(),
        {
            "type": "lighting.rdm",
            "payload": {
                "request_id": "r",
                "job_id": "j",
                "port_addresses": [0, "1", "x"],
                "context": {"sig": "s"},
            },
        },
    )
    await engine._lighting_rdm_task
    assert [m["type"] for m in sent] == ["lighting.rdm.progress", "lighting.rdm.result"]
    result = sent[-1]["payload"]
    assert (
        result["seen"] == [0, 1]
        and result["context"] == {"sig": "s"}
        and result["request_id"] == "r"
    )
    assert engine._hello_payload("")["capabilities"]["lighting_rdm"] is True
