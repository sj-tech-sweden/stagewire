from uuid import UUID

from pydantic import BaseModel, Field


class RoleMapping(BaseModel):
    """An Ontime field naming who plays an instrument, tied to that instrument's mic channel."""

    field: str = Field(..., min_length=1, max_length=64)
    # None until the user picks which channel is (for example) the piano mic.
    channel_id: UUID | None = None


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


class ProposalDecision(BaseModel):
    """Accept / decline names the exact proposal the user looked at, so a newer one is not hit."""

    proposal_id: str = Field(..., min_length=1, max_length=64)


class FetchQueued(BaseModel):
    request_id: str
    # False when the chosen utility has no live socket on this worker: the request is still
    # published (another worker may own the socket), the tab just warns that Link may be offline.
    utility_connected: bool
