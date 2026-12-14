"""Keeping a Stagewire job and its stockwire-rental job in step (#293).

Field ownership, once a job is linked (before that, every field is typed in whichever app the job
was made in, and the first create/link carries it over):

- stockwire-rental owns the rental period (``start_date``/``end_date``), the customer
  (``company_name`` and the contact person), ``location_in_venue``, the venue and the status.
  Stagewire refuses a different value for them (:func:`check_owned_writes`) and copies them from
  the rental job whenever a linked job is opened (:func:`apply_rental_job`).
- Stagewire owns the show title (the rental job's ``description``), the notes and everything in
  the plot. Edits to title/notes are pushed as a partial rental ``PUT`` (:func:`rental_update`).

There is no rental webhook; "refresh on open" (``POST /stockwire/jobs/{id}/refresh``) is the
rental -> Stagewire path, and its changes reach other open clients as a ``job.update`` event.

Venues are matched through ``Venue.stockwire_venue_id``. A rental venue no Stagewire venue is
linked to yet is not guessed: :func:`apply_rental_job` returns a *venue question* the job page
asks once, and the answer is remembered on the venue, so the next job at that venue just follows.
"""

from datetime import UTC, date, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.models import ProductionJob
from app.domains.venues.models import Venue

# Job columns stockwire-rental owns once linked, and the rental field each one comes from.
RENTAL_OWNED: dict[str, str] = {
    "start_date": "start_date",
    "end_date": "end_date",
    "company_name": "company_name",
    "location_in_venue": "location_in_venue",
}
# Job columns Stagewire owns and pushes, and the rental field each one is written to.
PUSHED: dict[str, str] = {"title": "description", "notes": "notes"}

EXTERNAL_SOURCE = "stagewire"


def _same(current: Any, wanted: Any) -> bool:
    """Equal as far as the user can tell: None and "" are the same empty text."""
    if isinstance(current, str) or isinstance(wanted, str):
        return (current or "") == (wanted or "")
    return current == wanted


def locked_fields(job: ProductionJob) -> set[str]:
    """The job fields that may not be written directly right now."""
    locked: set[str] = set()
    if job.venue_id is not None:
        # The venue's name, renamed with the venue (see venues router update_venue).
        locked.add("venue_name")
    if job.stockwire_job_id:
        locked.update(RENTAL_OWNED)
        locked.add("venue_name")
    return locked


def check_owned_writes(job: ProductionJob, data: dict) -> None:
    """Refuse a PATCH that changes a field this job does not own (409).

    Sending the current value is fine: the job details dialog saves the whole form, including
    read-only fields, and that must not fail.
    """
    blocked = sorted(
        key for key in locked_fields(job) & data.keys() if not _same(getattr(job, key), data[key])
    )
    if not blocked:
        return
    if job.stockwire_job_id:
        detail = f"{', '.join(blocked)} come from the linked Stockwire job; change them there"
    else:
        detail = "venue_name is the linked venue's name; rename the venue or unlink it"
    raise HTTPException(status.HTTP_409_CONFLICT, detail)


def rental_update(data: dict) -> dict:
    """The partial rental ``PUT`` body for a Stagewire PATCH (only the fields Stagewire owns)."""
    return {PUSHED[key]: (value or None) for key, value in data.items() if key in PUSHED}


def _as_date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


async def venue_for_rental(db: AsyncSession, stockwire_venue_id: Any) -> Venue | None:
    """The Stagewire venue remembered for a rental venue id, if any."""
    if stockwire_venue_id in (None, ""):
        return None
    return (
        await db.scalars(select(Venue).where(Venue.stockwire_venue_id == str(stockwire_venue_id)))
    ).first()


async def venues_named(db: AsyncSession, name: str) -> list[Venue]:
    """Stagewire venues with exactly this name, ignoring case and outer spaces."""
    wanted = (name or "").strip().lower()
    if not wanted:
        return []
    return list(
        (await db.scalars(select(Venue).where(func.lower(func.trim(Venue.name)) == wanted))).all()
    )


async def remember_venue(db: AsyncSession, venue: Venue, stockwire_venue_id: Any) -> None:
    """Link ``venue`` to a rental venue, taking the link away from any other venue first.

    One rental venue maps to one Stagewire venue (unique column), so answering the question again
    with a different Stagewire venue moves the link instead of failing.
    """
    sid = str(stockwire_venue_id)
    others = (
        await db.scalars(select(Venue).where(Venue.stockwire_venue_id == sid, Venue.id != venue.id))
    ).all()
    for other in others:
        other.stockwire_venue_id = None
    if others:
        await db.flush()
    venue.stockwire_venue_id = sid


async def _contact_name(sw, rental: dict, current: str) -> str:
    person_id = rental.get("contact_person_id")
    if not person_id:
        return ""
    person = await sw.get_person(person_id)
    if person is None:
        # Could not read it this time: keep what we had rather than blanking it.
        return current
    return " ".join(p for p in (person.get("first_name"), person.get("last_name")) if p).strip()


async def apply_rental_job(
    db: AsyncSession, job: ProductionJob, rental: dict, sw
) -> dict[str, Any]:
    """Copy the fields stockwire-rental owns from ``rental`` onto ``job`` and commit.

    Returns ``{"changed": bool, "venue_question": dict | None}``. The question is set when the
    rental job has a venue no Stagewire venue is linked to yet; the job keeps its current venue
    (or shows the rental venue's name as text) until the user answers it.
    """
    from app.domains.venues import service as venue_service

    changed = False

    def put(field: str, value: Any) -> None:
        nonlocal changed
        if not _same(getattr(job, field), value):
            setattr(job, field, value)
            changed = True

    put("start_date", _as_date(rental.get("start_date")))
    put("end_date", _as_date(rental.get("end_date")))
    put("company_name", str(rental.get("company_name") or ""))
    put("location_in_venue", str(rental.get("location_in_venue") or ""))
    put("stockwire_status", str(rental.get("status") or ""))
    put("contact_name", await _contact_name(sw, rental, job.contact_name))

    question: dict[str, Any] | None = None
    rental_venue_id = rental.get("venue_id")
    rental_venue_name = str(rental.get("venue_name") or "")
    if rental_venue_id not in (None, ""):
        venue = await venue_for_rental(db, rental_venue_id)
        if venue is not None:
            if job.venue_id != venue.id:
                # assign_venue copies the venue's dimensions and seeds an empty job's graph from
                # the venue's base rig, exactly like picking the venue by hand. It commits.
                job.stockwire_synced_at = datetime.now(UTC)
                await venue_service.assign_venue(db, job, venue)
                return {"changed": True, "venue_question": None}
        else:
            question = {
                "stockwire_venue_id": str(rental_venue_id),
                "name": rental_venue_name,
                "candidates": [
                    {"id": str(v.id), "name": v.name}
                    for v in await venues_named(db, rental_venue_name)
                    if v.stockwire_venue_id is None
                ],
            }
            if job.venue_id is None:
                put("venue_name", rental_venue_name)
    elif job.venue_id is None:
        put("venue_name", rental_venue_name)
    job.stockwire_synced_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(job)
    return {"changed": changed, "venue_question": question}
