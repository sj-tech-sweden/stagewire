"""Live channel levels from Mixing Station's metering subscription (issue #199, phase 2d).

One websocket to the console carries the levels of every watched channel. The subscription is
read-only: it asks for the channel mixer meters (type 0) and never changes a parameter. Its wire
format comes from Mixing Station's own API documentation (``/console/metering2/subscribe``, data
returned on ``/console/metering2/{id}`` as ``{"v": [...]}`` in dB, one value per requested index),
and the live console answers in the flat form ``{"v": [-90.0, ...]}``, which is what is read here.

Indices are 0-based strips. Channel number ``n`` is index ``n - 1`` unless the caller maps it
(``ConsoleCaps.input_strip``: both legs of a native stereo input share one strip, and a number with
no strip is not subscribed). Silence reads about -90 dB.
A channel lights above ``SIGNAL_ON_DB`` and stays lit through quiet gaps (``HOLD_SECONDS``), and
a reading only counts while it is fresh: a dropped connection must never leave a channel showing
signal that stopped long ago.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable, Iterable

import websockets

logger = logging.getLogger(__name__)

SUBSCRIPTION_ID = 7
METER_TYPE_CHANNEL = 0
INTERVAL_MS = 200
# A channel lights above SIGNAL_ON_DB and stays lit until it has been below SIGNAL_OFF_DB for
# HOLD_SECONDS. Sources that come and go (speech, gaps between songs) then do not flicker: the
# live sample showed active channels dropping to -45..-60 dB between phrases. The console's silence
# floor is about -90 dB. Tune on a show.
SIGNAL_ON_DB = -50.0
SIGNAL_OFF_DB = -60.0
HOLD_SECONDS = 1.5
FRESH_SECONDS = 2.0
RECONNECT_SECONDS = 2.0


def websocket_url(http_base: str) -> str:
    base = http_base.strip().rstrip("/")
    if base.startswith("https://"):
        return "wss://" + base[len("https://") :] + "/"
    if base.startswith("http://"):
        return "ws://" + base[len("http://") :] + "/"
    return "ws://" + base + "/"


def parse_levels(body: object) -> list[float] | None:
    """The dB values of one metering frame, in subscription order; None if it is not one."""
    if not isinstance(body, dict):
        return None
    values = body.get("v")
    if not isinstance(values, list):
        return None
    levels: list[float] = []
    for item in values:
        # The docs describe nested arrays (one list per index); the live console sends the value
        # directly. Both are read, and anything else makes the whole frame unusable.
        if isinstance(item, list) and item and isinstance(item[0], (int, float)):
            item = item[0]
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        levels.append(float(item))
    return levels


class MixerMeters:
    """Keeps one metering subscription open, for whichever channel numbers are watched."""

    def __init__(self, base_url: str) -> None:
        self._url = websocket_url(base_url)
        self._wanted: tuple[tuple[int, int], ...] = ()  # (channel number, strip index)
        self._resubscribe = asyncio.Event()
        self._levels: dict[int, tuple[float, float]] = {}  # channel number -> (dB, when)
        self._lit: dict[int, tuple[bool, float]] = {}  # channel number -> (has signal, last loud)
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self._run())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    def watch(
        self,
        numbers: Iterable[int],
        strip_index: Callable[[int], int | None] = lambda number: number - 1,
    ) -> None:
        """Ask for these channel numbers from now on. Cheap when nothing changed.

        ``strip_index`` maps a channel number to its console strip (``ConsoleCaps.input_strip``).
        A number without a strip is not watched, so it reads as unknown rather than another strip.
        """
        wanted = []
        for number in sorted({int(n) for n in numbers if int(n) >= 1}):
            strip = strip_index(number)
            if strip is not None and strip >= 0:
                wanted.append((number, strip))
        wanted = tuple(wanted)
        if wanted != self._wanted:
            self._wanted = wanted
            self._resubscribe.set()

    def signal(self, number: int, now: float | None = None) -> bool | None:
        """Whether the channel has signal: True/False from a fresh reading, None when unknown."""
        entry = self._levels.get(number)
        if entry is None:
            return None
        _level, when = entry
        if (now if now is not None else time.monotonic()) - when > FRESH_SECONDS:
            return None
        return self._lit.get(number, (False, 0.0))[0]

    async def _run(self) -> None:
        while True:
            try:
                await self._session()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the meters come back on their own
                logger.debug("mixer meters: %s; reconnecting", exc)
            self._levels.clear()
            await asyncio.sleep(RECONNECT_SECONDS)

    async def _session(self) -> None:
        async with websockets.connect(self._url, open_timeout=5, max_size=2**20) as ws:
            self._resubscribe.set()
            indices: list[int] = []
            while True:
                if self._resubscribe.is_set():
                    self._resubscribe.clear()
                    indices = sorted({strip for _number, strip in self._wanted})
                    await self._subscribe(ws, indices)
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                self._take(raw, indices)

    async def _subscribe(self, ws, indices: list[int]) -> None:
        await ws.send(
            json.dumps(
                {
                    "path": "/console/metering2/subscribe",
                    "method": "POST",
                    "body": {
                        "id": SUBSCRIPTION_ID,
                        "interval": INTERVAL_MS,
                        "binary": False,
                        "params": [{"type": METER_TYPE_CHANNEL, "index": i} for i in indices],
                    },
                }
            )
        )

    def _take(self, raw: object, indices: list[int], now: float | None = None) -> None:
        if not isinstance(raw, str):
            return
        try:
            message = json.loads(raw)
        except ValueError:
            return
        if not isinstance(message, dict) or message.get("path") != f"/console/metering2/{SUBSCRIPTION_ID}":
            return
        levels = parse_levels(message.get("body"))
        if levels is None or len(levels) != len(indices):
            return
        now = time.monotonic() if now is None else now
        numbers_of: dict[int, list[int]] = {}
        for number, strip in self._wanted:
            numbers_of.setdefault(strip, []).append(number)
        for index, level in zip(indices, levels):
            # A strip nobody watches any more (the frame raced a resubscribe) is dropped.
            for number in numbers_of.get(index, ()):
                self._record(number, level, now)

    def _record(self, number: int, level: float, now: float) -> None:
        self._levels[number] = (level, now)
        lit, last_loud = self._lit.get(number, (False, 0.0))
        if level > SIGNAL_ON_DB:
            self._lit[number] = (True, now)
        elif lit and level < SIGNAL_OFF_DB and now - last_loud > HOLD_SECONDS:
            self._lit[number] = (False, last_loud)
