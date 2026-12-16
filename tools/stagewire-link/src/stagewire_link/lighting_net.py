"""Read-only lighting network check: Art-Net nodes and the DMX heard on each universe.

What a scan does, for a few seconds and never more:

* sends one ArtPoll (UDP 6454, broadcast) and collects every ArtPollReply, so the operator sees the
  Art-Net nodes on the network with their names and the universes each output port is set to;
* listens to Art-Net DMX (ArtDmx, UDP 6454) and to sACN / E1.31 (UDP 5568, multicast; it joins the
  groups of the universes Stagewire asks about plus the E1.31 universe-discovery group) and records,
  per universe, who sends it, how fast, at which sACN priority, how many slots, and which slots
  carried a level above zero while it listened.

Nothing is ever sent except the single ArtPoll, which every Art-Net node is required to answer and
which every console already sends every few seconds. Link never outputs DMX here, so a scan cannot
change what any fixture does.

The numbers are reported RAW (Art-Net port-address 0-32767, sACN universe 1-63999). Mapping them to
Stagewire's universe numbers is the API's job, because the Art-Net "universe 0 is universe 1" choice
is a per-job convention, not something the wire says.

What a laptop cannot hear, and the API must therefore never call an error: Art-Net DMX that a console
UNICASTS to its nodes (only broadcast ArtDmx reaches this laptop), and sACN on a universe whose group
we did not join. The result says what was listened to, so the UI can say "not heard here" instead of
"no data".

Parsing is split from the sockets (``Collector.feed``) so the tests feed crafted packets without a
network, and ``scan`` takes endpoint factories for the same reason (see tests/test_lighting_net.py).
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import struct
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol

logger = logging.getLogger(__name__)

ARTNET_PORT = 6454
SACN_PORT = 5568
ARTNET_ID = b"Art-Net\x00"
ARTNET_PROTOCOL = 14
OP_POLL = 0x2000
OP_POLL_REPLY = 0x2100
OP_DMX = 0x5000

ACN_ID = b"ASC-E1.17\x00\x00\x00"
VECTOR_ROOT_DATA = 0x00000004
VECTOR_ROOT_EXTENDED = 0x00000008
VECTOR_FRAMING_DATA = 0x00000002
VECTOR_EXTENDED_DISCOVERY = 0x00000002
VECTOR_DISCOVERY_LIST = 0x00000001
SACN_DISCOVERY_UNIVERSE = 64214

# A scan is short on purpose: it is a check, not a monitor. The API asks for 3 s by default.
MIN_SECONDS = 1.0
MAX_SECONDS = 10.0
# sACN universes Link joins at most (each is a multicast group; switches with IGMP snooping keep a
# table per port, and a check of a big rig does not need more than this at once).
MAX_SACN_JOINS = 64


def sacn_group(universe: int) -> str:
    """The E1.31 multicast address of a universe: 239.255.<hi>.<lo>."""
    return f"239.255.{(universe >> 8) & 0xFF}.{universe & 0xFF}"


def build_artpoll() -> bytes:
    """An ArtPoll asking every node for one ArtPollReply (no 'reply on change', no diagnostics)."""
    return (
        ARTNET_ID
        + struct.pack("<H", OP_POLL)
        + struct.pack(">H", ARTNET_PROTOCOL)
        + b"\x00\x00"
    )


def _cstr(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("latin-1", errors="replace").strip()


def parse_artnet(data: bytes) -> tuple[int, bytes] | None:
    """(opcode, packet) for an Art-Net packet, None for anything else."""
    if len(data) < 10 or not data.startswith(ARTNET_ID):
        return None
    return struct.unpack_from("<H", data, 8)[0], data


def parse_poll_reply(data: bytes, sender_ip: str) -> dict | None:
    """One ArtPollReply as ``{ip, short_name, long_name, bind_index, ports: [...]}``.

    A node with more than four ports sends one reply per group of four (``bind_index`` 1, 2, ...),
    all from the same IP, so the caller merges replies by IP. Each port says whether it can OUTPUT
    DMX (port type bit 7, the direction a node feeds fixtures) or INPUT it, the 15-bit port-address
    it is set to (Net << 8 | Sub-Net << 4 | switch), and whether the output is transmitting now
    (GoodOutputA bit 7).
    """
    if len(data) < 207:
        return None
    ip = ".".join(str(b) for b in data[10:14])
    if ip == "0.0.0.0":
        ip = sender_ip
    net = data[18] & 0x7F
    sub = data[19] & 0x0F
    count = min(4, struct.unpack_from(">H", data, 172)[0])
    ports = []
    for i in range(count):
        port_type = data[174 + i]
        good_out = data[182 + i]
        can_out = bool(port_type & 0x80)
        can_in = bool(port_type & 0x40)
        if not (can_out or can_in):
            continue
        ports.append(
            {
                "index": i + 1,
                "output": can_out,
                "input": can_in,
                "out_address": (net << 8) | (sub << 4) | (data[190 + i] & 0x0F)
                if can_out
                else None,
                "in_address": (net << 8) | (sub << 4) | (data[186 + i] & 0x0F)
                if can_in
                else None,
                "transmitting": bool(good_out & 0x80) if can_out else False,
                "sacn_output": bool(good_out & 0x01) if can_out else False,
            }
        )
    bind_index = data[211] if len(data) > 211 else 0
    mac = ":".join(f"{b:02x}" for b in data[201:207])
    return {
        "ip": ip,
        "short_name": _cstr(data[26:44]),
        "long_name": _cstr(data[44:108]),
        "bind_index": bind_index,
        "mac": "" if mac == "00:00:00:00:00:00" else mac,
        "ports": ports,
    }


def parse_artdmx(data: bytes) -> tuple[int, bytes] | None:
    """(port_address, slot data) of an ArtDmx packet."""
    if len(data) < 18:
        return None
    address = ((data[15] & 0x7F) << 8) | data[14]
    length = struct.unpack_from(">H", data, 16)[0]
    return address, data[18 : 18 + min(length, 512)]


def parse_sacn(data: bytes) -> dict | None:
    """An E1.31 data packet or universe-discovery packet, None for anything else.

    Data: ``{kind: "data", cid, name, priority, universe, start_code, slots, preview, terminated}``.
    Discovery: ``{kind: "discovery", cid, name, universes: [...]}``.
    """
    if len(data) < 38 or data[4:16] != ACN_ID:
        return None
    vector = struct.unpack_from(">I", data, 18)[0]
    cid = data[22:38].hex()
    if vector == VECTOR_ROOT_DATA:
        if (
            len(data) < 126
            or struct.unpack_from(">I", data, 40)[0] != VECTOR_FRAMING_DATA
        ):
            return None
        options = data[112]
        count = struct.unpack_from(">H", data, 123)[0]
        return {
            "kind": "data",
            "cid": cid,
            "name": _cstr(data[44:108]),
            "priority": data[108],
            "universe": struct.unpack_from(">H", data, 113)[0],
            "start_code": data[125],
            "slots": data[126 : 126 + max(0, min(count - 1, 512))],
            "preview": bool(options & 0x80),
            "terminated": bool(options & 0x40),
        }
    if vector == VECTOR_ROOT_EXTENDED:
        if (
            len(data) < 120
            or struct.unpack_from(">I", data, 40)[0] != VECTOR_EXTENDED_DISCOVERY
        ):
            return None
        if struct.unpack_from(">I", data, 114)[0] != VECTOR_DISCOVERY_LIST:
            return None
        body = data[120:]
        universes = [
            struct.unpack_from(">H", body, i)[0] for i in range(0, len(body) - 1, 2)
        ]
        return {
            "kind": "discovery",
            "cid": cid,
            "name": _cstr(data[44:108]),
            "universes": universes,
        }
    return None


def _ranges(levels: bytearray, slots: int) -> list[list[int]]:
    """1-based [first, last] runs of slots whose level went above zero."""
    runs: list[list[int]] = []
    start = None
    for i in range(slots):
        if levels[i]:
            if start is None:
                start = i
        elif start is not None:
            runs.append([start + 1, i])
            start = None
    if start is not None:
        runs.append([start + 1, slots])
    return runs


@dataclass
class _Universe:
    levels: bytearray = field(default_factory=lambda: bytearray(512))
    slots: int = 0
    sources: dict[tuple, dict] = field(default_factory=dict)


class Collector:
    """Everything heard during one scan, fed one packet at a time."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.artnet: dict[int, _Universe] = {}
        self.sacn: dict[int, _Universe] = {}
        self.sacn_announced: dict[str, dict] = {}
        self.own_ips: set[str] = set()

    def feed(self, data: bytes, sender: tuple[str, int]) -> None:
        ip = sender[0]
        art = parse_artnet(data)
        if art is not None:
            opcode, packet = art
            if opcode == OP_POLL_REPLY:
                self._node(parse_poll_reply(packet, ip))
            elif opcode == OP_DMX and ip not in self.own_ips:
                parsed = parse_artdmx(packet)
                if parsed is not None:
                    self._dmx(
                        self.artnet, parsed[0], parsed[1], ("artnet", ip), ip, "", None
                    )
            return
        acn = parse_sacn(data)
        if acn is None:
            return
        if acn["kind"] == "discovery":
            entry = self.sacn_announced.setdefault(
                acn["cid"],
                {"cid": acn["cid"], "ip": ip, "name": acn["name"], "universes": []},
            )
            entry["universes"] = sorted(set(entry["universes"]) | set(acn["universes"]))
            return
        # 0x00 is DMX levels. 0xDD (per-address priority) and other start codes are not levels.
        if acn["terminated"] or acn["start_code"] != 0:
            return
        self._dmx(
            self.sacn,
            acn["universe"],
            acn["slots"],
            ("sacn", acn["cid"]),
            ip,
            acn["name"],
            acn["priority"],
            preview=acn["preview"],
        )

    def _node(self, reply: dict | None) -> None:
        if reply is None:
            return
        node = self.nodes.setdefault(
            reply["ip"],
            {
                "ip": reply["ip"],
                "short_name": "",
                "long_name": "",
                "mac": "",
                "ports": [],
            },
        )
        for key in ("short_name", "long_name", "mac"):
            node[key] = node[key] or reply[key]
        # Number ports across bind indexes so a 8-port node reads as ports 1-8, not 1-4 twice.
        offset = max(0, (reply["bind_index"] or 1) - 1) * 4
        known = {p["index"] for p in node["ports"]}
        for port in reply["ports"]:
            port = {**port, "index": port["index"] + offset}
            if port["index"] not in known:
                node["ports"].append(port)
        node["ports"].sort(key=lambda p: p["index"])

    @staticmethod
    def _dmx(
        table: dict[int, _Universe],
        universe: int,
        slots: bytes,
        key: tuple,
        ip: str,
        name: str,
        priority: int | None,
        preview: bool = False,
    ) -> None:
        entry = table.setdefault(universe, _Universe())
        entry.slots = max(entry.slots, len(slots))
        if not preview:
            levels = entry.levels
            for i, value in enumerate(slots):
                levels[i] = max(levels[i], value)
        source = entry.sources.setdefault(
            key,
            {
                "ip": ip,
                "name": name,
                "priority": priority,
                "packets": 0,
                "preview": preview,
            },
        )
        source["packets"] += 1
        source["preview"] = source["preview"] and preview
        if priority is not None:
            source["priority"] = max(source["priority"] or 0, priority)

    def result(self, seconds: float) -> dict:
        def universes(table: dict[int, _Universe], key: str) -> list[dict]:
            rows = []
            for number in sorted(table):
                entry = table[number]
                sources = [
                    {
                        "ip": s["ip"],
                        "name": s["name"],
                        "priority": s["priority"],
                        "fps": round(s["packets"] / seconds, 1) if seconds else 0,
                        "preview": s["preview"],
                    }
                    for s in entry.sources.values()
                ]
                sources.sort(key=lambda s: (-(s["priority"] or 0), s["ip"]))
                rows.append(
                    {
                        key: number,
                        "slots": entry.slots,
                        "active": _ranges(entry.levels, entry.slots),
                        "sources": sources,
                    }
                )
            return rows

        return {
            "nodes": [self.nodes[ip] for ip in sorted(self.nodes, key=_ip_key)],
            "artnet": universes(self.artnet, "port_address"),
            "sacn": universes(self.sacn, "universe"),
            "sacn_sources": sorted(
                self.sacn_announced.values(), key=lambda s: _ip_key(s["ip"])
            ),
        }


