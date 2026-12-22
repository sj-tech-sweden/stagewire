"""Read-only RDM patch check over Art-Net: which fixtures are on each node port, and how they are set.

What a read does (protocol 35, ``lighting.rdm``):

1. One ArtTodRequest (broadcast, UDP 6454) for the port-addresses Stagewire asks about. Every node
   that outputs one of them answers with ArtTodData: the RDM UIDs on that port (its Table of
   Devices, from the discovery the node runs on its own; Link never asks a node to flush it).
2. For each UID, RDM GET requests wrapped in ArtRdm, sent to the node that reported it:
   DEVICE_INFO (start address, footprint, current personality, model id), DEVICE_LABEL,
   MANUFACTURER_LABEL, DEVICE_MODEL_DESCRIPTION and DMX_PERSONALITY_DESCRIPTION for the current
   personality. One request at a time per node port (an RDM line is half duplex), ports in parallel.

A read only ever sends GET. A device that does not answer a GET is reported with what is known (its
UID) and ``error``.

Setting an address (protocol 36, ``lighting.rdm.set``, see ``set_address``) is the one SET Link
sends: DMX_START_ADDRESS, for one device the user picked and confirmed in Stagewire. Link finds the
node itself (a fresh ArtTodRequest for that port-address; the device must be in a node's table) rather
than trusting a node IP from an older read, then reads DEVICE_INFO back so the result shows what the
device really took. Never personality, never in bulk.

Raw port-addresses again: the API maps them to universes with the job's Art-Net numbering.

Packet layouts follow Art-Net 4 (ArtTodRequest/ArtTodData/ArtRdm) and ANSI E1.20 (RDM). In ArtRdm
the RDM packet is carried WITHOUT its 0xCC start code, but the checksum still includes it.
"""

from __future__ import annotations

import asyncio
import logging
import os
import struct
from collections.abc import Awaitable, Callable, Iterable

from .lighting_net import (
    ARTNET_ID,
    ARTNET_PORT,
    ARTNET_PROTOCOL,
    Endpoint,
    _broadcasts,
    local_ipv4,
    open_artnet,
)

logger = logging.getLogger(__name__)

OP_TOD_REQUEST = 0x8000
OP_TOD_DATA = 0x8100
OP_RDM = 0x8300

RDM_START = 0xCC
RDM_SUB_START = 0x01
CC_GET = 0x20
CC_GET_RESPONSE = 0x21
CC_SET = 0x30
CC_SET_RESPONSE = 0x31
RESPONSE_ACK = 0x00
RESPONSE_ACK_TIMER = 0x01
RESPONSE_NACK = 0x02

PID_DEVICE_INFO = 0x0060
PID_DEVICE_MODEL_DESCRIPTION = 0x0080
PID_MANUFACTURER_LABEL = 0x0081
PID_DEVICE_LABEL = 0x0082
PID_PERSONALITY_DESCRIPTION = 0x00E1
PID_DMX_START_ADDRESS = 0x00F0
# Health (protocol 38, #398): read only where SUPPORTED_PARAMETERS lists them, so a device that
# ignores unknown PIDs never costs a timeout per PID.
PID_SUPPORTED_PARAMETERS = 0x0050
PID_STATUS_MESSAGES = 0x0030
PID_STATUS_ID_DESCRIPTION = 0x0031
PID_DEVICE_HOURS = 0x0400
PID_LAMP_HOURS = 0x0401
PID_LAMP_STRIKES = 0x0402
PID_LAMP_STATE = 0x0403
# STATUS_MESSAGES asks for one status type and gets it and everything more severe.
STATUS_ADVISORY = 0x02
STATUS_TYPES = {
    0x02: "advisory",
    0x03: "warning",
    0x04: "error",
    0x12: "advisory cleared",
    0x13: "warning cleared",
    0x14: "error cleared",
}
# E1.20 table B-2: the status ids every device shares. Others are the maker's own; their text
# comes from STATUS_ID_DESCRIPTION when the device supports it.
STATUS_IDS = {
    0x0001: "calibration failed",
    0x0002: "sensor not found",
    0x0003: "sensor always on",
    0x0011: "lamp doused",
    0x0012: "lamp failed to strike",
    0x0021: "over temperature",
    0x0022: "under temperature",
    0x0023: "sensor out of range",
    0x0031: "over voltage",
    0x0032: "under voltage",
    0x0033: "over current",
    0x0034: "under current",
    0x0035: "phase",
    0x0036: "phase error",
    0x0037: "current",
    0x0038: "voltage",
    0x0041: "no dimmer",
    0x0042: "breaker tripped",
    0x0043: "load",
    0x0044: "dimmer failure",
    0x0045: "dimmer panic mode",
    0x0050: "ready",
    0x0051: "not ready",
    0x0052: "low fluid",
}
LAMP_STATES = {
    0x00: "off",
    0x01: "on",
    0x02: "strike",
    0x03: "standby",
    0x04: "not present",
    0x7F: "error",
}

