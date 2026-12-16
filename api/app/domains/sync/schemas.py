from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator


class SyncUtilityBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)


class SyncUtilityCreate(SyncUtilityBase):
    pass


class SyncUtilityUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)


class SyncUtilitySettingsUpdate(BaseModel):
    # Settings are grouped by domain: one utility can serve audio, video, both,
    # or lighting later. `extra` stays as the forward-compatible bag.
    ms_base_url: str | None = Field(None, max_length=512)
    ms_api_user: str | None = Field(None, max_length=255)
    # Leave blank to keep the currently stored password.
    ms_api_password: str | None = Field(None, max_length=512)
    domains: list[str] | None = None
    video_base_url: str | None = Field(None, max_length=512)
    # Leave blank to keep the currently stored key.
    video_token: str | None = Field(None, max_length=512)
    # Ontime (show rundown) has no API auth, so there is only a URL to store.
    ontime_base_url: str | None = Field(None, max_length=512)
    extra: dict = Field(default_factory=dict)


# The newest Link protocol this Stagewire knows (``LINK_PROTOCOL`` in tools/stagewire-link/.../
# engine.py, reported in sync.hello). A Link that reported an older number, or none, is "outdated".
# Bump both together when Link gains a message or behaviour Stagewire relies on.
# 3: per-write ``key`` so Link can write a second Ontime field (the mic-changes field).
# 4: person presets (preset.capture / ontime.presets, apply + restore on the console).
# 5: learning from the show (preset.learned, the `learn` flag in ontime.presets).
# 6: ontime.live carries `names` (rename strips or not) separately from `enabled` (a plan was
#    accepted), so person presets work with live names off. An older Link would keep renaming.
# 7: `sync.restart`, so Stagewire can restart a Link (e.g. after its connection details changed).
#    An older Link ignores the message, so the UI offers the button only from this protocol on.
# 8: `capabilities.console` (what the connected mixer supports, read from Mixing Station) and
#    colours / 48V / patch sockets written from it. An older Link writes GLD colour ids and paths,
#    which is wrong on other mixers (e.g. CQ), so it is flagged outdated.
# 9: a fetch for a rundown Ontime no longer has is answered with `code: rundown_missing` and the
#    real rundown list (older Links return a bare 404 error, leaving the picker empty).
# 10: stereo linking: `stereo_role` / `stereo_partner` in the channel snapshot, and Link links /
#     unlinks pairs (and can copy EQ / dynamics) when its sync_stereo setting is on.
# 11: person presets fade between two presets ramping the chosen sections over a duration, instead
#     of snapping every parameter at once. The `ontime.presets` payload now carries `fade_enabled`,
#     `fade_ms` and `fade_sections`; an older Link ignores them and snaps, so the UI only shows the
#     fade controls from this protocol on.
# 12: the FreeShow bridge (issue #195): `freeshow.assignment` / `freeshow.status` messages and the
#     `capabilities.freeshow` flag. An older Link never reports readiness, so the UI shows the
#     "waiting for Link" state from this protocol on.
# 13: Shure wireless integration (issue #198): `shure.assignment` / `shure.status` /
#     `shure.discover` / `shure.discover.result` messages and the `capabilities.shure` flag, plus
#     the per-channel `CHAN_NAME` modes. An older Link never talks to receivers on TCP 2202, so
#     Stagewire must not expect receiver names or status from it.
# 14: showday display screens (issue #199): `ontime.playback`, the running event and its timer,
#     so a display screen can count down the current block. An older Link never reports a timer,
#     and the screen says it is waiting for Link.
# 15: `battery_bars` per Shure channel in `shure.status` (transmitter battery, 0-5), for the
#     screens' wireless health widget.
# 16: `mixer.status`: the mute and signal state of the channel strips a job uses, read from
#     Mixing Station (mute by REST, signal from the metering subscription), for the screens' mixer
#     and line-check widgets.
# 17: `freeshow.live`: what FreeShow's output shows now (cleared or not, slide text, group), for the
#     screens' cue context.
# 18: `ontime.playback` carries the running order (`schedule`) and the custom field labels
#     (`custom_labels`), so the screens' run of show and custom fields work without a plan read.
# 19: a Link follows Ontime for any watched plan, so the timer and running order keep flowing
#     when the assigned list does not match. An older Link stops sending them in that case.
# 20: bus names are placed from the console's real strip layout. On a GLD an older Link wrote stereo
#     aux names onto the stereo inputs (the type Mixing Station calls "Aux") and skipped the
#     stereo matrixes. A console with no stereo-link switch (a GLD, which only gangs) also gets a
#     stereo pair's name on both legs.
# 21: a bus the console has no strip for is reported in the Link utilities page's error line
#     (sync.status.last_error) instead of only in Link's own log. Native stereo inputs take two
#     channel numbers (GLD-80 ST 1 = 45/46, ST 2 = 47/48) and Link maps them onto the console's
#     single stereo strip; an older Link would write ST 2 onto the wrong strip.
# 22: `mixer.levels` (issue #341): live meter levels for the screens' meter widgets. Stagewire
#     grants a `mixer.meters` lease while a screen with such a widget is online, and Link sends
#     levels only while it holds one. An older Link never sends levels, so the meters stay empty.
# 23: `mixer.selection` (issue #339): the input channel in PAFL on the console, so a channel list
#     can follow it ("Follow console"). An older Link never sends it, so following does nothing.
# 24: `mixer.demand` (issue #343): mixer data for a pushed list without a mic plan, asked for while
#     a screen with a mixer widget is online. An older Link ignores it and sends nothing.
# 25: a running line check (issue #344) asks for mixer data for up to 2 hours; a protocol-24 Link
#     stops after 2 minutes, so the check would stop ticking.
# 26: console drift report (issue #345): `sync.drift.request` / `sync.drift.result`. Only a Link
#     this new is asked (DRIFT_MIN_PROTOCOL); an older one is told to update instead of waiting.
# 27: Shure discovery sweeps TCP 2202 over an IP range (the Link's own /24s, or the operator's
#     `ranges`) and sends `shure.discover.progress` while it runs. An older Link only broadcasts
#     and sends no progress, so the UI shows an indeterminate "Scanning..." instead.
# 28: `log_level` in the settings Stagewire pushes. An older Link ignores it, logging at INFO.
# 29: PAFL (follow console) and live mutes read Mixing Station's messages without a `/val` path.
# 30: `log_level` (the level Link runs at) in the hello capabilities and the settings ack.
# 31: `settings` in the hello capabilities: the saved values the Link dialog shows (last reported).
# 32: the console check lists values the console did not answer (`unchecked`).
# 33: the console is written only by Send to utility (and a running mic plan). A reconnect
#     replays the list without writing it.
# 34: `lighting.scan` / `lighting.scan.result`: the Lights tab's read-only network check (Art-Net
#     nodes and the DMX heard per universe). Only a Link this new is asked
#     (LIGHTING_SCAN_MIN_PROTOCOL).
# 35: `lighting.rdm` / `lighting.rdm.progress` / `lighting.rdm.result`: the read-only RDM patch
#     check (address, footprint and personality of every RDM device the nodes report).
LATEST_LINK_PROTOCOL = 35
LIGHTING_SCAN_MIN_PROTOCOL = 34
LIGHTING_RDM_MIN_PROTOCOL = 35
DRIFT_MIN_PROTOCOL = 26
# The first protocol that understands ``sync.restart``. Separate from LATEST_LINK_PROTOCOL: a later
# bump makes a protocol-7 Link "outdated" but it can still be restarted remotely.
RESTART_MIN_PROTOCOL = 7


