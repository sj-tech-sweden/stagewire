"""WebSocket client and diff/apply engine."""

import asyncio
import json
import logging
import socket
import ssl
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import websockets
from websockets.exceptions import InvalidURI

from . import status
from .atem_discovery import DEFAULT_TIMEOUT as DISCOVERY_TIMEOUT
from .atem_discovery import discover as discover_atem
from .config import (
    LOG_LEVELS,
    Config,
    log_level_locked,
    resolve_log_level,
    running_log_level,
)
from .console_caps import ConsoleCaps
from .console_caps import probe as probe_console
from .console_names import fit_name
from .fade import is_fadeable, lerp, quantize
from .live_names import effective_names, managed_channels
from .mixer_meters import MixerMeters
from .mixer_status import read_mutes
from .mixer_switches import MixerSwitches
from .ms_client import MixingStationClient
from .ontime_client import OntimeClient, OntimeClientError
from .presets import (
    FadePlan,
    build_snap_blob,
    classify,
    describable,
    differences,
    flatten_blob,
    plan_actions,
    plan_definitions,
    retarget,
)
from .settings_ui import load_settings, reported_settings, save_settings
from .state import load_state, save_state
from .video_client import VideoClient

logger = logging.getLogger(__name__)


def ssl_context_for(url: str) -> ssl.SSLContext | None:
    """TLS context for a ``wss://`` URL, trusting the bundled certifi CA list.

    ``websockets`` verifies with Python's default context, which on a PyInstaller build of macOS
    has no system certificates to read, so every ``wss://`` connection to a normally certified
    server fails verification. certifi ships with httpx (already a dependency, and what Link's
    REST calls use), so both transports trust the same roots. ``ws://`` needs no context.
    """
    if not url.lower().startswith("wss://"):
        return None
    import certifi

    return ssl.create_default_context(cafile=certifi.where())


def describe_connection_error(exc: BaseException) -> str:
    """A one-line, actionable reason for a failed Stagewire connection.

    The usual causes (wrong URL, rejected token, certificate or DNS trouble) each surface as a
    different exception; their own messages are terse, so the common ones get a hint.
    """
    if isinstance(exc, ssl.SSLCertVerificationError):
        return f"TLS certificate not trusted ({exc.verify_message}); check the URL's host and clock"
    if isinstance(exc, socket.gaierror):
        return f"cannot resolve the Stagewire host ({exc}); check the WebSocket URL"
    if isinstance(exc, ConnectionRefusedError):
        return "connection refused; check the WebSocket URL and port"
    status_code = getattr(getattr(exc, "response", None), "status_code", None)
    if status_code in (401, 403):
        return f"Stagewire rejected the token (HTTP {status_code}); copy it again from Sync utilities"
    if status_code == 404:
        return "HTTP 404: the URL is not Stagewire's sync socket (expected .../api/v1/ws/sync-utilities)"
    if status_code is not None:
        return f"Stagewire answered HTTP {status_code} instead of opening the socket"
    code = getattr(getattr(exc, "rcvd", None), "code", None)
    if code == 1008:
        return "Stagewire closed the socket (policy): the token is revoked or not valid"
    if isinstance(exc, InvalidURI):
        return f"invalid WebSocket URL ({exc}); it must start with wss:// or ws://"
    return f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__


HEARTBEAT_SECONDS = 30

# Reported in sync.hello so Stagewire can tell an out-of-date Link from a current one. Bump it
# together with ``LATEST_LINK_PROTOCOL`` in api/app/domains/sync/schemas.py whenever Link gains a
# message or behaviour Stagewire relies on (2: live per-song mic names; 3: a per-write ``key`` so
# one ontime.write can fill a second field, the mic-changes field; 4: person presets; 5: learning
# from the show; 6: `names` in ontime.live, so presets work with live names switched off;
# 7: `sync.restart`, so Stagewire can restart Link remotely; 8: `capabilities.console`, what the
# connected mixer supports (colours, 48V, DCAs, sends, patching) read from Mixing Station, and
# colours / 48V / patch sockets written from it instead of GLD constants; 9: an ontime fetch for a
# rundown Ontime no longer has answers with `code: rundown_missing` and Ontime's real rundown
# list, so the rundown picker can repopulate; 10: stereo linking, i.e. `stereo_role` / `stereo_partner`
# in the channel snapshot, acted on by the sync_stereo setting). 11: person presets can fade between two
# presets (ramp chosen sections over a duration instead of snapping everything at once); the
# `ontime.presets` payload carries `fade_enabled` / `fade_ms` / `fade_sections`.
# 12: FreeShow bridge (removed again in #385; the protocol number stays).
# 13: Shure wireless integration (issue #198) — shure.assignment / shure.status / shure.discover
# messages, the capabilities.shure flag and per-channel CHAN_NAME modes over TCP 2202.
# 14: showday display screens (issue #199) — ontime.playback: the running event and its timer, so
# a screen can count down the current block.
# 15: transmitter battery bars per Shure channel (`battery_bars` in shure.status), for the screens'
# wireless health widget.
# 16: channel mute state (`mixer.status`) for the screens' mixer widget, read from Mixing Station.
# 17: `freeshow.live` for the screens (FreeShow bridge, removed in #385).
# 18: `ontime.playback` carries the running order (`schedule`) and the custom field labels, so the
# screens' run of show and custom fields do not depend on the mic plan having read the rundown.
# 19: Ontime is followed for any watched plan. Before, a Link whose assigned list did not match the
# watched plan sent no timer or running order, so the screens' clock and run of show went stale.
# 20: bus names are placed from the console's real strip layout. A GLD's two native stereo inputs
# are listed by Mixing Station as the type "Aux", so older Links wrote stereo aux names onto them
# (strips 45-48) and never named the stereo matrixes; a fixed Link is needed for correct names. A
# console with no stereo-link switch (a GLD, which only gangs) also gets a pair's name on both legs.
# 21: buses that find no strip on the console (more stereo auxes than a GLD has stereo mixes, a
# mono matrix on a console with none) are reported in the error line Link sends as
# sync.status.last_error; before they were only written to Link's own log. Native stereo inputs
# take two Stagewire channel numbers (GLD-80 ST 1 = 45/46, ST 2 = 47/48) and are mapped onto the
# console's one stereo strip each (ConsoleCaps.strip_index).
# 22: `mixer.levels` (issue #341): live meter levels for the screens, sent only while Stagewire holds
# a `mixer.meters` lease for the list (a screen with a meter widget is online). A stereo strip's
# two legs each get their own side.
# 23: `mixer.selection` (issue #339): the input channel in PAFL on the console, read from Mixing
# Station's `ch.N.solo`, so the channel list can follow it. Sent when it changes; empty when no
# input or several are in PAFL.
# 24: `mixer.demand` (issue #343): Stagewire asks for mixer data for the assigned list while a screen
# with a mixer widget is online and the list's "mixer data without a mic plan" switch is on. With no
# live mic plan for the list, Link then reads and sends mutes, signal and meters for its channels,
# and stops when the demand runs out. An older Link ignores it, so those screens stay empty.
# 25: a running line check (issue #344) holds a `mixer.demand` for up to 2 hours, and a shorter
# demand never cuts a longer one; a protocol-24 Link capped every demand at 2 minutes.
# 26: `sync.drift.request` / `sync.drift.result` (issue #345): Link reads names, 48V and patch from
# the console and reports where they differ from the assigned list. `sync.drift.fix` /
# `sync.drift.fixed` writes one reported field as Stagewire has it (the user's pick per row).
# 27: Shure discovery also sweeps TCP 2202 over an IP range (the laptop's own /24s, or the
# `ranges` text in `shure.discover`) and sends `shure.discover.progress` while it runs, so a
# receiver on another network card can be found and the operator sees what is being scanned.
# 28: `log_level` in the settings Stagewire pushes, applied at once (the env var still overrides it).
# 29: PAFL and live mute messages from Mixing Station are read when they come without ``/val`` in
# their path (a GLD answers that way). Before, `mixer.selection` (follow console) never fired.
# 30: `log_level` (the running level) in the hello capabilities and the settings ack, so Stagewire
# shows the level this Link is actually logging at.
# 31: `settings` in the hello capabilities: the saved values of the settings the Stagewire dialog edits,
# so the dialog shows what Link has (the last one reported). Reported on connect and after a save.
# 32: the console check lists values the console did not answer (`unchecked`) instead of reporting
# the console as matching; older Links just say "matches" when a value could not be read.
# 33: the console is written only by a Send to utility (a replayed list on reconnect is adopted for
# the console check but not written), an edit in Stagewire is staged, and a mic plan's live names
# are written only while the plan is running. Older Links write on every connect.
# 34: `lighting.scan` / `lighting.scan.result`: a few seconds of read-only listening for Art-Net
# nodes (one ArtPoll) and the DMX heard per universe (Art-Net and sACN), for the Lights tab's
# network check. An older Link ignores the request, so Stagewire asks it to update instead.
# 35: `lighting.rdm` / `lighting.rdm.progress` / `lighting.rdm.result`: the read-only RDM patch check
# (lighting_rdm.py): ArtTodRequest for the job's universes, then RDM GETs (address, footprint,
# personality, labels) for every device the nodes report. A read never sends an RDM SET.
# 36: `lighting.rdm.set` / `lighting.rdm.set.result`: set ONE device's DMX start address by RDM
# (lighting_rdm.set_address), picked and confirmed by an editor in Stagewire, then read it back.
# The only RDM SET Link sends; refused while an RDM read is running.
# 37: `lighting.identify` (start/stop) / `lighting.identify.status`: flash one fixture's identify
# channels over sACN at priority 200 while repeating the console's frame (lighting_identify.py);
# stops on request, when its time runs out, or when the connection to Stagewire drops.
# 38: the RDM check also reads device and lamp hours, lamp strikes and state, and status messages
# (only PIDs the device lists in SUPPORTED_PARAMETERS) for the lamp check (#398).
# 39: `lighting.monitor` (watch/stop) / `lighting.monitor.frame`: live DMX levels per universe while
# someone has the view open (lighting_monitor.py, #399). Listen only.
# 40: the monitor keeps up to 16 universes at once (was 4), so Stagewire's 3D view can draw a whole
# rig's live light from it.
# 41: `lighting.monitor` takes an optional `rate` (updates a second, up to 30), so the 3D view's
# live light can move as smoothly as the device draws instead of 10 times a second.
LINK_PROTOCOL = 41

# Where a new Link is downloaded when Stagewire names no other page in sync.ready.
DEFAULT_DOWNLOAD_URL = "https://github.com/sj-tech-sweden/stagewire/releases/latest"


def update_notice(payload: dict) -> dict:
    """The status fields for the "a newer Link is out" notice, from a sync.ready payload.

    Stagewire sends the newest protocol it knows (``latest_protocol``) and where to get Link
    (``download_url``). Only an http(s) link is kept, so a bad value cannot become a script link on
    the settings page. An older Stagewire sends neither: no notice.
    """
    latest = payload.get("latest_protocol")
    if not isinstance(latest, int) or isinstance(latest, bool):
        return {"update_available": False, "latest_protocol": 0, "download_url": ""}
    url = str(payload.get("download_url") or "").strip()
    if not url.lower().startswith(("https://", "http://")) or len(url) > 2000:
        url = DEFAULT_DOWNLOAD_URL
    return {
        "update_available": latest > LINK_PROTOCOL,
        "latest_protocol": latest,
        "download_url": url,
    }

# A Shure scan's progress goes to Stagewire at most this often (plus its first and last update).
SHURE_PROGRESS_SECONDS = 0.25

# How often the console's mute state is read for the display screens while the switches
# subscription (live mutes, issue #346) is down. Signal is live from the metering subscription.
MIXER_POLL_SECONDS = 2

# How often ontime.playback is re-sent when nothing changed, so a Stagewire that reconnected (or
# a screen that just paired) is never more than this far behind the timer.
PLAYBACK_RESYNC_SECONDS = 5
# Meter levels for the screens (issue #341). They are only sent while Stagewire holds a lease for
# the list (``mixer.meters``), at most every LEVELS_INTERVAL_SECONDS, and only when a value changed
# or LEVELS_RESYNC_SECONDS passed (so a screen can tell a steady level from a lost feed). A lease
# that is not renewed runs out by itself: a Stagewire that went away never leaves meters running.
LEVELS_INTERVAL_SECONDS = 0.2
LEVELS_RESYNC_SECONDS = 1.0
METER_LEASE_DEFAULT_SECONDS = 15.0
METER_LEASE_MAX_SECONDS = 60.0
# Stagewire's demand for mixer data of a list without a mic plan (issue #343). A screen asks for 40 s
# and renews it with each heartbeat (every 15 s); a running line check (issue #344) asks for as long
# as the check can run (2 h) and ends it when the check ends. No demand is held longer than this.
MIXER_DEMAND_DEFAULT_SECONDS = 40.0
MIXER_DEMAND_MAX_SECONDS = 2 * 60 * 60 + 60.0
# Levels are whole dB. Below LEVELS_FLOOR_DB counts as silence and is sent as the floor; the top
# leaves room above Allen & Heath's full scale (+18 on Mixing Station's meter scale).
LEVELS_FLOOR_DB = -60
LEVELS_CEILING_DB = 24

# How long a recalled preset may take to show up when read back. The console answers in a few ms;
# this only bounds a stuck recall (apply is asynchronous and reports nothing).
PRESET_VERIFY_SECONDS = 3.0
# A recall that has changed the channel but stopped short of the wanted values (the console clamped
# one) is done once the channel stays put this long. Measured against Mixing Station's offline GLD model: waiting out the whole verify
# window for every clamped value added 3 s to a cue, per mic.
PRESET_SETTLE_SECONDS = 0.25
# Learning from the show: a tweak must stay put this long before it becomes the person's preset (so a
# fader move in progress is not captured halfway), and tracked mics are checked this often.
LEARN_SETTLE_SECONDS = 3.0
LEARN_POLL_SECONDS = 2.0
# Fade cadence: how often a ramped preset writes its parameters. A fade of ``fade_ms`` is split into
# about ``fade_ms / FADE_STEP_MS`` frames, each writing every chosen parameter at once (concurrently),
# so the console's per-write latency, not this interval, is what can stretch the realized duration.
FADE_STEP_MS = 50
# A learned preset is re-sent (until Stagewire's table echoes it) no sooner than this.
LEARN_RESEND_SECONDS = 10.0


