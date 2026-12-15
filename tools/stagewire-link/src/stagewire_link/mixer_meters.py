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
# Clip warning (issue #347): a channel whose meter comes within CLIP_MARGIN_DB of the console's full
# scale (``dbfsOffset`` from /console/information: +18 on A&H GLD and CQ, i.e. 0 dBFS) is flagged,
# and stays flagged for CLIP_HOLD_SECONDS so a short peak is still seen on a screen. Without a known
# full scale nothing is flagged: the warning is never guessed from a default.
CLIP_MARGIN_DB = 3.0
CLIP_HOLD_SECONDS = 5.0
RECONNECT_SECONDS = 2.0


def websocket_url(http_base: str) -> str:
    base = http_base.strip().rstrip("/")
    if base.startswith("https://"):
        return "wss://" + base[len("https://") :] + "/"
    if base.startswith("http://"):
        return "ws://" + base[len("http://") :] + "/"
    return "ws://" + base + "/"


def _number(item: object) -> bool:
    return isinstance(item, (int, float)) and not isinstance(item, bool)


def parse_frame(body: object) -> list[list[float]] | None:
    """Every dB value of one metering frame, one list per requested index; None if it is not one.

    The docs describe nested arrays (one list per index) and Mixing Station sends them that way,
    with two values (L, R) for a stereo strip: ``{"v": [[-90.0], [-12.0, -14.0]]}``. A live GLD
    was also seen sending the value directly (``{"v": [-90.0]}``). Both are read, and anything
    else makes the whole frame unusable.
    """
    if not isinstance(body, dict):
        return None
    values = body.get("v")
    if not isinstance(values, list):
        return None
    frame: list[list[float]] = []
    for item in values:
        if _number(item):
            frame.append([float(item)])
        elif isinstance(item, list) and item and all(_number(v) for v in item):
            frame.append([float(v) for v in item])
        else:
            return None
    return frame


def parse_levels(body: object) -> list[float] | None:
    """The first dB value per index of one metering frame (the left side of a stereo strip)."""
    frame = parse_frame(body)
    return None if frame is None else [values[0] for values in frame]


class MixerMeters:
    """Keeps one metering subscription open, for whichever channel numbers are watched."""

    def __init__(self, base_url: str) -> None:
        self._url = websocket_url(base_url)
        self._wanted: tuple[tuple[int, int], ...] = ()  # (channel number, strip index)
        self._resubscribe = asyncio.Event()
        self._levels: dict[int, tuple[float, float]] = {}  # channel number -> (dB, when)
        self._lit: dict[int, tuple[bool, float]] = {}  # channel number -> (has signal, last loud)
        self._peaks: dict[int, float] = {}  # channel number -> loudest dB since ``levels`` last ran
        self._clipped: dict[int, float] = {}  # channel number -> when it last came near full scale
        # The console's full scale on this meter scale (``ConsoleCaps.dbfs_offset``); None = unknown
        self.full_scale_db: float | None = None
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

    def clip(self, number: int, now: float | None = None) -> bool | None:
        """Whether the channel came near full scale in the last CLIP_HOLD_SECONDS.

        None when that cannot be said: no fresh reading, or the console's full scale is unknown.
        """
        now = time.monotonic() if now is None else now
        if self.full_scale_db is None or self.signal(number, now) is None:
            return None
        when = self._clipped.get(number)
        return when is not None and now - when <= CLIP_HOLD_SECONDS

    def levels(
        self, numbers: Iterable[int], now: float | None = None
    ) -> dict[int, tuple[float, float] | None]:
        """``{number: (dB now, loudest dB since the last call)}``, or None without a fresh reading.

        The loudest value is reset for each number read, so a short peak between two reports is
        still reported once (issue #341: the screens draw peak hold from it).
        """
        now = time.monotonic() if now is None else now
        result: dict[int, tuple[float, float] | None] = {}
        for number in numbers:
            entry = self._levels.get(number)
            if entry is None or now - entry[1] > FRESH_SECONDS:
                result[number] = None
                self._peaks.pop(number, None)
                continue
            level = entry[0]
            result[number] = (level, max(level, self._peaks.pop(number, level)))
        return result

    async def _run(self) -> None:
        while True:
            try:
                await self._session()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the meters come back on their own
                logger.debug("mixer meters: %s; reconnecting", exc)
            self._levels.clear()
            self._peaks.clear()
            self._clipped.clear()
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
        frame = parse_frame(message.get("body"))
        if frame is None or len(frame) != len(indices):
            return
        now = time.monotonic() if now is None else now
        numbers_of: dict[int, list[int]] = {}
        for number, strip in self._wanted:
            numbers_of.setdefault(strip, []).append(number)
        for index, values in zip(indices, frame):
            # A strip nobody watches any more (the frame raced a resubscribe) is dropped.
            numbers = numbers_of.get(index, [])
            if len(numbers) == 2 and len(values) >= 2:
                # Both legs of a native stereo input (GLD-80 45/46): each shows its own side.
                self._record(numbers[0], values[0], now)
                self._record(numbers[1], values[1], now)
                continue
            # A mono strip, or a stereo strip Stagewire treats as one channel: the louder side.
            for number in numbers:
                self._record(number, max(values), now)

    def _record(self, number: int, level: float, now: float) -> None:
        self._levels[number] = (level, now)
        self._peaks[number] = max(level, self._peaks.get(number, level))
        if self.full_scale_db is not None and level >= self.full_scale_db - CLIP_MARGIN_DB:
            self._clipped[number] = now
        lit, last_loud = self._lit.get(number, (False, 0.0))
        if level > SIGNAL_ON_DB:
            self._lit[number] = (True, now)
        elif lit and level < SIGNAL_OFF_DB and now - last_loud > HOLD_SECONDS:
            self._lit[number] = (False, last_loud)