def link_is_outdated(capabilities: dict | None) -> bool:
    """True when a Link that has said hello reports an older protocol than this Stagewire.

    A utility that never connected has no capabilities yet: that is "unknown", not outdated.
    """
    if not capabilities:
        return False
    protocol = capabilities.get("protocol")
    return not isinstance(protocol, int) or protocol < LATEST_LINK_PROTOCOL


def link_can_report_drift(capabilities: dict | None) -> bool:
    """True when a connected Link answers ``sync.drift.request`` (issue #345)."""
    protocol = (capabilities or {}).get("protocol")
    return isinstance(protocol, int) and protocol >= DRIFT_MIN_PROTOCOL


class DriftItem(BaseModel):
    """One place the console differs from Stagewire's list."""

    number: int = Field(ge=1, le=512)
    field: Literal["name", "phantom", "patch"]
    stagewire: str | bool
    console: str | bool


class DriftUnchecked(BaseModel):
    """A value Link could not read from the console, so it was not compared (protocol 32)."""

    number: int = Field(ge=1, le=512)
    field: Literal["name", "phantom", "patch"]


class DriftResult(BaseModel):
    """Link's answer to ``sync.drift.request``. Read only: nothing was changed on the console."""

    request_id: str = Field(max_length=64)
    job_id: str = Field(default="", max_length=64)
    list_id: str = Field(default="", max_length=64)
    # The list the console was compared with, and how many channels it has (protocol 33).
    list_name: str = Field(default="", max_length=255)
    channels: int = Field(default=0, ge=0, le=2048)
    items: list[DriftItem] = Field(default_factory=list, max_length=2048)
    # Values the console did not answer: shown as "not checked", never as a match (protocol 32).
    unchecked: list[DriftUnchecked] = Field(default_factory=list, max_length=2048)
    error: str = Field(default="", max_length=1024)


class DriftFix(BaseModel):
    """One drift row resolved as "use Stagewire": Link writes that field to the console."""

    number: int = Field(ge=1, le=512)
    field: Literal["name", "phantom", "patch"]


class DriftFixResult(BaseModel):
    """Link's answer to ``sync.drift.fix``: an empty error means the console was written."""

    request_id: str = Field(max_length=64)
    number: int = Field(ge=0, le=512)
    field: str = Field(max_length=16)
    error: str = Field(default="", max_length=1024)