def _ip_key(ip: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in ip.split("."))
    except ValueError:
        return (999,)


class Endpoint(Protocol):
    async def recvfrom(self) -> tuple[bytes, tuple[str, int]]: ...

    async def sendto(self, data: bytes, address: tuple[str, int]) -> None: ...

    def close(self) -> None: ...


class _SocketEndpoint:
    """A non-blocking UDP socket read through the running loop."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.loop = asyncio.get_running_loop()

    async def recvfrom(self) -> tuple[bytes, tuple[str, int]]:
        return await self.loop.sock_recvfrom(self.sock, 2048)

    async def sendto(self, data: bytes, address: tuple[str, int]) -> None:
        await self.loop.sock_sendto(self.sock, data, address)

    def close(self) -> None:
        self.sock.close()


def local_ipv4() -> list[str]:
    """This computer's IPv4 addresses (not loopback), best effort and without sending anything."""
    found: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            # connect() on UDP only picks the route; nothing is transmitted.
            probe.connect(("8.8.8.8", 80))
            found.add(probe.getsockname()[0])
    except OSError:
        pass
    out = []
    for ip in found:
        try:
            address = ipaddress.IPv4Address(ip)
        except ValueError:
            continue
        if not (address.is_loopback or address.is_unspecified):
            out.append(ip)
    return sorted(out, key=_ip_key)


