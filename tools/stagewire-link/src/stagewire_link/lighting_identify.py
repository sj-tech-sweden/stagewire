"""Identify a fixture by flashing it (protocol 37, ``lighting.identify``).

While an editor has identify running, Link sends sACN (E1.31) on the fixture's universe at a
priority above the console's (``PRIORITY``). Receivers that follow E1.31 take the highest-priority
source for the whole universe, so Link does not send zeros for everything else: it listens to what
the console sends on that universe (sACN, or Art-Net on the matching port-address) and repeats it,
changing only the identify channels of the one fixture. Those channels flash between the levels the
editor set for the fixture's mode and zero (``FLASH_SECONDS`` each).

Stopping sends E1.31 "stream terminated" packets, so receivers drop Link at once and go back to the
console instead of waiting for the 2.5 s source timeout. Link stops by itself when the time the
editor chose runs out, when it loses its connection to Stagewire (the task is cancelled), and when a
new identify replaces this one.

The limit: a node fed by Art-Net only has no priority to compare. Whether it then follows Link's
sACN depends on the node's merge settings; Stagewire says so when the console sends Art-Net.

Only the channels Stagewire sends (the mode's identify channels) are ever changed from what the
console sends; nothing is guessed about the fixture's layout.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import struct
import time
import uuid
from collections.abc import Awaitable, Callable

from .lighting_net import (
    ACN_ID,
    ARTNET_PORT,
    SACN_PORT,
    Endpoint,
    local_ipv4,
    open_artnet,
    open_sacn,
    parse_artdmx,
    parse_artnet,
    parse_sacn,
    sacn_group,
)

logger = logging.getLogger(__name__)

# E1.31 priorities run 0-200, consoles default to 100. 200 wins over any console that has not
# been set to the maximum too.
PRIORITY = 200
SOURCE_NAME = "Stagewire Link identify"
FRAME_SECONDS = 1 / 25
FLASH_SECONDS = 0.5
MAX_MINUTES = 30
TERMINATE_PACKETS = 3
_OPTION_TERMINATED = 0x40


def build_sacn(
    cid: bytes, universe: int, sequence: int, slots: bytes, *, terminated: bool = False
) -> bytes:
    """One E1.31 data packet (start code 0, 512 slots) from ``cid`` at ``PRIORITY``."""
    slots = bytes(slots[:512]).ljust(512, b"\x00")
    dmp_length = 10 + 1 + len(slots)
    framing_length = 77 + dmp_length
    root_length = 22 + framing_length
    root = (
        struct.pack(">HH", 0x0010, 0x0000)
        + ACN_ID
        + struct.pack(">H", 0x7000 | root_length)
        + struct.pack(">I", 0x00000004)
        + cid
    )
    name = SOURCE_NAME.encode()[:63].ljust(64, b"\x00")
    framing = (
        struct.pack(">H", 0x7000 | framing_length)
        + struct.pack(">I", 0x00000002)
        + name
        + bytes([PRIORITY])
        + struct.pack(">H", 0)  # sync address: none
        + bytes([sequence & 0xFF, _OPTION_TERMINATED if terminated else 0])
        + struct.pack(">H", universe)
    )
    dmp = (
        struct.pack(">H", 0x7000 | dmp_length)
        + bytes([0x02, 0xA1])
        + struct.pack(">HHH", 0x0000, 0x0001, 1 + len(slots))
        + b"\x00"
        + slots
    )
    return root + framing + dmp


def apply_levels(base: bytes, address: int, levels: list[dict], on: bool) -> bytes:
    """The console's frame with only the identify channels set (``value`` when on, else 0)."""
    frame = bytearray(bytes(base[:512]).ljust(512, b"\x00"))
    for level in levels:
        slot = address + int(level["offset"]) - 2  # address and offset are both 1-based
        if 0 <= slot < 512:
            frame[slot] = int(level["value"]) if on else 0
    return bytes(frame)


class _Sender:
    """sACN out of every local IPv4 interface (the lighting network is often not the default
    route), as multicast to the universe's group."""

    def __init__(self, interfaces: list[str]) -> None:
        self.socks: list[socket.socket] = []
        for ip in interfaces or ["0.0.0.0"]:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 8)
            try:
                if ip != "0.0.0.0":
                    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
            except OSError:
                sock.close()
                continue
            sock.setblocking(False)
            self.socks.append(sock)

    async def send(self, packet: bytes, universe: int) -> None:
        loop = asyncio.get_running_loop()
        for sock in self.socks:
            try:
                await loop.sock_sendto(sock, packet, (sacn_group(universe), SACN_PORT))
            except OSError as exc:
                logger.debug("identify sACN send failed: %s", exc)

    def close(self) -> None:
        for sock in self.socks:
            sock.close()