# E1.20 NACK reason codes a SET of the start address can get, in words for the Lights tab.
NACK_REASONS = {
    0x0000: "unknown PID",
    0x0001: "format error",
    0x0002: "hardware fault",
    0x0003: "proxy reject",
    0x0004: "write protected",
    0x0005: "unsupported command class",
    0x0006: "data out of range",
    0x0007: "buffer full",
    0x0008: "packet size unsupported",
    0x0009: "sub-device out of range",
    0x000A: "proxy buffer full",
}

# E1.20 reserves manufacturer ids 0x7FF0-0x7FFF for prototyping/experimental use; Link is not a
# registered RDM manufacturer, so its controller UID lives there with a random device id.
LINK_MANUFACTURER = 0x7FF0

TOD_WAIT_SECONDS = 3.0
GET_TIMEOUT = 1.0
MAX_DEVICES = 512
MAX_SECONDS = 90.0


def uid_text(uid: bytes) -> str:
    """'7a70:00010203', the usual way RDM UIDs are written."""
    return f"{uid[:2].hex()}:{uid[2:6].hex()}"


def build_tod_request(port_addresses: Iterable[int]) -> list[bytes]:
    """ArtTodRequest packets; one per Net (a request carries one Net and up to 32 low bytes)."""
    by_net: dict[int, list[int]] = {}
    for address in sorted(set(port_addresses)):
        by_net.setdefault((address >> 8) & 0x7F, []).append(address & 0xFF)
    packets = []
    for net, lows in by_net.items():
        for i in range(0, len(lows), 32):
            chunk = lows[i : i + 32]
            packets.append(
                ARTNET_ID
                + struct.pack("<H", OP_TOD_REQUEST)
                + struct.pack(">H", ARTNET_PROTOCOL)
                + bytes(9)  # filler 1-2, spare 1-7
                + bytes([net, 0x00, len(chunk)])  # Net, Command TodFull, AdCount
                + bytes(chunk)
                + bytes(32 - len(chunk))
            )
    return packets


def parse_tod_data(data: bytes) -> dict | None:
    """``{port_address, uids, total}`` from an ArtTodData."""
    if len(data) < 28 or not data.startswith(ARTNET_ID):
        return None
    if struct.unpack_from("<H", data, 8)[0] != OP_TOD_DATA:
        return None
    net = data[21] & 0x7F
    address = (net << 8) | data[23]
    count = data[27]
    uids = []
    for i in range(count):
        start = 28 + i * 6
        if start + 6 > len(data):
            break
        uids.append(bytes(data[start : start + 6]))
    return {
        "port_address": address,
        "total": struct.unpack_from(">H", data, 24)[0],
        "uids": uids,
    }


def _checksum(packet: bytes) -> int:
    return (RDM_START + sum(packet)) & 0xFFFF


def build_rdm_get(
    dest: bytes, source: bytes, tn: int, pid: int, data: bytes = b""
) -> bytes:
    """An RDM GET (no start code, as ArtRdm carries it), checksum included."""
    return _build_rdm(dest, source, tn, CC_GET, pid, data)


def build_set_start_address(dest: bytes, source: bytes, tn: int, address: int) -> bytes:
    """SET DMX_START_ADDRESS: the only SET Link builds (see the module docstring)."""
    if not 1 <= address <= 512:
        raise ValueError("DMX start address must be 1-512")
    return _build_rdm(dest, source, tn, CC_SET, PID_DMX_START_ADDRESS, struct.pack(">H", address))


