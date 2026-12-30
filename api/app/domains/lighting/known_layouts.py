"""3D layouts that Stagewire knows already, put on a job's modes that have none.

A fixture type that came by name (typed in, a CSV, Stockwire, an MVR without its GDTF) has modes
with only a channel count, so the live light in the 3D view would draw it dark until somebody filled
its layout by hand. When live light starts it asks for this first (``fill_known``): a mode whose
fixture is in the company's own fixtures or in the bundled QLC+ library gets the layout from there.

It is a lookup and never a guess, since a wrong layout shows light that is not there:

- the maker and model have to be the same, letters and digits only ("Mega Par" = "MEGA-PAR").
  Without a maker on the type, the name may hold both, or be a model that only one maker has;
- the channel count has to be the same, and the mode's name too, unless every mode of that length
  has the same layout.

Only a mode without channels and cells is filled, as in ``console_sync``. One that an editor cleared
stays dark: ``service.update_mode`` keeps that as ``service.CLEARED_VISUAL``. (A mode can also hold
the other values of a layout and no channels: from a console that does not know the fixture.)
"""

import re
import unicodedata
import uuid
from functools import lru_cache

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.auth.deps import get_current_user
from app.domains.lighting import qlcplus, schemas, service
from app.domains.lighting import router as lighting_router
from app.domains.lighting.models import FixtureMode, FixtureType, OwnFixture

router = APIRouter(tags=["lighting"], dependencies=[Depends(get_current_user)])

# (mode name, channel count, layout)
Mode = tuple[str, int, dict]
# What a maker is also called, as _plain writes it -> as the QLC+ library has it
MAKER_ALIASES = {"adj": "americandj"}


def _plain(text: str | None) -> str:
    folded = unicodedata.normalize("NFD", (text or "").casefold())
    return re.sub(r"[^a-z0-9]", "", folded)


def _maker(text: str | None) -> str:
    plain = _plain(text)
    return MAKER_ALIASES.get(plain, plain)


class Known:
    """Fixtures by name: ``add`` them, then ``modes_of`` a type's maker and name."""

    def __init__(self) -> None:
        self._full: dict[str, list[Mode]] = {}
        self._model: dict[str, dict[str, list[Mode]]] = {}

    def add(self, manufacturer: str, model: str, modes: list[Mode]) -> None:
        maker, name = _maker(manufacturer), _plain(model)
        if not name:
            return
        self._full[maker + name] = modes
        self._model.setdefault(name, {})[maker] = modes

    def modes_of(self, manufacturer: str, name: str) -> list[Mode]:
        maker, model = _maker(manufacturer), _plain(name)
        if not model:
            return []
        if maker:
            found = self._full.get(maker + model)
            if found is not None:
                return found
        # the name may start with the maker ("ADJ Mega Bar"), also when the maker is filled in
        first, _, rest = name.strip().partition(" ")
        for full in (model, _maker(first) + _plain(rest)):
            found = self._full.get(full)
            if found is not None and (not maker or full.startswith(maker)):
                return found
        makers = {} if maker else self._model.get(model, {})
        return next(iter(makers.values())) if len(makers) == 1 else []


def layout_for(modes: list[Mode], name: str, footprint: int) -> dict:
    """The layout of the mode with this name and channel count, {} when that is not certain."""
    same_size = [m for m in modes if m[1] == footprint]
    named = [m for m in same_size if _plain(m[0]) == _plain(name)]
    layouts = [service.checked_visual(m[2]) for m in named or same_size]
    if not layouts or any(layout != layouts[0] for layout in layouts):
        return {}
    first = layouts[0]
    return first if first.get("channels") or first.get("cells") else {}


@lru_cache(maxsize=1)
def _qlcplus() -> Known:
    known = Known()
    for entry in qlcplus.library().values():
        modes = [(n, v["footprint"], qlcplus.mode_visual(v)) for n, v in entry["modes"].items()]
        known.add(entry["manufacturer"], entry["model"], modes)
    return known


def _is_bare(mode: FixtureMode) -> bool:
    visual = mode.visual or {}
    return visual != service.CLEARED_VISUAL and not (visual.get("channels") or visual.get("cells"))


async def _own(db: AsyncSession) -> Known:
    known = Known()
    for row in await db.scalars(select(OwnFixture)):
        modes = [(m["name"], m["footprint"], m.get("visual") or {}) for m in row.modes]
        known.add(row.manufacturer, row.name, modes)
    return known


async def fill_known(db: AsyncSession, job_id: uuid.UUID) -> list[FixtureType]:
    """Fill the job's modes without a layout; the types that changed."""
    bare = [t for t in await service.list_types(db, job_id) if any(_is_bare(m) for m in t.modes)]
    if not bare:
        return []
    # the company's own description of a fixture wins over the library's
    sources = [await _own(db), _qlcplus()]
    changed = []
    for fixture_type in bare:
        known = [s.modes_of(fixture_type.manufacturer, fixture_type.name) for s in sources]
        filled = False
        for mode in fixture_type.modes:
            if not _is_bare(mode):
                continue
            found = (layout_for(modes, mode.name, mode.footprint) for modes in known)
            layout = next((x for x in found if x), None)
            if layout:
                mode.visual = {**(mode.visual or {}), **layout}
                filled = True
        if filled:
            changed.append(fixture_type)
    if changed:
        await db.commit()
    return changed


@router.post(
    "/jobs/{job_id}/fixture-types/fill-known-layouts",
    response_model=list[schemas.FixtureTypeRead],
)
async def fill_known_layouts(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Give modes without a 3D layout the one Stagewire knows; answers with the types it changed."""
    await lighting_router._job_or_404(db, job_id)
    changed = [schemas.FixtureTypeRead.model_validate(t) for t in await fill_known(db, job_id)]
    for read in changed:
        await lighting_router._publish(job_id, None, "lighting.fixture_type.upsert", read)
    return changed
