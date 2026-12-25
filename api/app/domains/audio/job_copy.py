"""Start a new job from an earlier one (#381): ``POST /jobs/{id}/copy``.

A returning artist, client or tour gets the source job's lists, plot, lighting, video, power and
mic plan in a fresh job instead of rebuilding them by hand.

How the copy works:

1. Every row that will be copied (graph nodes and cables, the job's fixture library, mic plans,
   display screens and their presets, and the job itself) gets a new id first, in one ``id_map``.
2. Each row is then written with every id inside it replaced through the map: columns that point
   at another row, and any UUID anywhere in the JSON (``attributes``, ``ports``, a mic plan's
   config, a screen layout, the job's cable plan), also inside longer strings such as a
   ``legacy_ref`` and as dict keys (a mic plan's per-channel baselines).
3. A reference to a row of the source job that was *not* copied (a part left out, a derived node)
   is cut: a dict value becomes ``None``, a list item or dict key is dropped. So the copy never
   points back at the source job, whatever parts were picked (the test walks every id).
4. The job's sync (``backfill_job``) then derives the cables of the copied chains and the
   wireless transmitters, as for a venue's base rig (venues/base_rig.py), which is why derived
   nodes and cables are not copied.

Never copied (Samuel, in the issue): the Stockwire job link, bookings and requests
(``stockwire_booked``, ``stockwire_request_status``, requirement links), asset bindings (the
bound asset id and its ``stockwire_asset_*`` attributes), NetBox records, share links, history,
readiness marks, Link assignments, display pairings and device tokens, uploaded WWB and console
base files. Stockwire *product* ids stay, so the new job can be booked in one step.

Parts (all on by default) split the graph by domain: sound = ``audio``, lights = ``lighting``
(+ the job's fixture library and 3D looks), video = ``video``, power & rigging = ``power`` +
``rigging``, and the stage plot = ``other`` (plot objects, cases) plus the positions of
everything copied. Left out, the plot's positions are cleared, so the copied gear starts off the
plot.

Into an existing job (``into``): the job a Stockwire deeplink made for a rental job can be filled
from an earlier job, as long as nobody has changed it yet (``untouched``). It keeps its own
title, dates, venue and Stockwire link. With the same venue as the source, the base rig it got
when it was made is replaced by the source's (which has that rig, with the source's edits);
with another venue it stays, and the copied rows are added beside it as below.

Venue: by default the new job keeps the source job's venue and its own stage/venue shape. Another
venue (or none) is linked the normal way (``assign_venue``: its dimensions, and its base rig into
the empty job first); the copied rows are then added beside it, never merged by name, and their
links to the old venue's outlets and power groups are dropped.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.domains.audio.models import ProductionJob
from app.domains.display.models import DisplayScreen, ScreenPreset
from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.lighting.models import (
    FixtureMode,
    FixtureType,
    FixtureTypeModel,
    LightingLook,
)
from app.domains.micplan.models import MicPlan

UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

PARTS = ("sound", "plot", "lights", "video", "power", "micplan", "notes", "displays")

# graph domain -> the part that copies it; ``other`` holds the plot objects and cases
DOMAIN_PART = {
    "audio": "sound",
    "lighting": "lights",
    "video": "video",
    "power": "power",
    "rigging": "power",
    "other": "plot",
}

# Nodes and cables the job's sync makes from the copied ones (same lists as the base-rig copy).
DERIVED_KINDS = {"wireless_transmitter"}
DERIVED_EDGE_REFS = (
    "channel_sources:",
    "channel_receiver_in:",
    "channel_patch_points:",
    "output_patch_points:",
    "channel_list_outputs:",
    "stage_plot_elements.link:",
    "device.power:",
)
# List nodes are graph-native: the list readers take them only without a ``legacy_ref``.
NATIVE_KINDS = {"channel_list", "channel", "output", "video_list", "video_input", "video_output"}

# Per-asset / per-booking attributes: a new job starts unbooked and unbound.
DROPPED_ATTR_PREFIXES = ("stockwire_asset_", "netbox_")
# Links to the source venue's own supply rows, dropped when the copy goes to another venue.
VENUE_ATTRS = ("venue_outlet_id", "venue_group_id")

# Job columns the copy never takes over (the rest is the job's own setup: stage, venue shape,
# acoustics targets, cable plan).
JOB_SKIP = {
    "id",
    "created_at",
    "title",
    "event_date",
    "start_date",
    "end_date",
    "notes",
    "venue_id",
    "stockwire_job_id",
    "stockwire_status",
    "stockwire_synced_at",
    "contact_name",
}

# What the parts leave out of a mic plan: its run state, write log and Link (Ontime) binding.
MICPLAN_PRESET_KEEP = ("people", "baselines", "common")


@dataclass
class CopyResult:
    job: ProductionJob
    # True when an existing job was filled (``into``) rather than a new one made
    filled: bool = False
    node_ids: list[uuid.UUID] = field(default_factory=list)
    edge_ids: list[uuid.UUID] = field(default_factory=list)


class _Remapper:
    """Replaces source ids by copy ids in any value; cuts source ids that were not copied."""

    def __init__(self, id_map: dict[uuid.UUID, uuid.UUID], source_ids: set[uuid.UUID]):
        self.ids = {str(k).lower(): str(v) for k, v in id_map.items()}
        self.source = {str(s).lower() for s in source_ids}

    def _sub(self, match: re.Match) -> str:
        return self.ids.get(match.group(0).lower(), match.group(0))

    def is_cut(self, text: str) -> bool:
        """True when ``text`` names a source row that has no copy."""
        return any(
            m.group(0).lower() in self.source and m.group(0).lower() not in self.ids
            for m in UUID_RE.finditer(text)
        )

    def one(self, value: uuid.UUID | None) -> uuid.UUID | None:
        if value is None:
            return None
        key = str(value).lower()
        if key in self.ids:
            return uuid.UUID(self.ids[key])
        return None if key in self.source else value

    def __call__(self, value: Any) -> Any:
        if isinstance(value, dict):
            out = {}
            for k, v in value.items():
                if isinstance(k, str) and self.is_cut(k):
                    continue
                new_key = UUID_RE.sub(self._sub, k) if isinstance(k, str) else k
                out[new_key] = None if isinstance(v, str) and self.is_cut(v) else self(v)
            return out
        if isinstance(value, list):
            return [self(v) for v in value if not (isinstance(v, str) and self.is_cut(v))]
        if isinstance(value, str):
            return UUID_RE.sub(self._sub, value)
        if isinstance(value, uuid.UUID):
            return self.one(value)
        return value


def _columns(row: Any) -> dict[str, Any]:
    return {attr.key: getattr(row, attr.key) for attr in sa_inspect(type(row)).column_attrs}


# History entries the Stockwire link itself writes while setting a deeplink job up: the job
# page's refresh on open (``stockwire.router.refresh_job``: sync time, rental fields, the venue and
# its base rig) and the answer to "which venue is this?" (``answer_job_venue``). The history
# middleware labels an entry with its route's function name (``history.service.humanize``). They
# are not someone's work, so they don't make a job "touched"; anything else does.
SETUP_ROUTES = ("refresh_job", "answer_job_venue")


async def untouched(db: AsyncSession, job_id: uuid.UUID) -> bool:
    """True for a job nobody has changed yet: the job a Stockwire deeplink just made.

    Only such a job can be filled from an earlier one: its gear, if any, is its venue's base rig as
    it was copied in, never someone's work. Its only history is the Stockwire setup (above).
    """
    from app.domains.history.models import HistoryEntry
    from app.domains.history.service import humanize

    row = await db.scalar(
        select(HistoryEntry.id)
        .where(
            HistoryEntry.scope_kind == "job",
            HistoryEntry.scope_id == job_id,
            HistoryEntry.label.not_in([humanize(name) for name in SETUP_ROUTES]),
        )
        .limit(1)
    )
    return row is None


def _venue_snapshot_columns() -> set[str]:
    """The job columns ``assign_venue`` copies from a venue (its size, shapes, walls, name)."""
    from app.domains.venues import service as venue_service

    return {
        *venue_service.SNAPSHOT_FIELDS,
        *venue_service.SNAPSHOT_SHAPE_MAP.values(),
        *venue_service.SNAPSHOT_POLYGON_MAP.values(),
        "venue_background_image_url",
        "audience_polygon",
        "venue_name",
    }


async def _new_job(db, source, remap, new_job_id, title, parts, keep_venue) -> ProductionJob:
    skip = JOB_SKIP if keep_venue else JOB_SKIP | _venue_snapshot_columns()
    # Without the venue, its snapshot is left at the columns' defaults: "no venue" must not keep the
    # old venue's room and stage under the plot and acoustics. Another venue writes its own.
    values = {k: v for k, v in _columns(source).items() if k not in skip}
    values["cable_plan"] = remap(dict(source.cable_plan or {}))
    job = ProductionJob(
        id=new_job_id,
        title=title,
        notes=source.notes if "notes" in parts else "",
        venue_id=source.venue_id if keep_venue else None,
        **values,
    )
    db.add(job)
    return job


def _clean_attributes(attrs: dict, other_venue: bool) -> dict:
    out = {k: v for k, v in (attrs or {}).items() if not k.startswith(DROPPED_ATTR_PREFIXES)}
    if other_venue:
        for key in VENUE_ATTRS:
            if key in out:
                out[key] = None
    return out


async def copy_job(
    db: AsyncSession,
    source: ProductionJob,
    *,
    title: str,
    event_date=None,
    start_date=None,
    end_date=None,
    parts: set[str],
    keep_venue: bool = True,
    venue=None,
    into: ProductionJob | None = None,
) -> CopyResult:
    """Copy, all or nothing: see ``_copy`` (the work) and the module doc.

    Linking another venue commits the new job with that venue's base rig before the copied rows are
    written (``assign_venue`` commits). If the copy then fails, that half-made job is deleted, so a
    failed copy leaves no job behind. Every other path commits once, at the end.
    """
    try:
        return await _copy(
            db,
            source,
            title=title,
            event_date=event_date,
            start_date=start_date,
            end_date=end_date,
            parts=parts,
            keep_venue=keep_venue,
            venue=venue,
            into=into,
        )
    except Exception as exc:
        await db.rollback()
        new_job_id = getattr(exc, "copy_job_id", None)
        if new_job_id is not None:
            from app.domains.audio import service as audio_service

            stale = await db.get(ProductionJob, new_job_id)
            if stale is not None:
                await audio_service.purge_job(db, stale)
        raise


async def _copy(
    db: AsyncSession,
    source: ProductionJob,
    *,
    title: str,
    event_date=None,
    start_date=None,
    end_date=None,
    parts: set[str],
    keep_venue: bool = True,
    venue=None,
    into: ProductionJob | None = None,
) -> CopyResult:
    """Create the new job and copy the chosen ``parts`` of ``source`` into it (see module doc).

    ``venue`` is the other venue to link (a ``Venue``) when ``keep_venue`` is false; ``None`` then
    means no venue. ``into`` copies into that existing job instead (see ``untouched``); it keeps
    its own title, dates, venue and Stockwire link. Commits; the caller announces the job
    (``after_copy``).
    """
    from app.domains.venues import service as venue_service

    new_job_id = into.id if into is not None else uuid.uuid4()
    other_venue = (into.venue_id != source.venue_id) if into is not None else not keep_venue

    # --- what is copied ---------------------------------------------------------------------
    nodes = list(
        (
            await db.scalars(
                select(GraphDevice).where(
                    GraphDevice.job_id == source.id, GraphDevice.venue_id.is_(None)
                )
            )
        ).all()
    )
    edges = list(
        (
            await db.scalars(
                select(ConnectionEdge).where(
                    ConnectionEdge.job_id == source.id, ConnectionEdge.venue_id.is_(None)
                )
            )
        ).all()
    )
    fixture_types = list(
        (await db.scalars(select(FixtureType).where(FixtureType.job_id == source.id))).all()
    )
    type_ids = [t.id for t in fixture_types]
    fixture_modes = []
    if type_ids:
        query = select(FixtureMode).where(FixtureMode.fixture_type_id.in_(type_ids))
        fixture_modes = list((await db.scalars(query)).all())
    plans = list((await db.scalars(select(MicPlan).where(MicPlan.job_id == source.id))).all())
    screens = list(
        (await db.scalars(select(DisplayScreen).where(DisplayScreen.job_id == source.id))).all()
    )
    presets = list(
        (await db.scalars(select(ScreenPreset).where(ScreenPreset.job_id == source.id))).all()
    )
    looks = list(
        (await db.scalars(select(LightingLook).where(LightingLook.job_id == source.id))).all()
    )

    source_ids: set[uuid.UUID] = {source.id}
    for rows in (nodes, edges, fixture_types, fixture_modes, plans, screens, presets, looks):
        source_ids.update(r.id for r in rows)

    copied_nodes = [
        n
        for n in nodes
        if DOMAIN_PART.get(n.domain, "plot") in parts
        and n.kind not in DERIVED_KINDS
        # a list row with a legacy ref is a leftover the list readers already hide
        and not (n.kind in NATIVE_KINDS and n.legacy_ref)
    ]
    copied_node_ids = {n.id for n in copied_nodes}
    # A case's contents point at it (case_parent_id, a foreign key with no relationship()), so the
    # unit of work inserts in the order rows are added: parents first, by their depth in the cases.
    parent_of = {n.id: n.case_parent_id for n in copied_nodes}

    def depth(node_id: uuid.UUID) -> int:
        level, seen = 0, {node_id}
        while (parent := parent_of.get(node_id)) in parent_of and parent not in seen:
            level, node_id = level + 1, parent
            seen.add(parent)
        return level

    copied_nodes.sort(key=lambda n: depth(n.id))
    copied_edges = [
        e
        for e in edges
        if e.src_device_id in copied_node_ids
        and e.dst_device_id in copied_node_ids
        and not str((e.attributes or {}).get("legacy_ref") or "").startswith(DERIVED_EDGE_REFS)
    ]
    lights = "lights" in parts
    copied_types = fixture_types if lights else []
    copied_modes = fixture_modes if lights else []
    copied_looks = looks if lights else []
    copied_list_ids = {n.id for n in copied_nodes if n.kind == "channel_list"}
    copied_plans = [p for p in plans if p.list_id in copied_list_ids] if "micplan" in parts else []
    copied_screens = screens if "displays" in parts else []
    copied_presets = presets if "displays" in parts else []

    id_map: dict[uuid.UUID, uuid.UUID] = {source.id: new_job_id}
    for rows in (
        copied_nodes,
        copied_edges,
        copied_types,
        copied_modes,
        copied_looks,
        copied_plans,
        copied_screens,
        copied_presets,
    ):
        for row in rows:
            id_map[row.id] = uuid.uuid4()
    remap = _Remapper(id_map, source_ids)

    # --- the job --------------------------------------------------------------------------
    committed_early = False
    if into is not None:
        job = into
        if not other_venue:
            # The same venue: its base rig, copied in when the job was made, is in the source too
            # (with the source's edits), so the untouched copy goes rather than doubling the rig.
            # Only for the picked parts: the base-rig lights stay when only sound is copied.
            target = await db.execute(
                select(GraphDevice.id, GraphDevice.domain).where(GraphDevice.job_id == into.id)
            )
            gone = [i for i, domain in target if DOMAIN_PART.get(domain, "plot") in parts]
            await db.execute(
                delete(ConnectionEdge).where(
                    ConnectionEdge.job_id == into.id,
                    or_(
                        ConnectionEdge.src_device_id.in_(gone),
                        ConnectionEdge.dst_device_id.in_(gone),
                    ),
                )
            )
            await db.execute(delete(GraphDevice).where(GraphDevice.id.in_(gone)))
            if "plot" in parts:
                job.cable_plan = remap(dict(source.cable_plan or {}))
        if "notes" in parts and not (job.notes or "").strip():
            job.notes = source.notes
        await db.flush()
    else:
        job = await _new_job(db, source, remap, new_job_id, title, parts, keep_venue)
        job.event_date, job.start_date, job.end_date = event_date, start_date, end_date
        await db.flush()
        if other_venue:
            # the other venue's dimensions, and its base rig into the still empty job
            job = await venue_service.assign_venue(db, job, venue)
            committed_early = True

    try:
        # --- the graph ------------------------------------------------------------------------
        plot = "plot" in parts
        result = CopyResult(job=job, filled=into is not None)
        for node in copied_nodes:
            values = _columns(node)
            new_id = id_map[node.id]
            values.update(
                id=new_id,
                job_id=new_job_id,
                venue_id=None,
                attributes=remap(_clean_attributes(node.attributes, other_venue)),
                ports=remap(list(node.ports or [])),
                case_parent_id=remap.one(node.case_parent_id),
                stockwire_device_id=None,
                stockwire_booked=None,
                stockwire_request_status=None,
                revision=1,
            )
            # a device's ref is its own identity (``device:<id>``); others are remapped or cut
            ref = node.legacy_ref
            if ref and ref.startswith("device:"):
                ref = f"device:{new_id}"
            elif ref:
                ref = None if remap.is_cut(ref) else remap(ref)
            values["legacy_ref"] = ref
            if not plot:
                values.update(canvas_x_cm=None, canvas_y_cm=None)
            values.pop("created_at", None)
            db.add(GraphDevice(**values))
            result.node_ids.append(new_id)
        for edge in copied_edges:
            values = _columns(edge)
            new_id = id_map[edge.id]
            values.update(
                id=new_id,
                job_id=new_job_id,
                venue_id=None,
                src_device_id=id_map[edge.src_device_id],
                dst_device_id=id_map[edge.dst_device_id],
                attributes=remap(dict(edge.attributes or {})),
                revision=1,
            )
            values.pop("created_at", None)
            values.pop("updated_at", None)
            db.add(ConnectionEdge(**values))
            result.edge_ids.append(new_id)

        # --- lighting library -----------------------------------------------------------------
        for ftype in copied_types:
            values = _columns(ftype)
            values.update(id=id_map[ftype.id], job_id=new_job_id, venue_id=None)
            values.pop("created_at", None)
            values.pop("updated_at", None)
            db.add(FixtureType(**values))
        for mode in copied_modes:
            values = _columns(mode)
            values.update(
                id=id_map[mode.id], fixture_type_id=id_map[mode.fixture_type_id], venue_id=None
            )
            for key, value in list(values.items()):
                if isinstance(value, (dict, list)):
                    values[key] = remap(value)
            values.pop("created_at", None)
            values.pop("updated_at", None)
            db.add(FixtureMode(**values))
        # a type's GDTF body (geometry tree and meshes): copied with its type
        if copied_types:
            bodies = await db.scalars(
                select(FixtureTypeModel)
                .options(undefer(FixtureTypeModel.files))
                .where(FixtureTypeModel.fixture_type_id.in_([t.id for t in copied_types]))
            )
            for body in bodies.all():
                db.add(
                    FixtureTypeModel(
                        fixture_type_id=id_map[body.fixture_type_id],
                        parts=body.parts,
                        files=body.files,
                        size_bytes=body.size_bytes,
                    )
                )
        # the 3D view's looks: a head aimed at a spot names its device, remapped (or cut) here
        for look in copied_looks:
            values = _columns(look)
            values.update(id=id_map[look.id], job_id=new_job_id, data=remap(look.data or {}))
            db.add(LightingLook(**values))

        # --- mic plans: the plan and its presets, not its run state or Link binding -----------
        for plan in copied_plans:
            kept_presets = None
            if plan.presets:
                kept_presets = remap(
                    {k: v for k, v in plan.presets.items() if k in MICPLAN_PRESET_KEEP}
                )
            db.add(
                MicPlan(
                    id=id_map[plan.id],
                    job_id=new_job_id,
                    list_id=id_map[plan.list_id],
                    utility_id=None,
                    rundown_id="",
                    config=remap(dict(plan.config or {})),
                    snapshot=remap(dict(plan.snapshot or {})),
                    accepted=remap(dict(plan.accepted or {})),
                    proposal=None,
                    last_fetch={},
                    last_write=None,
                    live=None,
                    presets=kept_presets,
                )
            )

        # --- display screens: their layout, never their pairing --------------------------------
        for screen in copied_screens:
            values = _columns(screen)
            values.update(
                id=id_map[screen.id],
                job_id=new_job_id,
                pairing_code=None,
                pairing_expires_at=None,
                device_token_hash=None,
                last_seen_at=None,
                custom_layout_json=remap(dict(screen.custom_layout_json or {})),
                active_preset_id=remap(screen.active_preset_id),
            )
            values.pop("created_at", None)
            values.pop("updated_at", None)
            db.add(DisplayScreen(**values))
        for preset in copied_presets:
            values = _columns(preset)
            values.update(
                id=id_map[preset.id],
                job_id=new_job_id,
                grid_config_json=remap(dict(preset.grid_config_json or {})),
            )
            values.pop("created_at", None)
            db.add(ScreenPreset(**values))

        await db.commit()
    except Exception as exc:
        if committed_early:
            exc.copy_job_id = new_job_id  # type: ignore[attr-defined]
        raise
    await db.refresh(job)
    return result


async def after_copy(db: AsyncSession, result: CopyResult) -> None:
    """Derive the copy's chain cables and transmitters, and announce the new job.

    The job lists of every signed-in user hear of it on the instance room (``job.create``, or
    ``job.upsert`` for a filled job, which they may already show),
    AGENTS.md section 11. A filled job may be open (the deeplink just opened it): its pages get
    ``job.update`` and ``job.filled``, which reloads everything the page shows.
    """
    from app.domains.audio.schemas import ProductionJobRead
    from app.domains.audio.ws import publish_instance_event
    from app.domains.graph.backfill import backfill_job
    from app.domains.graph.scope import publish as publish_job_event

    if result.node_ids:
        await backfill_job(db, result.job.id)
        await db.commit()
    await db.refresh(result.job)
    read = ProductionJobRead.model_validate(result.job).model_dump(mode="json")
    await publish_instance_event("job.upsert" if result.filled else "job.create", read)
    if result.filled:
        await publish_job_event(result.job.id, "job.update", read)
        await publish_job_event(result.job.id, "job.filled", {"id": read["id"]})