def link_can_restart(capabilities: dict | None) -> bool:
    """True when a connected Link is new enough to act on ``sync.restart``."""
    protocol = (capabilities or {}).get("protocol")
    return isinstance(protocol, int) and protocol >= RESTART_MIN_PROTOCOL


class SyncUtilityOut(SyncUtilityBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    platform: str
    version: str
    console_model: str
    capabilities: dict
    ms_base_url: str
    has_api_password: bool = False
    video_has_token: bool = False
    settings: dict
    settings_revision: int
    settings_acked_revision: int
    last_seen_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    # Derived by the router from the in-process socket registry, not a stored column.
    connected: bool = False

    @field_validator("settings", "capabilities", mode="before")
    @classmethod
    def _empty_json_object(cls, value):
        # Rows created before these JSON columns existed can still hold NULL.
        return value or {}

    @computed_field  # type: ignore[prop-decorator]
    @property
    def outdated(self) -> bool:
        return link_is_outdated(self.capabilities)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def can_restart(self) -> bool:
        return link_can_restart(self.capabilities)


class SyncUtilityCreated(SyncUtilityOut):
    """Registration result: the raw token is returned exactly once."""

    token: str


class UtilityTokenOut(BaseModel):
    token: str


class SyncAssignmentCreate(BaseModel):
    utility_id: UUID
    job_id: UUID
    list_id: UUID


class SyncAssignmentUpdate(BaseModel):
    """What can be changed on a pushed list without sending it again."""

    mixer_without_plan: bool


class SyncAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    utility_id: UUID
    job_id: UUID
    list_id: UUID
    enabled: bool
    mixer_without_plan: bool = False
    last_pushed_at: datetime | None
    applied_revision: int
    last_error: str
    created_at: datetime


class AssignmentStaleness(BaseModel):
    """What changed in a pushed list since the last send, limited to what the utility writes."""

    assignment_id: UUID
    utility_id: UUID
    list_id: UUID
    # Scope names (names, colors, phantom, patch, dca, buses, sends, stereo). Empty = up to date.
    changed: list[str]


class ChannelSnapshot(BaseModel):
    channel_number: int
    name: str
    color: str
    phantom_power: bool = False
    # DCA indices this channel belongs to, and the first soft-patch connector
    # (e.g. "dSnake 3") the Stagewire channel is patched to.
    dca: list[int] = []
    patch: str = ""
    patch_label: str = ""
    patch_device: str = ""
    patch_family: str = ""
    # First dSnake channel occupied by this patch device (0 for the main box,
    # 24 for the first expansion, 32 for the second, ...).
    patch_base: int = 0
    tap_point: str = ""
    # Stereo link, as Stagewire models it: "primary" is the lower channel number. ``stereo_partner``
    # is the other leg's channel number (0 when not linked). Link uses them only when its stereo
    # sync is switched on.
    stereo_role: str = ""
    stereo_partner: int = 0


class DcaSnapshot(BaseModel):
    index: int
    name: str
    color: str


class FxSnapshot(BaseModel):
    index: int
    name: str


class AssignmentSnapshot(BaseModel):
    job_id: UUID
    list_id: UUID
    list_name: str
    console_model: str
    channels: list[ChannelSnapshot]
    outputs: list[dict]
    dcas: list[DcaSnapshot]
    fx: list[FxSnapshot]
    # Set by the router at push time; echoed back by the utility in sync.status.
    revision: int


class FreeShowBinding(BaseModel):
    """One planned FreeShow endpoint, sent to Link with the job's assignment."""

    device_id: UUID
    name: str = ""
    output_id: str = ""
    stage_layout: str = ""
    show_name: str = ""


class FreeShowWarning(BaseModel):
    """A showday readiness problem Link found (offline plugin, missing output/show, ...).

    ``code`` is deliberately a plain str (not a Literal): a newer Link may add a warning kind
    Stagewire does not know yet, and that must not make the server drop the whole report. The UI
    renders known codes with friendly copy and falls back to the raw ``message`` for unknown ones.
    """

    code: str
    message: str = ""
    # A str rather than a UUID: the binding's device id is a UUID today, but a future Link may
    # attach any identifier and a malformed one must not invalidate the whole report.
    device_id: str | None = None


class FreeShowStatusIngest(BaseModel):
    """Link's FreeShow plugin health + readiness report.

    Deliberately permissive on lists/counts: the payload is display-only and the browser applies
    it verbatim, so a newer Link adding a field must not make an old server drop the whole report.
    """

    model_config = ConfigDict(extra="allow")

    job_id: UUID
    reachable: bool = False
    transport: str = "http"
    shows: list[dict] = Field(default_factory=list)
    outputs: list[dict] = Field(default_factory=list)
    variables: int = 0
    warnings: list[FreeShowWarning] = Field(default_factory=list)
    error: str = ""
