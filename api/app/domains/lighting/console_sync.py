"""What a lighting console changed in its rig, back into the job (Stagewire Console).

The console reads the job's graph, compares it with its own rig, asks the person about what was
changed in both places, and sends only what has to change here. All of it is one request, so it is
one transaction (all or nothing) and one step to undo.

Every existing row comes with the ``revision`` the console read. If one of them was changed since,
nothing is written and the answer is 409 ``console_outdated``: the console reads the job again, and
asks again if it has to. The answer holds the job's graph and fixture types as they are after the
write, so the console knows exactly what Stagewire has without a second read that could already hold
somebody else's change.

Fixtures are named by their public id (``attributes.fixture_id``) and trusses by their graph node
id, as in the graph the console reads. A new one brings a ``key`` that the console made up; the
answer's ``ids`` say what it became, and a fixture may name a new truss by that key.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core.db import get_db
from app.domains.audio.ws import publish_job_event
from app.domains.auth.deps import get_current_user, require_editor
from app.domains.graph import (
    audio_native,
    devices_native,
    fixtures_native,
    rigging_native,
)
from app.domains.graph import schemas as graph_schemas
from app.domains.graph.derive import DeriveEdgesRoute
from app.domains.graph.ids import power_id_of, public_id
from app.domains.graph.models import ConnectionEdge, GraphDevice, scope_filter
from app.domains.graph.router import read_job_graph
from app.domains.graph.video_readers import device_has_video_input_points
from app.domains.lighting import schemas, service
from app.domains.lighting.models import FixtureMode, FixtureType
from app.domains.lighting.router import _job_or_404

router = APIRouter(
    tags=["lighting"], dependencies=[Depends(get_current_user)], route_class=DeriveEdgesRoute
)

MAX_ROWS = 2000
# far outside any venue, and still a sane number in the plot
Cm = Field(None, ge=-1_000_000, le=1_000_000)


class ConsoleType(BaseModel):
    """What a fixture is. It lands on the job's own type and mode of that name when there is one."""

    manufacturer: str = Field("", max_length=255)
    name: str = Field(..., min_length=1, max_length=255)
    mode: str = Field(..., min_length=1, max_length=128)
    footprint: int = Field(..., ge=1, le=512)
    visual: schemas.FixtureVisual = Field(default_factory=schemas.FixtureVisual)
    # Somebody described the channels in the console, so that wins over the layout of the mode here.
    # Otherwise the console's library only fills a mode that has none.
    own: bool = False
    # The mode of the job that a fixture has already, when only its layout is sent
    mode_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _channels_are_inside(self):
        channels = [*self.visual.channels, *(c for cell in self.visual.cells for c in cell)]
        if any(c.offset > self.footprint for c in channels):
            raise ValueError("A 3D view channel lies past the mode's channel count")
        return self


class _Row(BaseModel):
    """One row: an existing one by ``id`` and ``revision``, or a new one by ``key``. A field that is
    not sent stays as it is."""

    id: uuid.UUID | None = None
    revision: int | None = Field(None, ge=1)
    key: str | None = Field(None, min_length=1, max_length=64)
    name: str | None = Field(None, min_length=1, max_length=255)

    @model_validator(mode="after")
    def _old_or_new(self):
        if (self.id is None) == (self.key is None):
            raise ValueError("Send an id for an existing row or a key for a new one")
        if self.id is not None and self.revision is None:
            raise ValueError("An existing row needs its revision")
        if self.key is not None and not self.name:
            raise ValueError("A new row needs a name")
        return self


class ConsoleTruss(_Row):
    trim_height_cm: float | None = Field(None, ge=0, le=100_000)
    # its line on the plot, in cm like every position there
    points: list[tuple[float, float]] | None = Field(None, min_length=2, max_length=200)


class ConsoleFixture(_Row):
    type: ConsoleType | None = None
    universe: int | None = Field(None, ge=1, le=schemas.MAX_UNIVERSE)
    dmx_address: int | None = Field(None, ge=1, le=512)
    location: str | None = Field(None, max_length=255)
    # the id of a truss, or the key of a new one in the same request
    truss: str | None = Field(None, max_length=64)
    canvas_x_cm: float | None = Cm
    canvas_y_cm: float | None = Cm
    canvas_elevation_cm: float | None = Field(None, ge=0, le=100_000)


class ConsoleGone(BaseModel):
    id: uuid.UUID
    revision: int = Field(..., ge=1)


