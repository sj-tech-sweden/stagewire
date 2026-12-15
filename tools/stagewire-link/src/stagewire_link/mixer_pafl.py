"""Which input channel is in PAFL on the console, read from Mixing Station (issue #339).

Mixing Station exposes no selected channel (spike #338), but it does expose each strip's PAFL as
``ch.N.solo`` (a boolean, 0-based across all strips), and it follows the desk's own PAFL keys. So
Stagewire can follow PAFL: the engineer presses PAFL on a channel and the channel list lights it.

Read only: this module subscribes and never writes. Writing solo would change what the engineer
hears, which is why selecting from Stagewire was dropped (#340).

The wire format is Mixing Station's websocket API: ``POST /console/data/subscribe`` with
``{"path": "ch.N.solo", "format": "val"}`` per path (wildcards get no reply), after which the
current value and every change arrive on ``/console/data/get/ch.N.solo/val`` as ``{"value": ...}``.
Mixing Station closes a websocket after 30 s without a client message, so ``GET /app/state`` goes
out every ``KEEPALIVE_SECONDS``. Each new subscription is followed by a plain GET of the same path,
whose answer comes on that same path: the state is then known at once even if a console does not
send the initial value with the subscription. A path the console answers with an error (a strip
without PAFL) counts as "not in PAFL", so one odd strip cannot keep the whole list unknown.

The answer never guesses: exactly one watched input strip in PAFL gives its channel number(s) (both
legs of a native stereo input); none, several, or a strip whose state is not known yet give no
channel at all.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable, Iterable

import websockets

from .mixer_meters import websocket_url

logger = logging.getLogger(__name__)

KEEPALIVE_SECONDS = 10.0
RECONNECT_SECONDS = 2.0
_VALUE_PATH = re.compile(r"^/console/data/get/ch\.(\d+)\.solo/val$")


def solo_path(strip: int) -> str:
    return f"ch.{strip}.solo"


def parse_solo(message: object) -> tuple[int, bool] | None:
    """``(strip, in PAFL)`` from one websocket message, or None when it is not a PAFL value.

    An error answer for a strip's path means that strip has no PAFL to read: not in PAFL.
    """
    if not isinstance(message, dict):
        return None
    match = _VALUE_PATH.match(str(message.get("path") or ""))
    if match is None:
        return None
    if message.get("error"):
        return int(match.group(1)), False
    body = message.get("body")
    if not isinstance(body, dict):
        return None
    value = body.get("value")
    if isinstance(value, bool):
        return int(match.group(1)), value
    # Some consoles report switches as 0/1.
    if isinstance(value, (int, float)) and value in (0, 1):
        return int(match.group(1)), bool(value)
    return None


class MixerPafl:
    """Keeps one subscription to the PAFL switches of the watched input channels."""

    def __init__(self, base_url: str) -> None:
        self._url = websocket_url(base_url)
        self._wanted: tuple[tuple[int, int], ...] = ()  # (channel number, strip index)
        self._changed = asyncio.Event()
        self._solo: dict[
            int, bool
        ] = {}  # strip -> in PAFL, only for strips Mixing Station reported
        self._connected = False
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
        """Follow these channel numbers from now on. Cheap when nothing changed.

        ``strip_index`` is ``ConsoleCaps.input_strip``: both legs of a native stereo input share
        one strip, and a number without a strip is not watched.
        """
        wanted = []
        for number in sorted({int(n) for n in numbers if int(n) >= 1}):
            strip = strip_index(number)
            if strip is not None and strip >= 0:
                wanted.append((number, strip))
        wanted = tuple(wanted)
        if wanted != self._wanted:
            self._wanted = wanted
            self._changed.set()

    def selection(self) -> tuple[int, ...] | None:
        """The channel numbers in PAFL, ``()`` for none, or None while the state is unknown.

        Unknown means not connected, or a watched strip has not reported yet: a half-read console
        could otherwise show the one strip that answered first as "the" PAFL channel.
        """
        if not self._connected or not self._wanted:
            return None
        strips = {strip for _number, strip in self._wanted}
        if any(strip not in self._solo for strip in strips):
            return None
        soloed = {strip for strip in strips if self._solo[strip]}
        if len(soloed) != 1:
            return ()
        (strip,) = soloed
        return tuple(number for number, s in self._wanted if s == strip)

    async def _run(self) -> None:
        while True:
            try:
                await self._session()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - PAFL comes back on its own
                logger.debug("mixer pafl: %s; reconnecting", exc)
            self._connected = False
            self._solo.clear()
            await asyncio.sleep(RECONNECT_SECONDS)

    async def _session(self) -> None:
        async with websockets.connect(self._url, open_timeout=5, max_size=2**20) as ws:
            self._connected = True
            self._changed.set()
            subscribed: set[int] = set()
            keepalive_at = time.monotonic() + KEEPALIVE_SECONDS
            while True:
                if self._changed.is_set():
                    self._changed.clear()
                    subscribed = await self._resubscribe(ws, subscribed)
                now = time.monotonic()
                if now >= keepalive_at:
                    keepalive_at = now + KEEPALIVE_SECONDS
                    await ws.send(
                        json.dumps(
                            {"path": "/app/state", "method": "GET", "body": None}
                        )
                    )
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                self._take(raw, subscribed)

    async def _resubscribe(self, ws, subscribed: set[int]) -> set[int]:
        strips = {strip for _number, strip in self._wanted}
        for strip in sorted(subscribed - strips):
            await ws.send(self._request("/console/data/unsubscribe", strip))
            self._solo.pop(strip, None)
        for strip in sorted(strips - subscribed):
            await ws.send(self._request("/console/data/subscribe", strip))
            await ws.send(
                json.dumps(
                    {
                        "path": f"/console/data/get/{solo_path(strip)}/val",
                        "method": "GET",
                        "body": None,
                    }
                )
            )
        return strips

    @staticmethod
    def _request(path: str, strip: int) -> str:
        return json.dumps(
            {
                "path": path,
                "method": "POST",
                "body": {"path": solo_path(strip), "format": "val"},
            }
        )

    def _take(self, raw: object, subscribed: set[int]) -> None:
        if not isinstance(raw, str):
            return
        try:
            message = json.loads(raw)
        except ValueError:
            return
        parsed = parse_solo(message)
        if parsed is None:
            return
        strip, soloed = parsed
        # A late value for a strip nobody watches any more is dropped.
        if strip in subscribed:
            self._solo[strip] = soloed
