"""Label designs that users saved, for every job (the label editor's own presets).

A design is made from scratch or from another one, and the editor shows the saved ones together
with those that come with the app. They are company-wide: every logged-in user reads and prints
with them, and an editor saves, changes and removes them.

Realtime: every write publishes ``label_designs.update`` to the company-wide room
(``/ws/instance``), so an open editor in another browser follows at once (AGENTS.md section 11).
The event is without the designs, which can hold pictures: the page gets the list again.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import JSON, DateTime, String, Uuid, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, get_db
from app.domains.auth.deps import get_current_user, require_editor


class LabelDesign(Base):
    __tablename__ = "label_designs"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    # What the label is for: its fields and its list of items differ.
    kind: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(160))
    design: Mapped[dict] = mapped_column(JSON)
    updated_by: Mapped[str] = mapped_column(String(255), default="", server_default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DesignElement(BaseModel):
    """An element of a design. What a kind doesn't use is left out."""

    id: str = Field(max_length=100)
    kind: Literal["text", "barcode", "qrcode", "logo", "picture", "line", "box", "repeat"]
    x: float = Field(0, ge=-1000, le=1000)
    y: float = Field(0, ge=-1000, le=1000)
    w: float = Field(gt=0, le=1000)
    h: float = Field(gt=0, le=1000)
    rotate: Literal[0, 90, 180, 270] = 0
    text: str | None = Field(None, max_length=2000)
    size: float | None = Field(None, gt=0, le=1000)
    bold: bool | None = None
    align: Literal["left", "center", "right"] | None = None
    valign: Literal["top", "middle", "bottom"] | None = None
    fit: bool | None = None
    lines: int | None = Field(None, ge=1, le=50)
    source: str | None = Field(None, max_length=100)
    invert: bool | None = None
    # A picture is a part of the design, made small by the editor. An address would be loaded
    # from somewhere else.
    src: str | None = Field(
        None, max_length=400_000, pattern=r"^(data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+)?$"
    )
    photo: bool | None = None
    stroke: float | None = Field(None, ge=0, le=1000)
    fill: bool | None = None
    radius: float | None = Field(None, ge=0, le=1000)
    direction: Literal["right", "down"] | None = None
    line: bool | None = None
    onlyUsed: bool | None = None
    elements: list[DesignElement] | None = Field(None, max_length=200)


# A saved design is read by everyone who opens the label editor, pictures and all, so it is kept
# small: a handful of logos and photos fit. One picture alone may be 400 KB (``src``).
MAX_DESIGN_BYTES = 2_000_000


class Design(BaseModel):
    """A design of the package @sj-tech-sweden/label-printing, which also describes it."""

    version: Literal[2] = 2
    widthMm: float = Field(gt=0, le=1000)
    heightMm: float = Field(gt=0, le=1000)
    grow: Literal["", "width", "height"] = ""
    elements: list[DesignElement] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _small_and_flat(self):
        # The editor puts a repeated part only on the label itself, never inside another one
        # (EcLabelEditor), and the package lays out only those: so one level, and no deeper.
        for element in self.elements:
            if any(inner.elements is not None for inner in element.elements or []):
                raise ValueError("A repeated part can't hold another one")
        size = len(self.model_dump_json(exclude_none=True))
        if size > MAX_DESIGN_BYTES:
            raise ValueError(
                f"The design is too large ({size // 1000} kB, at most "
                f"{MAX_DESIGN_BYTES // 1000} kB). Use fewer or smaller pictures."
            )
        return self


class LabelDesignWrite(BaseModel):
    kind: Literal["device", "cable", "channel", "job"]
    name: str = Field(min_length=1, max_length=160)
    design: Design


class LabelDesignRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    name: str
    design: dict
    updated_by: str
    updated_at: datetime


router = APIRouter(prefix="/label-designs", tags=["reports"])


async def _all(db: AsyncSession) -> list[LabelDesignRead]:
    rows = await db.scalars(
        select(LabelDesign).order_by(func.lower(LabelDesign.name), LabelDesign.id)
    )
    return [LabelDesignRead.model_validate(row) for row in rows]


async def _publish() -> None:
    from app.domains.audio.ws import publish_instance_event

    await publish_instance_event("label_designs.update", {})


async def _get(db: AsyncSession, design_id: UUID) -> LabelDesign:
    row = await db.get(LabelDesign, design_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Label design not found")
    return row


def _fill(row: LabelDesign, payload: LabelDesignWrite, user) -> None:
    row.kind = payload.kind
    row.name = payload.name.strip() or payload.name
    row.design = payload.design.model_dump(exclude_none=True)
    row.updated_by = getattr(user, "email", "") or ""
    row.updated_at = datetime.now(UTC)


@router.get("", dependencies=[Depends(get_current_user)])
async def list_label_designs(db: AsyncSession = Depends(get_db)) -> list[LabelDesignRead]:
    """The label designs that users saved, by name."""
    return await _all(db)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_label_design(
    payload: LabelDesignWrite, db: AsyncSession = Depends(get_db), user=Depends(require_editor)
) -> LabelDesignRead:
    row = LabelDesign()
    _fill(row, payload, user)
    db.add(row)
    await db.commit()
    await _publish()
    return LabelDesignRead.model_validate(row)


@router.put("/{design_id}")
async def update_label_design(
    design_id: UUID,
    payload: LabelDesignWrite,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_editor),
) -> LabelDesignRead:
    row = await _get(db, design_id)
    _fill(row, payload, user)
    await db.commit()
    await _publish()
    return LabelDesignRead.model_validate(row)


@router.delete(
    "/{design_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_editor)],
)
async def delete_label_design(design_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    await db.delete(await _get(db, design_id))
    await db.commit()
    await _publish()
