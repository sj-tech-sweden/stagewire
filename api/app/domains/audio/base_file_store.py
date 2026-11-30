"""Persistence for imported console base scenes.

Some console file formats are proprietary. Rather than generating a possibly
invalid scene from scratch, Stagewire keeps a base file the user exported from
their own desk/app and patches the fields it understands (currently channel names
and colours). Files are keyed by the channel list that owns them, so a job can
have different bases for its FOH and monitor lists.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.models import ConsoleBaseFile

KINDS = ("qu", "mixing_station")


def is_known_kind(kind: str) -> bool:
    return kind in KINDS


async def get_base_file(
    db: AsyncSession, list_node_id: uuid.UUID, kind: str
) -> ConsoleBaseFile | None:
    return await db.get(ConsoleBaseFile, (list_node_id, kind))


async def list_base_files(db: AsyncSession, list_node_id: uuid.UUID) -> list[ConsoleBaseFile]:
    result = await db.scalars(
        select(ConsoleBaseFile)
        .where(ConsoleBaseFile.list_node_id == list_node_id)
        .order_by(ConsoleBaseFile.kind)
    )
    return list(result.all())


async def upsert_base_file(
    db: AsyncSession,
    list_node_id: uuid.UUID,
    kind: str,
    content: bytes,
    filename: str,
    *,
    job_id: uuid.UUID | None = None,
    venue_id: uuid.UUID | None = None,
) -> ConsoleBaseFile:
    """Store (or replace) a base scene. Caller commits."""
    if (job_id is None) == (venue_id is None):
        raise ValueError("upsert_base_file requires exactly one of job_id / venue_id")
    row = await get_base_file(db, list_node_id, kind)
    if row is None:
        row = ConsoleBaseFile(
            list_node_id=list_node_id,
            kind=kind,
            job_id=job_id,
            venue_id=venue_id,
            content=content,
            filename=filename,
        )
        db.add(row)
    else:
        row.content = content
        row.filename = filename
        row.job_id = job_id
        row.venue_id = venue_id
    await db.flush()
    return row


async def delete_base_file(db: AsyncSession, list_node_id: uuid.UUID, kind: str) -> bool:
    row = await get_base_file(db, list_node_id, kind)
    if row is None:
        return False
    await db.delete(row)
    await db.flush()
    return True


async def attach_to_view(db: AsyncSession, list_node_id: uuid.UUID, view) -> None:
    """Put any imported base scene bytes on the export view for the exporters.

    Mirrors how the WWB show file is attached: the exporter gets the same list
    object the legacy and graph readers produce, plus the user's own base file.
    """
    for kind, attribute in (
        ("qu", "qu_base_scene_content"),
        ("mixing_station", "mixing_station_base_scene_content"),
    ):
        row = await get_base_file(db, list_node_id, kind)
        setattr(view[0], attribute, row.content if row else None)