class SyncEngine:
    def __init__(
        self,
        config: Config,
        dry_run: bool = False,
        once: bool = False,
        on_restart: Callable[[], None] | None = None,
    ) -> None:
        self.config = config
        # Called when Stagewire sends ``sync.restart``. None for one-shot runs (``--once``), which
        # have nothing to come back as.
        self.on_restart = on_restart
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
        # Shure wireless integration (issue #198): the plugin owns the per-job receiver
        # mappings; the engine owns ONE cancellable poll task that applies CHAN_NAME and reports
        # lightweight status for every assignment.
        self._shure_poll_task: asyncio.Task | None = None
        # On-demand Shure scan (UDP broadcast + TCP sweep); at most one at a time.
        self._shure_discover_task: asyncio.Task | None = None
        # On-demand lighting network check (lighting_net.scan); at most one at a time.
        self._lighting_scan_task: asyncio.Task | None = None
        # On-demand RDM patch check (lighting_rdm.read); at most one at a time.
        self._lighting_rdm_task: asyncio.Task | None = None
        # One RDM address change at a time (lighting_rdm.set_address).
        self._lighting_rdm_set_task: asyncio.Task | None = None
        self._lighting_rdm_busy_replies: set[asyncio.Task] = set()
        # Identify output (lighting_identify.Identify.run); one at a time, replaced by a new start.
        self._lighting_identify_task: asyncio.Task | None = None
        # Live DMX monitor (lighting_monitor.Monitor): one per Link, renewed by `lighting.monitor`.
        self._lighting_monitor = None
        self._lighting_monitor_task: asyncio.Task | None = None
        self._lighting_monitor_echo: dict = {}
        # Live mic names (see live_names.py). Everything here works without Stagewire: the plan
        # tables and the channel snapshot are cached on disk, and the running song is read from
        # Ontime on the LAN by a loop that outlives any one websocket.
        self.assignment_list_id: str | None = None
        self._cached_assignment: dict | None = (
            None  # the last snapshot, as sent, for the cache
        )
        self.default_names: dict[int, str] = {}  # channel number -> channel-list name
        self.live_plans: dict[str, dict] = {}  # list id -> ontime.live payload
        self.live_touched: set[int] = (
            set()
        )  # strips we ever renamed: restored to default later
        self.live_event_id: str | None = None
        self._live_seen = False  # False until Ontime answered once
        self._playback_key: tuple | None = None  # what ontime.playback last carried
        self._playback_sent_at = 0.0
        self._mixer_polled_at = 0.0
        self._mutes: dict[int, bool] = {}
        self._schedule: dict = {}
        self._schedule_at = 0.0
        self._schedule_event: str | None = None
        self._meters: MixerMeters | None = None
        self._meters_url = ""
        self._switches: MixerSwitches | None = None  # PAFL and mute, one socket
        self._switches_url = ""
        self._selection_sent: dict[str, tuple[int, ...]] = {}  # list id -> PAFL numbers last sent
        self._mixer_sent: dict[str, tuple] = {}  # list id -> the mutes last sent
        self._mixer_sent_at: dict[str, float] = {}
        self._mute_version = 0  # the switches' mute_version last sent (issue #346)
        # Mutes read by the 2 s poll: all of them while the switches socket is down, else only
        # those it has not answered. Live values always win (see _merge_mutes).
        self._polled_mutes: dict[int, bool] = {}
        self._meter_leases: dict[str, float] = {}  # list id -> monotonic time the lease ends
        # list id -> monotonic time Stagewire's ``mixer.demand`` ends (issue #343)
        self._mixer_demand: dict[str, float] = {}
        self._levels_sent: dict[str, tuple] = {}  # list id -> the levels last sent
        self._levels_sent_at: dict[str, float] = {}
        self._live_dirty = (
            False  # names on the console may not match what they should be
        )
        self._live_retry_at = 0.0
        # (channel number, name) pairs the console refused even after fitting: skipped from then
        # on (logged once) so a name it will never take does not turn into a retry loop.
        self._live_rejected: set[tuple[int, str]] = set()
        # Person presets (docs/person-presets.md). The tables Stagewire pushed (blobs, scope, the
        # on switch) are cached on disk like the live tables; ``preset_applied`` records which
        # person's preset each mic carries so a restart mid-show can put mics back.
        self.presets_tables: dict[str, dict] = {}
        self.preset_applied: dict[int, str] = {}
        self._preset_dirty = False
        self._preset_retry_at = 0.0
        self._preset_scopes: list[dict] = []
        # What the connected mixer supports (console_caps.probe), cached per mixer model+firmware.
        # Starts as the legacy GLD assumptions until a probe succeeds.
        self.caps: ConsoleCaps = ConsoleCaps()
        self._caps_key = ""
        # Learning from the show (docs/person-presets.md): what each tracked mic's settings were
        # when last known (after our own recall), a tweak waiting to settle, mics whose person has
        # no preset yet (tracked from the baseline), and learned presets Stagewire has not echoed.
        self.preset_seen: dict[int, dict] = {}
        self._learn_candidate: dict[int, tuple[dict, float]] = {}
        self._learn_adopt: dict[int, str] = {}
        self._learn_unsent: dict[str, dict] = {}
        self._learn_sent_at: dict[
            str, float
        ] = {}  # when each was last sent (memory only)
        self._learn_next = 0.0
        # A restore that could not finish (console unreachable when the list was unassigned): the list
        # whose baselines are still needed, and when to try again.
        self._restore_list_id: str | None = None
        self._restore_retry_at = 0.0
        self._recall_actual: dict | None = None
        # In-flight fade ramps keyed by mic number. A newer cue for a mic cancels the old ramp (it is
        # replaced by a fresh one from the console's live value); see ``_recall`` / ``_run_fade``.
        self._fades: dict[int, asyncio.Task] = {}
        # path -> (max length, ascii only) from the console's own definition, read once.
        self._name_limits: dict[str, tuple[int | None, bool]] = {}
        self._live_task: asyncio.Task | None = None
        self._ws = None  # the current Stagewire socket, only for best-effort reports
        # Running drift reports, kept referenced until done (asyncio only holds weak references to
        # tasks, and a second request must not drop the first one mid-read).
        self._drift_tasks: set[asyncio.Task] = set()

    async def _send(self, websocket, event_type: str, payload: dict) -> None:
        await websocket.send(json.dumps({"type": event_type, "payload": payload}))

    async def run(self) -> None:
        """Run the Stagewire connection plus the local live-names loop that outlives it."""
        self._load_cache()
        self._live_task = asyncio.create_task(self._live_loop())
        self._levels_task = asyncio.create_task(self._levels_loop())
        try:
            await self._run_socket()
        finally:
            self._live_task.cancel()
            self._levels_task.cancel()

    async def _run_socket(self) -> None:
        delay = 1
        while True:
            try:
                async with websockets.connect(
                    f"{self.config.stagewire_ws_url}?token={self.config.utility_token}",
                    ssl=ssl_context_for(self.config.stagewire_ws_url),
                ) as websocket:
                    delay = 1
                    self._ws = websocket
                    # PAFL is only sent on change: a new socket starts with nothing sent.
                    self._selection_sent.clear()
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
                                f"{manufacturer} {model}".strip()
                                if manufacturer
                                else str(model)
                            )
                            await self._ensure_caps(console, info)
                            try:  # which parts of a channel a preset can cover (the UI's checkboxes)
                                self._preset_scopes = await console.preset_scopes()
                            except Exception:  # noqa: BLE001 - presets are optional
                                self._preset_scopes = []
                            status.update(
                                mixing_station="connected",
                                console_model=console_model,
                                # API reachable but nothing selected: say so instead of a blank
                                last_error=""
                                if console_model
                                else "Mixing Station is running but has no console selected",
                            )
                    except Exception as exc:  # noqa: BLE001 - informational only
                        logger.warning(
                            "could not read console model from Mixing Station: %s", exc
                        )
                        status.update(
                            mixing_station="disconnected", last_error=str(exc)
                        )
                    await self._send(
                        websocket, "sync.hello", self._hello_payload(console_model)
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
                        self._ws = None
                        heartbeat.cancel()
                        # A poll task holds the old socket; it must not send on it
                        # after a disconnect or keep running after a revoked token.
                        self._cancel_video_poll()
                        self._cancel_ontime_poll()
                        self._cancel_shure_poll()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - reconnect on any transport error
                # Say why. A silent retry loop is indistinguishable from "working" in a build with
                # no console, and the status page/tray only show what is put in the shared status.
                reason = describe_connection_error(exc)
                status.update(stagewire="disconnected", last_error=reason)
                logger.warning(
                    "cannot reach Stagewire: %s (retrying in %ss)", reason, delay
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)

    def _hello_payload(self, console_model: str) -> dict:
        capabilities = {
            "write": ["name", "color"],
            # "ontime" tells Stagewire this build understands the ontime.* messages.
            # An older Link ignores them silently, so without this flag the Mic
            # plan tab could only wait forever; with it, the tab can say "update Link".
            "ontime": True,
            # live per-song mic names, applied locally from a cached table
            "ontime_live": True,
            "protocol": LINK_PROTOCOL,
            "preset_scopes": self._preset_scopes,
            # what the connected mixer supports; Stagewire shows it on the utilities page
            "console": self.caps.summary(),
            # the level this Link logs at now (env override or saved, as applied); Stagewire shows it
            "log_level": running_log_level(),
            "log_level_locked": log_level_locked(),
            # the saved values Stagewire shows in its Link dialog (protocol 30; never secrets)
            "settings": reported_settings(),
            # protocol 34: the read-only Art-Net / sACN check (lighting_net.py). Always on: it only
            # listens (plus one ArtPoll), so it needs no plugin to be enabled.
            "lighting_scan": True,
            # protocol 35: the read-only RDM patch check (lighting_rdm.py).
            "lighting_rdm": True,
            # protocol 36: set one device's DMX start address by RDM, with read-back.
            "lighting_rdm_set": True,
            # protocol 37: flash a fixture to identify it (sACN, priority 200).
            "lighting_identify": True,
            # protocol 39: live DMX monitor, listen only.
            "lighting_monitor": True,
        }
        # Shure (issue #198): only announce it when the plugin is enabled, so Stagewire does not
        # expect receiver names/status from a Link that cannot talk on TCP 2202.
        if self._shure_active():
            capabilities["shure"] = True
            capabilities["shure_name_modes"] = [
                "disabled",
                "static_patch",
                "dynamic_performer",
            ]
        return {
            "platform": "python",
            # The protocol number doubles as the version: it is the one number that says how new this
            # Link is, and Stagewire compares it against LATEST_LINK_PROTOCOL for the "outdated" badge.
            "version": str(LINK_PROTOCOL),
            "console_model": console_model,
            "capabilities": capabilities,
        }

    async def announce(self) -> None:
        """Re-send the hello after settings were saved, so Stagewire shows what Link runs at now."""
        if self._ws is None:
            return
        try:
            await self._send(self._ws, "sync.hello", self._hello_payload(self.caps.model))
        except Exception:  # noqa: BLE001 - the next connect announces it again
            logger.debug("could not re-announce settings", exc_info=True)

    async def _ensure_caps(self, console, info: dict | None = None) -> bool:
        """Probe the connected mixer unless this model+firmware is already known.

        Returns True when the capabilities changed (a different mixer was selected in Mixing
        Station), so the caller can re-announce them to Stagewire.
        """
        try:
            info = info if info is not None else await console.console_info()
        except Exception:  # noqa: BLE001 - keep what we know; the apply itself will report
            return False
        key = "|".join(
            str(info.get(name) or "")
            for name in ("manufacturer", "currentModel", "firmwareVersion")
        )
        if key == self._caps_key:
            return False
        previous = self.caps
        self.caps = await probe_console(console, info)
        # Only remember the mixer once its parameter list was really read (and a console is
        # selected). A transient failure, or Mixing Station running with no console, must be retried
        # on the next apply instead of freezing the GLD defaults until the model changes.
        if self.caps.probed and info.get("currentModel"):
            self._caps_key = key
        logger.info("console capabilities: %s", self.caps.summary())
        return self.caps != previous

    async def _heartbeat(self, websocket) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            await self._send(websocket, "sync.ping", {})

    async def _handle(self, websocket, message: dict) -> bool:
        event_type = message.get("type")
        payload = message.get("payload") or {}
        if event_type == "sync.ready":
            notice = update_notice(payload)
            if notice["update_available"] and not status.snapshot()["update_available"]:
                logger.warning(
                    "a newer Link is available (protocol %s, this is %s): %s",
                    notice["latest_protocol"],
                    LINK_PROTOCOL,
                    notice["download_url"],
                )
            status.update(**notice)
            return False
        if event_type == "sync.restart":
            # Stagewire's "Restart Link" button. Deferred a moment so this handler returns and the
            # socket can close cleanly before the process is replaced.
            if self.on_restart is None:
                logger.warning("restart requested, but this run cannot restart itself")
                return False
            logger.info("restart requested from Stagewire")
            asyncio.get_running_loop().call_later(0.3, self.on_restart)
            return False
        if event_type == "sync.revoked":
            logger.error("utility revoked by Stagewire; stopping")
            self._cancel_video_poll()
            self._cancel_ontime_poll()
            self._cancel_shure_poll()
            return True
        if event_type == "sync.assignment" and payload.get("replay"):
            # A reconnect or refresh replays the list (protocol 33): adopt it so the console check can
            # compare against it, but write nothing and keep the revision that was last sent. Only a
            # Send to utility (a push, not a replay) writes the console.
            self._ingest_assignment(payload)
            self._save_cache()
            return False
        if event_type == "sync.assignment":
            self._ingest_assignment(payload)
            self.revision = int((payload.get("snapshot") or {}).get("revision", -1))
            self._save_cache()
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
        if event_type == "sync.drift.request":
            # Read only and can take a few seconds on a big list: off the socket loop, so names
            # and meters keep flowing meanwhile (issue #345).
            task = asyncio.create_task(self._report_drift(websocket, payload))
            self._drift_tasks.add(task)
            task.add_done_callback(self._drift_tasks.discard)
            return False
        if event_type == "sync.drift.fix":
            # One row of the drift report, resolved as "use Stagewire": write that field only.
            task = asyncio.create_task(self._fix_drift(websocket, payload))
            self._drift_tasks.add(task)
            task.add_done_callback(self._drift_tasks.discard)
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
                websocket,
                "sync.clear_stale.result",
                {"utility_id": self.assignment_id, "cleared": cleared},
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
                "ontime_now_poll_seconds",
                # Shure (issue #198): the poll/discovery/meter settings and the enable flag are
                # operator-local. Stagewire only pushes the `shure` domain -> plugin mapping.
                "shure_enabled",
                "shure_poll_seconds",
                "shure_discovery_timeout",
                "shure_meter_rate_ms",
            }
            for key, value in remote.items():
                # An unset level (Stagewire's "not set") leaves the Link's own choice alone.
                if key == "log_level" and str(value or "").upper() not in LOG_LEVELS:
                    continue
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
                if "shure" in domains:
                    plugins.append("shure")
                local["plugins"] = plugins
            save_settings(local)
            # Applied now, not at the next start: an environment override still wins (resolve_log_level).
            logging.getLogger().setLevel(resolve_log_level(local))
            if remote.get("utility_name"):
                status.update(utility_name=str(remote["utility_name"]))
            self.config = Config.load()
            logger.info("applied Stagewire settings revision %s", revision)
            await self._send(
                websocket,
                "sync.settings.ack",
                {"revision": revision, "log_level": running_log_level()},
            )
            await self.announce()
            return False
        if event_type == "sync.unassign":
            # Strips the live names renamed go back to their default BEFORE the defaults are
            # forgotten; afterwards there would be nothing to restore them to and the singer's
            # name would stay on the console for good.
            restore = effective_names(self.default_names, None, None, self.live_touched)
            if restore:
                await self._write_names(restore)
            # Mics carrying a person's preset go back to their baseline too (needs the baselines,
            # so before the tables are dropped below).
            await self._restore_before_forgetting(self.assignment_list_id or "")
            if (
                self._restore_list_id is None
            ):  # a restore still pending keeps its baselines
                self.presets_tables.pop(self.assignment_list_id or "", None)
            self.live_touched = set()
            self.live_plans.pop(self.assignment_list_id or "", None)
            self.desired = {}
            self.default_names = {}
            self._cached_assignment = None
            self.assignment_list_id = None
            self.assignment_id = None
            self.revision = -1
            self._save_cache()
            logger.info("assignment removed")
            return False
        if event_type == "video.assignment":
            return await self._handle_video_assignment(websocket, payload)
        if event_type == "video.unassign":
            requested = str(payload.get("assignment_id") or "")
            if (
                requested
                and self.video_assignment_id
                and requested != self.video_assignment_id
            ):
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
        if event_type == "shure.assignment":
            return await self._handle_shure_assignment(websocket, payload)
        if event_type == "shure.unassign":
            from .plugins import get_plugin

            plugin = get_plugin("shure")
            if plugin is not None:
                plugin.drop_assignment(str(payload.get("job_id") or ""))
            return False
        if event_type == "shure.discover":
            return await self._handle_shure_discover(websocket, payload)
        if event_type == "lighting.scan":
            return self._handle_lighting_scan(websocket, payload)
        if event_type == "lighting.rdm":
            return self._handle_lighting_rdm(websocket, payload)
        if event_type == "lighting.rdm.set":
            return self._handle_lighting_rdm_set(websocket, payload)
        if event_type == "lighting.identify":
            return self._handle_lighting_identify(websocket, payload)
        if event_type == "lighting.monitor":
            return self._handle_lighting_monitor(websocket, payload)
        if event_type == "ontime.fetch":
            return await self._handle_ontime_fetch(websocket, payload)
        if event_type == "ontime.watch":
            return await self._handle_ontime_watch(websocket, payload)
        if event_type == "ontime.live":
            return await self._handle_ontime_live(payload)
        if event_type == "mixer.meters":
            self._handle_meter_lease(payload)
            return False
        if event_type == "mixer.demand":
            self._handle_mixer_demand(payload)
            return False
        if event_type == "ontime.presets":
            return await self._handle_ontime_presets(payload)
        if event_type == "preset.capture":
            return await self._handle_preset_capture(websocket, payload)
        if event_type == "preset.describe":
            return await self._handle_preset_describe(websocket, payload)
        if event_type == "ontime.write":
            return await self._handle_ontime_write(websocket, payload)
        if event_type == "channel.upsert":
            number = payload.get("channel_number")
            if number is not None and self.assignment_id:
                label = payload.get("source_label") or ""
                self._set_default_name(int(number), label)
                self.desired[int(number)] = {
                    "name": label,
                    "color": payload.get("color_code") or "",
                }
                # The edited label is the strip's new *default*. While a song names this mic the
                # live name must still win, so overlay it before ``desired`` is used (writing the bare
                # default here replaced the singer until the next song). Staged only: the console
                # is written by the next Send to utility, not by an edit (protocol 33).
                self._overlay_live()
                self._save_cache()
            return False
        return False

    # --- assignment + live-name state ---------------------------------------------------------

    def _ingest_assignment(self, payload: dict) -> None:
        """Adopt a channel snapshot (from Stagewire, or from the on-disk cache at startup)."""
        snapshot = payload.get("snapshot") or {}
        self._cached_assignment = {
            key: payload.get(key)
            for key in ("assignment_id", "job_id", "list_id", "snapshot")
        }
        self.assignment_id = payload.get("assignment_id")
        self.assignment_list_id = str(payload.get("list_id") or "") or None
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
                # "primary" / "secondary" / "" and the partner's channel number (0 = none), from
                # Stagewire's stereo link; only used when stereo syncing is switched on.
                "stereo_role": channel.get("stereo_role") or "",
                "stereo_partner": int(channel.get("stereo_partner") or 0),
            }
            for channel in snapshot.get("channels", [])
            if str(channel.get("channel_number", "")).isdigit()
        }
        self.buses = list(snapshot.get("outputs") or [])
        self.dcas = list(snapshot.get("dcas") or [])
        self.fx = list(snapshot.get("fx") or [])
        # The snapshot's names are the channel-list defaults; remember them before any live
        # overlay so an idle mic can always go back to its default name.
        self.default_names = {
            n: str(c["name"]) for n, c in self.desired.items() if c["name"]
        }
        self._overlay_live()
        self._live_dirty = True

    def _set_default_name(self, number: int, label: str) -> None:
        """Record a strip's default (channel-list) name, in memory and in the cached snapshot."""
        if label:
            self.default_names[number] = label
        else:
            self.default_names.pop(number, None)
        snapshot = (self._cached_assignment or {}).get("snapshot") or {}
        for channel in snapshot.get("channels") or []:
            if str(channel.get("channel_number")) == str(number):
                channel["name"] = label

    def _live_plan(self) -> dict | None:
        return self.live_plans.get(self.assignment_list_id or "")

    def _overlay_live(self) -> None:
        """Put the running song's names (or the defaults) into ``desired``.

        ``desired`` is what a full apply writes, so this keeps a full re-sync from briefly
        resetting live names to the defaults.
        """
        for number, name in self.default_names.items():
            if number in self.desired:
                self.desired[number]["name"] = name
        names = effective_names(
            self.default_names, self._live_plan(), self.live_event_id, self.live_touched
        )
        for number, name in names.items():
            if number in self.desired:
                self.desired[number]["name"] = name

    def _load_cache(self) -> None:
        """Restore the last channel snapshot and live tables so a restart works offline."""
        cache = load_state()
        assignment = cache.get("assignment")
        if isinstance(assignment, dict):
            try:
                self._ingest_assignment(assignment)
            except (KeyError, TypeError, ValueError):
                logger.warning("ignoring unreadable cached assignment")
        plans = cache.get("live_plans")
        if isinstance(plans, dict):
            self.live_plans = {
                str(k): v for k, v in plans.items() if isinstance(v, dict)
            }
        self.live_touched = {
            int(n) for n in cache.get("live_touched") or [] if str(n).isdigit()
        }
        tables = cache.get("presets_tables")
        if isinstance(tables, dict):
            self.presets_tables = {
                str(k): v for k, v in tables.items() if isinstance(v, dict)
            }
        applied = cache.get("preset_applied")
        if isinstance(applied, dict):
            self.preset_applied = {
                int(n): str(p) for n, p in applied.items() if str(n).isdigit()
            }
        unsent = cache.get("learn_unsent")
        if isinstance(unsent, dict):
            self._learn_unsent = {
                str(k): v for k, v in unsent.items() if isinstance(v, dict)
            }
        if self.preset_applied and not self.assignment_list_id and self.presets_tables:
            # restarted while a restore was still pending: the baselines are in the cached table
            self._restore_list_id = next(iter(self.presets_tables))
        # A restart mid-show: reconcile what the console carries with who is on the mics now.
        self._preset_dirty = bool(self.preset_applied)
        self._overlay_live()
        if self.live_plans or self.live_touched:
            logger.info(
                "restored cached live-name tables for %d list(s)", len(self.live_plans)
            )

    def _save_cache(self) -> None:
        # The snapshot is only cached for the channel-list defaults and numbers the live names
        # need; it is the same data Stagewire sends on every connect.
        save_state(
            {
                "assignment": self._cached_assignment,
                "live_plans": self.live_plans,
                "live_touched": sorted(self.live_touched),
                "presets_tables": self.presets_tables,
                "preset_applied": {str(n): p for n, p in self.preset_applied.items()},
                "learn_unsent": self._learn_unsent,
            }
        )

    # --- live mic names ----------------------------------------------------------------------

    async def _handle_ontime_live(self, payload: dict) -> bool:
        """Adopt a per-song names table from Stagewire; the live loop applies it within a tick."""
        list_id = str(payload.get("list_id") or "")
        if not list_id:
            return False
        self.live_plans[list_id] = payload
        if list_id == self.assignment_list_id:
            self.live_touched |= managed_channels(payload)
            self._overlay_live()
            self._live_dirty = True
            self._preset_dirty = True  # who is on which mic may have changed
        self._save_cache()
        logger.info(
            "ontime: live names %s for %d song(s)",
            "on" if payload.get("enabled") else "off",
            len(payload.get("songs") or {}),
        )
        # Tell Stagewire which song we see right now (it cannot know after a reconnect).
        await self._report_now()
        return False

    async def _refresh_schedule(self, client, event_id: str | None) -> None:
        """Re-read the running order when the event changes, and at least every 30 s."""
        now = time.monotonic()
        if self._schedule and now - self._schedule_at < 30 and event_id == self._schedule_event:
            return
        try:
            self._schedule = await client.schedule()
        except OntimeClientError as exc:
            logger.debug("ontime: running order unavailable: %s", exc)
            return
        self._schedule_at, self._schedule_event = now, event_id

    async def _report_playback(self, snapshot: dict) -> None:
        """Tell Stagewire the timer and running event, for its display screens (issue #199).

        Sent when playback, the event or the duration changes, and every few seconds otherwise.
        The count itself is not sent each tick: a screen counts down from ``current_ms`` as of the
        moment the message arrived. Best-effort, like ontime.now, and it only dedupes what was
        actually sent, so a connection that was down is re-sent in full when it returns.
        """
        websocket = self._ws
        if websocket is None:
            return
        key = (snapshot["playback"], snapshot["event_id"], snapshot["duration_ms"])
        now = time.monotonic()
        if key == self._playback_key and now - self._playback_sent_at < PLAYBACK_RESYNC_SECONDS:
            return
        self._playback_key, self._playback_sent_at = key, now
        for plan in list(self.live_plans.values()):
            try:
                await self._send(
                    websocket,
                    "ontime.playback",
                    {
                        "job_id": str(plan.get("job_id") or ""),
                        "list_id": str(plan.get("list_id") or ""),
                        "playback": snapshot["playback"],
                        "event_id": snapshot["event_id"],
                        "event_title": snapshot["event_title"],
                        "current_ms": snapshot["current_ms"],
                        "duration_ms": snapshot["duration_ms"],
                        "schedule": self._schedule.get("events") or [],
                        "custom_labels": self._schedule.get("custom_labels") or {},
                    },
                )
            except Exception:  # noqa: BLE001 - a lost timer report only leaves the screen stale
                return

    async def _report_mixer(self) -> None:
        """Send Stagewire the mute and signal state of the strips the screens show (issue #199).

        Mute is followed live through the switches subscription (``MixerSwitches``, issue #346),
        and only polled every ``MIXER_POLL_SECONDS`` while that socket is down. Signal comes from
        the console's metering subscription, which is kept open for the watched channels. A report
        goes out when mute or signal changes, and on the usual resync. A console that cannot be
        reached is skipped this round: the screens keep the last state they were sent. A mute
        change between these 1 s rounds goes out from the levels loop (``_report_mutes``).
        """
        websocket = self._ws
        if websocket is None:
            return
        now = time.monotonic()
        lists = self._mixer_lists(now)
        numbers: set[int] = set()
        for _job_id, own in lists.values():
            numbers |= own
        if not numbers:
            # Nothing is wanted (any more): drop the console subscriptions so nothing is read.
            if self._meters is not None:
                self._meters.watch(())
            if self._switches is not None:
                self._switches.watch(())
            # and forget the mutes, so a later demand starts from a fresh read, not old state
            self._mutes = {}
            self._polled_mutes = {}
            self._mixer_polled_at = 0.0
            return
        if self._meters is None or self._meters_url != self.config.ms_base_url:
            if self._meters is not None:
                await self._meters.stop()
            self._meters = MixerMeters(self.config.ms_base_url)
            self._meters_url = self.config.ms_base_url
            self._meters.start()
        self._meters.watch(numbers, self.caps.input_strip)
        self._meters.full_scale_db = self.caps.dbfs_offset  # clip warning (issue #347)
        if self._switches is None or self._switches_url != self.config.ms_base_url:
            if self._switches is not None:
                await self._switches.stop()
            self._switches = MixerSwitches(self.config.ms_base_url)
            self._switches_url = self.config.ms_base_url
            self._switches.start()
        self._switches.watch(numbers, self.caps.input_strip)
        live = self._switches.mutes()
        # Poll what the subscription does not give: everything while its socket is down, and
        # while it is up only the channels it has not answered (a console that never answers a
        # mute subscription must not leave the screens with no mutes at all).
        if live is None:
            missing = numbers
        else:
            missing = {
                n for n in numbers if n not in live and self.caps.input_strip(n) is not None
            }
        if not missing:
            self._polled_mutes = {}
        elif now - self._mixer_polled_at >= MIXER_POLL_SECONDS:
            self._mixer_polled_at = now
            try:
                async with MixingStationClient(
                    self.config.ms_base_url,
                    password=self.config.ms_api_password,
                    user=self.config.ms_api_user,
                ) as console:
                    self._polled_mutes = await read_mutes(
                        console, missing, self.caps.input_strip
                    )
            except Exception as exc:  # noqa: BLE001 - an unreachable console is not an error here
                logger.debug("mixer status: console unavailable: %s", exc)
        self._mutes = self._merge_mutes(live)
        await self._send_mixer_status(lists, now)

    def _merge_mutes(self, live: dict[int, bool] | None) -> dict[int, bool]:
        """Live (subscribed) mutes, with polled ones only for channels the subscription lacks."""
        if live is None:
            return dict(self._polled_mutes)
        return {**{n: m for n, m in self._polled_mutes.items() if n not in live}, **live}

    async def _report_mutes(self) -> None:
        """Send a mute change the switches subscription just saw, without waiting for the 1 s
        round (issue #346). Cheap when nothing changed: one integer comparison."""
        switches = self._switches
        if self._ws is None or switches is None or switches.mute_version == self._mute_version:
            return
        self._mute_version = switches.mute_version
        live = switches.mutes()
        if live is None:
            return  # the socket dropped: the 1 s round polls instead
        self._mutes = self._merge_mutes(live)
        now = time.monotonic()
        await self._send_mixer_status(self._mixer_lists(now), now)

    async def _send_mixer_status(self, lists: dict[str, tuple[str, set[int]]], now: float) -> None:
        """``mixer.status`` per list whose mutes or signal changed, or whose resync is due."""
        websocket = self._ws
        if websocket is None or self._meters is None:
            return
        for list_id, (job_id, own) in lists.items():
            watched = sorted(own & set(self._mutes))
            if not watched:
                continue
            channels = [
                {
                    "number": n,
                    "muted": self._mutes[n],
                    "signal": self._meters.signal(n, now),
                    "clip": self._meters.clip(n, now),
                }
                for n in watched
            ]
            key = tuple((c["number"], c["muted"], c["signal"], c["clip"]) for c in channels)
            if (
                self._mixer_sent.get(list_id) == key
                and now - self._mixer_sent_at.get(list_id, 0.0) < PLAYBACK_RESYNC_SECONDS
            ):
                continue
            self._mixer_sent[list_id], self._mixer_sent_at[list_id] = key, now
            try:
                await self._send(
                    websocket,
                    "mixer.status",
                    {
                        "job_id": job_id,
                        "list_id": list_id,
                        "channels": channels,
                    },
                )
            except Exception:  # noqa: BLE001 - the next change or resync sends it again
                return

    def _mixer_lists(self, now: float | None = None) -> dict[str, tuple[str, set[int]]]:
        """``{list id: (job id, channel numbers)}`` whose mixer data Stagewire wants now.

        Every live mic plan, with the channels it uses. And the assigned list while Stagewire's
        ``mixer.demand`` holds, with all its channels: a screen with a mixer widget is online and
        the list's "without a mic plan" switch is on (issue #343), or a line check runs (issue
        #344, which must hear every channel, not only the plan's). Without either, nothing is read.
        """
        lists: dict[str, tuple[str, set[int]]] = {}
        for list_id, plan in self.live_plans.items():
            numbers = managed_channels(plan, any_names=True)
            if numbers:
                key = str(plan.get("list_id") or list_id)
                lists[key] = (str(plan.get("job_id") or ""), numbers)
        now = time.monotonic() if now is None else now
        for list_id, ends in list(self._mixer_demand.items()):
            if ends <= now:
                self._mixer_demand.pop(list_id, None)
        assigned = self.assignment_list_id
        if assigned and assigned in self._mixer_demand and self.desired:
            job_id = str((self._cached_assignment or {}).get("job_id") or "")
            planned = lists.get(assigned, (job_id, set()))
            lists[assigned] = (planned[0] or job_id, planned[1] | set(self.desired))
        return lists

    def _handle_mixer_demand(self, payload: dict, now: float | None = None) -> None:
        """Start, renew or end Stagewire's demand for a list's mixer data (issue #343).

        Renewed by every heartbeat of a screen that shows a mixer widget; without renewals it runs
        out by itself. Only the assigned list is ever served from it (``_mixer_lists``).
        """
        list_id = str(payload.get("list_id") or "")
        if not list_id:
            return
        if payload.get("want") is not True:
            self._mixer_demand.pop(list_id, None)
            return
        ttl = payload.get("ttl_seconds")
        if isinstance(ttl, bool) or not isinstance(ttl, (int, float)) or ttl <= 0:
            ttl = MIXER_DEMAND_DEFAULT_SECONDS
        now = time.monotonic() if now is None else now
        # Never shortens a longer demand already held: a screen's 40 s must not cut a line check's.
        ends = now + min(float(ttl), MIXER_DEMAND_MAX_SECONDS)
        self._mixer_demand[list_id] = max(ends, self._mixer_demand.get(list_id, 0.0))

    def _handle_meter_lease(self, payload: dict, now: float | None = None) -> None:
        """Start, renew or end the meter levels for one list (issue #341).

        Stagewire grants a lease while a screen with a meter widget is online and renews it with
        every ``mixer.status``. Without a renewal the lease runs out by itself.
        """
        list_id = str(payload.get("list_id") or "")
        if not list_id:
            return
        if payload.get("want") is not True:
            self._meter_leases.pop(list_id, None)
            return
        ttl = payload.get("ttl_seconds")
        if isinstance(ttl, bool) or not isinstance(ttl, (int, float)) or ttl <= 0:
            ttl = METER_LEASE_DEFAULT_SECONDS
        now = time.monotonic() if now is None else now
        self._meter_leases[list_id] = now + min(float(ttl), METER_LEASE_MAX_SECONDS)

    async def _levels_loop(self) -> None:
        """Send meter levels while a lease is held. Separate from the 1 s live loop: meters move
        five times a second, and nothing here may slow the names that loop writes."""
        while True:
            try:
                await self._report_levels()
            except Exception:
                logger.exception("mixer levels: iteration failed; continuing")
            try:
                await self._report_selection()
            except Exception:
                logger.exception("mixer selection: iteration failed; continuing")
            try:
                await self._report_mutes()
            except Exception:
                logger.exception("mixer mutes: iteration failed; continuing")
            await asyncio.sleep(LEVELS_INTERVAL_SECONDS)

    async def _report_levels(self, now: float | None = None) -> None:
        websocket = self._ws
        if websocket is None or self._meters is None or not self._meter_leases:
            return
        now = time.monotonic() if now is None else now
        lists = self._mixer_lists(now)
        for list_id, ends in list(self._meter_leases.items()):
            if ends <= now:
                self._meter_leases.pop(list_id, None)
                self._levels_sent.pop(list_id, None)
                continue
            entry = lists.get(list_id)
            if entry is None or not entry[1]:
                continue
            job_id, own = entry
            numbers = sorted(own)
            readings = self._meters.levels(numbers, now)
            channels = []
            for number in numbers:
                reading = readings.get(number)
                if reading is None:
                    # No fresh reading: the screen greys the meter out instead of showing silence.
                    channels.append({"number": number, "level": None, "peak": None})
                else:
                    level, peak = reading
                    channels.append(
                        {"number": number, "level": _whole_db(level), "peak": _whole_db(peak)}
                    )
            key = tuple((c["number"], c["level"], c["peak"]) for c in channels)
            if (
                self._levels_sent.get(list_id) == key
                and now - self._levels_sent_at.get(list_id, 0.0) < LEVELS_RESYNC_SECONDS
            ):
                continue
            self._levels_sent[list_id], self._levels_sent_at[list_id] = key, now
            try:
                await self._send(
                    websocket,
                    "mixer.levels",
                    {
                        "job_id": job_id,
                        "list_id": list_id,
                        "channels": channels,
                    },
                )
            except Exception:  # noqa: BLE001 - the next frame sends it again
                return

    async def _report_selection(self) -> None:
        """Tell Stagewire which input channel is in PAFL, per list, when it changes (issue #339).

        Runs in the fast levels loop so a PAFL press shows within a fraction of a second. Nothing is
        sent while the state is unknown (Mixing Station not reached, or not every watched strip has
        answered yet): an unknown state must not clear or move anyone's selection. The numbers are
        only those of the list itself, so a PAFL on a channel another list owns reads as none here.
        """
        websocket = self._ws
        if websocket is None or self._switches is None:
            return
        selected = self._switches.selection()
        if selected is None:
            return
        for list_id, (job_id, own) in self._mixer_lists().items():
            numbers = tuple(n for n in selected if n in own)
            if self._selection_sent.get(list_id) == numbers:
                continue
            logger.info("PAFL selection for list %s: %s", list_id, list(numbers) or "none")
            self._selection_sent[list_id] = numbers
            try:
                await self._send(
                    websocket,
                    "mixer.selection",
                    {
                        "job_id": job_id,
                        "list_id": list_id,
                        "numbers": list(numbers),
                    },
                )
            except Exception:  # noqa: BLE001 - sent again after the socket reconnects
                self._selection_sent.pop(list_id, None)
                return

    async def _report_now(self) -> None:
        """Best-effort: tell Stagewire the running song, for its "Now playing" line only."""
        websocket = self._ws
        if websocket is None or not self._live_seen:
            return
        for plan in list(self.live_plans.values()):
            try:
                await self._send(
                    websocket,
                    "ontime.now",
                    {
                        "job_id": str(plan.get("job_id") or ""),
                        "list_id": str(plan.get("list_id") or ""),
                        "event_id": self.live_event_id,
                    },
                )
            except Exception:  # noqa: BLE001 - a lost report only dims a label in the UI
                return

    async def _live_loop(self) -> None:
        """Follow Ontime's running song and keep the console names in step, with no internet.

        Runs for the life of the process (not per websocket): only Ontime and Mixing Station,
        both on this LAN, are needed. Names are written only when the running song changes, when
        a new table arrives, or after a failed write is retried. One bad iteration (a malformed
        table, a cache oddity) is logged and skipped: this task must outlive any single error, as
        nothing restarts it.
        """
        state: dict = {"client": None, "url": ""}
        try:
            while True:
                try:
                    await self._live_tick(state)
                except Exception:
                    logger.exception("live names: iteration failed; continuing")
                try:
                    await self._report_mixer()
                except Exception:
                    logger.exception("mixer status: iteration failed; continuing")
                await asyncio.sleep(
                    max(1, int(self.config.ontime_now_poll_seconds or 1))
                )
        finally:
            if state["client"] is not None:
                await state["client"].__aexit__()

    async def _live_tick(self, state: dict) -> None:
        plan = self._live_plan()
        # Any watched plan means Ontime is followed: the timer and running order go to the screens
        # (issue #199) even when the assigned list does not match a plan, which used to stop them.
        following = bool(
            managed_channels(plan)
            or any(managed_channels(p) for p in self.live_plans.values())
            or self.live_touched
            or self.preset_applied
            or self._presets_active()  # presets need the running song even with names off
        )
        base = self.config.ontime_base_url
        if following and base:
            try:
                if state["client"] is None or state["url"] != base:
                    if state["client"] is not None:
                        await state["client"].__aexit__()
                    state["client"], state["url"] = self._ontime_client(), base
                snapshot = await state["client"].poll()
                event_id = snapshot["event_id"]
                status.update(ontime="connected")
                await self._refresh_schedule(state["client"], event_id)
                await self._report_playback(snapshot)
                if not self._live_seen or event_id != self.live_event_id:
                    self._live_seen = True
                    self.live_event_id = event_id
                    self._overlay_live()
                    self._live_dirty = True
                    self._preset_dirty = True  # a new cue: apply / restore presets
                    await self._report_now()
            except OntimeClientError as exc:
                # Ontime unreachable is not "show stopped": keep the names as they are.
                status.update(ontime="disconnected")
                logger.warning("ontime: running song unavailable: %s", exc)
                if state["client"] is not None:
                    await state["client"].__aexit__()
                state["client"] = None
        if self._live_dirty and time.monotonic() >= self._live_retry_at:
            # Clear the flag BEFORE writing: a table or song change that arrives while the write is
            # in flight raises it again, and must not be wiped when the write finishes. Only a
            # failed write puts it back (and backs off).
            self._live_dirty = False
            if not await self._apply_live_names():
                self._live_dirty = True
                self._live_retry_at = time.monotonic() + 5
            else:
                self._live_retry_at = 0.0
        if self._preset_dirty and time.monotonic() >= self._preset_retry_at:
            # Same pattern as the names: clear first, so a change that arrives mid-write is kept.
            self._preset_dirty = False
            if not await self._apply_presets():
                self._preset_dirty = True
                self._preset_retry_at = time.monotonic() + 5
            else:
                self._preset_retry_at = 0.0
        if self._restore_list_id and time.monotonic() >= self._restore_retry_at:
            if await self._apply_presets(disable=True, list_id=self._restore_list_id):
                self.preset_applied = {}
                self.presets_tables.pop(self._restore_list_id, None)
                self._restore_list_id = None
                self._save_cache()
                logger.info("presets: the pending restore finished")
            else:
                self._restore_retry_at = time.monotonic() + 5
        if time.monotonic() >= self._learn_next:
            self._learn_next = time.monotonic() + LEARN_POLL_SECONDS
            await self._learn_tick()

    async def _apply_live_names(self) -> bool:
        """Write only the managed strips whose console name differs. True when nothing is left.

        Deliberately not a full ``apply()``: that reads every channel and rewrites colours, DCAs
        and routing, far too heavy (and too invasive) to run at every song change.
        """
        plan = self._live_plan()
        if self.live_event_id is None and not self.live_touched:
            # No mic plan is running and no show renamed a strip: nothing to name, and the console's
            # own names stay as they are (protocol 33; a plan only writes while it is run).
            return True
        names = effective_names(
            self.default_names, plan, self.live_event_id, self.live_touched
        )
        done = await self._write_names(names)
        if done and not managed_channels(plan) and self.live_touched:
            # Live names are off (or the plan is gone) and every strip is back on its default: stop
            # following Ontime instead of polling it for the rest of the process.
            self.live_touched = set()
            self._save_cache()
        return done

    async def _write_names(self, names: dict[int, str]) -> bool:
        """Write ``{channel number: name}`` where the console differs; True when none is left."""
        if not names:
            return True
        if self.write_blocked:
            return True  # Mixing Station refuses writes; retrying every second would only spam
        if self.dry_run:
            logger.info("dry-run live names: %s", names)
            return True
        errors: list[str] = []
        try:
            async with MixingStationClient(
                self.config.ms_base_url,
                password=self.config.ms_api_password,
                user=self.config.ms_api_user,
            ) as console:
                await console.check()
                for number, name in sorted(names.items()):
                    index = self.caps.strip_index(number)
                    if index is None:
                        continue  # the right leg of a native stereo input has no strip
                    if self.caps.placeholder_on_stereo_input(index, name):
                        continue  # keep the name typed on the desk for ST 1 / ST 2
                    path = f"ch.{index}.cfg.name"
                    name = await self._fit_name(console, path, name)
                    if not name:
                        # Nothing in it survives the console's rules (a Cyrillic name on an
                        # ASCII-only desk): leave the strip as it is rather than blank it.
                        if (number, "") not in self._live_rejected:
                            self._live_rejected.add((number, ""))
                            logger.warning(
                                "live names: ch %s: no usable characters, skipped",
                                number,
                            )
                        continue
                    if (number, name) in self._live_rejected:
                        continue
                    if str(await console.get_value(path) or "") == name:
                        continue
                    problems: list[str] = []
                    if await self._set(
                        console, path, name, "string", f"ch {number} name", problems
                    ):
                        return True
                    if problems and "rejected the value" in problems[0]:
                        # A refusal is permanent for this name: say so once and move on instead
                        # of retrying it every few seconds for the rest of the show.
                        self._live_rejected.add((number, name))
                        logger.warning(
                            "live names: %s (skipping it from now on)", problems[0]
                        )
                    else:
                        errors.extend(problems)
        except Exception as exc:  # noqa: BLE001 - Mixing Station may simply be off; retry later
            status.update(mixing_station="disconnected", last_error=str(exc))
            logger.warning("live names: Mixing Station unreachable: %s", exc)
            return False
        if errors:
            logger.warning("live names: %s", "; ".join(errors))
        return not errors

    # --- person presets ----------------------------------------------------------------------

    async def _handle_ontime_presets(self, payload: dict) -> bool:
        """Adopt the presets / baselines table Stagewire pushed; applied on the next tick."""
        list_id = str(payload.get("list_id") or "")
        if not list_id:
            return False
        if self._learn_unsent and list_id == self.assignment_list_id:
            people = dict(payload.get("people") or {})
            for person, item in list(self._learn_unsent.items()):
                same = json.dumps(people.get(person), sort_keys=True) == json.dumps(
                    item["blob"], sort_keys=True
                )
                if same or not payload.get("learn"):
                    # Stagewire has it (or will not take learned presets): nothing left to send
                    self._learn_unsent.pop(person, None)
                else:
                    people[person] = item[
                        "blob"
                    ]  # ours is newer than the table it just sent
            payload = {**payload, "people": people}
        self.presets_tables[list_id] = payload
        self._preset_dirty = True
        self._save_cache()
        await self._flush_learned()
        logger.info(
            "presets: %s, %d person preset(s), %d baseline(s)",
            "on" if payload.get("enabled") else "off",
            len(payload.get("people") or {}),
            len(payload.get("baselines") or {}),
        )
        return False

    async def _handle_preset_capture(self, websocket, payload: dict) -> bool:
        """Read one channel's settings from the console and send them to Stagewire.

        Read only: ``create`` snapshots a channel and changes nothing. Always answers, so the tab
        never waits on a Link that could not reach the console.
        """
        ref = {
            "request_id": str(payload.get("request_id") or ""),
            "job_id": str(payload.get("job_id") or ""),
            "list_id": str(payload.get("list_id") or ""),
        }
        try:
            number, scope = int(payload["channel_number"]), int(payload["scope"])
            async with MixingStationClient(
                self.config.ms_base_url,
                password=self.config.ms_api_password,
                user=self.config.ms_api_user,
            ) as console:
                blob = await console.create_channel_preset(number - 1, scope)
            reply = {**ref, "ok": True, "blob": blob}
            logger.info("presets: captured channel %s (scope %s)", number, scope)
        except Exception as exc:  # noqa: BLE001 - reported to the tab instead
            logger.warning("presets: capture failed: %s", exc)
            reply = {**ref, "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
        await self._send(websocket, "preset.captured", reply)
        return False

    async def _handle_preset_describe(self, websocket, payload: dict) -> bool:
        """Describe the editable parameters of a channel for the preset editor (read only).

        Reads the channel once to learn which settings its blob carries, then asks the console for
        each one's description (title, unit, min, max, step). Always answers.
        """
        ref = {
            "request_id": str(payload.get("request_id") or ""),
            "job_id": str(payload.get("job_id") or ""),
            "list_id": str(payload.get("list_id") or ""),
        }
        try:
            number, scope = int(payload["channel_number"]), int(payload["scope"])
            async with MixingStationClient(
                self.config.ms_base_url,
                password=self.config.ms_api_password,
                user=self.config.ms_api_user,
            ) as console:
                blob = await console.create_channel_preset(number - 1, scope)
                wanted = describable(blob.get("data") or {})
                paths, assignments = plan_definitions(number - 1, wanted)
                gate = asyncio.Semaphore(8)  # a few at a time, not all at once

                async def one(cache: str, path: str):
                    async with gate:
                        return cache, await console.parameter_definition(path)

                found = dict(
                    await asyncio.gather(*(one(c, p) for c, p in paths.items()))
                )
            sections: dict[str, dict] = {}
            for section, key, cache in assignments:
                spec = found.get(cache)
                if (
                    spec
                ):  # a setting the console does not describe is simply not editable
                    sections.setdefault(section, {})[key] = {
                        k: spec[k]
                        for k in ("title", "type", "unit", "min", "max", "delta")
                        if k in spec
                    }
            reply = {**ref, "ok": True, "sections": sections}
        except Exception as exc:  # noqa: BLE001 - reported to the tab instead
            logger.warning("presets: describe failed: %s", exc)
            reply = {**ref, "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
        await self._send(websocket, "preset.described", reply)
        return False

    async def _recall(
        self, console, number: int, blob: dict, *, fade: FadePlan | None = None
    ) -> str:
        """Apply ``blob`` to mic ``number``: ramp the chosen sections, or snap everything.

        With a ``fade`` plan whose sections are non-empty, the fadeable leaves of those sections are
        ramped from the console's live value to the target while everything else is recalled
        atomically (a section a console cannot set live, e.g. EQ bands on a Qu, is silently kept in
        the atomic part). The ramp runs as its own task so a later cue for the same mic cancels it and
        starts a fresh ramp from wherever the console is now — option 1: the mic is always converging
        on a valid preset, never left frozen between two. Restores (person -> baseline) fade the same
        way. Without a usable fade plan, or when one cannot be built, the original atomic recall runs.
        """
        # A newer cue (or a switch back to instant) cancels any in-flight fade for this mic first.
        prior = self._fades.pop(number, None)
        if prior is not None:
            prior.cancel()
        if fade and fade.sections:
            plan = await self._prepare_fade(console, number, blob, fade)
            if plan is not None:
                self._recall_actual = blob.get("data")
                self._fades[number] = asyncio.create_task(self._run_fade(number, plan))
                return "ok"
        return await self._recall_atomic(console, number, blob)

    async def _prepare_fade(
        self, console, number: int, blob: dict, fade: FadePlan
    ) -> dict | None:
        """Build the ramp plan (read-only): the snap blob plus the fade leaves from live values.

        Returns ``None`` when there is nothing to ramp (no chosen section is both numeric and live
        -settable here), so the caller falls back to the atomic recall. ``console`` is only read here;
        the writes happen in ``_run_fade`` on its own client so the ramp can outlive the cue pass.
        """
        index = number - 1
        data = blob.get("data") or {}
        if not data:
            return None
        leaves = flatten_blob(index, data)
        fade_sections = set(fade.sections)
        # Leave candidates: numeric leaves inside a section the operator chose to fade.
        candidates = [
            l
            for l in leaves
            if l["section"] in fade_sections and is_fadeable(l["value"])
        ]
        if not candidates:
            return None
        # Confirm each candidate is actually settable on this console (a Qu cannot set EQ bands
        # per-parameter, so those stay in the atomic recall and snap). A section the API refuses is
        # dropped from the ramp rather than failing the whole fade.
        confirmed = []
        for leaf in candidates:
            try:
                spec = await console.parameter_definition(leaf["console_path"])
            except Exception:  # noqa: BLE001 - treat any probe failure as "not settable here"
                spec = None
            if spec:
                confirmed.append(leaf)
        if not confirmed:
            return None
        snap_blob = build_snap_blob(blob, [leaf["blob_path"] for leaf in confirmed])
        # Read the live value each fade leaf holds now: the ramp starts here, so an interrupted fade
        # is continued from wherever the console actually is (option 1).
        fade_pairs: list[tuple[str, float, float]] = []
        is_int_map: dict[str, bool] = {}
        for leaf in confirmed:
            path = leaf["console_path"]
            try:
                current = await console.get_value(path)
            except Exception:  # noqa: BLE001 - if the read fails, jump straight to the target
                current = None
            target = leaf["value"]
            if current is None or not is_fadeable(current):
                start = target  # cannot read the live value: one-frame snap to target
            elif current == target:
                continue  # already there: no point ramping
            else:
                start = current
            fade_pairs.append((path, float(start), float(target)))
            is_int_map[path] = isinstance(target, int) and not isinstance(target, bool)
        if not fade_pairs:
            # Everything was already at target: nothing to ramp, let the atomic recall snap the rest.
            return None
        return {
            "index": index,
            "snap_blob": snap_blob,
            "fade_pairs": fade_pairs,
            "is_int": is_int_map,
            "duration_ms": max(1, int(fade.duration_ms)),
        }

    async def _run_fade(self, number: int, plan: dict) -> None:
        """Write the snap blob atomically, then ramp the fade leaves. Cancelled when a newer cue lands.

        Runs on its own client (opened here) so it can outlive the cue pass that started it; that is
        also what lets a fresh ramp for the same mic cancel this one mid-way and take over from live.
        """
        try:
            async with MixingStationClient(
                self.config.ms_base_url,
                password=self.config.ms_api_password,
                user=self.config.ms_api_user,
            ) as console:
                await console.check()
                snap = plan["snap_blob"]
                if snap.get("data"):
                    await console.apply_channel_preset(retarget(snap, plan["index"]))
                steps = max(1, round(plan["duration_ms"] / FADE_STEP_MS))
                for i in range(steps + 1):
                    frame = {
                        path: lerp(a, b, i / steps)
                        for (path, a, b) in plan["fade_pairs"]
                    }
                    await asyncio.gather(
                        *(
                            console.set_value(
                                path,
                                quantize(value, is_int=plan["is_int"].get(path, False)),
                                "int" if plan["is_int"].get(path, False) else "float",
                            )
                            for path, value in frame.items()
                        )
                    )
                    if i < steps:
                        await asyncio.sleep(FADE_STEP_MS / 1000.0)
        except asyncio.CancelledError:
            raise  # let the new cue's ramp take over
        except Exception as exc:  # noqa: BLE001 - a failed ramp is retried on the next cue
            logger.warning("presets: fade on mic %s failed: %s", number, exc)
            self._preset_dirty = True
        finally:
            self._fades.pop(number, None)

    async def _recall_atomic(self, console, number: int, blob: dict) -> str:
        """Apply ``blob`` to mic ``number`` and read it back: ``ok`` | ``adjusted`` | ``failed``.

        Recall is asynchronous and silent (HTTP 200 whether or not it took), so the channel is read
        back until it matches or ``PRESET_VERIFY_SECONDS`` pass:

        - already matching before the write: nothing to do (``ok``, no write at all);
        - matches afterwards: ``ok``;
        - changed but not all the way (the console clamped a value to its range): ``adjusted``;
        - **unchanged from before** (the console ignored it) or a section missing: ``failed``,
          retried once. An ignored recall leaves old values in place, which must not be mistaken
          for a clamp.
        """
        index = number - 1
        scope = int(blob.get("scope") or 0)
        wanted = blob.get("data")
        before = (await console.create_channel_preset(index, scope)).get("data")
        self._recall_actual = before
        if not differences(wanted, before):
            return "ok"
        status = "failed"
        for _attempt in (1, 2):
            await console.apply_channel_preset(retarget(blob, index))
            deadline = time.monotonic() + PRESET_VERIFY_SECONDS
            last, stable_since = None, 0.0
            while True:
                actual = (await console.create_channel_preset(index, scope)).get("data")
                self._recall_actual = actual
                status = classify(differences(wanted, actual))
                now = time.monotonic()
                if status == "ok" or now >= deadline:
                    break
                if status == "adjusted" and differences(before, actual):
                    # changed from before but short of the wanted values: wait until it stops moving
                    if actual != last:
                        last, stable_since = actual, now
                    elif now - stable_since >= PRESET_SETTLE_SECONDS:
                        break
                else:
                    last = None
                await asyncio.sleep(0.05)
            if status != "failed" and not differences(before, actual):
                status = "failed"  # nothing changed at all: the console did not take it
            if status != "failed":
                return status
        return "failed"

    def _presets_active(self) -> bool:
        """Presets are switched on for the assigned list and a plan was accepted."""
        table = self.presets_tables.get(self.assignment_list_id or "") or {}
        plan = self._live_plan()
        return bool(table.get("enabled") and plan and plan.get("enabled"))

    def _presets_plan(self, list_id: str, disable: bool) -> SimpleNamespace:
        """What to do now, from the cached table and the running song (pure, no console access).

        Planned again after a learned tweak has been committed, because that changes the blobs the
        actions would apply (see ``_apply_presets``).
        """
        table = self.presets_tables.get(list_id) or {}
        plan = self._live_plan()
        enabled = (
            not disable
            and bool(table.get("enabled"))
            and bool(plan and plan.get("enabled"))
        )
        scope = int(table.get("scope") or 0)

        def usable(blob) -> bool:
            # a blob under another scope than the list's would apply different parameters than the
            # baseline restores; Stagewire already withholds those, this is the second guard
            return (
                isinstance(blob, dict)
                and isinstance(blob.get("data"), dict)
                and (not scope or blob.get("scope") == scope)
            )

        people = {k: b for k, b in (table.get("people") or {}).items() if usable(b)}
        own = {
            int(k): b
            for k, b in (table.get("baselines") or {}).items()
            if str(k).isdigit() and usable(b)
        }
        # One shared baseline for all (``numbers`` None) or a selection of mics; a mic's own
        # baseline always wins over it.
        common = table.get("common") if isinstance(table.get("common"), dict) else {}
        common_blob = common.get("blob") if usable(common.get("blob")) else None
        common_numbers = common.get("numbers")

        def baseline_for(number: int):
            if number in own:
                return own[number]
            if common_blob is not None and (
                common_numbers is None or number in common_numbers
            ):
                return common_blob
            return None

        # Every mic that might need a baseline now: the plan's mics and any still carrying a preset.
        candidates = (
            set(managed_channels(plan, any_names=True))
            | set(self.preset_applied)
            | set(own)
        )
        baselines = {
            n: b for n in sorted(candidates) if (b := baseline_for(n)) is not None
        }
        desired: dict[int, list[str]] = {}
        if enabled and self.live_event_id and plan:
            for entry in (plan.get("songs") or {}).get(self.live_event_id) or []:
                if str(entry.get("channel_number", "")).isdigit():
                    desired[int(entry["channel_number"])] = [
                        str(p) for p in entry.get("persons") or []
                    ]
        actions = plan_actions(
            enabled=enabled,
            desired=desired,
            applied=self.preset_applied,
            people=set(people),
            baselines=set(baselines),
            reapply_same=bool(table.get("reapply_same")),
        )
        learning = enabled and bool(table.get("learn"))
        # Mics whose single person has no preset yet, but which have a baseline (so can be put
        # back): watched from their current state, so a first tweak becomes that person's preset.
        adopt: dict[int, str] = {}
        if learning:
            for number, persons in desired.items():
                person = persons[0] if len(persons) == 1 else None
                if (
                    person
                    and person not in people
                    and number in baselines
                    and number not in self.preset_applied
                ):
                    adopt[number] = person
        return SimpleNamespace(
            scope=scope,
            people=people,
            baselines=baselines,
            actions=actions,
            learning=learning,
            adopting={n: p for n, p in adopt.items() if self._learn_adopt.get(n) != p},
            dropped=[n for n in self._learn_adopt if n not in adopt],
            reapply_same=bool(table.get("reapply_same")),
        )

    async def _apply_presets(
        self, disable: bool = False, list_id: str | None = None
    ) -> bool:
        """Apply / restore presets for the running song. True when nothing is left to retry.

        ``disable=True`` treats presets as switched off (used before the tables are dropped on
        unassign) so every mic carrying a preset is put back to its baseline. ``list_id`` names the
        list whose table to use when it is no longer the assigned one (a restore still pending).
        """
        if list_id is None and self._restore_list_id:
            # A restore of the previous list is still owed and owns the mics that carry its presets:
            # the normal per-cue pass (no assigned list, so no baselines) must not "forget" them.
            return True
        lid = list_id or self.assignment_list_id or ""
        table = self.presets_tables.get(lid) or {}
        fade: FadePlan | None = None
        # A fade plan is built from the operator's choice (sections + duration). When they switch it
        # off, or name no sections, recall snaps everything. The chosen sections are only ramped if the
        # console can set them live; otherwise they are snapped by the atomic part.
        if table.get("fade_enabled") and table.get("fade_sections"):
            fade = FadePlan(
                sections=tuple(str(s) for s in table["fade_sections"]),
                duration_ms=int(table.get("fade_ms") or 400),
            )
        pending = self._presets_plan(lid, disable)
        if (
            not pending.actions
            and not pending.adopting
            and not pending.dropped
            and not (pending.learning and self.preset_applied)
        ):
            return True
        if self.write_blocked:
            return True  # Mixing Station refuses writes; nothing here can succeed
        if self.dry_run:
            logger.info(
                "dry-run presets: %s",
                [(a.kind, a.number, a.person) for a in pending.actions],
            )
            return True

        report: dict = {"applied": [], "restored": [], "problems": []}
        done = True
        try:
            async with MixingStationClient(
                self.config.ms_base_url,
                password=self.config.ms_api_password,
                user=self.config.ms_api_user,
            ) as console:
                await console.check()
                if pending.learning and await self._learn_pass(
                    console, pending.scope, immediate=True
                ):
                    # The cue is changing: take any tweak that has not settled yet NOW, before a
                    # replace or a restore overwrites it, so nothing done in the song is lost. A
                    # learned tweak changes the person's blob, which is exactly what may be applied
                    # next (the same person moving to another mic), so plan again with it.
                    pending = self._presets_plan(lid, disable)
                for number in pending.dropped:
                    self._learn_adopt.pop(number, None)
                    self.preset_seen.pop(number, None)
                    self._learn_candidate.pop(number, None)
                for action in pending.actions:
                    n = action.number
                    if action.kind == "forget":
                        # applied, but its baseline is gone: it cannot be put back
                        self.preset_applied.pop(n, None)
                        report["problems"].append(
                            {"mic": n, "what": "no baseline to restore"}
                        )
                        continue
                    if action.kind == "restore":
                        status = await self._recall(
                            console, n, pending.baselines[n], fade=fade
                        )
                        if status == "failed":
                            done = False  # a mic stuck on someone else's preset: keep retrying
                            report["problems"].append(
                                {"mic": n, "what": "restore failed"}
                            )
                            continue
                        self.preset_applied.pop(n, None)
                        self.preset_seen.pop(
                            n, None
                        )  # back on its baseline: nothing to watch
                        self._learn_candidate.pop(n, None)
                        report["restored"].append({"mic": n, "status": status})
                    else:
                        status = await self._recall(
                            console, n, pending.people[action.person], fade=fade
                        )
                        if status == "failed":
                            report["problems"].append(
                                {
                                    "mic": n,
                                    "person": action.person,
                                    "what": "apply failed",
                                }
                            )
                            continue  # not marked applied; the next cue tries again
                        self.preset_applied[n] = action.person
                        self._learn_adopt.pop(n, None)
                        self._learn_candidate.pop(n, None)
                        if self._recall_actual is not None:
                            self.preset_seen[n] = (
                                self._recall_actual
                            )  # what to compare tweaks to
                        report["applied"].append(
                            {"mic": n, "person": action.person, "status": status}
                        )
                    self._save_cache()
                for number, person in pending.adopting.items():
                    # start watching this mic from the state it is in now
                    self._learn_adopt[number] = person
                    self.preset_seen[number] = (
                        await console.create_channel_preset(number - 1, pending.scope)
                    ).get("data")
        except Exception as exc:  # noqa: BLE001 - the console may simply be off; retry the restores
            logger.warning("presets: console unreachable: %s", exc)
            return False
        await self._report_presets(report)
        return done

    async def _restore_before_forgetting(self, list_id: str) -> None:
        """Put mics carrying a preset back before their baselines are dropped (unassign, unwatch).

        If the console cannot be reached the baselines are the only way back, so they and the record
        of which mics changed are **kept** and the restore is retried by the live loop, instead of
        being thrown away with the plan.
        """
        if not self.preset_applied:
            return
        if await self._apply_presets(disable=True, list_id=list_id):
            self.preset_applied = {}
            self._restore_list_id = None
        else:
            self._restore_list_id = list_id
            logger.warning("presets: could not restore mics yet; will keep trying")

    def _learn_scope(self) -> tuple[bool, int, dict]:
        """``(learning on, scope, table)`` for the assigned list."""
        table = self.presets_tables.get(self.assignment_list_id or "") or {}
        plan = self._live_plan()
        on = bool(
            table.get("enabled") and table.get("learn") and plan and plan.get("enabled")
        )
        return on, int(table.get("scope") or 0), table

    async def _learn_tick(self) -> None:
        """Every few seconds: look at the tracked mics and learn tweaks that have settled."""
        on, scope, _table = self._learn_scope()
        tracked = set(self.preset_applied) | set(self._learn_adopt)
        if not on or not scope or not tracked or self.write_blocked:
            self._learn_candidate.clear()
            return
        try:
            async with MixingStationClient(
                self.config.ms_base_url,
                password=self.config.ms_api_password,
                user=self.config.ms_api_user,
            ) as console:
                await self._learn_pass(console, scope, immediate=False)
        except Exception as exc:  # noqa: BLE001 - the console may be off; try again next time
            logger.warning("presets: could not look for tweaks: %s", exc)

    async def _learn_pass(self, console, scope: int, *, immediate: bool) -> int:
        """Compare each tracked mic with what we last knew; learn a change once it has settled.

        **Persons only**: a tracked mic is one a person's preset was applied to (or a person without
        one is standing on). Baselines are never touched. ``immediate`` takes a pending tweak at once
        (used at a cue change); otherwise it must stay put for ``LEARN_SETTLE_SECONDS``.
        """
        committed = 0
        tracked = {**self._learn_adopt, **self.preset_applied}
        for number, person in sorted(tracked.items()):
            actual = (await console.create_channel_preset(number - 1, scope)).get(
                "data"
            )
            seen = self.preset_seen.get(number)
            if seen is None:
                # Known to carry a preset but not what it held (Link restarted mid-show: this is
                # only kept in memory). Take the state as it is now as the point to compare with,
                # so tweaks from here on are learned instead of silently never being.
                self.preset_seen[number] = actual
                continue
            if not differences(seen, actual):
                self._learn_candidate.pop(number, None)
                continue
            now = time.monotonic()
            candidate = self._learn_candidate.get(number)
            if candidate is None or differences(candidate[0], actual):
                self._learn_candidate[number] = (
                    actual,
                    now,
                )  # still moving: start counting again
                candidate = self._learn_candidate[number]
            if immediate or now - candidate[1] >= LEARN_SETTLE_SECONDS:
                await self._commit_learned(number, person, actual, scope)
                committed += 1
        return committed

    async def _commit_learned(
        self, number: int, person: str, data: dict, scope: int
    ) -> None:
        """Make the tweak the person's preset: locally at once, and tell Stagewire.

        Local first, so it keeps working offline and the next cue already uses it; the table and the
        report are cached on disk until Stagewire's own table echoes the same settings back.
        """
        blob = {
            "data": data,
            "scope": scope,
            "channel": {"offset": number - 1, "type": 0},
        }
        list_id = self.assignment_list_id or ""
        table = self.presets_tables.setdefault(list_id, {})
        table["people"] = {**(table.get("people") or {}), person: blob}
        self.preset_seen[number] = data
        self._learn_candidate.pop(number, None)
        self._learn_adopt.pop(number, None)
        self.preset_applied[number] = (
            person  # it carries this person's settings now: restore later
        )
        plan = self._live_plan() or {}
        self._learn_unsent[person] = {
            "job_id": str(plan.get("job_id") or ""),
            "list_id": list_id,
            "key": person,
            "channel_number": number,
            "blob": blob,
        }
        self._save_cache()
        logger.info("presets: learned %s's settings from mic %s", person, number)
        await self._flush_learned()

    async def _flush_learned(self) -> None:
        """Send learned presets Stagewire has not echoed yet (best effort; retried on reconnect)."""
        websocket = self._ws
        if websocket is None:
            return
        now = time.monotonic()
        for person, item in list(self._learn_unsent.items()):
            # one that was just sent is on its way: do not repeat it every time another is learned
            if (
                now - self._learn_sent_at.get(person, float("-inf"))
                < LEARN_RESEND_SECONDS
            ):
                continue
            try:
                await self._send(websocket, "preset.learned", item)
                self._learn_sent_at[person] = now
            except Exception:  # noqa: BLE001 - kept in the cache, sent again next time
                return

    async def _report_presets(self, report: dict) -> None:
        """Best-effort: tell Stagewire what happened, for the tab's log only."""
        websocket = self._ws
        if websocket is None:
            return
        plan = self._live_plan() or {}
        try:
            await self._send(
                websocket,
                "preset.report",
                {
                    "job_id": str(plan.get("job_id") or ""),
                    "list_id": str(self.assignment_list_id or ""),
                    "event_id": self.live_event_id,
                    **report,
                },
            )
        except Exception:  # noqa: BLE001 - a lost report only dims a log line
            return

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
        self.ontime_watches = [
            w for w in payload.get("watches") or [] if isinstance(w, dict)
        ]
        logger.info("ontime: watching %d mic plan(s)", len(self.ontime_watches))
        # Forget revisions of lists no longer watched so a re-added list refetches at once.
        live = {self._ontime_key(w) for w in self.ontime_watches}
        self.ontime_revisions = {
            k: v for k, v in self.ontime_revisions.items() if k in live
        }
        # A plan that is no longer watched (moved to another Link, or removed) must stop naming
        # strips here; its cached table goes and the strips return to their default names.
        watched = {str(w.get("list_id")) for w in self.ontime_watches}
        if (
            self.assignment_list_id
            and self.assignment_list_id not in watched
            and self.preset_applied
        ):
            await self._restore_before_forgetting(
                self.assignment_list_id
            )  # baselines still cached
        # a table whose restore is still pending is kept until it has been put back
        self.presets_tables = {
            k: v
            for k, v in self.presets_tables.items()
            if k in watched or k == self._restore_list_id
        }
        if any(list_id not in watched for list_id in self.live_plans):
            self.live_plans = {k: v for k, v in self.live_plans.items() if k in watched}
            self._overlay_live()
            self._live_dirty = True
            self._save_cache()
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
                                {
                                    **self._ontime_ref(watch),
                                    "ok": False,
                                    "error": str(exc),
                                },
                            )
                        continue
                    if (
                        key in self.ontime_revisions
                        and self.ontime_revisions[key] == revision
                    ):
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
        logger.info(
            "ontime: write requested for %d song(s)", len(payload.get("writes") or [])
        )
        if plugin is None or not self.config.ontime_base_url:
            reply = {
                **ref,
                "ok": False,
                "error": "Ontime URL not configured",
                "results": [],
            }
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
        if (
            self.video_assignment_id
            and assignment_id
            and assignment_id != self.video_assignment_id
        ):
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
                await plugin.apply(
                    PluginContext(engine=self, console=client, errors=errors)
                )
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
                if (
                    not assignment_id
                    or not self.config.video_base_url
                    or not self.config.video_token
                ):
                    continue
                errors: list[str] = []
                async with VideoClient(
                    self.config.video_base_url, self.config.video_token
                ) as client:
                    devices = await plugin.collect_telemetry(
                        client, self.video_snapshot, errors
                    )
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

    # --- Shure wireless integration (issue #198) ----------------------------------------------

    def _shure_active(self) -> bool:
        """Whether this Link can talk to Shure receivers.

        The `shure` domain in Stagewire settings adds "shure" to `config.plugins`; the
        operator-local `shure_enabled` flag is an OR override for a standalone install. Both
        gate the hello capability and the poll loop, so a Link never reports a capability it
        cannot act on.
        """
        return "shure" in (self.config.plugins or []) or bool(
            getattr(self.config, "shure_enabled", False)
        )

    def _current_live_names(self) -> dict[int, str]:
        """Current Ontime performer names keyed by mixer channel number.

        Reuses the same cached `ontime.live` tables the Mixing Station scribble strips follow,
        so a `dynamic_performer` CHAN_NAME shows the same person the console shows. Shure name
        sync is still independent: it reads these names but never writes Mixing Station.
        """
        names: dict[int, str] = {}
        for plan in self.live_plans.values():
            names.update(
                effective_names(self.default_names, plan, self.live_event_id, self.live_touched)
            )
        return names

    async def _handle_shure_assignment(self, websocket, payload: dict) -> bool:
        """Store a (replayed) Shure mapping and start at most ONE poll task.

        `shure.assignment` is replayed on connect/hello/refresh, so the plugin overwrites its
        mapping by job id (idempotent) and the single loop re-reads it on every tick.
        """
        from .plugins import get_plugin

        plugin = get_plugin("shure")
        job_id = str(payload.get("job_id") or "")
        if plugin is None or not job_id:
            return False
        plugin.set_assignment(payload)
        if self._shure_poll_task is None or self._shure_poll_task.done():
            self._shure_poll_task = asyncio.create_task(self._shure_telemetry_loop(websocket))
        return False

    async def _handle_shure_discover(self, websocket, payload: dict) -> bool:
        """Start an on-demand Shure scan off the socket loop and return at once.

        A sweep of a /24 takes a few seconds (a typed range up to ~15 s), and names, meters
        and drift reports must keep flowing meanwhile, so it runs as a task, like drift
        reports. Only one scan runs at a time: a new request cancels the previous one (the
        operator re-scanning with a corrected range does not want the old results).
        """
        previous = self._shure_discover_task
        if previous is not None and not previous.done():
            previous.cancel()
        self._shure_discover_task = asyncio.create_task(self._run_shure_discover(websocket, payload))
        return False

    async def _run_shure_discover(self, websocket, payload: dict) -> None:
        """Scan, sending throttled `shure.discover.progress` and ONE `shure.discover.result`.

        Always reply (even with an empty device list) so the requester can match request_id
        instead of timing out, exactly like `video.discover` / ATEM discovery. Progress goes out
        at most every SHURE_PROGRESS_SECONDS plus the first and the last update, so a fast sweep
        does not flood the socket with one frame per probed host.
        """
        from .plugins import get_plugin

        request_id = str(payload.get("request_id") or "")
        ranges = str(payload.get("ranges") or "")[:256]
        result = {"request_id": request_id, "kind": "shure", "devices": []}
        plugin = get_plugin("shure")
        loop = asyncio.get_running_loop()
        last_sent = 0.0

        async def on_progress(update: dict) -> None:
            nonlocal last_sent
            now = loop.time()
            done = update.get("scanned") == update.get("total")
            if update.get("scanned") and not done and now - last_sent < SHURE_PROGRESS_SECONDS:
                return
            last_sent = now
            await self._send(websocket, "shure.discover.progress", update)

        if plugin is not None:
            try:
                result = await plugin.discover(
                    request_id,
                    timeout=float(getattr(self.config, "shure_discovery_timeout", 2.0) or 2.0),
                    ranges=ranges,
                    on_progress=on_progress,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - still send a well-formed result
                logger.warning("Shure discovery failed: %s", exc)
        try:
            await self._send(websocket, "shure.discover.result", result)
        except Exception as exc:  # noqa: BLE001 - the socket closed mid-scan
            logger.info("Shure discovery result not sent: %s", exc)

    def _handle_lighting_scan(self, websocket, payload: dict) -> bool:
        """Start a lighting network check off the socket loop; a new request replaces a running one.

        The scan listens for a few seconds, and names, meters and drift reports must keep flowing
        meanwhile, so it runs as a task like the Shure scan.
        """
        previous = self._lighting_scan_task
        if previous is not None and not previous.done():
            previous.cancel()
        self._lighting_scan_task = asyncio.create_task(self._run_lighting_scan(websocket, payload))
        return False

    async def _run_lighting_scan(self, websocket, payload: dict) -> None:
        """Listen, then send ONE `lighting.scan.result` echoing request_id and job_id.

        Always replies, also when the sockets could not be opened (the warnings say why), so the
        requester matches request_id instead of timing out.
        """
        request_id = str(payload.get("request_id") or "")
        job_id = str(payload.get("job_id") or "")
        universes = []
        for value in payload.get("universes") or []:
            try:
                universes.append(int(value))
            except (TypeError, ValueError):
                continue
        try:
            seconds = float(payload.get("seconds") or 3.0)
        except (TypeError, ValueError):
            seconds = 3.0
        try:
            result = await self.lighting_scan(universes, seconds)
            result["error"] = ""
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - still send a well-formed result
            logger.warning("lighting scan failed: %s", exc)
            result = {
                "nodes": [],
                "artnet": [],
                "sacn": [],
                "sacn_sources": [],
                "listened": {"seconds": 0, "artnet": False, "sacn": False, "sacn_universes": []},
                "warnings": [],
                "error": str(exc) or type(exc).__name__,
            }
        # `context` is Stagewire's own (signed) note about the request; echoed untouched so the
        # server can tell which job asked without keeping state between workers.
        context = payload.get("context")
        result.update(
            request_id=request_id,
            job_id=job_id,
            context=context if isinstance(context, dict) else {},
        )
        try:
            await self._send(websocket, "lighting.scan.result", result)
        except Exception as exc:  # noqa: BLE001 - the socket closed mid-scan
            logger.info("lighting scan result not sent: %s", exc)

    def _handle_lighting_rdm(self, websocket, payload: dict) -> bool:
        """Start an RDM read off the socket loop; a new request replaces a running one."""
        previous = self._lighting_rdm_task
        if previous is not None and not previous.done():
            previous.cancel()
        self._lighting_rdm_task = asyncio.create_task(self._run_lighting_rdm(websocket, payload))
        return False

    async def _run_lighting_rdm(self, websocket, payload: dict) -> None:
        """Read, sending throttled `lighting.rdm.progress`, then ONE `lighting.rdm.result`.

        The result echoes request_id, job_id and Stagewire's signed `context` untouched, like the
        network check. Always replies, so the requester never waits for a timeout.
        """
        request_id = str(payload.get("request_id") or "")
        job_id = str(payload.get("job_id") or "")
        context = payload.get("context")
        addresses = []
        for value in payload.get("port_addresses") or []:
            try:
                addresses.append(int(value))
            except (TypeError, ValueError):
                continue
        loop = asyncio.get_running_loop()
        last_sent = 0.0

        async def on_progress(update: dict) -> None:
            nonlocal last_sent
            now = loop.time()
            if update.get("read") != update.get("total") and now - last_sent < 0.5:
                return
            last_sent = now
            await self._send(
                websocket,
                "lighting.rdm.progress",
                {
                    "request_id": request_id,
                    "job_id": job_id,
                    "context": context if isinstance(context, dict) else {},
                    **update,
                },
            )

        try:
            result = await self.lighting_rdm(addresses, on_progress)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - still send a well-formed result
            logger.warning("RDM read failed: %s", exc)
            result = {"devices": [], "ports": [], "warnings": [], "error": str(exc) or type(exc).__name__}
        result.update(
            request_id=request_id,
            job_id=job_id,
            context=context if isinstance(context, dict) else {},
        )
        try:
            await self._send(websocket, "lighting.rdm.result", result)
        except Exception as exc:  # noqa: BLE001 - the socket closed mid-read
            logger.info("RDM result not sent: %s", exc)

    def _handle_lighting_rdm_set(self, websocket, payload: dict) -> bool:
        """Start one RDM address change off the socket loop.

        Unlike a read, a running change is never cancelled by a new request (a half-done SET is
        worse than a refused one): the new request is answered with an error instead, and so is
        one that arrives while an RDM read has the Art-Net port busy.
        """
        busy = ""
        if self._lighting_rdm_set_task is not None and not self._lighting_rdm_set_task.done():
            busy = "another address change is running"
        elif self._lighting_rdm_task is not None and not self._lighting_rdm_task.done():
            busy = "an RDM read is running; try again when it finishes"
        task = asyncio.create_task(self._run_lighting_rdm_set(websocket, payload, busy))
        if not busy:
            self._lighting_rdm_set_task = task
        else:
            # Only a reply; keep it referenced so it is not collected before it runs.
            self._lighting_rdm_busy_replies.add(task)
            task.add_done_callback(self._lighting_rdm_busy_replies.discard)
        return False

    async def _run_lighting_rdm_set(self, websocket, payload: dict, busy: str = "") -> None:
        """Set, then send ONE `lighting.rdm.set.result` echoing request_id, job_id and context."""
        request_id = str(payload.get("request_id") or "")
        job_id = str(payload.get("job_id") or "")
        context = payload.get("context")
        uid = str(payload.get("uid") or "")
        try:
            port_address = int(payload.get("port_address"))
            address = int(payload.get("address"))
        except (TypeError, ValueError):
            port_address, address = -1, 0
        result: dict
        if busy:
            result = {"uid": uid, "ok": False, "error": busy}
        else:
            try:
                result = await self.lighting_rdm_set(port_address, uid, address)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - still send a well-formed result
                logger.warning("RDM address change failed: %s", exc)
                result = {"uid": uid, "ok": False, "error": str(exc) or type(exc).__name__}
        result.update(
            request_id=request_id,
            job_id=job_id,
            context=context if isinstance(context, dict) else {},
        )
        try:
            await self._send(websocket, "lighting.rdm.set.result", result)
        except Exception as exc:  # noqa: BLE001 - the socket closed mid-change
            logger.info("RDM address change result not sent: %s", exc)

    def lighting_monitor(self):
        """The monitor to use (tests replace this to feed packets without sockets)."""
        from .lighting_monitor import Monitor

        return Monitor()

    def _handle_lighting_monitor(self, websocket, payload: dict) -> bool:
        """Watch (start or renew) or stop universes; one monitor task serves them all.

        Every `lighting.monitor.frame` echoes the job_id and signed context of the latest watch,
        so the API can tell which job room it belongs to without a database lookup.
        """
        universes = payload.get("universes") if isinstance(payload.get("universes"), list) else []
        if str(payload.get("action") or "watch") == "stop":
            if self._lighting_monitor is not None:
                self._lighting_monitor.stop(
                    [int(u["universe"]) for u in universes if isinstance(u, dict)] or None
                )
            return False
        context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
        self._lighting_monitor_echo = {"job_id": str(payload.get("job_id") or ""), "context": context}
        if self._lighting_monitor is None or self._lighting_monitor_task is None or (
            self._lighting_monitor_task.done()
        ):
            self._lighting_monitor = self.lighting_monitor()
            self._lighting_monitor_task = None
        try:
            rate = payload.get("rate")
            self._lighting_monitor.watch(
                [u for u in universes if isinstance(u, dict)],
                float(payload.get("seconds") or 30),
                float(rate) if isinstance(rate, (int, float)) else None,
            )
        except (KeyError, TypeError, ValueError) as exc:
            logger.info("bad lighting.monitor request: %s", exc)
            return False
        if self._lighting_monitor_task is None:
            monitor = self._lighting_monitor

            async def send(update: dict) -> None:
                try:
                    await self._send(
                        websocket,
                        "lighting.monitor.frame",
                        {**self._lighting_monitor_echo, **update},
                    )
                except Exception as exc:  # noqa: BLE001 - the socket closed
                    logger.info("monitor frame not sent: %s", exc)
                    monitor.stop()

            self._lighting_monitor_task = asyncio.create_task(monitor.run(send))
        return False

    def _handle_lighting_identify(self, websocket, payload: dict) -> bool:
        """Start (replacing a running one) or stop identify; the work runs off the socket loop."""
        previous = self._lighting_identify_task
        task = asyncio.create_task(self._run_lighting_identify(websocket, payload, previous))
        if str(payload.get("action") or "") == "start":
            self._lighting_identify_task = task
        else:
            self._lighting_rdm_busy_replies.add(task)
            task.add_done_callback(self._lighting_rdm_busy_replies.discard)
        return False

    async def _run_lighting_identify(self, websocket, payload: dict, previous) -> None:
        """Stop what runs (it sends its own inactive status), then start the new target if asked.

        Every `lighting.identify.status` echoes request_id, job_id and the signed context of the
        request it belongs to, like the other lighting messages.
        """
        import time as _time

        request_id = str(payload.get("request_id") or "")
        job_id = str(payload.get("job_id") or "")
        context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
        target: dict = {}

        async def status(update: dict) -> None:
            try:
                await self._send(
                    websocket,
                    "lighting.identify.status",
                    {
                        "request_id": request_id,
                        "job_id": job_id,
                        "context": context,
                        "universe": target.get("universe"),
                        "address": target.get("address"),
                        "until": target.get("until"),
                        **update,
                    },
                )
            except Exception as exc:  # noqa: BLE001 - the socket closed
                logger.info("identify status not sent: %s", exc)

        if previous is not None and not previous.done():
            previous.cancel()
            try:
                await previous
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        if str(payload.get("action") or "") != "start":
            await status({"active": False, "mirrored": "", "error": "", "ended": "stopped"})
            return
        try:
            from .lighting_identify import MAX_MINUTES

            minutes = min(max(float(payload.get("minutes") or 10), 0.1), MAX_MINUTES)
            levels = [
                {"offset": int(item["offset"]), "value": max(0, min(255, int(item["value"])))}
                for item in payload.get("levels") or []
            ]
            port = payload.get("artnet_port_address")
            target = {
                "universe": int(payload["universe"]),
                "address": int(payload["address"]),
                "artnet_port_address": int(port) if port is not None else None,
                "levels": levels,
                "until": _time.time() + minutes * 60,
            }
            if not (1 <= target["universe"] <= 63999 and 1 <= target["address"] <= 512 and levels):
                raise ValueError("universe, address or channels out of range")
        except (KeyError, TypeError, ValueError) as exc:
            target = {}
            await status({"active": False, "mirrored": "", "error": f"bad request: {exc}"})
            return
        ended = "time"
        try:
            await self.lighting_identify(target, status)
        except asyncio.CancelledError:
            ended = "stopped"
            # A replacement or a stop: say this run ended, then let the cancel through.
            await status({"active": False, "mirrored": "", "error": "", "ended": ended})
            raise
        except Exception as exc:  # noqa: BLE001 - still report that output stopped
            logger.warning("identify failed: %s", exc)
            await status({"active": False, "mirrored": "", "error": str(exc), "ended": "error"})
            return
        await status({"active": False, "mirrored": "", "error": "", "ended": ended})

    async def lighting_identify(self, target: dict, on_status) -> None:
        """The output itself; a method so tests can replace it without a network."""
        from .lighting_identify import Identify

        await Identify().run(target, on_status)

    async def lighting_rdm_set(self, port_address: int, uid: str, address: int) -> dict:
        """The change itself; a method so tests can replace it without a network."""
        from .lighting_rdm import set_address

        return await set_address(port_address, uid, address)

    async def lighting_rdm(self, port_addresses: list[int], on_progress) -> dict:
        """The RDM read itself; a method so tests can replace it without a network."""
        from .lighting_rdm import read

        return await read(port_addresses, on_progress=on_progress)

    async def lighting_scan(self, universes: list[int], seconds: float) -> dict:
        """The scan itself; a method so tests can replace it without a network."""
        from .lighting_net import scan

        return await scan(universes, seconds)

    async def _shure_tick(self, websocket, job_id: str) -> None:
        """Apply CHAN_NAME per mode and report lightweight receiver status for one job."""
        from .plugins import get_plugin

        plugin = get_plugin("shure")
        if plugin is None:
            return
        names: list[dict] = []
        try:
            names = await plugin.sync_names(job_id, self._current_live_names())
        except Exception as exc:  # noqa: BLE001 - keep reporting status
            logger.warning("Shure name sync failed for %s: %s", job_id, exc)
        try:
            report = await plugin.collect_status(
                job_id,
                meter_rate_ms=int(getattr(self.config, "shure_meter_rate_ms", 100) or 100),
            )
        except Exception as exc:  # noqa: BLE001 - a dead receiver must not stop the loop
            logger.warning("Shure status poll failed for %s: %s", job_id, exc)
            report = {"job_id": job_id, "receivers": [], "error": str(exc)}
        report["names"] = names
        await self._send(websocket, "shure.status", report)
        reachable = any(r.get("reachable") for r in report.get("receivers", []))
        status.update(shure="connected" if reachable else "disconnected")

    async def _shure_telemetry_loop(self, websocket) -> None:
        """One task serves every Shure assignment; replays refresh its inputs.

        The first tick runs immediately (a static label should land without waiting a whole
        poll interval), then every `shure_poll_seconds`. The loop owns one socket, so it is
        cancelled in `_run_socket`'s finally and on `sync.revoked`.
        """
        from .plugins import get_plugin

        while True:
            try:
                plugin = get_plugin("shure")
                if self._shure_active() and plugin is not None:
                    for job_id in list(plugin.assignments().keys()):
                        await self._shure_tick(websocket, job_id)
                await asyncio.sleep(
                    max(1, int(getattr(self.config, "shure_poll_seconds", 5) or 5))
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the next tick can recover
                status.update(shure="disconnected")
                logger.warning("shure telemetry poll failed: %s", exc)

    def _cancel_shure_poll(self) -> None:
        """Stop the in-flight Shure poll task (and any scan) before its socket goes away."""
        for task in (
            self._shure_poll_task,
            self._shure_discover_task,
            self._lighting_scan_task,
            self._lighting_rdm_task,
            self._lighting_rdm_set_task,
            self._lighting_identify_task,
            self._lighting_monitor_task,
        ):
            if task is not None and not task.done():
                task.cancel()
        self._shure_poll_task = None
        self._shure_discover_task = None
        self._lighting_scan_task = None
        self._lighting_rdm_task = None
        self._lighting_rdm_set_task = None
        self._lighting_identify_task = None
        self._lighting_monitor_task = None
        self._lighting_monitor = None

    async def _set(self, console, path, value, value_format, label, errors) -> bool:
        """Write one parameter; return True if writes must stop (permission denied)."""
        if value_format == "string" and path.endswith(".cfg.name"):
            value = await self._fit_name(console, path, str(value))
            if not value:
                errors.append(f"{label}: no characters the console accepts, skipped")
                return False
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

    async def _fit_name(self, console, path: str, name: str) -> str:
        """The name as the console will accept it (ASCII, max length), read from its definition.

        Falls back to the name unchanged when the console cannot say (the write is then judged by
        Mixing Station itself, as before).
        """
        if path not in self._name_limits:
            try:
                self._name_limits[path] = await console.name_constraints(path)
            except Exception:  # noqa: BLE001 - an unknown limit must never block a write
                return name
        max_len, ascii_only = self._name_limits[path]
        return fit_name(name, max_len, ascii_only)

    async def _report_drift(self, websocket, payload: dict) -> None:
        """Answer ``sync.drift.request``: where the console differs from the assigned list."""
        from .plugins.mixing_station import drift

        result: dict = {
            "request_id": str(payload.get("request_id") or ""),
            # The page resolves a row as "use the console" on this job's channel, by number.
            "job_id": str((self._cached_assignment or {}).get("job_id") or ""),
            "list_id": self.assignment_list_id or "",
            # Which list the console was compared with, so a list that is not the one on screen shows.
            "list_name": str(((self._cached_assignment or {}).get("snapshot") or {}).get("list_name") or ""),
            "channels": len(self.desired),
            "items": [],
            "unchecked": [],
            "error": "",
        }
        if not self.desired:
            result["error"] = "no channel list is assigned to this Link"
        else:
            try:
                async with MixingStationClient(
                    self.config.ms_base_url,
                    password=self.config.ms_api_password,
                    user=self.config.ms_api_user,
                ) as console:
                    await console.check()
                    unchecked: list[dict] = []
                    result["items"] = await drift(self, console, unchecked)
                    result["unchecked"] = unchecked
            except Exception as exc:  # noqa: BLE001 - reported to the page instead
                result["error"] = f"Could not read the console through Mixing Station: {exc}"
        try:
            await self._send(websocket, "sync.drift.result", result)
        except Exception:  # noqa: BLE001 - the page times out and offers a retry
            logger.debug("could not send the drift report", exc_info=True)

    async def _fix_drift(self, websocket, payload: dict) -> None:
        """Answer ``sync.drift.fix``: write one field of one channel as Stagewire has it."""
        from .plugins.mixing_station import fix_drift

        try:
            number = int(payload.get("number") or 0)
        except (TypeError, ValueError):
            number = 0
        field = str(payload.get("field") or "")
        result = {
            "request_id": str(payload.get("request_id") or ""),
            "number": number,
            "field": field,
            "error": "",
        }
        if self.write_blocked:
            result["error"] = self.write_blocked
        elif self.dry_run:
            result["error"] = "Link runs in dry-run mode and writes nothing"
        elif not self.desired:
            result["error"] = "no channel list is assigned to this Link"
        else:
            try:
                async with MixingStationClient(
                    self.config.ms_base_url,
                    password=self.config.ms_api_password,
                    user=self.config.ms_api_user,
                ) as console:
                    await console.check()
                    index = self.caps.strip_index(number) if number in self.desired else None
                    if index is not None:
                        # Same local safety copy as a full apply keeps, before the first write.
                        self._snapshot({number: await console.get_channel(index)})
                    result["error"] = await fix_drift(self, console, number, field)
            except Exception as exc:  # noqa: BLE001 - reported to the page instead
                result["error"] = f"Could not write through Mixing Station: {exc}"
        try:
            await self._send(websocket, "sync.drift.fixed", result)
        except Exception:  # noqa: BLE001 - the page times out and offers a retry
            logger.debug("could not send the drift fix result", exc_info=True)

    async def clear_stale(self, console) -> int:
        from .plugins import get_plugin

        plugin = get_plugin("mixing_station")
        if plugin is None:
            return 0
        from .plugins.base import PluginContext

        return await plugin.clear_stale(PluginContext(engine=self, console=console))

    @staticmethod
    def _patch_family(wanted: dict) -> str | None:
        """The connector family Stagewire's patch implies (``dsnake`` or ``local``), else None.

        From the dSnake cabling where drawn, otherwise from the device name. Deliberately no config
        default here: a source-switch console changes a real input source, so a patch whose origin is
        unknown must leave it alone instead of guessing dSnake.
        """
        family = str(wanted.get("patch_family") or "").lower()
        device = str(wanted.get("patch_device") or "").lower()
        if family.startswith("dsnake"):
            return "dsnake"
        if family in ("local", "lcl"):
            return "local"
        if not family:
            if any(
                token in device
                for token in ("ar84", "ar2412", "ab168", "dsnake", "stagebox")
            ):
                return "dsnake"
            if "local" in device:
                return "local"
        return None

    def _source_id(self, wanted: dict) -> int | None:
        """Source-switch choice (Qu: Local / dSnake) for a patch, or None to leave the input alone."""
        family = self._patch_family(wanted)
        return self.caps.resolve_source(family) if family else None

    def _route_id(self, console, routing: dict, wanted: dict) -> int | None:
        """Resolve a Stagewire patch connector to a console routing enum id."""
        for label in (wanted.get("patch"), wanted.get("patch_label")):
            if label:
                found = routing.get(console.normalise_socket(label))
                if found is not None:
                    return found
        import re

        match = re.search(
            r"\d+", f"{wanted.get('patch_label') or ''} {wanted.get('patch') or ''}"
        )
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
            elif any(
                token in device for token in ("ar2412", "ab168", "dsnake", "stagebox")
            ):
                prefix = "dSnake"
            elif "local" in device:
                prefix = "Local"
            else:
                prefix = self.config.routing_prefix or "dSnake"
            # Read the socket names the console itself lists first: they give the family spelling and
            # the local-socket offset for any mixer. The configured prefix/offset below are only the
            # fallback for a console whose labels could not be read.
            detected = self.caps.resolve_socket(prefix, number)
            if detected is not None:
                return detected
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
            # Compare what the console will actually hold, or a name it truncates would look
            # different (and be rewritten) on every apply.
            name = await self._fit_name(console, path, name)
            before = await console.get_value(path)
            if (
                name
                and before is not None
                and str(before) != name
                and await self._set(console, path, name, "string", f"{label} name", errors)
            ):
                return True
        color_id = self.caps.color_id(color)
        if color_id is not None:
            path = f"ch.{index}.cfg.color"
            before = await console.get_value(path)
            if (
                before is not None
                and not self._same_color(before, color_id)
                and await self._set(console, path, color_id, "int", f"{label} colour", errors)
            ):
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
            # The user may have switched mixers in Mixing Station since Link connected: re-read
            # what this one supports and tell Stagewire, before any write depends on it.
            if await self._ensure_caps(console) and self._ws is not None:
                try:
                    status.update(console_model=self.caps.model)
                    await self._send(
                        self._ws, "sync.hello", self._hello_payload(self.caps.model)
                    )
                except Exception:
                    logger.debug(
                        "could not re-announce console capabilities", exc_info=True
                    )
            current: dict[int, dict] = {}
            for number in sorted(self.desired):
                index = self.caps.strip_index(number)
                if index is not None:
                    current[number] = await console.get_channel(index)
            self.current = current
            self._snapshot(current)
            status.update(mixing_station="connected", last_error="")

            if self.dry_run:
                for number, wanted in self.desired.items():
                    logger.info(
                        "dry-run ch %s: %s -> %s", number, current.get(number), wanted
                    )
                return ""

            for key in self.config.plugins or ["mixing_station"]:
                plugin = get_plugin(key)
                if plugin is None:
                    errors.append(f"unknown plugin: {key}")
                    continue
                if not plugin.drives_console:
                    continue  # video / Ontime run on their own paths with their own clients
                blocked = await plugin.apply(
                    PluginContext(engine=self, console=console, errors=errors)
                )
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


def _whole_db(value: float) -> int:
    """A meter reading as whole dB, kept between the silence floor and the ceiling."""
    return max(LEVELS_FLOOR_DB, min(LEVELS_CEILING_DB, round(value)))