def _build_rdm(dest: bytes, source: bytes, tn: int, cc: int, pid: int, data: bytes) -> bytes:
    length = 24 + len(data)  # start code .. end of parameter data
    body = (
        bytes([RDM_SUB_START, length])
        + dest
        + source
        + bytes([tn & 0xFF, 0x01, 0x00])  # TN, port id 1, message count
        + struct.pack(">H", 0)  # root device
        + bytes([cc])
        + struct.pack(">HB", pid, len(data))
        + data
    )
    return body + struct.pack(">H", _checksum(body))


def wrap_artrdm(port_address: int, rdm: bytes) -> bytes:
    return (
        ARTNET_ID
        + struct.pack("<H", OP_RDM)
        + struct.pack(">H", ARTNET_PROTOCOL)
        + bytes([0x01, 0x00])  # RdmVer 1.0, filler
        + bytes(7)  # spare
        + bytes(
            [(port_address >> 8) & 0x7F, 0x00, port_address & 0xFF]
        )  # Net, ArProcess, Address
        + rdm
    )


def parse_artrdm(data: bytes) -> dict | None:
    """The RDM response inside an ArtRdm: ``{source, tn, cc, pid, response, data}``."""
    if len(data) < 24 + 24 or not data.startswith(ARTNET_ID):
        return None
    if struct.unpack_from("<H", data, 8)[0] != OP_RDM:
        return None
    rdm = data[24:]
    if rdm[0] != RDM_SUB_START:
        return None
    length = rdm[1]
    if length < 24 or len(rdm) < length - 1 + 2:
        return None
    body = rdm[: length - 1]
    checksum = struct.unpack_from(">H", rdm, length - 1)[0]
    if checksum != _checksum(body):
        return None
    pdl = body[22]
    return {
        "source": bytes(body[8:14]),
        "tn": body[14],
        "response": body[15],
        "cc": body[19],
        "pid": struct.unpack_from(">H", body, 20)[0],
        "data": bytes(body[23 : 23 + pdl]),
    }


def parse_device_info(data: bytes) -> dict | None:
    if len(data) < 19:
        return None
    (
        _protocol,
        model_id,
        _category,
        _software,
        footprint,
        personality,
        personality_count,
        start_address,
        _subdevices,
        _sensors,
    ) = struct.unpack(">HHHIHBBHHB", data[:19])
    return {
        "model_id": model_id,
        "footprint": footprint,
        "personality": personality,
        "personality_count": personality_count,
        # 0xFFFF: the device takes no DMX address (footprint 0).
        "address": None if start_address == 0xFFFF else start_address,
    }


def _text(data: bytes) -> str:
    return data.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()


class RdmClient:
    """GETs over one Art-Net socket; responses are matched by device UID and transaction number."""

    def __init__(self, endpoint: Endpoint, source_uid: bytes | None = None) -> None:
        self.endpoint = endpoint
        self.source = source_uid or struct.pack(">H", LINK_MANUFACTURER) + os.urandom(4)
        self.tn = 0
        self.pending: dict[tuple[bytes, int], asyncio.Future] = {}
        self.tods: list[tuple[str, dict]] = []

    def feed(self, data: bytes, sender: tuple[str, int]) -> None:
        tod = parse_tod_data(data)
        if tod is not None:
            self.tods.append((sender[0], tod))
            return
        reply = parse_artrdm(data)
        if reply is None or reply["cc"] not in (CC_GET_RESPONSE, CC_SET_RESPONSE):
            return
        future = self.pending.pop((reply["source"], reply["tn"]), None)
        if future is not None and not future.done():
            future.set_result(reply)

    async def get(
        self, node_ip: str, port_address: int, uid: bytes, pid: int, data: bytes = b""
    ) -> dict | None:
        self.tn = (self.tn + 1) & 0xFF
        tn = self.tn
        future = asyncio.get_running_loop().create_future()
        self.pending[(uid, tn)] = future
        packet = wrap_artrdm(
            port_address, build_rdm_get(uid, self.source, tn, pid, data)
        )
        try:
            await self.endpoint.sendto(packet, (node_ip, ARTNET_PORT))
            reply = await asyncio.wait_for(future, GET_TIMEOUT)
        except (TimeoutError, OSError):
            return None
        finally:
            self.pending.pop((uid, tn), None)
        return reply if reply.get("response") == RESPONSE_ACK else None

    async def set_start_address(
        self, node_ip: str, port_address: int, uid: bytes, address: int
    ) -> dict | None:
        """The SET response as it came (ACK, ACK_TIMER or NACK), or None without an answer."""
        self.tn = (self.tn + 1) & 0xFF
        tn = self.tn
        future = asyncio.get_running_loop().create_future()
        self.pending[(uid, tn)] = future
        packet = wrap_artrdm(port_address, build_set_start_address(uid, self.source, tn, address))
        try:
            await self.endpoint.sendto(packet, (node_ip, ARTNET_PORT))
            return await asyncio.wait_for(future, GET_TIMEOUT)
        except (TimeoutError, OSError):
            return None
        finally:
            self.pending.pop((uid, tn), None)


