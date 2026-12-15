from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class RoleMapping(BaseModel):
    """An Ontime field naming who plays an instrument, tied to that instrument's mic channel."""

    field: str = Field(..., min_length=1, max_length=64)
    # None until the user picks which channel is (for example) the piano mic.
    channel_id: UUID | None = None


class PresetsConfig(BaseModel):
    """Person presets: off by default; ``scope`` is the console's bit mask of what they touch."""

    enabled: bool = False
    # Default EQ + Dyn on a GLD (bits 4 and 3). Never faders: Main is a different bit.
    scope: int = Field((1 << 3) | (1 << 4), ge=0, le=2**31 - 1)
    # Re-apply a person's preset even when they already had the mic in the previous song.
    reapply_same: bool = False
    # Which mics the COMMON baseline restores: ``None`` = every mic in the plan, or a selection of
    # channel ids. A mic's own baseline always wins over the common one.
    common_channel_ids: list[UUID] | None = Field(None, max_length=500)
    # Learn from the show: tweaks made on the console while a person is on a mic update **that
    # person's** preset (and create it if they had none). Never the baselines.
    learn: bool = False
    # Fade between presets: ramp chosen sections over ``fade_ms`` instead of snapping when a person
    # takes or leaves a mic. Only ``fade_sections`` are ramped; everything else (and any section a
    # console cannot set live, e.g. EQ bands on a Qu) is applied at once. An empty ``fade_sections``
    # (or ``fade_enabled`` off) falls back to the instant recall.
    fade_enabled: bool = False
    # Ramp duration in ms. Bounded so a mistuned value cannot leave a mic chasing for seconds: the
    # realized fade is ``fade_ms`` plus the console's write overhead, so keep it short.
    fade_ms: int = Field(400, ge=50, le=5000)
    # Which processing sections to ramp. Defaults to EQ only: the most audible, smallest section: it
    # fades smoothest. More sections widen the ramp to more parameters, making each step larger
    # (steppier) for the same ``fade_ms``.
    fade_sections: list[str] = Field(default_factory=lambda: ["eq"])


class CaptureRequest(BaseModel):
    """Ask Link to read a channel's settings from the console and store them."""

    kind: Literal["person", "baseline", "common"]
    # person: the person key; baseline / common: ignored (``channel_id`` is the mic that is read;
    # for "common" it is only the reference the shared baseline is taken from)
    key: str = Field("", max_length=200)
    # The console channel to read: the mic for a baseline, the mic the person is on for a preset.
    channel_id: UUID


class DescribeRequest(BaseModel):
    """Ask Link for the console's own description of a channel's parameters (range, unit, step)."""

    channel_id: UUID


class PresetEdit(BaseModel):
    """Edit a captured preset: ``values = {"gate": {"thr": -35.0}, "dyn": {"on": true}}``."""

    kind: Literal["person", "baseline", "common"]
    key: str = Field("", max_length=200)
    values: dict[str, dict[str, bool | int | float]] = Field(..., max_length=8)


class MicPreference(BaseModel):
    """A soft preference on one mic (see ``solver.MicPref`` for how it is weighed).

    With ``person_key`` it says "this person should get this mic if possible" and ``priority``
    (1-5) is how much; without it, it ranks the mic ("use the best ones first") and 0 means no
    rank. Both are only preferences: they never make a plan infeasible.
    """

    person_key: str | None = Field(None, max_length=200)
    # Several people for one mic (they share it when they never sing together). ``person_key``
    # is the older single form and is still accepted; both are folded into ``person_keys``.
    person_keys: list[str] = Field(default_factory=list, max_length=50)
    # The mic's rank ("use this one first"), independent of who is named. Older clients sent
    # one ``priority`` for both; without ``strength`` and with people named it is read as the
    # strength of the wish, as it always was.
    priority: int = Field(0, ge=0, le=5)
    # How strongly the named people should get this mic (1-5); None = the older single form.
    strength: int | None = Field(None, ge=0, le=5)


MicType = Literal["handheld", "headset", "lavalier", "instrument"]


class MicNeedConfig(BaseModel):
    """House rules for "how many mics does the show need?" (``micneed.py``), per channel list."""

    # Songs that must lie between two different people on one mic (0 = just never the same song).
    gap_songs: int = Field(1, ge=0, le=10)
    # At most this many different people on a mic; None = no limit, 1 = a mic per person.
    max_people_per_mic: int | None = Field(None, ge=1, le=20)
    # Let a person move between mics song by song instead of keeping one all show.
    allow_change: bool = False
    spare_mics: int = Field(0, ge=0, le=50)
    spare_percent: int = Field(0, ge=0, le=100)


class MicPlanConfigUpdate(BaseModel):
    utility_id: UUID | None = None
    rundown_id: str = Field("", max_length=64)
    solist_field: str = Field("Solist", min_length=1, max_length=64)
    write_field: str = Field("Ljud", min_length=1, max_length=64)
    # Plan-owned field for "who changes mic vs the previous song"; empty turns it off.
    changes_field: str = Field("Mikbyten", max_length=64)
    roles: list[RoleMapping] = Field(default_factory=list, max_length=12)
    # Names that take no mic (placeholders such as "X"); compared by trimmed, case-folded text.
    ignored: list[str] = Field(default_factory=list, max_length=200)
    # Per-list switch for live per-song mic names on the console (see micplan/live.py).
    live_names: bool = True
    # None = leave the stored person-presets settings as they are. The connection form and the
    # live-names switch do not send this block, and must not reset it to the defaults.
    presets: PresetsConfig | None = None
    # Per-mic preferences: mic channel id -> preference. The whole map is replaced when sent; None
    # leaves the stored preferences alone (like ``presets``), so the connection form and the
    # live-names switch, which do not send it, never wipe them.
    mic_preferences: dict[str, MicPreference] | None = Field(None, max_length=500)
    # Mic-need rules and each person's mic type (person key -> type; anyone missing is a handheld).
    # None leaves the stored values alone, like the blocks above.
    need: MicNeedConfig | None = None
    person_types: dict[str, MicType] | None = Field(None, max_length=500)


class ManualPlanUpdate(BaseModel):
    """The manual plan: person (as typed in Ontime) -> the mic channel they get.

    The whole map is replaced. Several persons naming one mic is a group sharing it; a person
    mapped to ``None`` is released back to the solver.
    """

    assignments: dict[str, UUID | None] = Field(..., max_length=500)


class LockUpdate(BaseModel):
    locked: bool


class VersionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)


class ProposalDecision(BaseModel):
    """Accept / decline names the exact proposal the user looked at, so a newer one is not hit."""

    proposal_id: str = Field(..., min_length=1, max_length=64)


class FetchQueued(BaseModel):
    request_id: str
    # False when the chosen utility has no live socket on this worker: the request is still
    # published (another worker may own the socket), the tab just warns that Link may be offline.
    utility_connected: bool
