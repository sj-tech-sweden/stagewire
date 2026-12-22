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
    PID_DMX_START_ADDRESS,
    PID_PERSONALITY_DESCRIPTION,
    _checksum,
    build_rdm_get,
    build_tod_request,
    parse_artrdm,
    parse_device_info,
    read,
    set_address,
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
        # health (protocol 38): lamp strikes are not listed, so never asked
        lighting_rdm.PID_SUPPORTED_PARAMETERS: struct.pack(
            ">5H",
            lighting_rdm.PID_DEVICE_HOURS,
            lighting_rdm.PID_LAMP_HOURS,
            lighting_rdm.PID_LAMP_STATE,
            lighting_rdm.PID_STATUS_MESSAGES,
            lighting_rdm.PID_STATUS_ID_DESCRIPTION,
        ),
        lighting_rdm.PID_DEVICE_HOURS: struct.pack(">I", 5120),
        lighting_rdm.PID_LAMP_HOURS: struct.pack(">I", 712),
        lighting_rdm.PID_LAMP_STRIKES: struct.pack(">I", 99),
        lighting_rdm.PID_LAMP_STATE: b"\x01",
        lighting_rdm.PID_STATUS_MESSAGES: struct.pack(">HBHhh", 0, 0x03, 0x0021, 85, 0)
        + struct.pack(">HBHhh", 0, 0x04, 0x8001, 0, 0),
        lighting_rdm.PID_STATUS_ID_DESCRIPTION: b"Fan stalled",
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