async def _read_device(
    client: RdmClient, node_ip: str, port_address: int, uid: bytes
) -> dict:
    row: dict = {
        "uid": uid_text(uid),
        "node_ip": node_ip,
        "port_address": port_address,
        "manufacturer": "",
        "model": "",
        "label": "",
        "address": None,
        "footprint": None,
        "personality": None,
        "personality_count": None,
        "personality_name": "",
        "device_hours": None,
        "lamp_hours": None,
        "lamp_strikes": None,
        "lamp_state": "",
        "status_messages": [],
        "error": "",
    }
    info = await client.get(node_ip, port_address, uid, PID_DEVICE_INFO)
    parsed = parse_device_info(info["data"]) if info else None
    if parsed is None:
        row["error"] = "no answer"
        return row
    row.update(parsed)
    for pid, key in (
        (PID_MANUFACTURER_LABEL, "manufacturer"),
        (PID_DEVICE_MODEL_DESCRIPTION, "model"),
        (PID_DEVICE_LABEL, "label"),
    ):
        reply = await client.get(node_ip, port_address, uid, pid)
        if reply:
            row[key] = _text(reply["data"])
    if parsed["personality"]:
        reply = await client.get(
            node_ip,
            port_address,
            uid,
            PID_PERSONALITY_DESCRIPTION,
            bytes([parsed["personality"]]),
        )
        # Response: personality (1), footprint (2), description.
        if reply and len(reply["data"]) >= 3:
            row["personality_name"] = _text(reply["data"][3:])
    await _read_health(client, node_ip, port_address, uid, row)
    return row


def parse_supported(data: bytes) -> set[int]:
    return {struct.unpack(">H", data[i : i + 2])[0] for i in range(0, len(data) - 1, 2)}


def _u32(reply: dict | None) -> int | None:
    if reply and len(reply["data"]) >= 4:
        return struct.unpack(">I", reply["data"][:4])[0]
    return None


def parse_status_messages(data: bytes) -> list[tuple[int, int, int, int]]:
    """(type, status id, data 1, data 2) per 9-byte entry (sub-device, type, id, data, data)."""
    out = []
    for i in range(0, len(data) - 8, 9):
        _sub, kind, sid, d1, d2 = struct.unpack(">HBHhh", data[i : i + 9])
        out.append((kind, sid, d1, d2))
    return out


async def _read_health(
    client: RdmClient, node_ip: str, port_address: int, uid: bytes, row: dict
) -> None:
    """Hours, lamp and status messages, each only when the device lists the PID as supported.

    Reading STATUS_MESSAGES takes the queued messages off the device, as with any RDM controller;
    they are not lost to the user, since the report shows them.
    """
    reply = await client.get(node_ip, port_address, uid, PID_SUPPORTED_PARAMETERS)
    if not reply:
        return
    supported = parse_supported(reply["data"])
    if PID_DEVICE_HOURS in supported:
        row["device_hours"] = _u32(await client.get(node_ip, port_address, uid, PID_DEVICE_HOURS))
    if PID_LAMP_HOURS in supported:
        row["lamp_hours"] = _u32(await client.get(node_ip, port_address, uid, PID_LAMP_HOURS))
    if PID_LAMP_STRIKES in supported:
        row["lamp_strikes"] = _u32(
            await client.get(node_ip, port_address, uid, PID_LAMP_STRIKES)
        )
    if PID_LAMP_STATE in supported:
        reply = await client.get(node_ip, port_address, uid, PID_LAMP_STATE)
        if reply and reply["data"]:
            row["lamp_state"] = LAMP_STATES.get(reply["data"][0], f"state {reply['data'][0]}")
    if PID_STATUS_MESSAGES in supported:
        reply = await client.get(
            node_ip, port_address, uid, PID_STATUS_MESSAGES, bytes([STATUS_ADVISORY])
        )
        for kind, sid, d1, d2 in parse_status_messages(reply["data"]) if reply else []:
            text = STATUS_IDS.get(sid, "")
            if not text and PID_STATUS_ID_DESCRIPTION in supported:
                described = await client.get(
                    node_ip, port_address, uid, PID_STATUS_ID_DESCRIPTION, struct.pack(">H", sid)
                )
                text = _text(described["data"]) if described else ""
            row["status_messages"].append(
                {
                    "type": STATUS_TYPES.get(kind, f"type {kind}"),
                    "id": sid,
                    "text": text or f"status 0x{sid:04X}",
                    "data": [d1, d2],
                }
            )


