"""Shure wireless receiver client (issue #198).

Shure receivers expose an ASCII command protocol on TCP port 2202: a command is
framed as ``< GET 1 CHAN_NAME >`` and the receiver answers ``< REP ... >`` lines.
This module is Link's first persistent TCP client, so every read is bounded by
``timeout`` and every command is serialised behind a lock (a receiver answers
one command at a time; two concurrent writers would interleave replies).

``fit_chan_name`` sanitises names before they are written. It is deliberately a
mirror of :func:`console_names.fit_name`: Mixing Station and Shure receivers
both reject non-ASCII / over-long names, so the performer name a strip shows and
the name a receiver shows must come from the same folding rules. Note that
``CHAN_NAME`` updates the RECEIVER's front-panel display, not the handheld /
bodypack transmitter screen -- ``dynamic_performer`` therefore only really helps
on ShowLink-capable setups; on others the two labels drift (issue #198's
"transmitter vs receiver label drift" note).

Discovery is a short-lived UDP broadcast probe mirroring
:mod:`atem_discovery`: one non-blocking socket, one deadline, tolerant parsing,
and no exceptions escaping to the caller. A broadcast only reaches the network the
laptop's default route sits on, so :func:`sweep_receivers` adds a TCP sweep of
port 2202 over an IP range (the laptop's own /24s, or one the operator typed):
it finds a receiver on a second network card or behind a router, reports its
progress, and also serves as the "check this one IP" probe for a manual add.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
import unicodedata
from collections.abc import Awaitable, Callable
from typing import Protocol, Self

logger = logging.getLogger(__name__)

SHURE_PORT = 2202

# ``CHAN_NAME`` is what the receiver's own display shows (not the bodypack /
# handheld transmitter screen, which keeps its own label), so the limit governs
# the receiver front panel only. Every Shure family in scope has an 8-character
# display; keep prefixes here so a future 12-char model is a one-line change.
MODEL_NAME_LIMITS: dict[str, int] = {
    "ULXD": 8,
    "QLXD": 8,
    "AD": 8,
    "AD4Q": 8,
    "SLXD": 8,
    "SLXD4": 8,
    "default": 8,
}

# NFKD does not decompose these, so fold them explicitly (same set as
# console_names.fit_name) or a Swedish/Norwegian name loses the letter entirely.
_EXTRA = str.maketrans(
    {"ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "ß": "ss", "đ": "d", "ł": "l"}
)

DISCOVERY_PROBE = b"< GET 0 MODEL >"
_MAX_RESPONSES = 64
_REPLY_SIZE = 2048

# A discovery reply is a REP-style line; these are the fields Stagewire records
# in ``attributes.shure.observed``. Unknown / differently-named keys are ignored
# so a reply from newer firmware still yields a usable device row.
_DISCOVERY_FIELDS = {
    "MODEL": "model",
    "FW_VER": "firmware",
    "FIRMWARE": "firmware",
    "RF_BAND": "rf_band",
    "RFBAND": "rf_band",
    "CHANNEL_COUNT": "channel_count",
    "NUM_CHANNELS": "channel_count",
    "CHANNELS": "channel_count",
}


class ShureClientError(Exception):
    """A Shure command failed (connect, timeout, EOF or closed connection)."""


class UdpEndpoint(Protocol):
    """The async datagram surface discovery needs (trivially fakeable)."""

    async def sendto(self, data: bytes, address: tuple[str, int]) -> None: ...

    async def recvfrom(self) -> tuple[bytes, tuple[str, int]]: ...

    def close(self) -> None: ...


def _model_name_limit(model: str | None) -> int:
    """Longest model-prefix match wins (``AD4Q`` over ``AD``); else ``default``."""
    upper = (model or "").upper()
    best_key = ""
    for prefix in MODEL_NAME_LIMITS:
        if (
            prefix != "default"
            and upper.startswith(prefix)
            and len(prefix) > len(best_key)
        ):
            best_key = prefix
    return MODEL_NAME_LIMITS[best_key] if best_key else MODEL_NAME_LIMITS["default"]


def fit_chan_name(name: str, model: str | None = None) -> str:
    """Fold ``name`` to a receiver-safe ``CHAN_NAME``.

    NFKD transliteration (``Björn`` -> ``Bjorn``), then keep only printable
    ASCII (0x20-0x7E) so control characters and braces never corrupt the wire
    frame, collapse runs of whitespace, finally truncate to the model's display
    limit. Returns ``""`` when nothing survives -- callers MUST skip the write
    rather than blank the receiver's label.
    """
    folded = unicodedata.normalize("NFKD", name.translate(_EXTRA))
    ascii_only = "".join(
        ch for ch in folded if 0x20 <= ord(ch) <= 0x7E and not unicodedata.combining(ch)
    )
    collapsed = " ".join(ascii_only.split())
    return collapsed[: _model_name_limit(model)].rstrip()


def _frame_tokens(line: str) -> list[str]:
    """Strip the ``< ... >`` frame and brace wrappers, return split tokens."""
    text = line.strip()
    text = text.removeprefix("<")
    text = text.removesuffix(">")
    return text.replace("{", " ").replace("}", " ").split()


def parse_reply(line: str) -> tuple[int, str, str] | None:
    """Parse ``< REP 1 CHAN_NAME {Vocal} >`` into ``(1, "CHAN_NAME", "Vocal")``.

    Also handles a bare value (``< REP 0 MODEL ULXD4Q >`` -> ``"ULXD4Q"``) and
    lines without angle brackets. Returns ``None`` for anything that is not a
    well-formed REP (e.g. an unsolicited ``SAMPLE`` metering line).
    """
    tokens = _frame_tokens(line)
    if len(tokens) < 3 or tokens[0].upper() != "REP":
        return None
    try:
        channel = int(tokens[1])
    except ValueError:
        return None
    param = tokens[2].upper()
    value = " ".join(tokens[3:]).strip()
    return channel, param, value


def _int_or_none(token: str) -> int | None:
    try:
        return int(token)
    except (TypeError, ValueError):
        return None


def parse_sample(line: str) -> dict | None:
    """Parse a ``< SAMPLE ... >`` metering line, tolerating two encodings.

    Shure firmware emits either keyed (``SAMPLE 1 AUDIO_LVL 42 RF_LVL 88``) or
    positional (``SAMPLE 1 42 88``) samples. Always returns at least
    ``{"channel", "audio_lvl", "rf_lvl"}``; missing levels are ``None``.
    Returns ``None`` for non-SAMPLE lines so a stray REP is never misapplied.
    """
    tokens = _frame_tokens(line)
    if not tokens or tokens[0].upper() != "SAMPLE":
        return None
    rest = tokens[1:]
    result: dict = {"channel": 0, "audio_lvl": None, "rf_lvl": None}
    if rest and _int_or_none(rest[0]) is not None:
        result["channel"] = int(rest[0])
    upper = [token.upper() for token in rest]
    for index, token in enumerate(upper):
        if token in ("AUDIO_LVL", "AUDIO") and index + 1 < len(rest):
            result["audio_lvl"] = _int_or_none(rest[index + 1])
        elif token in ("RF_LVL", "RF") and index + 1 < len(rest):
            result["rf_lvl"] = _int_or_none(rest[index + 1])
    # Positional fallback: <channel> <audio> <rf>.
    numeric = [token for token in rest if _int_or_none(token) is not None]
    if result["audio_lvl"] is None and result["rf_lvl"] is None and len(numeric) >= 3:
        result["audio_lvl"] = int(numeric[1])
        result["rf_lvl"] = int(numeric[2])
    return result


def _frequency_mhz(value: str | None) -> float | None:
    """Shure reports FREQUENCY in kHz on most firmware; convert large values."""
    if value is None:
        return None
    try:
        number = float(value.strip())
    except (TypeError, ValueError):
        return None
    return number / 1000.0 if number > 1000 else number


def _command_frame(text: str) -> bytes:
    """Build one CRLF-terminated command frame without double-wrapping.

    Commands and replies are both newline-terminated lines so either end can
    use ``StreamReader.readline()``; the ``< ... >`` frame marks the payload.
    """
    stripped = text.strip()
    if stripped.startswith("<") and stripped.endswith(">"):
        frame = stripped
    else:
        frame = f"< {stripped} >"
    return (frame + "\r\n").encode("ascii", errors="replace")


class ShureReceiverClient:
    """Async TCP client for one Shure receiver on ``host:port``.

    A single connection is reused for every command in a poll pass. All network
    awaits are wrapped in ``asyncio.wait_for(self.timeout, ...)`` so a silent or
    half-open receiver can never hang the poll loop. Use as an async context
    manager; ``close()`` is idempotent.
    """

    def __init__(self, host: str, port: int = SHURE_PORT, timeout: float = 2.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()

    async def __aenter__(self) -> Self:
        await self.connect()
        return self

    async def __aexit__(self, *args) -> None:
        await self.close()

    async def connect(self) -> None:
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), self.timeout
            )
        except (OSError, TimeoutError) as exc:
            raise ShureClientError(
                f"connect {self.host}:{self.port}: {type(exc).__name__}"
            ) from exc
        self._reader, self._writer = reader, writer

    async def close(self) -> None:
        writer, self._writer = self._writer, None
        self._reader = None
        if writer is None:
            return
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), self.timeout)
        except (OSError, TimeoutError):
            pass

    async def command(self, text: str) -> str:
        """Send one command frame and return the single reply line (stripped).

        The lock keeps a whole command/reply pair atomic: without it two
        concurrent callers could each consume the other's REP line.
        """
        async with self._lock:
            return await self._command_locked(text)

    async def _command_locked(self, text: str) -> str:
        if self._reader is None or self._writer is None:
            raise ShureClientError("not connected")
        try:
            self._writer.write(_command_frame(text))
            await self._writer.drain()
            line = await asyncio.wait_for(self._reader.readline(), self.timeout)
        except (OSError, TimeoutError) as exc:
            raise ShureClientError(f"command {text!r}: {type(exc).__name__}") from exc
        if not line:
            raise ShureClientError(f"command {text!r}: connection closed (EOF)")
        return line.decode("ascii", errors="replace").strip()

    async def get(self, channel: int, param: str) -> str | None:
        """``GET {channel} {param}`` -> the REP value, or ``None`` on a bad REP."""
        reply = await self.command(f"GET {channel} {param}")
        parsed = parse_reply(reply)
        return parsed[2] if parsed else None

    async def set_chan_name(
        self, channel: int, name: str, model: str | None = None
    ) -> bool:
        """Fit and write ``{channel} CHAN_NAME``; ``True`` on a REP ack.

        The value is wrapped in ``{...}`` on the wire (Shure's SET form). An
        empty fitted name is a no-op (never blank an operator's label).
        """
        fitted = fit_chan_name(name, model)
        if not fitted:
            return False
        reply = await self.command(f"SET {channel} CHAN_NAME {{{fitted}}}")
        return parse_reply(reply) is not None

    async def get_channel_status(self, channel: int) -> dict:
        """Collect per-channel status; a single failed param never aborts the rest.

        Audio/RF levels are ints, FREQUENCY is normalised to MHz when the raw
        value looks like kHz, and the remaining fields are plain strings.
        """
        result: dict = {
            "channel": channel,
            "audio_lvl": None,
            "rf_lvl": None,
            "battery_bars": None,
            "frequency_mhz": None,
            "group_channel": "",
            "chan_name": "",
            "encryption": "",
            "dante": "",
        }
        plan = (
            ("AUDIO_LVL", "audio_lvl", _int_or_none),
            ("RF_LVL", "rf_lvl", _int_or_none),
            # Transmitter battery bars as the receiver reports them (0-5). From Shure's command
            # reference (< GET n BATT_BARS > -> < REP n BATT_BARS yyy >); not yet checked on hardware.
            ("BATT_BARS", "battery_bars", _int_or_none),
            ("FREQUENCY", "frequency_mhz", _frequency_mhz),
            ("GROUP_CHAN", "group_channel", str),
            ("CHAN_NAME", "chan_name", str),
            ("ENCRYPTION", "encryption", str),
            ("DANTE", "dante", str),
        )
        for param, key, convert in plan:
            try:
                value = await self.get(channel, param)
            except ShureClientError:
                continue
            if value is None:
                continue
            result[key] = convert(value)
        return result

    async def device_info(self) -> dict:
        """``GET 0`` identity fields; missing params leave empty strings."""
        info: dict = {"model": "", "firmware": "", "rf_band": "", "serial": ""}
        for param, key in (
            ("MODEL", "model"),
            ("FW_VER", "firmware"),
            ("RF_BAND", "rf_band"),
            ("SERIAL_NUM", "serial"),
        ):
            try:
                value = await self.get(0, param)
            except ShureClientError:
                continue
            if value is not None:
                info[key] = value
        return info

    async def enable_metering(self, rate_ms: int = 100) -> None:
        """Best-effort ``SET 0 METER_RATE``; failures must not break a poll."""
        try:
            await self.command(f"SET 0 METER_RATE {rate_ms}")
        except ShureClientError:
            logger.debug("Shure metering not enabled on %s", self.host)

    async def read_sample(self) -> dict | None:
        """Read one unsolicited metering line; no command is sent."""
        async with self._lock:
            if self._reader is None:
                raise ShureClientError("not connected")
            try:
                line = await asyncio.wait_for(self._reader.readline(), self.timeout)
            except (OSError, TimeoutError) as exc:
                raise ShureClientError(f"read sample: {type(exc).__name__}") from exc
            if not line:
                return None
            return parse_sample(line.decode("ascii", errors="replace").strip())


class _AsyncUdpEndpoint:
    """Non-blocking datagram socket driven by the running event loop."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._loop = asyncio.get_running_loop()

    async def sendto(self, data: bytes, address: tuple[str, int]) -> None:
        await self._loop.sock_sendto(self._sock, data, address)

    async def recvfrom(self) -> tuple[bytes, tuple[str, int]]:
        return await self._loop.sock_recvfrom(self._sock, _REPLY_SIZE)

    def close(self) -> None:
        self._sock.close()


def _open_udp_endpoint() -> UdpEndpoint:
    """Open an ephemeral UDP socket that may send limited-broadcast datagrams."""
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


def _channels_from_model(model: str) -> int:
    """Best-effort channel count when a discovery reply omits CHANNEL_COUNT."""
    upper = model.upper()
    if "4Q" in upper:
        return 4
    if "4D" in upper:
        return 2
    return 1


def _device_from_reply(data: bytes, ip: str) -> dict | None:
    """Tolerant parse: any REP-bearing reply yields a device keyed by its IP."""
    tokens = _frame_tokens(data.decode("ascii", errors="ignore"))
    if not tokens or "REP" not in [token.upper() for token in tokens]:
        return None
    fields: dict = {"model": "", "rf_band": "", "firmware": "", "channel_count": 0}
    for index, token in enumerate(tokens):
        key = _DISCOVERY_FIELDS.get(token.upper())
        if key is None or index + 1 >= len(tokens):
            continue
        value = tokens[index + 1]
        if key == "channel_count":
            parsed = _int_or_none(value)
            if parsed is not None:
                fields[key] = parsed
        elif not fields[key]:
            fields[key] = value
    if not fields["channel_count"]:
        fields["channel_count"] = _channels_from_model(fields["model"])
    return {"identifier": ip, "ip": ip, **fields}


async def discover_receivers(
    timeout: float = 2.0,
    port: int = SHURE_PORT,
    endpoint_factory: Callable[[], UdpEndpoint] | None = None,
) -> list[dict]:
    """Broadcast a MODEL probe and collect receiver replies until ``timeout``.

    ``endpoint_factory`` is the test seam: pass a fake endpoint (or a callable
    returning one) to avoid touching the network; when omitted the module-level
    ``_open_udp_endpoint`` is used (which tests may also monkeypatch, mirroring
    ``atem_discovery``). One socket, one shared deadline, dedupe by source IP,
    and absolutely no exception escaping -- discovery failure is ``[]``.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + max(0.05, float(timeout))
    factory = endpoint_factory or _open_udp_endpoint
    found: dict[str, dict] = {}
    endpoint: UdpEndpoint | None = None
    try:
        endpoint = factory()
        for target in ("<broadcast>", "255.255.255.255"):
            try:
                await endpoint.sendto(DISCOVERY_PROBE, (target, port))
            except OSError as exc:
                # "<broadcast>" is not resolvable on every platform; the
                # numeric limited-broadcast address below still goes out.
                logger.debug("Shure discovery probe to %s failed: %s", target, exc)
        while len(found) < _MAX_RESPONSES and loop.time() < deadline:
            try:
                data, (ip, _src_port) = await asyncio.wait_for(
                    endpoint.recvfrom(), deadline - loop.time()
                )
            except (TimeoutError, OSError):
                break
            device = _device_from_reply(data, ip)
            if device is not None:
                found.setdefault(ip, device)  # first observation wins
    except Exception as exc:  # noqa: BLE001 - discovery must never raise
        logger.debug("Shure discovery failed: %s", exc)
        return []
    finally:
        if endpoint is not None:
            try:
                endpoint.close()
            except Exception:
                logger.debug("Shure discovery endpoint close failed", exc_info=True)
    return [found[ip] for ip in sorted(found)]


# --- IP range sweep ----------------------------------------------------------------------------
# Bounds: a sweep must finish in seconds on a venue LAN. 64 parallel connects with a 0.8 s
# budget each cover a /24 in about 3-4 s, and the host cap stops a typo like "10.0.0.0/8"
# from turning into a 16-million-connection scan.
MAX_SCAN_HOSTS = 1024
SWEEP_CONCURRENCY = 64
SWEEP_TIMEOUT = 0.8

_SHORT_RANGE_RE = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){3})-(\d{1,3})$")


class ScanRangeError(ValueError):
    """The operator's IP range text cannot be scanned (bad syntax or too many hosts)."""


def _range_hosts(token: str) -> list[ipaddress.IPv4Address]:
    """Expand ONE range token: ``a.b.c.d``, ``a.b.c.0/24``, ``a.b.c.10-40`` or ``a-b`` (full IPs)."""
    try:
        if "/" in token:
            network = ipaddress.IPv4Network(token, strict=False)
            if network.num_addresses > MAX_SCAN_HOSTS + 2:
                raise ScanRangeError(f"{token} is too big to scan (max {MAX_SCAN_HOSTS} addresses)")
            # hosts() drops network/broadcast; a /31 or /32 has no such pair to drop.
            return list(network.hosts()) if network.prefixlen < 31 else list(network)
        short = _SHORT_RANGE_RE.match(token)
        if short:
            start = ipaddress.IPv4Address(short.group(1))
            end_octet = int(short.group(2))
            if end_octet > 255:
                raise ValueError(token)
            end = ipaddress.IPv4Address(int(start) - (int(start) & 0xFF) + end_octet)
        elif "-" in token:
            first, last = token.split("-", 1)
            start, end = ipaddress.IPv4Address(first.strip()), ipaddress.IPv4Address(last.strip())
        else:
            return [ipaddress.IPv4Address(token)]
    except ScanRangeError:
        raise
    except ValueError as exc:
        raise ScanRangeError(f"{token} is not an IP address, range or subnet") from exc
    if int(end) < int(start):
        raise ScanRangeError(f"{token}: the range ends before it starts")
    if int(end) - int(start) + 1 > MAX_SCAN_HOSTS:
        raise ScanRangeError(f"{token} is too big to scan (max {MAX_SCAN_HOSTS} addresses)")
    return [ipaddress.IPv4Address(n) for n in range(int(start), int(end) + 1)]


def parse_scan_ranges(text: str) -> tuple[list[str], list[str]]:
    """Parse the operator's range text into ``(labels, hosts)``.

    Tokens are separated by commas or whitespace; each is a single IP, a CIDR subnet, a
    full range (``10.0.0.5-10.0.0.40``) or a last-octet range (``10.0.0.5-40``). Hosts are
    de-duplicated in order and capped at :data:`MAX_SCAN_HOSTS` in total. Raises
    :class:`ScanRangeError` with an operator-readable message; an empty text yields
    ``([], [])`` (the caller falls back to the laptop's own networks).
    """
    labels: list[str] = []
    hosts: dict[str, None] = {}
    # A space around the dash ("10.0.0.5 - 40") must not split one range into three tokens.
    normalised = re.sub(r"\s*-\s*", "-", text or "")
    for token in re.split(r"[\s,;]+", normalised.strip()):
        if not token:
            continue
        labels.append(token)
        for address in _range_hosts(token):
            hosts.setdefault(str(address), None)
        if len(hosts) > MAX_SCAN_HOSTS:
            raise ScanRangeError(f"too many addresses to scan (max {MAX_SCAN_HOSTS})")
    return labels, list(hosts)


async def probe_receiver(
    ip: str, port: int = SHURE_PORT, timeout: float = SWEEP_TIMEOUT
) -> dict | None:
    """TCP-probe one address; a device dict if it answers ``GET 0 MODEL`` like a Shure.

    A host with nothing on 2202 refuses (fast) or never answers (bounded by ``timeout``);
    a host that accepts but does not answer the Shure way is not a receiver either. Only
    a non-empty MODEL counts, so a random service on the port never becomes a device row.
    Never raises.
    """
    try:
        async with ShureReceiverClient(ip, port, timeout=timeout) as client:
            model = await client.get(0, "MODEL")
            if not model:
                return None
            device = {
                "identifier": ip,
                "ip": ip,
                "model": model,
                "rf_band": "",
                "firmware": "",
                "channel_count": _channels_from_model(model),
            }
            for param, key in (("RF_BAND", "rf_band"), ("FW_VER", "firmware")):
                try:
                    value = await client.get(0, param)
                except ShureClientError:
                    continue
                if value:
                    device[key] = value
            return device
    except Exception:  # noqa: BLE001 - a sweep probes hundreds of hosts; none may raise
        return None


ProgressCallback = Callable[[int, int, int], Awaitable[None]]


async def sweep_receivers(
    hosts: list[str],
    port: int = SHURE_PORT,
    timeout: float = SWEEP_TIMEOUT,
    concurrency: int = SWEEP_CONCURRENCY,
    on_progress: ProgressCallback | None = None,
    probe: Callable[[str, int, float], Awaitable[dict | None]] | None = None,
) -> list[dict]:
    """Probe every host on TCP ``port`` with bounded parallelism; return found receivers.

    ``on_progress(scanned, total, found)`` is awaited after each host so the caller can
    report progress (the caller throttles what it sends). A failing callback is logged
    and ignored: progress is cosmetic, the sweep result is not. ``probe`` is the test seam
    (defaults to :func:`probe_receiver`). Results are sorted by IP, like discovery.
    """
    probe_fn = probe or probe_receiver
    total = len(hosts)
    found: dict[str, dict] = {}
    pending = iter(hosts)
    scanned = 0

    async def worker() -> None:
        nonlocal scanned
        for ip in pending:  # one shared iterator: each host is taken by exactly one worker
            device = await probe_fn(ip, port, timeout)
            scanned += 1
            if device is not None:
                found[ip] = device
            if on_progress is not None:
                try:
                    await on_progress(scanned, total, len(found))
                except Exception:  # noqa: BLE001 - progress must never stop the sweep
                    logger.debug("Shure sweep progress callback failed", exc_info=True)

    workers = max(1, min(concurrency, total))
    if total:
        await asyncio.gather(*(worker() for _ in range(workers)))
    return [found[ip] for ip in sorted(found, key=lambda a: ipaddress.IPv4Address(a))]