def _shared_udp(port: int) -> socket.socket:
    """A UDP socket on ``port`` that shares the port with console software on the same laptop."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    sock.setblocking(False)
    try:
        sock.bind(("", port))
    except OSError:
        sock.close()
        raise
    return sock


def open_artnet() -> Endpoint:
    sock = _shared_udp(ARTNET_PORT)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    return _SocketEndpoint(sock)


def open_sacn(universes: Iterable[int], interfaces: Iterable[str]) -> Endpoint:
    """Bind 5568 and join each universe's group (and the discovery group) on every interface."""
    sock = _shared_udp(SACN_PORT)
    groups = [sacn_group(u) for u in universes] + [sacn_group(SACN_DISCOVERY_UNIVERSE)]
    targets = list(interfaces) or ["0.0.0.0"]
    for group in groups:
        for interface in targets:
            try:
                sock.setsockopt(
                    socket.IPPROTO_IP,
                    socket.IP_ADD_MEMBERSHIP,
                    socket.inet_aton(group) + socket.inet_aton(interface),
                )
            except OSError:
                # Already joined through another interface, or this one has no multicast route.
                continue
    return _SocketEndpoint(sock)


def _broadcasts(ips: Iterable[str]) -> list[str]:
    targets = {"255.255.255.255"}
    for ip in ips:
        targets.add(
            str(ipaddress.IPv4Network(f"{ip}/24", strict=False).broadcast_address)
        )
    return sorted(targets)


