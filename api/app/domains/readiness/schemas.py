from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Domain = Literal["sound", "lights", "video", "power", "rigging", "bookings"]
Severity = Literal["blocker", "warning"]


class FindingTarget(BaseModel):
    """Where a finding is fixed: the workspace mode to open and the item to select there.

    ``id`` is the id the item's own area uses for it (a graph node id, a channel's public id, a
    power node's ``power_id``); the web resolves it against the graph it already holds.
    """

    mode: str
    id: str | None = None


class FindingAck(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    acknowledged_by: str
    acknowledged_at: datetime


class Finding(BaseModel):
    # code:target, stable while the item exists: what an acknowledgement is stored under
    key: str
    domain: Domain
    severity: Severity
    code: str
    # i18n key (``readiness.finding.<code>``) and its params; ``detail`` may carry the English
    # text an older check already produces (graph validation), shown under the translated line
    message: str
    params: dict[str, Any] = Field(default_factory=dict)
    target: FindingTarget
    ack: FindingAck | None = None


class ConsoleCheck(BaseModel):
    """The last console check (issue #345) Link reported for this job: a summary only."""

    at: datetime
    utility_id: str
    list_name: str = ""
    channels: int = 0
    differences: int = 0
    unchecked: int = 0
    error: str = ""


class ReadinessRead(BaseModel):
    findings: list[Finding]
    # the checks that ran, so an empty page can say what was looked at
    checks: list[str]
    console_check: ConsoleCheck | None = None


class AckWrite(BaseModel):
    key: str = Field(min_length=1, max_length=255)
