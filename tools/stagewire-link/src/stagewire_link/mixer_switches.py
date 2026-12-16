"""PAFL and mute of the watched input channels, followed live from Mixing Station.

Two switches per input strip, on one websocket:

- ``ch.N.solo``, the strip's PAFL (issue #339). Mixing Station exposes no selected channel (spike
  #338), but PAFL follows the desk's own keys, so Stagewire can follow it: the engineer presses
  PAFL on a channel and the channel list lights it. A path the console answers with an error (a
  strip without PAFL) counts as "not in PAFL", so one odd strip cannot keep the whole list unknown.
- ``ch.N.mix.on``, the strip's Main mix on flag (issue #346): ``true`` for an open channel, so
  muted is ``not value``. It used to be polled every 2 s (``mixer_status.read_mutes``, still the
  fallback while this socket is down); subscribed, a mute reaches the screens at once and Mixing
  Station is not asked for every strip every 2 s. An error answer leaves that strip's mute unknown
  (it is not sent), exactly as the poll skips it: never a guessed "muted".

Read only: this module subscribes and never writes. Writing solo would change what the engineer
hears, which is why selecting from Stagewire was dropped (#340).

The wire format is Mixing Station's websocket API: ``POST /console/data/subscribe`` with
``{"path": "ch.N.solo", "format": "val"}`` per path (wildcards get no reply), after which the
current value and every change arrive on ``/console/data/get/ch.N.solo`` (the live messages; the
GET answers come on the same path with ``/val``, see ``_VALUE_PATH``) as ``{"body": {"value": ...}}``.
Mixing Station closes a websocket after 30 s without a client message, so ``GET /app/state`` goes
out every ``KEEPALIVE_SECONDS``. Each new subscription is followed by a plain GET of the same path,
whose answer comes on that same path: the state is then known at once even if a console does not
send the initial value with the subscription.

The PAFL answer never guesses: exactly one watched input strip in PAFL gives its channel number(s)
(both legs of a native stereo input); none, several, or a strip whose state is not known yet give
no channel at all.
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
SOLO = "solo"
MIX_ON = "mix.on"
FIELDS = (SOLO, MIX_ON)
# Mixing Station answers a subscription on the path with a trailing ``/val`` (the GET we send), but
# the live value messages come back without it (seen on a GLD, debug log of protocol 27): both forms
# must match or every PAFL and mute change is dropped as an unread message.
_VALUE_PATH = re.compile(r"^/console/data/get/ch\.(\d+)\.(solo|mix\.on)(?:/val)?$")


def switch_path(strip: int, field: str) -> str:
    return f"ch.{strip}.{field}"


def solo_path(strip: int) -> str:
    return switch_path(strip, SOLO)


def parse_switch(message: object) -> tuple[str, int, bool | None] | None:
    """``(field, strip, value)`` from one websocket message, or None when it is not a switch.

    The value is None for an error answer on a mute path (unknown, not "muted"); an error on a
    PAFL path is "not in PAFL".
    """
    if not isinstance(message, dict):
        return None
    match = _VALUE_PATH.match(str(message.get("path") or ""))
    if match is None:
        return None
    strip, field = int(match.group(1)), match.group(2)
    if message.get("error"):
        return field, strip, (False if field == SOLO else None)
    body = message.get("body")
    if not isinstance(body, dict):
        return None
    value = body.get("value")
    if isinstance(value, bool):
        return field, strip, value
    # Some consoles report switches as 0/1.
    if isinstance(value, (int, float)) and value in (0, 1):
        return field, strip, bool(value)
    return None


def parse_solo(message: object) -> tuple[int, bool] | None:
    """``(strip, in PAFL)`` from one websocket message, or None when it is not a PAFL value."""
    parsed = parse_switch(message)
    if parsed is None or parsed[0] != SOLO:
        return None
    return parsed[1], bool(parsed[2])


class MixerSwitches:
    """Keeps one subscription to the PAFL and mute switches of the watched input channels."""

    def __init__(self, base_url: str) -> None:
        self._url = websocket_url(base_url)
        self._wanted: tuple[tuple[int, int], ...] = ()  # (channel number, strip index)
        self._changed = asyncio.Event()
        # (field, strip) -> value, only for switches Mixing Station reported
        self._values: dict[tuple[str, int], bool] = {}
        self._connected = False
        self._task: asyncio.Task | None = None
        # Bumped whenever a mute value changes (or is forgotten), so the engine's fast loop can
        # send mixer.status at once without comparing every channel five times a second.
        self.mute_version = 0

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

    @property
    def connected(self) -> bool:
        return self._connected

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
        if any((SOLO, strip) not in self._values for strip in strips):
            return None
        soloed = {strip for strip in strips if self._values[(SOLO, strip)]}
        if len(soloed) != 1:
            return ()
        (strip,) = soloed
        return tuple(number for number, s in self._wanted if s == strip)

    def mutes(self) -> dict[int, bool] | None:
        """``{channel number: muted}`` for the watched channels whose mute is known.

        None while not connected (the caller then polls instead). Both legs of a native stereo
        input read their one strip.
        """
        if not self._connected:
            return None
        return {
            number: not self._values[(MIX_ON, strip)]
            for number, strip in self._wanted
            if (MIX_ON, strip) in self._values
        }

    async def _run(self) -> None:
        while True:
            try:
                await self._session()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the switches come back on their own
                logger.debug("mixer switches: %s; reconnecting", exc)
            self._connected = False
            self._values.clear()
            self.mute_version += 1
            await asyncio.sleep(RECONNECT_SECONDS)

    async def _session(self) -> None:
        async with websockets.connect(self._url, open_timeout=5, max_size=2**20) as ws:
            logger.info("mixer switches: connected to %s", self._url)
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
            for field in FIELDS:
                await ws.send(self._request("/console/data/unsubscribe", strip, field))
                self._values.pop((field, strip), None)
            self.mute_version += 1
        for strip in sorted(strips - subscribed):
            for field in FIELDS:
                await ws.send(self._request("/console/data/subscribe", strip, field))
                await ws.send(
                    json.dumps(
                        {
                            "path": f"/console/data/get/{switch_path(strip, field)}/val",
                            "method": "GET",
                            "body": None,
                        }
                    )
                )
        return strips

    @staticmethod
    def _request(path: str, strip: int, field: str) -> str:
        return json.dumps(
            {
                "path": path,
                "method": "POST",
                "body": {"path": switch_path(strip, field), "format": "val"},
            }
        )

    def _take(self, raw: object, subscribed: set[int]) -> None:
        if not isinstance(raw, str):
            return
        try:
            message = json.loads(raw)
        except ValueError:
            return
        parsed = parse_switch(message)
        if parsed is None:
            # Logged so a console's answer that is not understood shows up in the debug log.
            logger.debug("mixer switches: unread message %s", raw[:300])
            return
        field, strip, value = parsed
        # A late value for a strip nobody watches any more is dropped.
        if strip not in subscribed:
            return
        key = (field, strip)
        if value is None:
            if self._values.pop(key, None) is not None and field == MIX_ON:
                self.mute_version += 1
            return
        if self._values.get(key) != value:
            if field == SOLO:
                logger.info(
                    "mixer switches: %s %s", switch_path(strip, SOLO), "in PAFL" if value else "off"
                )
            self._values[key] = value
            if field == MIX_ON:
                self.mute_version += 1
