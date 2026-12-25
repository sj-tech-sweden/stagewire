"""Live DMX monitor (Link protocol 39, #399): what the console sends, per universe, as it changes.

Read-only: Link only listens (sACN multicast per universe, Art-Net on UDP 6454), never sends DMX.
Stagewire asks for a few universes at a time (``watch``) and renews the ask while someone has the
view open; a universe nobody renews stops after its ``seconds`` (and the whole monitor when none is
left), so a closed browser tab never leaves Link listening.

Per universe Link keeps every source it hears and reports the one a node would most likely output:
the highest-priority sACN source (the most recent on a tie), else the latest Art-Net sender. Two
sACN sources on the top priority, two Art-Net senders, or sACN and Art-Net at once are flagged as a
fight. Updates are throttled: at most ``1 / rate()`` apart (10 a second unless a watcher asks for more), only the channels that changed, with
the whole universe again every ``KEYFRAME_SECONDS`` (so a late viewer fills in) and whenever the
sources change.

A laptop on a switch hears multicast sACN and broadcast Art-Net, but not unicast Art-Net sent to a
node's own IP; such a universe simply shows no source (the view says so as a hint, not a fault).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

from .lighting_net import (
    Endpoint,
    local_ipv4,
    open_artnet,
    open_sacn,
    parse_artdmx,
    parse_artnet,
    parse_sacn,
)

logger = logging.getLogger("stagewire_link.lighting_monitor")

# 16 from protocol 40 (the 3D view's live light watches every patched universe; the DMX monitor
# table still shows up to 4). Each universe costs one multicast group and at most RATE small
# updates a second, only the channels that changed.
MAX_UNIVERSES = 16
MAX_SECONDS = 60.0
STALE_SECONDS = 2.5
# Updates a second. 10 unless a watcher asks for more (protocol 41): the 3D view asks for what the
# device it runs on can draw, up to MAX_RATE, so a fast computer gets smooth fades and a phone is
# not sent more than it shows. With several watchers the highest live request wins.
DEFAULT_RATE = 10
MAX_RATE = 30
TICK_SECONDS = 1 / DEFAULT_RATE
KEYFRAME_SECONDS = 5.0
OP_DMX = 0x5000


class Watch:
    """One universe: the sources heard and what was last reported."""

    def __init__(self, universe: int, port_address: int | None) -> None:
        self.universe = universe
        self.port_address = port_address
        self.sacn: dict[str, dict] = {}
        self.artnet: dict[str, dict] = {}
        self._sent: bytes | None = None
        self._sources_sent: list | None = None
        self._keyframe_at = 0.0

    def feed(self, data: bytes, ip: str, now: float) -> None:
        sacn = parse_sacn(data)
        if sacn is not None:
            if (
                sacn["kind"] != "data"
                or sacn["universe"] != self.universe
                or sacn["start_code"] != 0
                or sacn["preview"]
            ):
                return
            if sacn["terminated"]:
                self.sacn.pop(sacn["cid"], None)
                return
            self.sacn[sacn["cid"]] = {
                "name": sacn["name"],
                "ip": ip,
                "priority": sacn["priority"],
                "seen": now,
                "frame": bytes(sacn["slots"]),
            }
            return
        if self.port_address is None:
            return
        artnet = parse_artnet(data)
        if artnet is None or artnet[0] != OP_DMX:
            return
        dmx = parse_artdmx(data)
        if dmx is None or dmx[0] != self.port_address:
            return
        self.artnet[ip] = {"seen": now, "frame": bytes(dmx[1])}

    def _live(self, now: float) -> tuple[list[dict], list[tuple[str, dict]]]:
        for table in (self.sacn, self.artnet):
            for key in [k for k, v in table.items() if now - v["seen"] > STALE_SECONDS]:
                del table[key]
        sacn = sorted(self.sacn.values(), key=lambda s: (-s["priority"], -s["seen"]))
        artnet = sorted(self.artnet.items(), key=lambda kv: -kv[1]["seen"])
        return sacn, artnet

    def tick(self, now: float) -> dict | None:
        """The update to send now, or None when nothing changed."""
        sacn, artnet = self._live(now)
        if sacn:
            frame = sacn[0]["frame"]
        elif artnet:
            frame = artnet[0][1]["frame"]
        else:
            frame = b""
        frame = (frame + bytes(512))[:512]
        sources = [
            {"kind": "sacn", "name": s["name"], "ip": s["ip"], "priority": s["priority"]}
            for s in sacn
        ] + [{"kind": "artnet", "name": "", "ip": ip, "priority": None} for ip, _ in artnet]
        top = [s for s in sacn if s["priority"] == sacn[0]["priority"]] if sacn else []
        fight = len(top) > 1 or len(artnet) > 1 or (bool(sacn) and bool(artnet))
        message: dict = {"universe": self.universe, "sources": sources, "fight": fight}
        if (
            self._sent is None
            or sources != self._sources_sent
            or now - self._keyframe_at >= KEYFRAME_SECONDS
        ):
            message["levels"] = list(frame)
            self._keyframe_at = now
        else:
            changes = [[i + 1, frame[i]] for i in range(512) if frame[i] != self._sent[i]]
            if not changes:
                return None
            message["changes"] = changes
        self._sent = frame
        self._sources_sent = sources
        return message


class Monitor:
    """The universes being watched and their expiry; ``run`` listens until none is left."""

    def __init__(
        self,
        *,
        sacn_factory: Callable[[list[int], list[str]], Endpoint] | None = None,
        artnet_factory: Callable[[], Endpoint] | None = None,
        interfaces: Callable[[], list[str]] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._sacn_factory = sacn_factory or open_sacn
        self._artnet_factory = artnet_factory or open_artnet
        self._interfaces = interfaces or local_ipv4
        self._clock = clock
        self.watches: dict[int, Watch] = {}
        self._until: dict[int, float] = {}
        # requested rates and until when each holds (a request lapses like the watch it came with)
        self._rates: list[tuple[int, float]] = []

    def rate(self) -> int:
        """Updates a second now: the highest request still live, else DEFAULT_RATE."""
        now = self._clock()
        self._rates = [(r, until) for r, until in self._rates if until > now]
        return max([DEFAULT_RATE, *(r for r, _ in self._rates)])

    def watch(self, universes: list[dict], seconds: float, rate: float | None = None) -> None:
        """Start or renew universes (``{universe, artnet_port_address}``), at most MAX_UNIVERSES.

        ``rate`` (protocol 41, optional): the updates a second this watcher wants, 1 to MAX_RATE.
        """
        seconds = min(max(float(seconds), 1.0), MAX_SECONDS)
        now = self._clock()
        if rate is not None:
            self._rates.append((int(min(max(float(rate), 1.0), MAX_RATE)), now + seconds))
        for item in universes:
            number = int(item["universe"])
            if not 1 <= number <= 63999:
                continue
            port = item.get("artnet_port_address")
            port = int(port) if port is not None else None
            if number not in self.watches:
                if len(self.watches) >= MAX_UNIVERSES:
                    continue
                self.watches[number] = Watch(number, port)
            else:
                self.watches[number].port_address = port
            self._until[number] = now + seconds

    def stop(self, universes: list[int] | None = None) -> None:
        for number in list(self.watches) if universes is None else universes:
            self.watches.pop(int(number), None)
            self._until.pop(int(number), None)

    def _expire(self) -> None:
        now = self._clock()
        gone = [n for n, until in self._until.items() if until <= now]
        if gone:
            self.stop(gone)

    async def run(self, on_update: Callable[[dict], Awaitable[None]]) -> None:
        """Listen and report until no universe is watched (or cancelled). Never raises."""
        interfaces = self._interfaces()
        artnet: Endpoint | None = None
        try:
            artnet = self._artnet_factory()
        except OSError as exc:
            logger.info("monitor: Art-Net (UDP 6454) not available: %s", exc)
        sacn: Endpoint | None = None
        joined: set[int] = set()
        tasks: list[asyncio.Task] = []

        async def listen(endpoint: Endpoint) -> None:
            while True:
                try:
                    data, sender = await endpoint.recvfrom()
                except OSError:
                    return
                now = self._clock()
                for watch in list(self.watches.values()):
                    try:
                        watch.feed(data, sender[0], now)
                    except Exception:  # noqa: BLE001 - one bad packet must not stop the view
                        logger.debug("unreadable packet in the monitor", exc_info=True)

        if artnet is not None:
            tasks.append(asyncio.create_task(listen(artnet)))
        sacn_task: asyncio.Task | None = None
        try:
            while True:
                self._expire()
                if not self.watches:
                    return
                if set(self.watches) != joined:
                    # Rejoin the multicast groups for the new set of universes.
                    if sacn_task is not None:
                        sacn_task.cancel()
                    if sacn is not None:
                        sacn.close()
                    joined = set(self.watches)
                    try:
                        sacn = self._sacn_factory(sorted(joined), interfaces)
                        sacn_task = asyncio.create_task(listen(sacn))
                    except OSError as exc:
                        sacn, sacn_task = None, None
                        logger.info("monitor: sACN (UDP 5568) not available: %s", exc)
                now = self._clock()
                for watch in list(self.watches.values()):
                    update = watch.tick(now)
                    if update is not None:
                        await on_update(update)
                await asyncio.sleep(1 / self.rate())
        finally:
            for task in [*tasks, sacn_task]:
                if task is not None:
                    task.cancel()
            for endpoint in (artnet, sacn):
                if endpoint is not None:
                    try:
                        endpoint.close()
                    except Exception:  # noqa: BLE001
                        pass