def get_response(
    request: bytes, devices: dict | None = None, cc: int = CC_GET_RESPONSE, response: int = 0
) -> bytes | None:
    """Answer the RDM request inside an ArtRdm like the addressed device would."""
    rdm = request[24:]
    dest, source, tn = rdm[2:8], rdm[8:14], rdm[14]
    pid = struct.unpack_from(">H", rdm, 20)[0]
    table = (devices if devices is not None else DEVICES).get(bytes(dest))
    if table is None or pid not in table:
        return None
    pd = table[pid]
    body = (
        bytes([0x01, 24 + len(pd)])
        + source
        + dest
        + bytes([tn, response, 0x00])
        + b"\x00\x00"
        + bytes([cc])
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


def test_the_only_set_is_the_start_address() -> None:
    builders = sorted(name for name in dir(lighting_rdm) if name.startswith("build_"))
    assert builders == ["build_rdm_get", "build_set_start_address", "build_tod_request"]
    rdm = lighting_rdm.build_set_start_address(SPOT, b"\x7f\xf0\x00\x00\x00\x01", 3, 201)
    assert rdm[19] == 0x30 and struct.unpack_from(">H", rdm, 20)[0] == PID_DMX_START_ADDRESS
    assert struct.unpack_from(">H", rdm, 23)[0] == 201
    for bad in (0, 513):
        try:
            lighting_rdm.build_set_start_address(SPOT, bytes(6), 1, bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} was accepted")


class SettableNode(FakeNode):
    """A node whose devices take (or refuse) SET DMX_START_ADDRESS. ``clamp`` makes a device ACK
    and keep its old address, like a fixture that ignores the value."""

    def __init__(self, refuse: bool = False, clamp: bool = False, second_node: bool = False):
        super().__init__()
        self.devices = {uid: dict(table) for uid, table in DEVICES.items()}
        self.refuse = refuse
        self.clamp = clamp
        self.second_node = second_node
        self.sets: list[int] = []

    async def sendto(self, data: bytes, address) -> None:
        opcode = struct.unpack_from("<H", data, 8)[0]
        if opcode == OP_TOD_REQUEST:
            self.inbox.put_nowait((tod_data(0, [SPOT, WASH, MUTE]), ("10.0.0.50", 6454)))
            if self.second_node:
                self.inbox.put_nowait((tod_data(0, [SPOT]), ("10.0.0.51", 6454)))
            return
        rdm = data[24:]
        if rdm[19] != 0x30:
            reply = get_response(data, self.devices)
            if reply is not None:
                self.inbox.put_nowait((reply, ("10.0.0.50", 6454)))
            return
        assert address == ("10.0.0.50", 6454)
        dest = bytes(rdm[2:8])
        value = struct.unpack_from(">H", rdm, 23)[0]
        self.sets.append(value)
        table = self.devices[dest]
        if self.refuse:
            table[PID_DMX_START_ADDRESS] = b"\x00\x04"  # NACK: write protected
            reply = get_response(data, self.devices, cc=0x31, response=0x02)
        else:
            if not self.clamp:
                info = bytearray(table[PID_DEVICE_INFO])
                struct.pack_into(">H", info, 14, value)
                table[PID_DEVICE_INFO] = bytes(info)
            table[PID_DMX_START_ADDRESS] = b""
            reply = get_response(data, self.devices, cc=0x31)
        self.inbox.put_nowait((reply, ("10.0.0.50", 6454)))


async def test_set_address_changes_one_device_and_reads_it_back(monkeypatch) -> None:
    """Covers: the node is found by a fresh ToD, the old address is read first, one SET is sent,
    and ``ok`` comes from the read-back; a NACK, a device that ACKs but keeps its address, a
    device no node lists, and a device two nodes list are all refused with a reason."""
    monkeypatch.setattr(lighting_rdm, "GET_TIMEOUT", 0.05)
    kw = {"interfaces": lambda: ["10.0.0.2"], "tod_wait": 0.02, "settle": 0}

    node = SettableNode()
    result = await set_address(0, "4d50:00000001", 201, artnet_factory=lambda: node, **kw)
    assert result["ok"] and result["error"] == "" and node.closed
    assert (result["previous"], result["address"], result["node_ip"]) == (101, 201, "10.0.0.50")
    assert node.sets == [201]

    node = SettableNode(refuse=True)
    result = await set_address(0, "4d50:00000001", 201, artnet_factory=lambda: node, **kw)
    assert not result["ok"] and result["error"] == "the device refused: write protected"

    node = SettableNode(clamp=True)
    result = await set_address(0, "4d50:00000001", 201, artnet_factory=lambda: node, **kw)
    assert not result["ok"] and result["address"] == 101
    assert result["error"] == "the device reports another address after the change"

    node = SettableNode()
    result = await set_address(0, "4d50:000000ff", 201, artnet_factory=lambda: node, **kw)
    assert result["error"] == "no node lists this device on that universe now"
    assert node.sets == []

    node = SettableNode(second_node=True)
    result = await set_address(0, "4d50:00000001", 201, artnet_factory=lambda: node, **kw)
    assert "more than one node" in result["error"] and node.sets == []

    result = await set_address(0, "nope", 201, artnet_factory=lambda: node, **kw)
    assert result["error"] == "not an RDM UID"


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
    # health: only the PIDs the device lists; standard status ids named, the maker's described
    assert (spot["device_hours"], spot["lamp_hours"], spot["lamp_strikes"]) == (5120, 712, None)
    assert spot["lamp_state"] == "on"
    assert spot["status_messages"] == [
        {"type": "warning", "id": 0x0021, "text": "over temperature", "data": [85, 0]},
        {"type": "error", "id": 0x8001, "text": "Fan stalled", "data": [0, 0]},
    ]
    wash = by_uid["4d50:00000002"]
    assert wash["address"] == 121
    # no SUPPORTED_PARAMETERS answer: no health asked for
    assert (wash["device_hours"], wash["lamp_hours"], wash["status_messages"]) == (None, None, [])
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


async def test_engine_sets_one_address_and_refuses_while_busy(monkeypatch) -> None:
    from stagewire_link.engine import SyncEngine

    sent: list[dict] = []
    release = asyncio.Event()

    class Socket:
        async def send(self, text: str) -> None:
            sent.append(json.loads(text))

    async def fake_set(self, port_address, uid, address):
        await release.wait()
        return {"uid": uid, "ok": True, "address": address, "port_address": port_address}

    monkeypatch.setattr(SyncEngine, "lighting_rdm_set", fake_set)
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    payload = {
        "request_id": "r",
        "job_id": "j",
        "uid": "4d50:00000001",
        "port_address": 0,
        "address": 201,
        "context": {"sig": "s"},
    }
    await engine._handle(Socket(), {"type": "lighting.rdm.set", "payload": payload})
    await engine._handle(
        Socket(), {"type": "lighting.rdm.set", "payload": {**payload, "request_id": "r2"}}
    )
    for _ in range(20):
        if sent:
            break
        await asyncio.sleep(0)
    # The second request is refused at once; the first is still running.
    assert sent[0]["payload"]["request_id"] == "r2"
    assert sent[0]["payload"]["error"] == "another address change is running"
    release.set()
    await engine._lighting_rdm_set_task
    first = sent[-1]
    assert first["type"] == "lighting.rdm.set.result"
    assert first["payload"]["ok"] and first["payload"]["context"] == {"sig": "s"}
    assert engine._hello_payload("")["capabilities"]["lighting_rdm_set"] is True