async def scan(
    universes: Iterable[int],
    seconds: float = 3.0,
    *,
    artnet_factory: Callable[[], Endpoint] | None = None,
    sacn_factory: Callable[[list[int], list[str]], Endpoint] | None = None,
    interfaces: Callable[[], list[str]] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> dict:
    """Listen for ``seconds`` and return what was heard; never raises.

    ``universes`` are the sACN universes to join (Stagewire's planned universes). The result echoes
    ``listened`` (seconds, the joined sACN universes, whether Art-Net and sACN could be opened) and
    carries ``warnings`` for what could not be listened to, so the API can tell "silent" from "not
    listened to".
    """
    seconds = max(MIN_SECONDS, min(MAX_SECONDS, float(seconds or 3.0)))
    wanted = sorted({int(u) for u in universes if 1 <= int(u) <= 63999})[
        :MAX_SACN_JOINS
    ]
    ips = (interfaces or local_ipv4)()
    collector = Collector()
    collector.own_ips = set(ips)
    warnings: list[str] = []
    endpoints: list[Endpoint] = []
    artnet: Endpoint | None = None
    sacn: Endpoint | None = None
    try:
        artnet = (artnet_factory or open_artnet)()
        endpoints.append(artnet)
    except OSError as exc:
        warnings.append(
            f"Art-Net (UDP {ARTNET_PORT}) could not be opened on this computer: {exc}"
        )
    try:
        sacn = (sacn_factory or open_sacn)(wanted, ips)
        endpoints.append(sacn)
    except OSError as exc:
        warnings.append(
            f"sACN (UDP {SACN_PORT}) could not be opened on this computer: {exc}"
        )

    if artnet is not None:
        poll = build_artpoll()
        for target in _broadcasts(ips):
            try:
                await artnet.sendto(poll, (target, ARTNET_PORT))
            except OSError as exc:
                logger.debug("ArtPoll to %s failed: %s", target, exc)

    deadline = clock() + seconds

    async def listen(endpoint: Endpoint) -> None:
        while True:
            remaining = deadline - clock()
            if remaining <= 0:
                return
            try:
                data, sender = await asyncio.wait_for(endpoint.recvfrom(), remaining)
            except TimeoutError:
                return
            except OSError as exc:
                logger.debug("lighting scan receive failed: %s", exc)
                return
            try:
                collector.feed(data, sender)
            except Exception:
                logger.debug(
                    "unreadable lighting packet from %s", sender, exc_info=True
                )

    try:
        await asyncio.gather(*(listen(e) for e in endpoints))
    finally:
        for endpoint in endpoints:
            try:
                endpoint.close()
            except Exception:
                logger.debug("closing a lighting scan socket failed", exc_info=True)

    result = collector.result(seconds)
    result["listened"] = {
        "seconds": seconds,
        "artnet": artnet is not None,
        "sacn": sacn is not None,
        "sacn_universes": wanted if sacn is not None else [],
        "interfaces": ips,
    }
    result["warnings"] = warnings
    return result


ScanFn = Callable[..., Awaitable[dict[str, Any]]]
