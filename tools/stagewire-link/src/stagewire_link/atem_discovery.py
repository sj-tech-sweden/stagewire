"""Read-only, on-demand ATEM switcher discovery for Stagewire Link.

The ATEM control protocol is not publicly documented. Third-party implementations
agree on a 20-byte "client hello" (SYN) packet, and the ATEM software sends its
discovery announcements on UDP 10023 while control traffic uses UDP 9910.
Firmware behaviour varies, so this module deliberately uses two complementary
methods instead of betting on a single undocumented packet format:

1. Send the hello to the limited/interface broadcast on UDP 10023 and collect
   any replies (``source="udp_response"``).
2. As a fallback, send the same hello to every host on the active subnet's
   control port (9910) and collect replies from hosts that look like an ATEM
   (``source="subnet_probe"``).

Both methods share one short-lived, non-blocking UDP socket and one overall
deadline, so discovery is bounded even on a network with no switchers. Nothing
here authenticates, configures or writes to a device; the only outbound data is
the fixed, public hello packet. Parsing is intentionally conservative: an
undecodable reply still yields a device identified by its IP.
"""

import asyncio
import ipaddress
import logging
import re
import socket
from collections.abc import Iterable
from typing import Protocol

logger = logging.getLogger(__name__)

ANNOUNCEMENT_PORT = 10023
CONTROL_PORT = 9910
DEFAULT_TIMEOUT = 4.0

# 12-byte header (0x10 = SYN/hello, 0x0014 = 20-byte packet, zeroed session and
# sequence fields) followed by the 8-byte client hello payload described by
# third-party ATEM protocol docs. No secrets or per-device data are involved.
HELLO_PACKET = bytes.fromhex("1014" + "00" * 10 + "0100000000000000")

# Bounds keep a stray flood of replies or a large subnet from outliving the
# caller's timeout budget.
MAX_RESPONSES = 64
MAX_PROBE_HOSTS = 254
ANNOUNCEMENT_SHARE = 0.55
REPLY_SIZE = 2048

_STRING_RE = re.compile(rb"[ -~]{3,}")
_HOSTNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{1,61}[A-Za-z0-9]$")
_SERIAL_RE = re.compile(
    r"^(?:SN|S/N|SERIAL)\s*[:=]?\s*([A-Za-z0-9-]{5,32})$", re.IGNORECASE
)


class UdpEndpoint(Protocol):
    """The tiny async socket surface discovery needs (also easy to fake in tests)."""

    async def sendto(self, data: bytes, address: tuple[str, int]) -> None: ...

    async def recvfrom(self) -> tuple[bytes, tuple[str, int]]: ...

    def close(self) -> None: ...


class _AsyncUdpEndpoint:
    """Non-blocking datagram socket driven by the running event loop."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        # sock_sendto/sock_recvfrom require the socket to be registered with
        # the loop; calling them from a different loop is a programming error.
        self._loop = asyncio.get_running_loop()

    async def sendto(self, data: bytes, address: tuple[str, int]) -> None:
        await self._loop.sock_sendto(self._sock, data, address)

    async def recvfrom(self) -> tuple[bytes, tuple[str, int]]:
        return await self._loop.sock_recvfrom(self._sock, REPLY_SIZE)

    def close(self) -> None:
        self._sock.close()


def _open_udp_endpoint() -> UdpEndpoint:
    """Open an ephemeral UDP socket that can send limited-broadcast datagrams."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        # Deliberately all interfaces: discovery broadcasts from here and the devices answer to this
        # source port, on whichever network card they share with the laptop. Binding one interface
        # would miss replies on a multi-homed venue laptop (wired + Wi-Fi). The port is ephemeral.
        sock.bind(("0.0.0.0", 0))
        sock.setblocking(False)
    except BaseException:
        sock.close()
        raise
    return _AsyncUdpEndpoint(sock)


def _local_networks(network: str | None) -> list[ipaddress.IPv4Network]:
    """Resolve the subnet(s) to probe. An explicit override wins and is never scanned here."""
    if network:
        try:
            parsed = ipaddress.ip_network(network, strict=False)
        except ValueError:
            logger.warning("ignoring invalid ATEM discovery network %r", network)
            return []
        return [parsed] if isinstance(parsed, ipaddress.IPv4Network) else []

    # The address of the machine itself is enough for a pragmatic /24 guess:
    # ATEM switchers on a small venue LAN almost always share that subnet.
    candidates: set[str] = set()
    try:
        for info in socket.getaddrinfo(
            socket.gethostname(), None, socket.AF_INET, socket.SOCK_DGRAM
        ):
            candidates.add(info[4][0])
    except OSError:
        pass
    # Connecting a UDP socket only selects the default-route interface; it does
    # not transmit anything, so this is safe on an isolated/air-gapped LAN.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            candidates.add(probe.getsockname()[0])
    except OSError:
        pass

    networks: list[ipaddress.IPv4Network] = []
    for candidate in sorted(candidates):
        try:
            address = ipaddress.IPv4Address(candidate)
        except ValueError:
            continue
        if address.is_loopback or address.is_unspecified:
            continue
        networks.append(ipaddress.IPv4Network(f"{address}/24", strict=False))
    return networks


def _broadcast_targets(networks: Iterable[ipaddress.IPv4Network]) -> list[str]:
    """Limited broadcast plus each interface's directed broadcast."""
    targets = {"255.255.255.255"}
    targets.update(str(network.broadcast_address) for network in networks)
    return sorted(targets)