class ConsoleChanges(BaseModel):
    trusses: list[ConsoleTruss] = Field(default_factory=list, max_length=MAX_ROWS)
    fixtures: list[ConsoleFixture] = Field(default_factory=list, max_length=MAX_ROWS)
    gone_trusses: list[ConsoleGone] = Field(default_factory=list, max_length=MAX_ROWS)
    gone_fixtures: list[ConsoleGone] = Field(default_factory=list, max_length=MAX_ROWS)

    @model_validator(mode="after")
    def _each_once(self):
        for rows, gone in (
            (self.trusses, self.gone_trusses),
            (self.fixtures, self.gone_fixtures),
        ):
            names = [str(r.id or r.key) for r in rows] + [str(g.id) for g in gone]
            if len(names) != len(set(names)):
                raise ValueError("The same row is in it twice")
        # The answer's ``ids`` holds the new trusses and fixtures in one map, so a key names one
        # new row of either kind (a truss and a fixture with the same key lost one of their ids).
        keys = [r.key for r in [*self.trusses, *self.fixtures] if r.key is not None]
        if len(keys) != len(set(keys)):
            raise ValueError("Two new rows have the same key")
        return self


class ConsoleSynced(BaseModel):
    ids: dict[str, str]  # key -> fixture id or truss id, of the new ones
    graph: graph_schemas.GraphRead
    types: list[schemas.FixtureTypeRead]


def _outdated() -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT,
        detail={"code": "console_outdated", "message": "The rig was changed in the meantime"},
    )


def _fill(mode: FixtureMode, visual: dict | None, replace: bool) -> None:
    """Give a mode the console's layout. One that has channels keeps them, unless told otherwise."""
    before = mode.visual or {}
    if visual and (replace or not (before.get("channels") or before.get("cells"))):
        # what the console does not know, such as how the head is mounted, stays
        mode.visual = {**{k: v for k, v in before.items() if k != "cells"}, **visual}


async def _use_type(db: AsyncSession, job_id: uuid.UUID, wanted: ConsoleType) -> FixtureMode:
    """The mode in the job's library for this type, made when it is missing (not committed)."""
    maker = wanted.manufacturer.strip()
    name = wanted.name.strip()
    visual = service.checked_visual(wanted.visual.model_dump(exclude_none=True))
    types = await service.list_types(db, job_id)
    if wanted.mode_id is not None:
        for mode in (m for t in types for m in t.modes):
            if mode.id == wanted.mode_id and mode.footprint == wanted.footprint:
                _fill(mode, visual, wanted.own)
                return mode
    named = [t for t in types if t.name.casefold() == name.casefold()]
    # the same maker first, then one that nobody wrote a maker for
    fixture_type = next(
        (t for t in named if t.manufacturer.casefold() == maker.casefold()), None
    ) or next((t for t in named if not t.manufacturer or not maker), None)
    if fixture_type is None:
        fixture_type = FixtureType(job_id=job_id, name=name, manufacturer=maker, modes=[])
        db.add(fixture_type)
        await db.flush()
    elif maker and not fixture_type.manufacturer:
        fixture_type.manufacturer = maker

    # One that has this name with another channel count stays: other fixtures may use it
    names = [wanted.mode, f"{wanted.mode[:110]} ({wanted.footprint} ch)"]
    modes = {m.name.casefold(): m for m in fixture_type.modes}
    for mode_name in names:
        mode = modes.get(mode_name.casefold())
        if mode is not None and mode.footprint == wanted.footprint:
            _fill(mode, visual, wanted.own)
            return mode
    free = next((n for n in names if n.casefold() not in modes), None)
    if free is None:  # both names are taken with other counts
        free = f"{wanted.mode[:80]} {uuid.uuid4().hex[:8]}"
    return await service.ensure_mode(db, fixture_type, free, wanted.footprint, visual)


async def _write_fixture(
    db: AsyncSession, job_id: uuid.UUID, node: GraphDevice, row: ConsoleFixture, trusses: dict
) -> None:
    sent = row.model_fields_set
    attributes = dict(node.attributes or {})
    if row.type is not None:
        mode = await _use_type(db, job_id, row.type)
        fixture_type = await service.get_type(db, job_id, mode.fixture_type_id)
        attributes |= {
            "fixture_type_id": str(fixture_type.id),
            "fixture_mode_id": str(mode.id),
            "fixture_type": fixture_type.name,
            "channel_mode": mode.name,
            "footprint": mode.footprint,
        }
    for key in ("universe", "dmx_address", "location"):
        if key in sent:
            value = getattr(row, key)
            if value is None:
                attributes.pop(key, None)
            else:
                attributes[key] = value
    if "truss" in sent:
        if row.truss is None:
            attributes.pop("rigging_point_id", None)
        elif row.truss in trusses:
            attributes["rigging_point_id"] = str(trusses[row.truss].id)
        else:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Truss not found")
    if row.name:
        # a fixture without gear behind it is named after its purpose: keep the two in step
        if attributes.get("purpose") and attributes["purpose"] == node.name:
            attributes["purpose"] = row.name
        node.name = row.name
    node.attributes = attributes
    for key in ("canvas_x_cm", "canvas_y_cm", "canvas_elevation_cm"):
        if key in sent:
            setattr(node, key, getattr(row, key))