class Mirror:
    """The latest frame the console sends on one universe, so Link can repeat it.

    sACN wins over Art-Net (it carries a priority); among sACN sources the highest priority, and
    Link's own packets (its CID) are ignored. ``source`` says what is being repeated.
    """

    def __init__(self, universe: int, port_address: int | None, own_cid: bytes) -> None:
        self.universe = universe
        self.port_address = port_address
        self.own = own_cid.hex()
        self.frame = bytes(512)
        self.source = ""
        self._sacn_priority = -1
        self._sacn_seen = 0.0

    def feed(self, data: bytes, now: float) -> None:
        sacn = parse_sacn(data)
        if sacn is not None:
            if (
                sacn["kind"] != "data"
                or sacn["cid"] == self.own
                or sacn["universe"] != self.universe
                or sacn["start_code"] != 0
                or sacn["preview"]
                or sacn["terminated"]
            ):
                return
            stale = now - self._sacn_seen > 2.5
            if sacn["priority"] >= self._sacn_priority or stale:
                self._sacn_priority = sacn["priority"]
                self._sacn_seen = now
                self.frame = bytes(sacn["slots"])
                self.source = "sacn"
            return
        if self.port_address is None:
            return
        artnet = parse_artnet(data)
        if artnet is None or artnet[0] != 0x5000:
            return
        dmx = parse_artdmx(data)
        if dmx is None or dmx[0] != self.port_address:
            return
        if self.source == "sacn" and now - self._sacn_seen <= 2.5:
            return
        self.frame = bytes(dmx[1])
        self.source = "artnet"


class Identify:
    """One identify run; ``start`` replaces the target, ``run`` drives the output until stopped."""

    def __init__(
        self,
        *,
        sender_factory: Callable[[list[str]], _Sender] | None = None,
        listen_factory: Callable[[int, list[str]], list[Endpoint]] | None = None,
        interfaces: Callable[[], list[str]] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.cid = uuid.uuid4().bytes
        self._sender_factory = sender_factory or _Sender
        self._listen_factory = listen_factory or _listen
        self._interfaces = interfaces or local_ipv4
        self._clock = clock
        self.target: dict | None = None

    async def run(
        self, target: dict, on_status: Callable[[dict], Awaitable[None]] | None = None
    ) -> None:
        """Flash ``target`` until ``until`` (epoch seconds) or until cancelled; never raises."""
        universe = int(target["universe"])
        interfaces = self._interfaces()
        mirror = Mirror(universe, target.get("artnet_port_address"), self.cid)
        try:
            sender = self._sender_factory(interfaces)
        except OSError as exc:
            if on_status:
                await on_status({"active": False, "error": f"sACN could not be sent: {exc}"})
            return
        listeners: list[Endpoint] = []
        try:
            listeners = self._listen_factory(universe, interfaces)
        except OSError as exc:
            # Still identify, but without the console's frame the rest of the universe is dark.
            logger.info("identify cannot listen to the console: %s", exc)

        async def listen(endpoint: Endpoint) -> None:
            while True:
                try:
                    data, _ = await endpoint.recvfrom()
                except OSError:
                    return
                try:
                    mirror.feed(data, self._clock())
                except Exception:
                    logger.debug("unreadable packet while identifying", exc_info=True)

        tasks = [asyncio.create_task(listen(e)) for e in listeners]
        self.target = target
        sequence = 0
        started = self._clock()
        reported = None
        try:
            # Give the console a moment to be heard first, so the first frames already repeat it.
            await asyncio.sleep(0.2)
            while self._clock() < float(target["until"]):
                on = int((self._clock() - started) / FLASH_SECONDS) % 2 == 0
                frame = apply_levels(mirror.frame, int(target["address"]), target["levels"], on)
                await sender.send(build_sacn(self.cid, universe, sequence, frame), universe)
                sequence += 1
                if on_status and reported != mirror.source:
                    reported = mirror.source
                    await on_status({"active": True, "mirrored": mirror.source, "error": ""})
                await asyncio.sleep(FRAME_SECONDS)
        finally:
            for task in tasks:
                task.cancel()
            frame = mirror.frame
            for _ in range(TERMINATE_PACKETS):
                try:
                    await sender.send(
                        build_sacn(self.cid, universe, sequence, frame, terminated=True), universe
                    )
                except Exception:  # noqa: BLE001 - best effort while stopping
                    break
                sequence += 1
            sender.close()
            for endpoint in listeners:
                try:
                    endpoint.close()
                except Exception:  # noqa: BLE001
                    pass
            self.target = None


def _listen(universe: int, interfaces: list[str]) -> list[Endpoint]:
    endpoints: list[Endpoint] = [open_sacn([universe], interfaces)]
    try:
        endpoints.append(open_artnet())
    except OSError as exc:
        logger.info("identify: Art-Net (UDP %s) not available: %s", ARTNET_PORT, exc)
    return endpoints