def _probe_hosts(networks: Iterable[ipaddress.IPv4Network]) -> list[str]:
    """Enumerate usable addresses (capped) for the control-port fallback."""
    hosts: list[str] = []
    for network in networks:
        for address in network.hosts():
            hosts.append(str(address))
            if len(hosts) >= MAX_PROBE_HOSTS:
                return hosts
    return hosts


def _looks_like_atem(data: bytes) -> bool:
    """Cheap sanity check: a plausible 12-byte ATEM header with a matching length.

    The flag bits differ between firmware versions, so we do not require an
    exact value -- only a non-zero command word and a length field that fits the
    datagram. A false positive merely produces a discovered IP; false negatives
    would silently hide a switcher.
    """
    if len(data) < 12:
        return False
    word = int.from_bytes(data[:2], "big")
    length = word & 0x07FF
    return word != 0 and 12 <= length <= len(data)


def _parse_fields(data: bytes) -> tuple[str, str, str]:
    """Best-effort extraction of (serial, hostname, model) from printable reply bytes.

    Reply payloads are binary ATEM protocol frames; scanning for printable runs
    avoids depending on command layouts that change with firmware. We only claim
    a hostname/model when the text is unmistakable, and never invent an identity:
    the IP is used when nothing readable is present.
    """
    strings: list[str] = []
    for match in _STRING_RE.finditer(data[12:]):
        text = match.group().decode("ascii", errors="ignore").strip()
        if text and text not in strings:
            strings.append(text)

    serial = hostname = model = ""
    for text in strings:
        if not model and text.lower().startswith("atem") and len(text) <= 64:
            model = text
        if not serial:
            match = _SERIAL_RE.match(text)
            if match:
                serial = match.group(1)
        if (
            not hostname
            and _HOSTNAME_RE.match(text)
            and ("." in text or "-" in text)
            and not text.lower().startswith("atem")
            and not text.isdigit()
        ):
            hostname = text
    return serial, hostname, model


def _device_from_reply(data: bytes, ip: str, source: str) -> dict[str, str] | None:
    """Build one result row; ``identifier`` prefers a stable label over the IP."""
    if not _looks_like_atem(data):
        return None
    serial, hostname, model = _parse_fields(data)
    return {
        "identifier": serial or hostname or ip,
        "ip": ip,
        "hostname": hostname,
        "model": model,
        "source": source,
    }


def _remember(found: dict[str, dict], device: dict) -> None:
    """Dedupe by IP; the first observation wins (announcement before probe)."""
    found.setdefault(device["ip"], device)


async def _announce(
    endpoint: UdpEndpoint,
    targets: Iterable[str],
    deadline: float,
    found: dict[str, dict],
) -> None:
    """Broadcast the hello and collect replies until the announcement deadline."""
    loop = asyncio.get_running_loop()
    for target in targets:
        try:
            await endpoint.sendto(HELLO_PACKET, (target, ANNOUNCEMENT_PORT))
        except OSError as exc:
            logger.debug("ATEM discovery broadcast to %s failed: %s", target, exc)

    while len(found) < MAX_RESPONSES and loop.time() < deadline:
        try:
            data, (ip, _port) = await asyncio.wait_for(
                endpoint.recvfrom(), deadline - loop.time()
            )
        except (TimeoutError, OSError):
            break
        device = _device_from_reply(data, ip, "udp_response")
        if device:
            _remember(found, device)


async def _probe_subnet(
    endpoint: UdpEndpoint,
    hosts: Iterable[str],
    deadline: float,
    found: dict[str, dict],
) -> None:
    """Fallback: hello every subnet host on the control port, collect responders.

    Using one socket and matching replies by source IP keeps this bounded and
    avoids one socket per host. Hosts that do not answer simply age out at the
    shared deadline.
    """
    pending = set(hosts)
    if not pending:
        return
    loop = asyncio.get_running_loop()
    for ip in pending:
        try:
            await endpoint.sendto(HELLO_PACKET, (ip, CONTROL_PORT))
        except OSError as exc:
            logger.debug("ATEM discovery probe to %s failed: %s", ip, exc)

    while pending and loop.time() < deadline:
        try:
            data, (ip, _port) = await asyncio.wait_for(
                endpoint.recvfrom(), deadline - loop.time()
            )
        except (TimeoutError, OSError):
            break
        pending.discard(ip)
        device = _device_from_reply(data, ip, "subnet_probe")
        if device:
            _remember(found, device)


async def discover(
    timeout: float = DEFAULT_TIMEOUT, network: str | None = None
) -> list[dict]:
    """Discover ATEM switchers within ``timeout`` seconds; returns [] if none answer.

    ``network`` (e.g. ``"127.0.0.0/30"``) overrides interface detection so tests
    can constrain the probe set; callers must still mock the UDP endpoint, as no
    unit test should open a real socket. Results are sorted by IP for stability.
    """
    loop = asyncio.get_running_loop()
    budget = max(0.05, float(timeout))
    deadline = loop.time() + budget
    announcement_deadline = min(deadline, loop.time() + budget * ANNOUNCEMENT_SHARE)
    networks = _local_networks(network)

    found: dict[str, dict] = {}
    try:
        endpoint = _open_udp_endpoint()
    except OSError as exc:
        # No broadcast permission (e.g. a locked-down container): still report
        # a clean empty result rather than failing the WebSocket round-trip.
        logger.warning("ATEM discovery could not open a UDP socket: %s", exc)
        return []
    try:
        await _announce(
            endpoint, _broadcast_targets(networks), announcement_deadline, found
        )
        if loop.time() < deadline:
            await _probe_subnet(endpoint, _probe_hosts(networks), deadline, found)
    finally:
        endpoint.close()
    return [found[ip] for ip in sorted(found)]
