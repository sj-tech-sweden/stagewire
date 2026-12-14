from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.models import ProductionJob
from app.domains.graph.models import GraphDevice
from app.domains.venues.base_rig import after_clone, clone_base_rig_to_job
from app.domains.venues.models import Venue

SNAPSHOT_FIELDS = (
    "venue_width_cm",
    "venue_height_cm",
    "stage_x_cm",
    "stage_y_cm",
    "stage_width_cm",
    "stage_height_cm",
    "target_spl_db",
    "listening_height_cm",
)

SNAPSHOT_SHAPE_MAP = {
    "footprint_shape": "venue_footprint_shape",
    "stage_shape": "venue_stage_shape",
    # The job column carries a venue_ prefix, so this cannot sit in SNAPSHOT_FIELDS (which copies
    # under the same name).
    "stage_deck_height_cm": "venue_stage_deck_height_cm",
    "ceiling_height_cm": "venue_ceiling_height_cm",
    "has_walls": "venue_has_walls",
}

# Custom-polygon outlines (footprint in venue cm, stage in stage-relative cm) copied
# onto the job so the stage plot shows the same drawn shape once the venue is assigned.
SNAPSHOT_POLYGON_MAP = {
    "footprint_polygon": "venue_footprint_polygon",
    "stage_polygon": "venue_stage_polygon",
    "stage_stairs": "venue_stage_stairs",
    "surfaces": "venue_surfaces",
    "wall_sides": "venue_wall_sides",
}


async def list_venues(db: AsyncSession) -> list[Venue]:
    result = await db.execute(select(Venue).order_by(Venue.name))
    return list(result.scalars().all())


async def get_venue(db: AsyncSession, venue_id: UUID) -> Venue | None:
    return await db.get(Venue, venue_id)


async def create_venue(db: AsyncSession, data: dict) -> Venue:
    venue = Venue(**data)
    db.add(venue)
    await db.commit()
    await db.refresh(venue)
    return venue


async def update_venue(db: AsyncSession, venue: Venue, data: dict) -> Venue:
    for key, value in data.items():
        setattr(venue, key, value)
    await db.commit()
    await db.refresh(venue)
    return venue


async def rename_jobs(db: AsyncSession, venue: Venue) -> list[ProductionJob]:
    """Give every job at ``venue`` the venue's current name; return the jobs that changed.

    A job's ``venue_name`` is derived from its venue while one is linked (#293): the job PATCH
    refuses another value, the migration aligned old rows, and this keeps it right after a rename.
    The name is stored rather than joined at read time so every reader (reports, crew view,
    job lists, realtime payloads) keeps reading one column.
    """
    jobs = list(
        (
            await db.scalars(
                select(ProductionJob).where(
                    ProductionJob.venue_id == venue.id, ProductionJob.venue_name != venue.name
                )
            )
        ).all()
    )
    for job in jobs:
        job.venue_name = venue.name
    if jobs:
        await db.commit()
        for job in jobs:
            await db.refresh(job)
    return jobs


async def delete_venue(db: AsyncSession, venue: Venue) -> None:
    await db.execute(
        update(ProductionJob).where(ProductionJob.venue_id == venue.id).values(venue_id=None)
    )
    from app.domains.history import service as history

    await history.purge(db, "venue", venue.id)
    await db.delete(venue)
    await db.commit()


def _apply_venue_snapshot(job: ProductionJob, venue: Venue) -> None:
    for field in SNAPSHOT_FIELDS:
        setattr(job, field, getattr(venue, field))
    for venue_field, job_field in SNAPSHOT_SHAPE_MAP.items():
        setattr(job, job_field, getattr(venue, venue_field))
    for venue_field, job_field in SNAPSHOT_POLYGON_MAP.items():
        setattr(job, job_field, list(getattr(venue, venue_field) or []))
    job.venue_background_image_url = venue.background_image_url
    job.audience_polygon = list(venue.audience_polygon or [])
    job.venue_name = venue.name


async def assign_venue(db: AsyncSession, job: ProductionJob, venue: Venue | None) -> ProductionJob:
    job.venue_id = venue.id if venue else None
    if venue is not None:
        _apply_venue_snapshot(job, venue)
        # A job that already has a graph was either assigned before or edited by hand, so we leave
        # it untouched. Otherwise the venue's Standard Base Rig seeds the job's graph.
        if not await _job_has_graph(db, job.id):
            copied = await clone_base_rig_to_job(db, venue.id, job.id)
            await after_clone(db, job.id, copied)
    await db.commit()
    await db.refresh(job)
    return job


async def _job_has_graph(db: AsyncSession, job_id: UUID) -> bool:
    existing = (
        await db.scalars(select(GraphDevice).where(GraphDevice.job_id == job_id).limit(1))
    ).first()
    return existing is not None


async def propagate_venue(
    db: AsyncSession, venue: Venue, scope: str
) -> tuple[list[ProductionJob], list[dict]]:
    """Copy the venue's current dimensions into the jobs that use it.

    scope="all" updates every job assigned to the venue. scope="newer" only updates
    jobs created since the venue was last propagated (or since the venue was created,
    if it has never been propagated).
    """
    query = select(ProductionJob).where(ProductionJob.venue_id == venue.id)
    if scope == "newer":
        cutoff = venue.propagated_at or venue.created_at
        query = query.where(ProductionJob.created_at > cutoff)
    result = await db.execute(query)
    jobs = list(result.scalars().all())
    conflicts: list[dict] = []
    for job in jobs:
        _apply_venue_snapshot(job, venue)
        # Push the Standard Base Rig additively: an empty job gets the full rig, while a job that
        # already has gear keeps its layout and only gains new venue items (never overwritten).
        copied = await clone_base_rig_to_job(db, venue.id, job.id)
        await after_clone(db, job.id, copied)
        # the job kept its own patch on these sockets; the caller reports them (#267)
        conflicts += [
            {**c, "job_id": str(job.id), "job_title": job.title} for c in copied.conflicts
        ]
    venue.propagated_at = datetime.now()
    await db.commit()
    for job in jobs:
        await db.refresh(job)
    return jobs, conflicts
