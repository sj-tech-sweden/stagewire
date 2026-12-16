"""Shure wireless plugin for Stagewire Link (issue #198).

A non-console, engine-owned plugin: ``apply`` / ``clear_stale`` are deliberate
no-ops (``drives_console = False``). The engine's ``_shure_loop`` calls
``sync_names`` and ``collect_status`` on each poll, and ``discover`` on a
``shure.discover`` request; the engine owns the poll cadence and the socket.

Assignments are replayed on connect / hello / refresh, so ``set_assignment``
simply OVERWRITES the stored payload (idempotent) and name writes are diffed
against ``self._applied_names``: re-syncing the same names must not re-write the
receiver every five seconds. The idempotency key includes the job id so two
jobs addressed to the same physical receiver do not suppress each other.

Names are folded with :func:`shure_client.fit_chan_name` before being sent:
receiver displays (not bodypack / handheld transmitter screens) show
``CHAN_NAME``, so ``dynamic_performer`` only matches the transmitter label on
ShowLink-capable setups. That transmitter/receiver drift is a known limitation,
not something this plugin can paper over.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from ..atem_discovery import _local_networks
from ..shure_client import (
    MAX_SCAN_HOSTS,
    SHURE_PORT,
    ScanRangeError,
    ShureClientError,
    ShureReceiverClient,
    discover_receivers,
    fit_chan_name,
    parse_scan_ranges,
    sweep_receivers,
)
from .base import PluginContext, UtilityPlugin

logger = logging.getLogger(__name__)

# The laptop's own subnets (a /24 per local IPv4 address), shared with ATEM discovery. A
# module attribute so tests can monkeypatch it instead of reading the real interfaces.
local_networks = _local_networks


def _as_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _channel_row(slot: int, status: dict) -> dict:
    """Project get_channel_status() into the shure.status channel shape."""
    return {
        "channel": int(status.get("channel") or slot),
        "frequency_mhz": status.get("frequency_mhz"),
        "group_channel": str(status.get("group_channel") or ""),
        "audio_lvl": status.get("audio_lvl"),
        "rf_lvl": status.get("rf_lvl"),
        "battery_bars": status.get("battery_bars"),
        "chan_name": str(status.get("chan_name") or ""),
        "encryption": str(status.get("encryption") or ""),
        "dante": str(status.get("dante") or ""),
    }


def _overlay_sample(channels: list[dict], sample: dict | None) -> None:
    """Best-effort: fold a metering SAMPLE's levels onto its matching channel."""
    if not isinstance(sample, dict):
        return
    for row in channels:
        if row["channel"] == sample.get("channel"):
            for key in ("audio_lvl", "rf_lvl"):
                value = sample.get(key)
                if value is not None:
                    row[key] = value
            break