async def read(
    port_addresses: Iterable[int],
    *,
    artnet_factory: Callable[[], Endpoint] | None = None,
    interfaces: Callable[[], list[str]] | None = None,
    tod_wait: float = TOD_WAIT_SECONDS,
    on_progress: Callable[[dict], Awaitable[None]] | None = None,
) -> dict:
    """Ask the nodes for their devices and read each one; never raises."""
    wanted = sorted({int(a) for a in port_addresses if 0 <= int(a) <= 0x7FFF})
    result: dict = {"devices": [], "ports": [], "warnings": [], "error": ""}
    if not wanted:
        return result
    try:
        endpoint = (artnet_factory or open_artnet)()
    except OSError as exc:
        result["error"] = (
            f"Art-Net (UDP {ARTNET_PORT}) could not be opened on this computer: {exc}"
        )
        return result
    client = RdmClient(endpoint)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + MAX_SECONDS

    async def receive() -> None:
        while True:
            try:
                data, sender = await endpoint.recvfrom()
            except OSError:
                return
            try:
                client.feed(data, sender)
            except Exception:
                logger.debug("unreadable RDM packet from %s", sender, exc_info=True)

    receiver = asyncio.create_task(receive())
    try:
        for target in _broadcasts((interfaces or local_ipv4)()):
            for packet in build_tod_request(wanted):
                try:
                    await endpoint.sendto(packet, (target, ARTNET_PORT))
                except OSError as exc:
                    logger.debug("ArtTodRequest to %s failed: %s", target, exc)
        await asyncio.sleep(tod_wait)

        # A node may send its table in several ArtTodData blocks; merge per (node, port).
        ports: dict[tuple[str, int], set[bytes]] = {}
        for node_ip, tod in client.tods:
            if tod["port_address"] in wanted:
                ports.setdefault((node_ip, tod["port_address"]), set()).update(
                    tod["uids"]
                )
        result["ports"] = [
            {"node_ip": ip, "port_address": pa, "devices": len(uids)}
            for (ip, pa), uids in sorted(ports.items())
        ]
        jobs = [
            (ip, pa, uid) for (ip, pa), uids in ports.items() for uid in sorted(uids)
        ]
        if len(jobs) > MAX_DEVICES:
            result["warnings"].append(
                f"Only the first {MAX_DEVICES} RDM devices were read"
            )
            jobs = jobs[:MAX_DEVICES]
        done = 0
        total = len(jobs)

        async def port_worker(items: list[tuple[str, int, bytes]]) -> list[dict]:
            nonlocal done
            rows = []
            for ip, pa, uid in items:
                if loop.time() > deadline:
                    rows.append(
                        {
                            "uid": uid_text(uid),
                            "node_ip": ip,
                            "port_address": pa,
                            "error": "not read (time limit)",
                        }
                    )
                    continue
                rows.append(await _read_device(client, ip, pa, uid))
                done += 1
                if on_progress is not None:
                    try:
                        await on_progress({"read": done, "total": total})
                    except Exception:
                        logger.debug("RDM progress failed", exc_info=True)
            return rows

        by_port: dict[tuple[str, int], list] = {}
        for job in jobs:
            by_port.setdefault((job[0], job[1]), []).append(job)
        rows = await asyncio.gather(*(port_worker(items) for items in by_port.values()))
        result["devices"] = sorted(
            (row for chunk in rows for row in chunk),
            key=lambda r: (r["port_address"], r.get("address") or 0, r["uid"]),
        )
    finally:
        receiver.cancel()
        try:
            endpoint.close()
        except Exception:
            logger.debug("closing the RDM socket failed", exc_info=True)
    return result


