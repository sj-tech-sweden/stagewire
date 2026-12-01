"""WebSocket client and diff/apply engine."""

import asyncio
import json
import logging
from pathlib import Path

import websockets

from . import status
from .atem_discovery import DEFAULT_TIMEOUT as DISCOVERY_TIMEOUT
from .atem_discovery import discover as discover_atem
from .colors import map_gld_colour
from .config import Config
from .ms_client import MixingStationClient
from .ontime_client import OntimeClient, OntimeClientError
from .settings_ui import load_settings, save_settings
from .video_client import VideoClient

logger = logging.getLogger(__name__)

HEARTBEAT_SECONDS = 30


class SyncEngine:
    def __init__(self, config: Config, dry_run: bool = False, once: bool = False) -> None:
        self.config = config
        self.dry_run = dry_run
        self.once = once
        self.desired: dict[int, dict] = {}
        self.assignment_id: str | None = None
        self.revision: int = -1
        self.buses: list[dict] = []
        self.dcas: list[dict] = []
        self.fx: list[dict] = []
        # Set when Mixing Station refuses writes (e.g. API write access disabled),
        # so we do not hammer it with one failing POST per channel on every event.
        self.write_blocked: str = ""
        # Video assignments are independent of the audio path: they own a
        # separate snapshot, error list and polling task (see _video_* below).
        self.video_snapshot: dict = {}
        self.video_assignment_id: str | None = None
        self.video_revision: int = -1
        self.video_errors: list[str] = []
        # Slot -> SHA-256 of the key already applied. Fingerprints (never keys)
        # let a replayed snapshot avoid re-sending unchanged secrets.
        self.video_applied_keys: dict[int, str] = {}
        self._video_poll: asyncio.Task | None = None
        # Ontime: the mic-plan lists Stagewire wants watched (one entry per channel list), the
        # last rundown revision seen for each, and the task polling for changes. Like video, the
        # task owns one socket and must be cancelled when that socket goes away.
        self.ontime_watches: list[dict] = []
        self.ontime_revisions: dict[str, object] = {}
        self._ontime_poll: asyncio.Task | None = None

    async def _send(self, websocket, event_type: str, payload: dict) -> None:
        await websocket.send(json.dumps({"type": event_type, "payload": payload}))

    async def run(self) -> None:
        delay = 1
        while True:
            try:
                async with websockets.connect(
                    f"{self.config.stagewire_ws_url}?token={self.config.utility_token}"
                ) as websocket:
                    delay = 1
                    status.update(stagewire="connected")
                    # Ask Mixing Station which console is connected instead of
                    # hardcoding or asking the user to configure a model.
                    console_model = ""
                    try:
                        async with MixingStationClient(
                            self.config.ms_base_url,
                            password=self.config.ms_api_password,
                            user=self.config.ms_api_user,
                        ) as console:
                            info = await console.console_info()
                            model = info.get("currentModel") or info.get("name") or ""
                            manufacturer = info.get("manufacturer") or ""
                            console_model = (
                                f"{manufacturer} {model}".strip() if manufacturer else str(model)
                            )
                            status.update(
                                mixing_station="connected",
                                console_model=console_model,
                                last_error="",
                            )
                    except Exception as exc:  # noqa: BLE001 - informational only
                        logger.warning("could not read console model from Mixing Station: %s", exc)
                        status.update(mixing_station="disconnected", last_error=str(exc))
                    await self._send(
                        websocket,
                        "sync.hello",
                        {
                            "platform": "python",
                            "version": "0.1.0",
                            "console_model": console_model,
                            # "ontime" tells Stagewire this build understands the ontime.* messages.
                            # An older Link ignores them silently, so without this flag the Mic
                            # plan tab could only wait forever; with it, the tab can say "update Link".
                            "capabilities": {"write": ["name", "color"], "ontime": True},
                        },
                    )
                    heartbeat = asyncio.create_task(self._heartbeat(websocket))
                    try:
                        async for raw in websocket:
                            try:
                                message = json.loads(raw)
                            except (TypeError, ValueError):
                                continue
                            if not isinstance(message, dict):
                                continue
                            stop = await self._handle(websocket, message)
                            if stop:
                                return
                            if self.once and self.revision >= 0:
                                return
                    finally:
                        heartbeat.cancel()
                        # A poll task holds the old socket; it must not send on it
                        # after a disconnect or keep running after a revoked token.
                        self._cancel_video_poll()
                        self._cancel_ontime_poll()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - reconnect on any transport error
                logger.warning("disconnected from Stagewire; reconnecting in %ss", delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)

    async def _heartbeat(self, websocket) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            await self._send(websocket, "sync.ping", {})

    async def _handle(self, websocket, message: dict) -> bool:
        event_type = message.get("type")
        payload = message.get("payload") or {}
        if event_type == "sync.ready":
            return False
        if event_type == "sync.revoked":
            logger.error("utility revoked by Stagewire; stopping")
            self._cancel_video_poll()
            self._cancel_ontime_poll()
            return True
        if event_type == "sync.assignment":
            snapshot = payload.get("snapshot") or {}
            self.assignment_id = payload.get("assignment_id")
            self.revision = int(snapshot.get("revision", -1))
            self.desired = {
                int(channel["channel_number"]): {
                    "name": channel.get("name") or "",
                    "color": channel.get("color") or "",
                    "phantom_power": bool(channel.get("phantom_power")),
                    "dca": [int(value) for value in channel.get("dca") or []],
                    "patch": channel.get("patch") or "",
                    "patch_label": channel.get("patch_label") or "",
                    "patch_device": channel.get("patch_device") or "",
                    "patch_family": channel.get("patch_family") or "",
                    "patch_base": int(channel.get("patch_base") or 0),
                    "tap_point": channel.get("tap_point") or "",
                }
                for channel in snapshot.get("channels", [])
                if str(channel.get("channel_number", "")).isdigit()
            }
            self.buses = list(snapshot.get("outputs") or [])
            self.dcas = list(snapshot.get("dcas") or [])
            self.fx = list(snapshot.get("fx") or [])
            error = await self.apply()
            await self._send(
                websocket,
                "sync.status",
                {
                    "assignment_id": self.assignment_id,
                    "applied_revision": self.revision,
                    "last_error": error,
                },
            )
            return False
        if event_type == "list.upsert":
            # Job edits (soft patch, DCA, channel changes) publish list.upsert;
            # ask Stagewire for fresh snapshots instead of going stale.
            await self._send(websocket, "sync.refresh", {})
            return False
        if event_type == "sync.clear_stale":
            cleared = 0
            try:
                async with MixingStationClient(
                    self.config.ms_base_url,
                    password=self.config.ms_api_password,
                    user=self.config.ms_api_user,
                ) as console:
                    cleared = await self.clear_stale(console)
            except Exception as exc:  # noqa: BLE001
                logger.error("clear stale labels failed: %s", exc)
            await self._send(
                websocket, "sync.clear_stale.result", {"utility_id": self.assignment_id, "cleared": cleared}
            )
            return False
        if event_type == "sync.settings":
            remote = payload.get("settings") or {}
            revision = int(payload.get("revision", -1))
            local = load_settings()
            # Local-only values (WebSocket URL, token, API password) are never
            # pushed from Stagewire, so they stay as the operator set them.
            # Only Stagewire connection values stay local; Mixing Station API
            # credentials are deliberately managed from the Stagewire settings UI.
            # hyperdeck-tools settings are operator-local secrets too: a Stagewire
            # settings push must never replace the URL, token or poll interval.
            local_keys = {
                "stagewire_ws_url",
                "utility_token",
                "video_poll_seconds",
                "ontime_poll_seconds",
            }
            for key, value in remote.items():
                if key not in local_keys:
                    local[key] = value
            # A utility may serve audio, video, both (same machine) or neither.
            # Lighting is reserved for a future plugin and is ignored for now.
            if "domains" in remote:
                domains = set(remote.get("domains") or [])
                plugins = []
                if "audio" in domains:
                    plugins.append("mixing_station")
                if "video" in domains:
                    plugins.append("video")
                if "ontime" in domains:
                    plugins.append("ontime")
                local["plugins"] = plugins
            save_settings(local)
            if remote.get("utility_name"):
                status.update(utility_name=str(remote["utility_name"]))
            self.config = Config.load()
            logger.info("applied Stagewire settings revision %s", revision)
            await self._send(websocket, "sync.settings.ack", {"revision": revision})
            return False
        if event_type == "sync.unassign":
            self.desired = {}
            self.assignment_id = None
            self.revision = -1
            logger.info("assignment removed")
            return False
        if event_type == "video.assignment":
            return await self._handle_video_assignment(websocket, payload)
        if event_type == "video.unassign":
            requested = str(payload.get("assignment_id") or "")
            if requested and self.video_assignment_id and requested != self.video_assignment_id:
                return False
            self._cancel_video_poll()
            self.video_snapshot = {}
            self.video_assignment_id = None
            self.video_revision = -1
            self.video_errors = []
            self.video_applied_keys = {}
            status.update(video="unknown")
            logger.info("video assignment removed")
            return False
        if event_type == "video.discover":
            return await self._handle_video_discover(websocket, payload)
        if event_type == "ontime.fetch":
            return await self._handle_ontime_fetch(websocket, payload)
        if event_type == "ontime.watch":
            return await self._handle_ontime_watch(websocket, payload)
        if event_type == "ontime.write":
            return await self._handle_ontime_write(websocket, payload)
        if event_type == "channel.upsert":
            number = payload.get("channel_number")
            if number is not None and self.assignment_id:
                self.desired[int(number)] = {
                    "name": payload.get("source_label") or "",
                    "color": payload.get("color_code") or "",
                }
                error = await self.apply()
                await self._send(
                    websocket,
                    "sync.status",
                    {
                        "assignment_id": self.assignment_id,
                        "applied_revision": self.revision,
                        "last_error": error,
                    },
                )
            return False
        return False

    # --- Ontime (mic plan) ------------------------------------------------------------------
    # Request/response over the one Stagewire socket, like video discovery: every reply carries
    # the request's job/list ids so Stagewire can file it. Link never decides anything here; it
    # reads the rundown, and writes one custom field only on an explicit ontime.write.

    def _ontime_client(self) -> OntimeClient:
        """Seam for tests: they swap in a client on an httpx MockTransport."""
        return OntimeClient(self.config.ontime_base_url)

    @staticmethod
    def _ontime_ref(payload: dict) -> dict:
        return {
            "request_id": str(payload.get("request_id") or ""),
            "job_id": str(payload.get("job_id") or ""),
            "list_id": str(payload.get("list_id") or ""),
        }

    async def _ontime_collect(self, request: dict) -> dict:
        """Read the rundown for one request; always returns a well-formed ``ontime.rundown``."""
        from .plugins import get_plugin

        ref = self._ontime_ref(request)
        plugin = get_plugin("ontime")
        if plugin is None or not self.config.ontime_base_url:
            status.update(ontime="disconnected")
            return {**ref, "ok": False, "error": "Ontime URL not configured"}
        try:
            async with self._ontime_client() as client:
                data = await plugin.fetch(client, request)
        except OntimeClientError as exc:
            status.update(ontime="disconnected")
            return {**ref, "ok": False, "error": str(exc)}
        status.update(ontime="connected")
        return {**ref, **data}

    async def _handle_ontime_fetch(self, websocket, payload: dict) -> bool:
        logger.info("ontime: fetch requested (request %s)", payload.get("request_id"))
        result = await self._ontime_collect(payload)
        if result.get("ok"):
            logger.info("ontime: rundown read, sending to Stagewire")
        else:
            logger.warning("ontime: could not read rundown: %s", result.get("error"))
        await self._send(websocket, "ontime.rundown", result)
        return False

    async def _handle_ontime_watch(self, websocket, payload: dict) -> bool:
        """Replace the watch list; an empty list stops polling."""
        self.ontime_watches = [w for w in payload.get("watches") or [] if isinstance(w, dict)]
        logger.info("ontime: watching %d mic plan(s)", len(self.ontime_watches))
        # Forget revisions of lists no longer watched so a re-added list refetches at once.
        live = {self._ontime_key(w) for w in self.ontime_watches}
        self.ontime_revisions = {k: v for k, v in self.ontime_revisions.items() if k in live}
        self._cancel_ontime_poll()
        if self.ontime_watches:
            self._ontime_poll = asyncio.create_task(self._ontime_watch_loop(websocket))
        return False

    @staticmethod
    def _ontime_key(watch: dict) -> str:
        return f"{watch.get('job_id')}:{watch.get('list_id')}"

    async def _ontime_watch_loop(self, websocket) -> None:
        """Poll the cheap rundown listing and resend a rundown only when its revision moves.

        The first pass after a (re)connect always sends, so Stagewire catches up on edits made
        while Link was offline. Our own accepted write bumps the revision too; Stagewire then
        recomputes, finds nothing to change and shows no new proposal.
        """
        from .plugins import get_plugin

        plugin = get_plugin("ontime")
        if plugin is None:
            return
        while True:
            try:
                for watch in list(self.ontime_watches):
                    if not self.config.ontime_base_url:
                        break
                    key = self._ontime_key(watch)
                    try:
                        async with self._ontime_client() as client:
                            _rid, revision = await plugin.revision(
                                client, str(watch.get("rundown_id") or "") or None
                            )
                    except OntimeClientError as exc:
                        status.update(ontime="disconnected")
                        # Report the outage once; a repeating identical error stays quiet.
                        if self.ontime_revisions.get(key) != ("error", str(exc)):
                            self.ontime_revisions[key] = ("error", str(exc))
                            await self._send(
                                websocket,
                                "ontime.rundown",
                                {**self._ontime_ref(watch), "ok": False, "error": str(exc)},
                            )
                        continue
                    if key in self.ontime_revisions and self.ontime_revisions[key] == revision:
                        status.update(ontime="connected")
                        continue
                    result = await self._ontime_collect(watch)
                    # Only remember the revision once it was actually delivered.
                    self.ontime_revisions[key] = revision if result.get("ok") else None
                    await self._send(websocket, "ontime.rundown", result)
                await asyncio.sleep(max(1, int(self.config.ontime_poll_seconds or 10)))
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the next tick can recover
                status.update(ontime="disconnected")
                logger.warning("ontime watch poll failed: %s", exc)
                await asyncio.sleep(max(1, int(self.config.ontime_poll_seconds or 10)))

    async def _handle_ontime_write(self, websocket, payload: dict) -> bool:
        """Write accepted values; always answers so Stagewire can show per-song outcomes."""
        from .plugins import get_plugin

        ref = self._ontime_ref(payload)
        plugin = get_plugin("ontime")
        logger.info("ontime: write requested for %d song(s)", len(payload.get("writes") or []))
        if plugin is None or not self.config.ontime_base_url:
            reply = {**ref, "ok": False, "error": "Ontime URL not configured", "results": []}
        else:
            try:
                async with self._ontime_client() as client:
                    results = await plugin.write(client, payload)
                reply = {**ref, "ok": True, "results": results}
            except OntimeClientError as exc:
                reply = {**ref, "ok": False, "error": str(exc), "results": []}
        await self._send(websocket, "ontime.write.result", reply)
        return False

    def _cancel_ontime_poll(self) -> None:
        """Stop the watch task before its socket goes away."""
        task = self._ontime_poll
        self._ontime_poll = None
        if task is not None and not task.done():
            task.cancel()

    async def _handle_video_discover(self, websocket, payload: dict) -> bool:
        """Return on-demand discovery results on the very socket that asked.

        Discovery is read-only and independent of hyperdeck-tools/assignments.
        Always answer, even for an unsupported kind or a failed scan, so the
        requester can match the request_id instead of waiting for a timeout.
        """
        request_id = str(payload.get("request_id") or "")
        kind = str(payload.get("kind") or "")
        devices: list[dict] = []
        if kind == "atem":
            try:
                devices = await discover_atem(timeout=DISCOVERY_TIMEOUT)
            except Exception as exc:  # noqa: BLE001 - still send a well-formed result
                logger.warning("ATEM discovery failed: %s", exc)
        elif kind:
            logger.info("unsupported video discovery kind: %s", kind)
        await self._send(
            websocket,
            "video.discover.result",
            {"request_id": request_id, "kind": kind, "devices": devices},
        )
        return False

    async def _handle_video_assignment(self, websocket, payload: dict) -> bool:
        """Store a video snapshot, apply it once, then start telemetry polling."""
        assignment_id = str(payload.get("assignment_id") or "")
        if self.video_assignment_id and assignment_id and assignment_id != self.video_assignment_id:
            self._cancel_video_poll()
            self.video_applied_keys = {}
        self.video_assignment_id = assignment_id or None
        snapshot = payload.get("snapshot") or {}
        self.video_snapshot = snapshot
        try:
            revision = int(snapshot.get("revision", -1))
        except (TypeError, ValueError):
            revision = -1
        self.video_revision = revision
        self.video_errors = []

        error = await self._apply_video()
        self.video_errors = [error] if error else []
        # Only claim the revision when the whole snapshot was applied.
        await self._send(
            websocket,
            "video.status",
            {
                "assignment_id": self.video_assignment_id,
                "applied_revision": -1 if error else revision,
                "last_error": error,
            },
        )
        # Poll even after a failed apply: hyperdeck-tools may come back later.
        self._cancel_video_poll()
        self._video_poll = asyncio.create_task(self._video_telemetry_loop(websocket))
        return False

    async def _apply_video(self) -> str:
        """Diff/push the current video snapshot; return an error string for status."""
        from .plugins import get_plugin
        from .plugins.base import PluginContext

        errors: list[str] = []
        if not self.config.video_base_url or not self.config.video_token:
            errors.append("hyperdeck-tools URL/token not configured")
            status.update(video="disconnected")
            return "; ".join(errors)
        plugin = get_plugin("video")
        if plugin is None:
            errors.append("video plugin unavailable")
            status.update(video="disconnected")
            return "; ".join(errors)
        try:
            async with VideoClient(
                self.config.video_base_url, self.config.video_token
            ) as client:
                await plugin.apply(PluginContext(engine=self, console=client, errors=errors))
        except Exception as exc:  # noqa: BLE001 - report and let telemetry retry
            errors.append(f"hyperdeck-tools unreachable: {exc}")
            status.update(video="disconnected")
        else:
            status.update(video="connected" if not errors else "degraded")
        return "; ".join(errors)

    async def _video_telemetry_loop(self, websocket) -> None:
        """Send read-only device state on the same socket while assigned."""
        from .plugins import get_plugin

        plugin = get_plugin("video")
        if plugin is None:
            return
        while True:
            try:
                await asyncio.sleep(max(1, int(self.config.video_poll_seconds or 10)))
                assignment_id = self.video_assignment_id
                if not assignment_id or not self.config.video_base_url or not self.config.video_token:
                    continue
                errors: list[str] = []
                async with VideoClient(
                    self.config.video_base_url, self.config.video_token
                ) as client:
                    devices = await plugin.collect_telemetry(client, self.video_snapshot, errors)
                await self._send(
                    websocket,
                    "video.telemetry",
                    {
                        "assignment_id": assignment_id,
                        "revision": self.video_revision,
                        "devices": devices,
                    },
                )
                self.video_errors = errors
                status.update(video="degraded" if errors else "connected")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the next tick can recover
                status.update(video="disconnected")
                logger.warning("video telemetry poll failed: %s", exc)

    def _cancel_video_poll(self) -> None:
        """Stop any in-flight telemetry task before its socket goes away."""
        task = self._video_poll
        self._video_poll = None
        if task is not None and not task.done():
            task.cancel()

    async def _set(self, console, path, value, value_format, label, errors) -> bool:
        """Write one parameter; return True if writes must stop (permission denied)."""
        try:
            await console.set_value(path, value, value_format)
            return False
        except PermissionError as exc:
            self.write_blocked = str(exc)
            logger.error("%s", exc)
            return True
        except Exception as exc:  # noqa: BLE001 - keep applying the other channels
            errors.append(f"{label}: {exc}")
            return False

    async def clear_stale(self, console) -> int:
        from .plugins import get_plugin

        plugin = get_plugin("mixing_station")
        if plugin is None:
            return 0
        from .plugins.base import PluginContext

        return await plugin.clear_stale(PluginContext(engine=self, console=console))

    def _route_id(self, console, routing: dict, wanted: dict) -> int | None:
        """Resolve a Stagewire patch connector to a console routing enum id."""
        for label in (wanted.get("patch"), wanted.get("patch_label")):
            if label:
                found = routing.get(console.normalise_socket(label))
                if found is not None:
                    return found
        import re

        match = re.search(r"\d+", f"{wanted.get('patch_label') or ''} {wanted.get('patch') or ''}")
        if match:
            number = int(match.group())
            # The family comes from Stagewire's dSnake cabling where known,
            # otherwise from the device name, otherwise from config.
            family = str(wanted.get("patch_family") or "")
            device = str(wanted.get("patch_device") or "").lower()
            if family:
                prefix = family
                if prefix.lower().startswith("dsnake"):
                    number += int(wanted.get("patch_base") or 0)
            elif "ar84" in device:
                prefix = "dSnakeExp"
            elif any(token in device for token in ("ar2412", "ab168", "dsnake", "stagebox")):
                prefix = "dSnake"
            elif "local" in device:
                prefix = "Local"
            else:
                prefix = self.config.routing_prefix or "dSnake"
            offset = int(self.config.routing_local_offset or 0)
            candidates = [
                f"{prefix} {number}",
                f"{prefix} {number:02d}",
                f"Lcl {number + offset}",
                f"Local {number + offset}",
            ]
            for candidate in candidates:
                found = routing.get(console.normalise_socket(candidate))
                if found is not None:
                    return found
        return None

    async def _write_strip(self, console, index, name, color, label, errors) -> bool:
        """Write name/colour on any console strip (bus, DCA, FX)."""
        if name:
            path = f"ch.{index}.cfg.name"
            before = await console.get_value(path)
            if before is not None and str(before) != name:
                if await self._set(console, path, name, "string", f"{label} name", errors):
                    return True
        color_id = map_gld_colour(color)
        if color_id is not None:
            path = f"ch.{index}.cfg.color"
            before = await console.get_value(path)
            if before is not None and not self._same_color(before, color_id):
                if await self._set(console, path, color_id, "int", f"{label} colour", errors):
                    return True
        return False

    @staticmethod
    def _same_color(before, color_id: int) -> bool:
        # Mixing Station reports colours as floats (e.g. 2.0), the scene as ints.
        try:
            return abs(float(before) - float(color_id)) < 0.5
        except (TypeError, ValueError):
            return str(before) == str(color_id)

    async def apply(self) -> str:
        from .plugins import get_plugin
        from .plugins.base import PluginContext

        errors: list[str] = []
        if self.write_blocked:
            return self.write_blocked
        async with MixingStationClient(
            self.config.ms_base_url,
            password=self.config.ms_api_password,
            user=self.config.ms_api_user,
        ) as console:
            try:
                await console.check()
            except Exception as exc:  # noqa: BLE001
                status.update(mixing_station="disconnected", last_error=str(exc))
                return f"Mixing Station unreachable: {exc}"
            current: dict[int, dict] = {}
            for number in sorted(self.desired):
                current[number] = await console.get_channel(number - 1)
            self.current = current
            self._snapshot(current)
            status.update(mixing_station="connected", last_error="")

            if self.dry_run:
                for number, wanted in self.desired.items():
                    logger.info("dry-run ch %s: %s -> %s", number, current.get(number), wanted)
                return ""

            for key in self.config.plugins or ["mixing_station"]:
                plugin = get_plugin(key)
                if plugin is None:
                    errors.append(f"unknown plugin: {key}")
                    continue
                blocked = await plugin.apply(PluginContext(engine=self, console=console, errors=errors))
                if blocked:
                    return self.write_blocked
        return "; ".join(errors)

    def _snapshot(self, current: dict[int, dict]) -> None:
        """Keep a local copy of previous console values before any write."""
        path = Path("stagewire-sync-snapshot.json")
        if path.exists():
            return
        try:
            path.write_text(json.dumps(current, indent=2), encoding="utf-8")
        except OSError:
            logger.warning("could not write local snapshot")