async def _remove_fixture(
    db: AsyncSession, job_id: uuid.UUID, fixture_id: uuid.UUID, node: GraphDevice
) -> None:
    """Delete a fixture as the Lights tab does. Gear that also is something else (it feeds power,
    holds patch points or another fixture) stays, and only stops being this fixture."""
    on_gear = devices_native.is_device(node)
    others = on_gear and any(
        (n.attributes or {}).get("fixture_device_id") == str(public_id(node))
        for n in (await fixtures_native.host_nodes(db, job_id)).values()
    )
    busy = on_gear and (
        others
        or power_id_of(node) is not None
        or await audio_native.node_has_points(db, job_id, node.id)
        or await device_has_video_input_points(db, job_id, public_id(node))
    )
    await fixtures_native.delete_fixture(db, job_id, fixture_id)
    if not on_gear or busy:
        return
    for edge in (
        await db.scalars(select(ConnectionEdge).where(scope_filter(ConnectionEdge, job_id)))
    ).all():
        if node.id in (edge.src_device_id, edge.dst_device_id):
            await db.delete(edge)
    await db.delete(node)


@router.post("/jobs/{job_id}/lighting/console-sync", response_model=ConsoleSynced)
async def sync_from_console(
    job_id: uuid.UUID,
    body: ConsoleChanges,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_editor),
) -> ConsoleSynced:
    await _job_or_404(db, job_id)
    nodes = list(
        (await db.scalars(select(GraphDevice).where(scope_filter(GraphDevice, job_id)))).all()
    )
    hosts = {f: n for n in nodes if (f := fixtures_native.fixture_id_of(n)) is not None}
    points = {n.id: n for n in nodes if n.kind == "rigging_point"}
    for rows, known in (
        ([*body.fixtures, *body.gone_fixtures], hosts),
        ([*body.trusses, *body.gone_trusses], points),
    ):
        for row in rows:
            if row.id is not None and (
                row.id not in known or known[row.id].revision != row.revision
            ):
                raise _outdated()

    # what everyone has on screen now, to tell them afterwards what became of it
    before = {n.id: n.revision for n in nodes}
    edges = list(
        (await db.scalars(select(ConnectionEdge).where(scope_filter(ConnectionEdge, job_id)))).all()
    )
    ends = [(str(e.id), e.src_device_id, e.dst_device_id) for e in edges]
    ids: dict[str, str] = {}
    used: set[uuid.UUID] = set()  # the types that may have become new or got a layout
    trusses = {str(n.id): n for n in points.values()}  # and the new ones, by key
    try:
        for row in body.trusses:
            if row.id is not None:
                node = points[row.id]
            else:
                node = rigging_native.point_node(job_id, len(points) + len(ids), {"name": row.name})
                db.add(node)
                ids[row.key] = str(node.id)
                trusses[row.key] = node
            if row.name:
                node.name = row.name
            attributes = dict(node.attributes or {})
            if row.trim_height_cm is not None:
                attributes["trim_height_cm"] = row.trim_height_cm
            if row.points is not None:
                shape = attributes.get("plot_shape") or {"kind": "line"}
                attributes["plot_shape"] = {**shape, "points": [list(p) for p in row.points]}
            node.attributes = attributes
        await db.flush()

        for number, row in enumerate(body.fixtures):
            if row.id is not None:
                node = hosts[row.id]
            else:
                fixture_id = uuid.uuid4()
                position = len(hosts) + number
                node = GraphDevice(
                    id=uuid.uuid4(),
                    job_id=job_id,
                    domain="lighting",
                    kind="fixture",
                    name=row.name,
                    position=position,
                    attributes={"fixture_id": str(fixture_id), "fixture_position": position},
                    ports=[],
                )
                db.add(node)
                ids[row.key] = str(fixture_id)
            await _write_fixture(db, job_id, node, row, trusses)
            if row.type is not None:
                used.add(uuid.UUID(node.attributes["fixture_type_id"]))
        await db.flush()

        for gone in body.gone_fixtures:
            await _remove_fixture(db, job_id, gone.id, hosts[gone.id])
        for gone in body.gone_trusses:
            await rigging_native.clear_references(db, points[gone.id])
            await db.delete(points[gone.id])
        await db.commit()
    except StaleDataError:  # changed between our read and our write
        await db.rollback()
        raise _outdated() from None

    graph = await read_job_graph(db, job_id)
    after = {d.id: d for d in graph.devices}
    for node_id, device in after.items():
        if before.get(node_id) != device.revision:
            await publish_job_event(job_id, "graph.device.upsert", device)
    for node_id in before.keys() - after.keys():
        await publish_job_event(
            job_id,
            "graph.device.delete",
            {"id": str(node_id), "edge_ids": [e for e, *at in ends if node_id in at]},
        )
    types = [
        schemas.FixtureTypeRead.model_validate(t) for t in await service.list_types(db, job_id)
    ]
    for read in types:
        if read.id in used:
            await publish_job_event(job_id, "lighting.fixture_type.upsert", read)
    return ConsoleSynced(ids=ids, graph=graph, types=types)