def parse_uid(text: str) -> bytes | None:
    """'7a70:00010203' (as ``uid_text`` writes it) back to 6 bytes."""
    digits = str(text or "").replace(":", "").strip()
    if len(digits) != 12:
        return None
    try:
        return bytes.fromhex(digits)
    except ValueError:
        return None


async def set_address(
    port_address: int,
    uid_str: str,
    address: int,
    *,
    artnet_factory: Callable[[], Endpoint] | None = None,
    interfaces: Callable[[], list[str]] | None = None,
    tod_wait: float = TOD_WAIT_SECONDS,
    settle: float = 0.3,
) -> dict:
    """SET one device's DMX start address, then read DEVICE_INFO back; never raises.

    ``ok`` is true only when the read-back start address equals ``address``: an ACK alone is not
    trusted, because some fixtures ACK and then clamp or ignore the value.
    """
    result: dict = {
        "uid": uid_str,
        "port_address": port_address,
        "requested": address,
        "ok": False,
        "previous": None,
        "address": None,
        "footprint": None,
        "node_ip": "",
        "error": "",
    }
    uid = parse_uid(uid_str)
    if uid is None:
        result["error"] = "not an RDM UID"
        return result
    if not 0 <= port_address <= 0x7FFF or not 1 <= address <= 512:
        result["error"] = "address out of range"
        return result
    try:
        endpoint = (artnet_factory or open_artnet)()
    except OSError as exc:
        result["error"] = f"Art-Net (UDP {ARTNET_PORT}) could not be opened on this computer: {exc}"
        return result
    client = RdmClient(endpoint)

    async def receive() -> None:
        while True:
            try:
                data, sender = await endpoint.recvfrom()
            except OSError:
                return
            try:
                client.feed(data, sender)
            except Exception:
                logger.debug("unreadable RDM packet from %s", sender, exc_info=True)

    receiver = asyncio.create_task(receive())
    try:
        for target in _broadcasts((interfaces or local_ipv4)()):
            for packet in build_tod_request([port_address]):
                try:
                    await endpoint.sendto(packet, (target, ARTNET_PORT))
                except OSError as exc:
                    logger.debug("ArtTodRequest to %s failed: %s", target, exc)
        await asyncio.sleep(tod_wait)
        nodes = sorted(
            {ip for ip, tod in client.tods if tod["port_address"] == port_address and uid in tod["uids"]}
        )
        if not nodes:
            result["error"] = "no node lists this device on that universe now"
            return result
        if len(nodes) > 1:
            # Two nodes outputting the same universe both list it; a SET through either reaches
            # it, but the answer is only unambiguous through one. Refuse rather than pick.
            result["error"] = "more than one node lists this device; set it on the fixture"
            return result
        node_ip = nodes[0]
        result["node_ip"] = node_ip

        before = await client.get(node_ip, port_address, uid, PID_DEVICE_INFO)
        info = parse_device_info(before["data"]) if before else None
        if info is None:
            result["error"] = "the device did not answer"
            return result
        result["previous"] = info["address"]
        if info["footprint"] == 0 or info["address"] is None:
            result["error"] = "the device takes no DMX address"
            return result

        reply = await client.set_start_address(node_ip, port_address, uid, address)
        if reply is None:
            result["error"] = "the device did not answer the change"
            return result
        if reply["response"] == RESPONSE_NACK:
            reason = struct.unpack(">H", reply["data"][:2])[0] if len(reply["data"]) >= 2 else -1
            result["error"] = f"the device refused: {NACK_REASONS.get(reason, f'reason {reason}')}"
            return result
        if reply["response"] == RESPONSE_ACK_TIMER and len(reply["data"]) >= 2:
            # Estimated wait in tenths of a second; capped so a bad value can't hold the task.
            await asyncio.sleep(min(struct.unpack(">H", reply["data"][:2])[0] / 10, 5.0))
        else:
            await asyncio.sleep(settle)

        after = await client.get(node_ip, port_address, uid, PID_DEVICE_INFO)
        info = parse_device_info(after["data"]) if after else None
        if info is None:
            result["error"] = "the change was sent but the device did not answer the read-back"
            return result
        result["address"] = info["address"]
        result["footprint"] = info["footprint"]
        result["ok"] = info["address"] == address
        if not result["ok"]:
            result["error"] = "the device reports another address after the change"
    finally:
        receiver.cancel()
        try:
            endpoint.close()
        except Exception:
            logger.debug("closing the RDM socket failed", exc_info=True)
    return result