class ShurePlugin(UtilityPlugin):
    key = "shure"
    label = "Shure wireless"
    capabilities = ("name", "status", "discovery")
    drives_console = False

    def __init__(self) -> None:
        # Assignments are keyed by job id; applied-name keys are
        # (job_id, receiver_id, receiver_channel) -> last successfully written
        # fitted name, so replays never re-write an unchanged label.
        self._assignments: dict[str, dict] = {}
        self._applied_names: dict[tuple[str, str | int, int], str] = {}

    async def apply(self, context: PluginContext) -> bool:
        """No console snapshot to apply; the engine's poll loop drives us."""
        return False

    async def clear_stale(self, context: PluginContext) -> int:
        """Nothing is owned on the receiver that could go stale."""
        return 0

    def set_assignment(self, payload: dict) -> None:
        """Store a shure.assignment by job id; overwrite on replay = idempotent."""
        job_id = str(payload.get("job_id") or "")
        receivers = [r for r in (payload.get("receivers") or []) if isinstance(r, dict)]
        channels = [c for c in (payload.get("channels") or []) if isinstance(c, dict)]
        self._assignments[job_id] = {
            "job_id": job_id,
            "receivers": receivers,
            "channels": channels,
            "live_names": bool(payload.get("live_names", False)),
        }

    def drop_assignment(self, job_id: str) -> None:
        """Forget a job and its applied names so a fresh assignment re-writes."""
        self._assignments.pop(job_id, None)
        for key in [k for k in self._applied_names if k[0] == job_id]:
            self._applied_names.pop(key, None)

    def assignments(self) -> dict[str, dict]:
        """The live assignment mapping (read by the engine's poll loop)."""
        return self._assignments

    async def sync_names(self, job_id: str, live_names: dict[int, str]) -> list[dict]:
        """Write fitted CHAN_NAMEs for one job, ONE connection per receiver.

        ``live_names`` is keyed by the 1-based MIXER channel number. Channels
        are grouped by the receiver's (ip, port) so a receiver with four slots
        is opened once, not four times. A channel whose ``receiver_id`` is not
        in the assignment's receivers cannot be written: we skip the write and
        report it with status ``error`` (still returning a row, so the status
        payload has exactly one entry per channel).
        """
        assignment = self._assignments.get(job_id)
        if assignment is None:
            return []
        receivers = assignment.get("receivers") or []
        channels = assignment.get("channels") or []
        by_id: dict[str, dict] = {
            str(r.get("device_id")): r
            for r in receivers
            if isinstance(r, dict) and r.get("device_id") is not None
        }

        results: list[dict] = []
        groups: dict[tuple[str, int], list[tuple[int, str, int, str, str | None]]] = {}

        for index, ch in enumerate(channels):
            rid = str(ch.get("receiver_id") or "")
            rch = _as_int(ch.get("receiver_channel")) or 0
            cnum = _as_int(ch.get("channel_number")) or 0
            mode = str(ch.get("name_mode") or "disabled")
            row: dict = {
                "channel_number": cnum,
                "receiver_id": rid,
                "receiver_channel": rch,
                "name": "",
                "status": "",
            }
            results.append(row)

            if mode == "disabled":
                row["status"] = "disabled"
                continue
            if mode == "static_patch":
                desired = ch.get("static_label") or ch.get("source_label") or ""
            elif mode == "dynamic_performer":
                desired = (
                    live_names.get(cnum)
                    or ch.get("static_label")
                    or ch.get("source_label")
                    or ""
                )
            else:
                row["status"] = "disabled"
                continue

            receiver = by_id.get(rid)
            if receiver is None:
                row["name"] = fit_chan_name(str(desired), None)
                row["status"] = "error"  # no receiver to write to
                continue
            model = str(receiver.get("model") or "") or None
            fitted = fit_chan_name(str(desired), model)
            if not fitted:
                row["status"] = "empty"
                continue
            row["name"] = fitted
            key = (job_id, rid, rch)
            if self._applied_names.get(key) == fitted:
                row["status"] = "unchanged"
                continue
            ip = str(receiver.get("ip") or "")
            port = _as_int(receiver.get("port")) or SHURE_PORT
            groups.setdefault((ip, port), []).append((index, rid, rch, fitted, model))

        for (ip, port), items in groups.items():
            try:
                async with ShureReceiverClient(ip, port) as client:
                    for index, rid, rch, fitted, model in items:
                        try:
                            ok = await client.set_chan_name(rch, fitted, model)
                        except ShureClientError:
                            results[index]["status"] = "error"
                            continue
                        if ok:
                            self._applied_names[(job_id, rid, rch)] = fitted
                            results[index]["status"] = "written"
                        else:
                            results[index]["status"] = "error"
            except ShureClientError:
                for item in items:
                    results[item[0]]["status"] = "error"
            except Exception:  # noqa: BLE001 - sync_names must never raise
                for item in items:
                    results[item[0]]["status"] = "error"
        return results

    async def collect_status(self, job_id: str, meter_rate_ms: int = 100) -> dict:
        """Build a shure.status payload for one job; never raise.

        One connection per receiver is reused for device_info(), every slot's
        get_channel_status() and a best-effort read_sample(). ``meter_rate_ms`` is the
        operator's METER_RATE subscription (Link config ``shure_meter_rate_ms``): without
        enabling it the receiver streams no SAMPLE lines, so read_sample() would always
        time out. A dead receiver is reported as ``reachable: False`` with an error string.
        """
        result: dict = {"job_id": job_id, "receivers": [], "error": ""}
        assignment = self._assignments.get(job_id)
        if assignment is None:
            return result
        for receiver in assignment.get("receivers") or []:
            rid = str(receiver.get("device_id") or "")
            ip = str(receiver.get("ip") or "")
            port = _as_int(receiver.get("port")) or SHURE_PORT
            count = _as_int(receiver.get("channel_count")) or 0
            row: dict = {
                "device_id": rid,
                "ip": ip,
                "reachable": False,
                "model": "",
                "rf_band": "",
                "firmware": "",
                "channels": [],
                "error": "",
            }
            try:
                async with ShureReceiverClient(ip, port) as client:
                    info = await client.device_info()
                    row["model"] = str(receiver.get("model") or info.get("model") or "")
                    row["rf_band"] = str(
                        receiver.get("rf_band") or info.get("rf_band") or ""
                    )
                    row["firmware"] = str(info.get("firmware") or "")
                    for slot in range(1, count + 1):
                        status = await client.get_channel_status(slot)
                        row["channels"].append(_channel_row(slot, status))
                    # Subscribe to unsolicited SAMPLE metering before trying to read one.
                    await client.enable_metering(meter_rate_ms)
                    sample: dict | None = None
                    try:
                        sample = await client.read_sample()
                    except Exception:  # noqa: BLE001 - metering is optional
                        sample = None
                    _overlay_sample(row["channels"], sample)
                    row["reachable"] = True
            except Exception as exc:  # noqa: BLE001 - report offline, keep polling
                row["reachable"] = False
                row["error"] = str(exc) or type(exc).__name__
            result["receivers"].append(row)
        return result

    async def discover(
        self,
        request_id: str,
        timeout: float = 2.0,
        ranges: str = "",
        on_progress: Callable[[dict], Awaitable[None]] | None = None,
    ) -> dict:
        """Find receivers and return a ``shure.discover.result``; never raises.

        Two methods, because a UDP broadcast only reaches the network the default route is on:

        * with no ``ranges`` (the default "scan my network"), the UDP broadcast probe AND a TCP
          sweep of every /24 this laptop has an address on, run side by side;
        * with ``ranges`` typed by the operator (``10.0.0.0/24``, ``10.0.0.5-40``, one IP), only
          the TCP sweep of exactly those hosts, so "check 10.0.0.5" never lists other receivers.

        ``on_progress`` gets a ``shure.discover.progress`` payload (ranges, scanned, total,
        found) once before the sweep starts and after each probed host; the engine throttles
        what it sends. ``timeout`` is Link's operator-local ``shure_discovery_timeout`` and
        bounds the broadcast listen only. The result echoes ``ranges`` / ``total`` so the UI
        can say what was scanned, and carries an ``error`` for a range it could not parse.
        """
        result: dict = {
            "request_id": request_id,
            "kind": "shure",
            "devices": [],
            "ranges": [],
            "scanned": 0,
            "total": 0,
            "error": "",
        }
        try:
            labels, hosts = parse_scan_ranges(ranges)
        except ScanRangeError as exc:
            result["error"] = str(exc)
            return result
        auto = not labels
        if auto:
            try:
                networks = local_networks(None)
            except Exception:  # noqa: BLE001 - fall back to the broadcast alone
                networks = []
            labels = [str(network) for network in networks]
            hosts = [str(h) for network in networks for h in network.hosts()][:MAX_SCAN_HOSTS]
        result["ranges"] = labels
        result["total"] = len(hosts)

        async def progress(scanned: int, total: int, found: int) -> None:
            result["scanned"] = scanned
            if on_progress is not None:
                await on_progress(
                    {
                        "request_id": request_id,
                        "kind": "shure",
                        "ranges": labels,
                        "scanned": scanned,
                        "total": total,
                        "found": found,
                    }
                )

        async def no_broadcast() -> list[dict]:
            return []

        try:
            await progress(0, len(hosts), 0)
        except Exception:  # noqa: BLE001 - progress is cosmetic
            logger.debug("Shure discovery progress failed", exc_info=True)
        try:
            broadcast, swept = await asyncio.gather(
                discover_receivers(timeout=timeout) if auto else no_broadcast(),
                sweep_receivers(hosts, on_progress=progress),
            )
        except Exception as exc:  # noqa: BLE001 - never raise on a request
            logger.warning("Shure discovery failed: %s", exc)
            result["error"] = str(exc) or type(exc).__name__
            return result
        # Merge by IP: the broadcast reply may carry a channel count the TCP probe only guesses
        # from the model, so it wins; the probe fills whatever the broadcast left empty.
        merged: dict[str, dict] = {d["ip"]: dict(d) for d in swept if d.get("ip")}
        for device in broadcast:
            ip = device.get("ip")
            if not ip:
                continue
            merged[ip] = {**merged.get(ip, {}), **{k: v for k, v in device.items() if v}}
        result["devices"] = [merged[ip] for ip in sorted(merged, key=_ip_sort_key)]
        if auto and not labels and not result["devices"]:
            result["error"] = "Could not tell which network this computer is on; type an IP range"
        return result


def _ip_sort_key(ip: str) -> tuple[int, ...]:
    """Numeric IP order (10.0.0.9 before 10.0.0.10); a non-IP key sorts last."""
    try:
        return tuple(int(part) for part in ip.split("."))
    except ValueError:
        return (999,)
