"""Digital-console endpoints: profile, bus budget, stereo links, soft patch, fader map, accessories.

All routes sit under ``/jobs/{job_id}/...`` next to the audio router. Writes go through
``console_service`` so the pairing and budget invariants hold, then publish the changed nodes like
every other audio write.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.audio import (
    console,
    console_service,
    dsnake,
    place_service,
    ripple,
    schemas,
    service,
)
from app.domains.auth.deps import get_current_user
from app.domains.graph import audio_native, patching, scope, similar
from app.domains.graph import schemas as graph_schemas
from app.domains.graph.mirror import MirrorToGraphRoute
from app.domains.graph.scope import Ctx
from app.domains.graph.scope import publish as publish_job_event
from app.domains.settings.channel_templates import TemplateChannel
from app.domains.stockwire.client import StockwireClient
from app.domains.stockwire.config import load_integration_config

router = APIRouter(
    prefix="/jobs",
    tags=["audio:console"],
    dependencies=[Depends(get_current_user)],
    route_class=MirrorToGraphRoute,
)


class ConsoleProfileSet(BaseModel):
    """Exactly one of the four ways to set a console's profile."""

    preset: str | None = None
    profile: dict | None = None
    from_stockwire: bool = False
    clear: bool = False


class LinkRequest(BaseModel):
    primary_channel_id: UUID
    secondary_channel_id: UUID | None = None


class ChannelMove(BaseModel):
    """Move channels so they start at ``to`` as one block (issue #322); see ``channel_move``."""

    channel_ids: list[UUID] = Field(min_length=1, max_length=512)
    to: int = Field(ge=1, le=10000)
    # plan only: report what would change (numbers, gaps) without writing it
    dry_run: bool = False


class PlaceTemplate(BaseModel):
    """Which template variant the channels came from (kept on the element for a duplicate)."""

    item_type: str = Field(min_length=1, max_length=64)
    variant_id: str = Field(min_length=1, max_length=64)


class PlaceItem(BaseModel):
    """Place a plot item with its channels in one write (issue #323); see ``place_service``."""

    # the plot element node to create (the body ``POST graph/devices`` takes); None = only
    # plan/add the channels
    element: graph_schemas.GraphDeviceCreate | None = None
    # or an existing plot element (its public id) that gets the channels added after its own
    # (issue #325: "Add channels" in the inspector); not together with ``element``
    element_id: UUID | None = None
    # the channel list to fill; None = the job's first list, or with no list yet a new one
    # called ``list_name``
    list_id: UUID | None = None
    list_name: str = Field(default="Inputs", min_length=1, max_length=255)
    # the template channels the user kept ticked, in order
    channels: list[TemplateChannel] = Field(default_factory=list, max_length=64)
    template: PlaceTemplate | None = None
    dry_run: bool = False


class SocketRef(BaseModel):
    device_id: UUID
    port_id: str
    socket: int = Field(default=1, ge=1)


class AccessoryPick(BaseModel):
    product_id: int
    name: str = ""
    quantity: int = Field(default=1, ge=1)


async def _require_scope(db: AsyncSession, job_id: Ctx) -> None:
    """404 unless the job (or venue) exists. Every route here takes a job id;
    ``venue_console.router`` serves the same handlers for a venue's base rig by passing a
    ``VenueScope`` in its place (#267)."""
    await scope.require(db, job_id)


async def _require_list(db: AsyncSession, job_id: Ctx, list_id: UUID):
    await _require_scope(db, job_id)
    row = await service.get_channel_list(db, list_id, job_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    return row


def _channel_dict(channel: Any) -> dict:
    return {
        "id": str(channel.id),
        "channel_number": channel.channel_number or 0,
        "source_label": channel.source_label,
        "is_stereo_linked": bool(channel.is_stereo_linked),
        "stereo_link_role": channel.stereo_link_role,
        "stereo_partner_id": channel.stereo_partner_id,
    }


def _summary(row: Any) -> dict:
    profile = console_service.profile_of(row)
    buses = console_service.buses_of(row.outputs)
    pairs = [
        {"primary": str(c.id), "secondary": c.stereo_partner_id, "channel_number": c.channel_number}
        for c in row.channels
        if c.stereo_link_role == "primary"
    ]
    return {
        "list_id": str(row.id),
        "simple": console.is_simple(profile),
        "profile": profile.model_dump() if profile else None,
        "source": profile.source if profile else "none",
        "budget": console.bus_budget(profile, buses, _effective_fx(row)),
        "links": pairs,
        "dcas": _live_dcas(row, row_strip_ids(row)),
        "dca_count": profile.dcas if profile else 0,
        "fx": _live_fx(row, {str(c.id) for c in row.channels}),
        "fx_capacity": profile.dsp_inputs.fx_returns if profile else 0,
        "bus_sends": _live_bus_sends(row),
        "bus_taps": _bus_taps(row),
    }


async def _publish_channels(db: AsyncSession, job_id: Ctx, nodes: list) -> None:
    await audio_native.publish_nodes(db, job_id, [n.id for n in nodes])
    for node in nodes:
        channel = await service.get_channel(db, audio_native.public_id(node), job_id)
        if channel is not None:
            await publish_job_event(
                job_id, "channel.upsert", schemas.AudioChannelPatchRead.model_validate(channel)
            )


@router.get("/{job_id}/console-presets")
async def console_presets(job_id: UUID) -> list[dict]:
    """Built-in profiles an engineer can pick when the Stockwire product has no ``specs.mixer``."""
    return console.list_presets()


@router.get("/{job_id}/channel-lists/{list_id}/console")
async def get_console(job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Profile (or ``simple``), live bus budget and stereo pairs of one console."""
    return _summary(await _require_list(db, job_id, list_id))


@router.put("/{job_id}/channel-lists/{list_id}/console-profile")
async def set_console_profile(
    job_id: UUID,
    list_id: UUID,
    payload: ConsoleProfileSet,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Pick a preset, type a manual profile, re-read Stockwire ``specs.mixer``, or clear to simple.

    A manual profile is validated strictly (422 on a bad value). Reading from Stockwire needs the
    list's mixer product to be set and to carry ``specs.mixer``; otherwise 422 and the engineer
    falls back to a preset or manual entry (spec §5).
    """
    row = await _require_list(db, job_id, list_id)
    chosen = [
        bool(payload.preset),
        payload.profile is not None,
        payload.from_stockwire,
        payload.clear,
    ]
    if sum(chosen) != 1:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Send exactly one of preset, profile, from_stockwire or clear",
        )
    stored: dict | None
    if payload.clear:
        stored = None
    elif payload.preset:
        profile = console.preset_profile(payload.preset)
        if profile is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown console preset")
        stored = profile.model_dump()
    elif payload.profile is not None:
        try:
            profile = console.MixerProfile.model_validate({**payload.profile, "source": "manual"})
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        stored = profile.model_dump()
    else:
        stored = await _profile_from_stockwire(db, row)
    updated = await service.update_channel_list(db, row, {"mixer_profile": stored})
    await audio_native.publish_nodes(
        db, job_id, [await audio_native.node_id_of(db, audio_native.LIST, list_id)]
    )
    await publish_job_event(job_id, "list.upsert", schemas.ChannelListRead.model_validate(updated))
    return _summary(updated)


async def _profile_from_stockwire(db: AsyncSession, row: Any) -> dict:
    if not row.mixer_product_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Pick the console's Stockwire product first"
        )
    # imported lazily: the audio router imports this package's helpers, so a module-level import
    # of it here would be circular
    from app.domains.audio.router import stockwire_product_fetcher

    fetch = await stockwire_product_fetcher(db)
    if fetch is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Stockwire integration is not configured")
    try:
        product = await fetch(str(row.mixer_product_id))
    except Exception as exc:  # noqa: BLE001 - upstream failure is reported, not raised
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Stockwire lookup failed: {exc}") from exc
    profile = console.parse_mixer_specs(product)
    if profile is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "This Stockwire product has no specs.mixer; choose a preset or enter it manually",
        )
    return profile.model_dump()


@router.post("/{job_id}/channel-lists/{list_id}/console/link")
async def link_channels(
    job_id: UUID,
    list_id: UUID,
    payload: LinkRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_list(db, job_id, list_id)
    primary, secondary = await console_service.link_pair(
        db, job_id, list_id, payload.primary_channel_id, payload.secondary_channel_id
    )
    await db.commit()
    await _publish_channels(db, job_id, [primary, secondary])
    return _summary(await service.get_channel_list(db, list_id, job_id))


@router.post("/{job_id}/channel-lists/{list_id}/console/unlink")
async def unlink_channels(
    job_id: UUID,
    list_id: UUID,
    payload: LinkRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_list(db, job_id, list_id)
    nodes = await console_service.unlink_pair(db, job_id, payload.primary_channel_id)
    await db.commit()
    await _publish_channels(db, job_id, nodes)
    return _summary(await service.get_channel_list(db, list_id, job_id))


@router.post("/{job_id}/channel-lists/{list_id}/channels/move")
async def move_channels(
    job_id: UUID,
    list_id: UUID,
    payload: ChannelMove,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Move one or more channels to another number; the channels in between shift.

    ``dry_run`` answers what the move would do, so the UI can warn about a gap a stereo pair
    needs before anything changes. Every changed channel is published like any channel edit.
    """
    await _require_list(db, job_id, list_id)
    plan, nodes = await console_service.move_channels(
        db, job_id, list_id, payload.channel_ids, payload.to, dry_run=payload.dry_run
    )
    if not payload.dry_run:
        await db.commit()
        await _publish_channels(db, job_id, nodes)
    return {
        "numbers": plan.numbers,
        "start": plan.start,
        "gaps": plan.gaps,
        # the moved block's ids in their new order (the other changed ids only shift)
        "moved": plan.moved,
        "applied": not payload.dry_run,
    }


@router.post("/{job_id}/plot-items")
async def place_plot_item(
    job_id: UUID,
    payload: PlaceItem,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Create a plot item and give it channels: empty ones of the list first, then new ones.

    ``dry_run`` answers which channel numbers each template channel would take (``reused`` tells
    an empty channel taken over from a new one) without writing, for the add dialog. Applied, it
    is one undo step; the element, the list (when one was made) and every channel are published.
    """
    result = await place_service.place_item(
        db,
        job_id,
        element=payload.element.model_dump() if payload.element else None,
        element_id=payload.element_id,
        list_id=payload.list_id,
        list_name=payload.list_name,
        wants=payload.channels,
        template=payload.template.model_dump() if payload.template else None,
        dry_run=payload.dry_run,
    )
    if not payload.dry_run:
        others = [n.id for n in result.changed if n.kind != audio_native.CHANNEL]
        await audio_native.publish_nodes(db, job_id, others)
        await _publish_channels(
            db, job_id, [n for n in result.changed if n.kind == audio_native.CHANNEL]
        )
    element = None
    if result.element is not None:
        await db.refresh(result.element)
        element = graph_schemas.GraphDeviceRead.model_validate(result.element).model_dump(
            mode="json"
        )
    return {
        "element": element,
        "list_id": result.list_id,
        "created_list": result.created_list,
        "channels": [
            {"name": c.name, "kind": c.kind, "numbers": c.numbers, "reused": c.reused}
            for c in result.channels
        ],
        "beyond": result.beyond,
        "applied": not payload.dry_run,
    }


@router.get("/{job_id}/channel-lists/{list_id}/fader-map")
async def get_fader_map(job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Surface layer grid (banks x layers) from the profile; ``enabled`` is False without one."""
    row = await _require_list(db, job_id, list_id)
    return _fader_map(row)


def _fader_map(row: Any) -> dict:
    channels = [_channel_dict(c) for c in row.channels]
    live = {c["id"] for c in channels}
    return console.fader_map(
        console_service.profile_of(row),
        channels,
        console_service.buses_of(row.outputs),
        row.fader_layout,
        _live_fx(row, live),
        _live_dcas(row, row_strip_ids(row)),
    )


def _effective_fx(row: Any) -> list[dict]:
    """The stored (configured) engines plus the console's remaining built-in ones (placeholders)."""
    return console.effective_fx(console_service.profile_of(row), row.fx_config)


def row_strip_ids(row: Any) -> set[str]:
    """Ids a DCA may hold: input strips, FX returns / sends and mixes that still exist."""
    ids = {str(c.id) for c in row.channels if c.stereo_link_role != "secondary"}
    ids |= {console.fx_strip_id(e["id"]) for e in _effective_fx(row)}
    ids |= {console.fx_send_strip_id(e["id"]) for e in _effective_fx(row)}
    ids |= {str(o.id) for o in row.outputs}
    return ids


def _live_fx(row: Any, live_channels: set[str]) -> list[dict]:
    """FX engines minus sends from deleted channels (a delete leaves no stale ids behind)."""
    return [
        {**e, "sends": [c for c in e.get("sends") or [] if c in live_channels]}
        for e in _effective_fx(row)
    ]


def _live_dcas(row: Any, live: set[str]) -> dict:
    return {
        n: {**cfg, "members": [m for m in cfg.get("members") or [] if m in live]}
        for n, cfg in (row.dca_config or {}).items()
    }


def _live_bus_sends(row: Any) -> dict:
    channel_ids = {str(c.id) for c in row.channels if c.stereo_link_role != "secondary"}
    return console.live_bus_sends(row.bus_sends, console_service.buses_of(row.outputs), channel_ids)


def _bus_taps(row: Any) -> dict:
    """``{bus_id: {channel_id: tap}}`` for the channels that send to each bus, read from the
    channels' ``bus_tap_points`` (what the input list edits), falling back to the channel's own tap
    point and then the bus's, so a send with no override still shows what it really uses."""
    sends = _live_bus_sends(row)
    buses = {b["id"]: b for b in console_service.buses_of(row.outputs)}
    channels = {str(c.id): c for c in row.channels}
    out: dict[str, dict[str, str]] = {}
    for bus_id, members in sends.items():
        if buses[bus_id]["role"] == "matrix":
            continue
        out[bus_id] = {
            cid: (getattr(channels[cid], "bus_tap_points", None) or {}).get(bus_id)
            or getattr(channels[cid], "tap_point", None)
            or buses[bus_id]["tap_point"]
            for cid in members
        }
    return out


class DcaConfigSet(BaseModel):
    # DCA number -> {"name": str, "members": [strip ids]}; replaces the whole configuration
    dcas: dict[str, dict] = Field(default_factory=dict)


class FxEngine(BaseModel):
    id: str
    name: str = ""
    type: str = "reverb"
    stereo_return: bool = True
    send_mode: str = "mono"
    sends: list[UUID] = Field(default_factory=list)


class FxConfigSet(BaseModel):
    fx: list[FxEngine] = Field(default_factory=list)


class BusSendsSet(BaseModel):
    # bus id -> sources (channel ids; bus ids for a matrix); replaces every send of the list
    sends: dict[str, list[str]] = Field(default_factory=dict)


class BusTapSet(BaseModel):
    # The tap point to set on a bus's sends. With ``channel_id`` only that channel's send changes;
    # without it every channel on the bus is reset to it (and it becomes the bus's own tap point).
    bus_id: str
    tap_point: str
    channel_id: str | None = None


class FaderLayoutSet(BaseModel):
    # slot key ("layer:bank:fader") -> strip id, "empty", or null; null / omitted = not pinned.
    # ``layout: null`` resets to the default fill.
    layout: dict[str, str | None] | None = None


class FaderAutofill(BaseModel):
    # all = start over from the default fill (the reset); missing = place only unplaced strips
    mode: str = Field(default="all", pattern="^(all|missing)$")


class FaderAdd(BaseModel):
    strip_ids: list[str] = Field(min_length=1)
    # put another copy of a strip that is already on the surface on the next free fader
    duplicate: bool = False


@router.post("/{job_id}/channel-lists/{list_id}/fader-layout/autofill")
async def autofill_faders(
    job_id: UUID,
    list_id: UUID,
    payload: FaderAutofill | None = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Lay the faders out from the default fill and store it, so it is yours from then on.

    ``all`` (default) starts over; ``missing`` only places strips that are on no fader yet.
    """
    row = await _require_list(db, job_id, list_id)
    channels = [_channel_dict(c) for c in row.channels]
    live = {c["id"] for c in channels}
    try:
        layout = console.fader_autofill(
            console_service.profile_of(row),
            channels,
            console_service.buses_of(row.outputs),
            row.fader_layout,
            _live_fx(row, live),
            _live_dcas(row, row_strip_ids(row)),
            payload.mode if payload else "all",
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    updated = await _store(db, job_id, list_id, row, {"fader_layout": layout or None})
    return _fader_map(updated)


@router.post("/{job_id}/channel-lists/{list_id}/fader-layout/add")
async def add_to_faders(
    job_id: UUID,
    list_id: UUID,
    payload: FaderAdd,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Put strips (typically the hidden built-in FX) on the first free faders in one step.

    Everything currently auto-placed is pinned where it is, so adding never shuffles the surface;
    the layout becomes custom. 422 when a strip is unknown or the surface is full.
    """
    row = await _require_list(db, job_id, list_id)
    channels = [_channel_dict(c) for c in row.channels]
    live = {c["id"] for c in channels}
    try:
        layout = console.fader_add(
            console_service.profile_of(row),
            channels,
            console_service.buses_of(row.outputs),
            row.fader_layout,
            _live_fx(row, live),
            _live_dcas(row, row_strip_ids(row)),
            payload.strip_ids,
            payload.duplicate,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    updated = await _store(db, job_id, list_id, row, {"fader_layout": layout})
    return _fader_map(updated)


@router.put("/{job_id}/channel-lists/{list_id}/fader-layout")
async def set_fader_layout(
    job_id: UUID,
    list_id: UUID,
    payload: FaderLayoutSet,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Pin strips to fader slots (the full layout is replaced); ``null`` resets to the default."""
    row = await _require_list(db, job_id, list_id)
    stored: dict | None = None
    if payload.layout is not None:
        profile = console_service.profile_of(row)
        # the same strip set the map shows: inputs, FX returns, mixes, FX sends and named DCAs
        # (a layout may pin any of them, so validating against fewer would reject a pin of an FX)
        ids = {
            s["id"]
            for s in console.fader_strips(
                profile,
                [_channel_dict(c) for c in row.channels],
                console_service.buses_of(row.outputs),
                _live_fx(row, {str(c.id) for c in row.channels}),
                _live_dcas(row, row_strip_ids(row)),
            )
        }
        try:
            stored = console.validate_fader_layout(profile, payload.layout, ids) or None
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    updated = await service.update_channel_list(db, row, {"fader_layout": stored})
    await audio_native.publish_nodes(
        db, job_id, [await audio_native.node_id_of(db, audio_native.LIST, list_id)]
    )
    await publish_job_event(job_id, "list.upsert", schemas.ChannelListRead.model_validate(updated))
    return _fader_map(updated)


class BulkAssignment(BaseModel):
    # the channel (or, for ``out_socket``, the bus) to set; a null ``ref`` clears it
    channel_id: UUID | None = None
    bus_id: UUID | None = None
    ref: SocketRef | None = None


class BulkSoftPatch(BaseModel):
    assignments: list[BulkAssignment]
    append: bool = False
    field: str = Field(default="dsp_source", pattern="^(dsp_source|direct_out|out_socket)$")


class BusEndpoint(BaseModel):
    # one endpoint of a bus: a single socket (mono) or its first socket (stereo / LCR follow on)
    # ... or the full list of refs when the sockets are not adjacent
    refs: list[SocketRef] = Field(min_length=1, max_length=3)
    # route just one part of a stereo / LCR bus (L, R or C) to the single socket in ``refs``
    side: Literal["L", "R", "C"] | None = None


class BusPatch(BaseModel):
    endpoints: list[BusEndpoint] = Field(default_factory=list)
    append: bool = False


class AutoPatch(BaseModel):
    # channels for ``dsp_source`` (inputs) and ``direct_out``; buses for ``out_socket``
    channel_ids: list[UUID] = Field(default_factory=list)
    bus_ids: list[UUID] = Field(default_factory=list)
    field: str = Field(default="dsp_source", pattern="^(dsp_source|direct_out|out_socket)$")
    device_id: UUID
    port_id: str
    start_socket: int = Field(default=1, ge=1)
    skip_taken: bool = True
    dry_run: bool = False
    # add the planned endpoint to a bus's existing ones instead of replacing them
    append: bool = False
    # let input sockets that other strips already use be reused (a split source)
    allow_shared: bool = False


class RipplePatch(BaseModel):
    """Step a hand-patched chain onto the rows after it (``ripple``): channels or buses."""

    template_channel_id: UUID | None = None
    channel_ids: list[UUID] = Field(default_factory=list, max_length=256)
    template_bus_id: UUID | None = None
    bus_ids: list[UUID] = Field(default_factory=list, max_length=256)
    dry_run: bool = False
    # when a port runs out: patch the rows that fit (the rest stay as they are) instead of 409
    fit_only: bool = False
    # when a device runs out: add one like it, wired like it, and continue there (#332,
    # ``graph.similar``); each must be a device the plan without it overflows on
    similar_device_ids: list[UUID] = Field(default_factory=list, max_length=8)


class ExpansionCard(BaseModel):
    protocol: str
    channels_in: int = Field(default=0, ge=0)
    channels_out: int = Field(default=0, ge=0)


class ExpansionSet(BaseModel):
    installed: list[ExpansionCard] = Field(default_factory=list)


@router.get("/{job_id}/channel-lists/{list_id}/soft-patch")
async def get_soft_patch(job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Console input-domain audio sockets, and which DSP strip uses each (input / direct out).

    Sockets come from the console input domain only: the mixer plus the stageboxes that reach it
    (when a mixer is set), or every stagebox wired into the rig (when none is). A stagebox or
    Dante card added to the job shows up here as soon as it is connected. Cameras, mics, DIs and
    isolated stageboxes are excluded, so a camera XLR in never appears as a soft-patch target. A
    strip pointing at a socket that no longer exists (device removed, or dropped out of the input
    domain) is flagged ``orphaned`` instead of silently dropped.
    """
    row = await _require_list(db, job_id, list_id)
    hardware = await console_service.job_hardware(db, job_id)
    edges = await console_service.job_edges(db, job_id)
    # Scope the soft patch to the console input domain: the mixer plus the stageboxes that
    # reach it (when a mixer is set), or every stagebox wired into the rig (when none is).
    # This keeps cameras/mics/DIs and isolated stageboxes out of the target list (plan §2).
    mixer = next(
        (
            d
            for d in hardware
            if console.is_mixer_device(d)
            and (d.attributes or {}).get("sound_list_id") == str(list_id)
        ),
        None,
    )
    domain = console.console_input_devices(hardware, edges, mixer)
    sockets = console.audio_sockets(domain)
    # where each box's sockets land on the dSnake stream (the boxes are chained: offsets add up)
    dsnake.annotate_sockets(sockets, dsnake.resolve_chains(hardware, edges))
    by_key = {s["key"]: s for s in sockets}
    channel_nodes = await console_service.job_channel_nodes(db, job_id)
    nodes = {str(audio_native.public_id(n)): n for n in channel_nodes}
    strips = []
    for channel in row.channels:
        node = nodes.get(str(channel.id))
        entry = {**_channel_dict(channel)}
        for field in ("dsp_source", "direct_out"):
            ref = getattr(channel, field)
            entry[field] = ref
            keys = console_service.occupied(ref, node) if (ref and node) else []
            # orphaned: the stored (L) socket is gone; a missing R alone does not hide the patch
            entry[f"{field}_orphaned"] = bool(ref) and bool(keys) and keys[0] not in by_key
            for index, key in enumerate(keys):
                if key in by_key:
                    by_key[key].setdefault(f"{field}_channel_ids", []).append(str(channel.id))
                    if (
                        by_key[key].setdefault(f"{field}_channel_id", str(channel.id))
                        == str(channel.id)
                        and len(keys) > 1
                    ):
                        # a native stereo strip holds L and R: the grid reads "Keys L", "Keys R"
                        by_key[key][f"{field}_side"] = "LR"[index]
        strips.append(entry)
    # an input socket feeding several strips is a split source: flag it so the UI can hint at it
    for socket in sockets:
        socket["shared"] = len(socket.get("dsp_source_channel_ids") or []) > 1
    numbers = {c["id"]: c["channel_number"] for c in strips}
    for entry in strips:
        key = console.socket_key(entry["dsp_source"])
        entry["shared_with"] = [
            {"channel_id": other, "channel_number": numbers.get(other)}
            for other in (by_key.get(key, {}).get("dsp_source_channel_ids") or [])
            if other != entry["id"]
        ]
    used: dict[tuple[str, str], int] = {}
    for socket in sockets:
        if socket.get("dsp_source_channel_id") or socket.get("direct_out_channel_id"):
            key = (socket["device_id"], socket["port_id"])
            used[key] = used.get(key, 0) + 1
    ports: dict[tuple[str, str], dict] = {}
    for socket in sockets:
        key = (socket["device_id"], socket["port_id"])
        entry = ports.setdefault(
            key,
            {
                "device_id": socket["device_id"],
                "device_name": socket["device_name"],
                "port_id": socket["port_id"],
                "direction": socket["direction"],
                "connector": socket["connector"],
                "label": socket.get("port_label") or None,
                "channels": 0,
            },
        )
        entry["channels"] += 1
    for key, entry in ports.items():
        entry["used"] = used.get(key, 0)
    # ``ports`` is the compact view for big sources (a 128-channel Dante card is one entry, not
    # 128 rows); ``sockets`` stays for exact lookups.
    buses = [
        {
            "id": str(o.id),
            "name": o.name,
            "mode": o.mode,
            "role": o.role,
            "out_socket": o.out_socket,
            "out_endpoints": o.out_endpoints or [],
        }
        for o in sorted(row.outputs, key=lambda o: o.position or 0)
    ]
    for bus in buses:
        for endpoint in bus["out_endpoints"]:
            for key in console.endpoint_keys(endpoint):
                if key in by_key:
                    by_key[key]["out_socket_bus_id"] = bus["id"]
                    by_key[key]["out_endpoint_id"] = endpoint["id"]
                    # which half of the bus this socket carries (the grid shows "Main L")
                    by_key[key]["out_socket_side"] = console.endpoint_side(endpoint, key)
    return {"sockets": sockets, "ports": list(ports.values()), "channels": strips, "buses": buses}


@router.put("/{job_id}/channels/{channel_id}/soft-patch")
async def set_soft_patch(
    job_id: UUID,
    channel_id: UUID,
    payload: SocketRef | None = None,
    move: bool = Query(False, description="Free a taken socket instead of answering 409"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Map a physical input socket to this DSP strip (body null clears it)."""
    return await _assign(db, job_id, channel_id, "dsp_source", payload, move)


@router.put("/{job_id}/channels/{channel_id}/direct-out")
async def set_direct_out(
    job_id: UUID,
    channel_id: UUID,
    payload: SocketRef | None = None,
    move: bool = Query(False, description="Free a taken socket instead of answering 409"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Route this DSP strip straight to a physical output socket; takes no bus slot."""
    return await _assign(db, job_id, channel_id, "direct_out", payload, move)


async def _assign(
    db: AsyncSession,
    job_id: Ctx,
    channel_id: UUID,
    field: str,
    payload: SocketRef | None,
    move: bool = False,
) -> dict:
    await _require_scope(db, job_id)
    freed: set[str] = set()
    node = await console_service.assign_socket(
        db,
        job_id,
        channel_id,
        field,
        payload.model_dump() if payload else None,
        move=move,
        freed=freed,
    )
    await db.commit()
    await _publish_channels(db, job_id, [node])
    await patching.publish(db, job_id, freed - {str(node.id)})
    channel = await service.get_channel(db, channel_id, job_id)
    result = _channel_dict(channel) | {field: getattr(channel, field)}
    if payload is not None and not getattr(channel, field):
        # The write was accepted but the graph sync that follows it dropped the link again (the
        # chain is the source of truth and could not resolve it). Report that instead of a 200 the
        # UI would turn into a "linked" toast for a link that is not there.
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The link was not kept: the patch chain does not resolve that socket",
        )
    if field == "dsp_source":
        # not an error: one source may feed several strips (FOH + monitor channels, each with its
        # own processing). The caller shows a hint listing them.
        result["shared_with"] = await console_service.shared_with(
            db, job_id, node, getattr(channel, field)
        )
    return result


# --- Stockwire accessories / expansion cards --------------------------------------------------


def normalize_accessories(payload: Any) -> list[dict]:
    """Stockwire's accessories response as ``{product_id, name, quantity, required}`` rows.

    The endpoint's exact envelope is not pinned down, so this accepts a bare list or an object with
    ``items`` / ``accessories`` / ``results`` / ``data`` and the common field spellings; rows
    without a numeric product id are dropped. Stockwire-rental returns a bare list of
    ``{accessory_product_id, accessory_name, accessory_sku, quantity, required}``.
    """
    if isinstance(payload, dict):
        for key in ("items", "accessories", "results", "data"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
    if not isinstance(payload, list):
        return []
    rows: list[dict] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        nested = item.get("accessory") if isinstance(item.get("accessory"), dict) else {}
        raw_id = (
            item.get("accessory_product_id")
            or item.get("accessory_id")
            or item.get("product_id")
            or nested.get("id")
            or item.get("id")
        )
        try:
            product_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        try:
            quantity = max(int(item.get("quantity") or item.get("default_quantity") or 1), 1)
        except (TypeError, ValueError):
            quantity = 1
        rows.append(
            {
                "product_id": product_id,
                "name": str(
                    item.get("accessory_name")  # stockwire-rental's own field
                    or item.get("name")
                    or item.get("product_name")
                    or nested.get("name")
                    or ""
                ),
                "sku": str(item.get("accessory_sku") or item.get("sku") or nested.get("sku") or ""),
                "quantity": quantity,
                "required": bool(item.get("required") or item.get("is_required")),
            }
        )
    return rows


@router.get("/{job_id}/channel-lists/{list_id}/accessories")
async def suggested_accessories(
    job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)
) -> dict:
    """Stageboxes / expansion cards Stockwire lists for the console, flagged if already bundled."""
    row = await _require_list(db, job_id, list_id)
    if not row.mixer_product_id:
        return {"suggestions": [], "bundled": row.bundled_accessories or []}
    cfg = await load_integration_config(db)
    if not cfg.get("api_key"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Stockwire integration is not configured")
    sw = StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])
    try:
        raw = await sw.list_product_accessories(row.mixer_product_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Stockwire lookup failed: {exc}") from exc
    bundled = {a["product_id"] for a in row.bundled_accessories or []}
    suggestions = [
        {**acc, "bundled": acc["product_id"] in bundled} for acc in normalize_accessories(raw)
    ]
    return {"suggestions": suggestions, "bundled": row.bundled_accessories or []}


@router.put("/{job_id}/channel-lists/{list_id}/accessories")
async def set_bundled_accessories(
    job_id: UUID,
    list_id: UUID,
    payload: list[AccessoryPick],
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Replace the hardware bundled with this console; the next Stockwire sync requires them all.

    Duplicate product ids are merged (quantities add up) so a bundle never lists a product twice.
    """
    row = await _require_list(db, job_id, list_id)
    merged: dict[int, dict] = {}
    for pick in payload:
        entry = merged.setdefault(
            pick.product_id, {"product_id": pick.product_id, "name": pick.name, "quantity": 0}
        )
        entry["quantity"] += pick.quantity
        entry["name"] = entry["name"] or pick.name
    updated = await service.update_channel_list(
        db, row, {"bundled_accessories": list(merged.values())}
    )
    await audio_native.publish_nodes(
        db, job_id, [await audio_native.node_id_of(db, audio_native.LIST, list_id)]
    )
    await publish_job_event(job_id, "list.upsert", schemas.ChannelListRead.model_validate(updated))
    return {"bundled": updated.bundled_accessories or []}


@router.get("/{job_id}/channel-lists/{list_id}/propose-mixer")
async def propose_mixer(
    job_id: UUID,
    list_id: UUID,
    category_id: list[int] | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Consoles from the Stockwire catalog ranked by how well they cover this list.

    The need is the list's DSP strips plus its buses priced in bus-pool slots (``mixer_need``).
    Two catalog queries are merged: one by input count (finds simple/analog desks too) and one that
    also requires a bus pool of the needed size (finds digital desks a plain input query might rank
    below the page limit). Every candidate is then judged locally with its *own* pool rules
    (``fit_mixer``), so a desk whose odd/even pairing wastes a slot, or that lacks a needed bus
    role, is shown as not fitting with the reason.
    """
    row = await _require_list(db, job_id, list_id)
    channels = [_channel_dict(c) for c in row.channels]
    buses = console_service.buses_of(row.outputs)
    need = console.mixer_need(channels, buses)
    cfg = await load_integration_config(db)
    if not cfg.get("api_key"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Stockwire integration is not configured")
    sw = StockwireClient(base_url=cfg["base_url"], token=cfg["api_key"])
    base = {"min_inputs": need["strips"] or None, "limit": limit}
    queries = [dict(base)]
    if need["bus_slots"]:
        queries.append({**base, "min_bus_slots": need["bus_slots"]})
    found: dict[str, dict] = {}
    try:
        for query in queries:
            for category in category_id or [None]:
                page = await sw.search_products(category_id=category, **query)
                for item in page.get("items") or []:
                    found.setdefault(str(item.get("id")), item)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Stockwire lookup failed: {exc}") from exc
    proposals = [
        {
            "product_id": pid,
            "name": item.get("name") or "",
            "sku": item.get("sku"),
            **console.fit_mixer(need, buses, item),
        }
        for pid, item in found.items()
    ]
    return {"need": need, "candidates": console.rank_proposals(proposals)[:limit]}


@router.put("/{job_id}/channel-lists/{list_id}/dcas")
async def set_dcas(
    job_id: UUID, list_id: UUID, payload: DcaConfigSet, db: AsyncSession = Depends(get_db)
) -> dict:
    """Name the console's DCAs and choose what each one controls (replaces the configuration)."""
    row = await _require_list(db, job_id, list_id)
    valid = row_strip_ids(row)
    # A member whose strip is gone since the client loaded its draft is dropped quietly: a deleted
    # channel (it was saved before) or a removed FX engine (its ``fx-`` / ``fxs-`` strips; the FX
    # save already pruned them from the stored DCAs). Any other unknown id is still an error.
    previous = {m for cfg in (row.dca_config or {}).values() for m in cfg.get("members") or []}

    def stale(member: str) -> bool:
        return member not in valid and (member in previous or member.startswith(("fx-", "fxs-")))

    cleaned = {
        n: {**cfg, "members": [m for m in cfg.get("members") or [] if not stale(str(m))]}
        for n, cfg in payload.dcas.items()
    }
    try:
        stored = console.validate_dca_config(console_service.profile_of(row), cleaned, valid)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    updated = await _store(db, job_id, list_id, row, {"dca_config": stored or None})
    return _summary(updated)


async def _write_taps(db: AsyncSession, job_id: Ctx, row: Any, taps: dict[str, dict]) -> list:
    """Write ``bus_tap_points`` onto channels (``{channel_id: map or None}``); returns the nodes."""
    nodes = []
    for channel_id, points in taps.items():
        await audio_native.update_channel(db, UUID(channel_id), {"bus_tap_points": points or None})
        nodes.append(await console_service.channel_node_of(db, job_id, UUID(channel_id)))
    return nodes


@router.put("/{job_id}/channel-lists/{list_id}/bus-sends")
async def set_bus_sends(
    job_id: UUID, list_id: UUID, payload: BusSendsSet, db: AsyncSession = Depends(get_db)
) -> dict:
    """Choose which channels feed each bus and which buses feed each matrix (replaces them all).

    Sends that point at a channel or bus deleted since the client loaded its draft are dropped
    quietly (the read side prunes them too); any other unknown id is a 422. A channel's tap for a
    bus lives on the channel (``bus_tap_points``): a newly added channel starts at its existing
    tap for that bus, else the bus's tap point, and a removed one forgets it.
    """
    row = await _require_list(db, job_id, list_id)
    buses = console_service.buses_of(row.outputs)
    bus_by_id = {b["id"]: b for b in buses}
    channel_ids = {str(c.id) for c in row.channels if c.stereo_link_role != "secondary"}
    live_ids = channel_ids | set(bus_by_id)
    previous = {s for srcs in (row.bus_sends or {}).values() for s in console.source_ids(srcs)}
    previous_buses = set(row.bus_sends or {})
    cleaned = {
        bus_id: [s for s in sources if s in live_ids or s not in previous]
        for bus_id, sources in payload.sends.items()
        if bus_id in bus_by_id or bus_id not in previous_buses
    }
    try:
        stored = console.validate_bus_sends(cleaned, buses, channel_ids)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    # keep each channel's per-bus tap in step with who is on the bus
    old_live = _live_bus_sends(row)
    channels = {str(c.id): c for c in row.channels}
    taps: dict[str, dict] = {}
    for bus_id in set(old_live) | set(stored):
        if bus_by_id.get(bus_id, {}).get("role") == "matrix":
            continue
        before, after = set(old_live.get(bus_id, [])), set(stored.get(bus_id, []))
        for cid in (before | after) & channel_ids:
            if (cid in before) == (cid in after):
                continue
            points = taps.setdefault(
                cid, dict(getattr(channels[cid], "bus_tap_points", None) or {})
            )
            if cid in after:
                points.setdefault(bus_id, bus_by_id[bus_id]["tap_point"])
            else:
                points.pop(bus_id, None)
    nodes = await _write_taps(db, job_id, row, taps)
    updated = await _store(db, job_id, list_id, row, {"bus_sends": stored or None})
    await _publish_channels(db, job_id, nodes)
    return _summary(await _require_list(db, job_id, list_id) if nodes else updated)


@router.put("/{job_id}/channel-lists/{list_id}/bus-taps")
async def set_bus_tap(
    job_id: UUID, list_id: UUID, payload: BusTapSet, db: AsyncSession = Depends(get_db)
) -> dict:
    """Set the tap point of a bus's sends: one channel's, or every channel on the bus at once.

    The bus-wide form resets all the bus's channels to the tap (and stores it as the bus's own tap
    point), after which a single channel can still be changed with ``channel_id``. The tap is the
    channel's ``bus_tap_points`` entry, the same value the input list's tap-point dialog edits.
    """
    row = await _require_list(db, job_id, list_id)
    if payload.tap_point not in console.TAP_POINTS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"tap_point must be one of {', '.join(console.TAP_POINTS)}",
        )
    buses = {b["id"]: b for b in console_service.buses_of(row.outputs)}
    bus = buses.get(payload.bus_id)
    if bus is None or bus["role"] == "matrix" or bus["role"] not in console.SEND_TARGET_ROLES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bus has no channel sends")
    members = _live_bus_sends(row).get(payload.bus_id, [])
    if payload.channel_id is not None and payload.channel_id not in members:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Channel does not send to the bus"
        )
    targets = [payload.channel_id] if payload.channel_id else members
    channels = {str(c.id): c for c in row.channels}
    taps = {
        cid: {
            **(getattr(channels[cid], "bus_tap_points", None) or {}),
            payload.bus_id: payload.tap_point,
        }
        for cid in targets
    }
    nodes = await _write_taps(db, job_id, row, taps)
    bus_node = None
    if payload.channel_id is None:
        await audio_native.update_output(
            db, UUID(payload.bus_id), {"tap_point": payload.tap_point}, job_id
        )
        bus_node = await console_service.output_node_of(db, job_id, UUID(payload.bus_id))
    await db.commit()
    await _publish_channels(db, job_id, nodes)
    if bus_node is not None:
        await audio_native.publish_nodes(db, job_id, [bus_node.id])
    updated = await _require_list(db, job_id, list_id)
    await publish_job_event(job_id, "list.upsert", schemas.ChannelListRead.model_validate(updated))
    return _summary(updated)


@router.put("/{job_id}/channel-lists/{list_id}/fx")
async def set_fx(
    job_id: UUID,
    list_id: UUID,
    payload: FxConfigSet,
    force: bool = Query(False, description="Save even if the FX sends overflow the bus pool"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Configure the console's built-in FX engines and which channels send to each.

    When the console counts FX sends in its bus pool (``fx_send`` among its pool roles) the
    engines' sends are budgeted: a configuration that overflows the pool is refused (409) unless
    ``force``.
    Removing an engine also removes its return / send from every DCA.
    """
    row = await _require_list(db, job_id, list_id)
    profile = console_service.profile_of(row)
    channel_ids = {str(c.id) for c in row.channels if c.stereo_link_role != "secondary"}
    try:
        stored = console.validate_fx_config(
            profile, [{**e.model_dump(mode="json")} for e in payload.fx], channel_ids
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    after_fx = console.effective_fx(profile, stored)
    budget = console.bus_budget(profile, console_service.buses_of(row.outputs), after_fx)
    if not budget["ok"] and not force:
        before = console.bus_budget(
            profile, console_service.buses_of(row.outputs), _effective_fx(row)
        )
        if budget["over_by"] > before["over_by"] or len(budget["violations"]) > len(
            before["violations"]
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail={"message": "; ".join(budget["violations"]), "budget": budget},
            )
    # engines that no longer exist at all (a built-in one that is merely reset stays on the surface)
    gone = {e["id"] for e in _effective_fx(row)} - {e["id"] for e in after_fx}
    data: dict = {"fx_config": stored or None}
    if gone and row.dca_config:
        dead = {console.fx_strip_id(i) for i in gone} | {console.fx_send_strip_id(i) for i in gone}
        pruned = {
            n: {**cfg, "members": [m for m in cfg.get("members") or [] if m not in dead]}
            for n, cfg in row.dca_config.items()
        }
        data["dca_config"] = {n: c for n, c in pruned.items() if c["name"] or c["members"]} or None
    updated = await _store(db, job_id, list_id, row, data)
    return _summary(updated)


async def _store(db: AsyncSession, job_id: Ctx, list_id: UUID, row: Any, data: dict) -> Any:
    updated = await service.update_channel_list(db, row, data)
    await audio_native.publish_nodes(
        db, job_id, [await audio_native.node_id_of(db, audio_native.LIST, list_id)]
    )
    await publish_job_event(job_id, "list.upsert", schemas.ChannelListRead.model_validate(updated))
    return updated


@router.put("/{job_id}/channel-lists/{list_id}/soft-patch/bulk")
async def bulk_soft_patch(
    job_id: UUID,
    list_id: UUID,
    payload: BulkSoftPatch,
    move: bool = Query(False, description="Free a taken socket instead of answering 409"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Set or clear many sockets (inputs, direct outs, bus outputs) at once; all or nothing."""
    row = await _require_list(db, job_id, list_id)
    items = []
    for a in payload.assignments:
        target = a.bus_id if payload.field == "out_socket" else a.channel_id
        if target is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Each assignment needs a bus_id (out_socket) or a channel_id",
            )
        items.append((target, a.ref.model_dump() if a.ref else None))
    freed: set[str] = set()
    nodes = await console_service.assign_many(
        db, job_id, items, payload.field, (list_id, row), payload.append, move=move, freed=freed
    )
    await db.commit()
    await _publish_channels(db, job_id, nodes)
    await patching.publish(db, job_id, freed - {str(n.id) for n in nodes})
    return {"updated": len(nodes)}


@router.post("/{job_id}/channel-lists/{list_id}/soft-patch/auto")
async def auto_soft_patch(
    job_id: UUID,
    list_id: UUID,
    payload: AutoPatch,
    move: bool = Query(False, description="Free a taken socket instead of answering 409"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Patch channels (inputs, direct outs) or buses, in order, onto consecutive sockets.

    "Ch 1-16 to Dante 1-16", "these 8 direct outs to the AR2412 outs from 5", "Mix 1-8 to Dante out
    1-8". A stereo bus takes two adjacent sockets, an LCR bus three. Sockets used by other strips
    are skipped (or refused with ``skip_taken`` false); the selection's own current sockets count as
    free so re-patching is repeatable. Input sockets may be shared by several strips (a split
    source): with ``allow_shared`` nothing counts as taken. ``dry_run`` returns the plan only; a bus
    plan with ``append`` adds an endpoint to each bus instead of replacing its endpoints.
    """
    row = await _require_list(db, job_id, list_id)
    buses_mode = payload.field == "out_socket"
    ids = payload.bus_ids if buses_mode else payload.channel_ids
    if not ids:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose at least one bus" if buses_mode else "Choose at least one channel",
        )
    pool = (
        {str(o.id): o for o in row.outputs} if buses_mode else {str(c.id): c for c in row.channels}
    )
    chosen = []
    for item_id in ids:
        item = pool.get(str(item_id))
        if item is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{item_id} is not in this list")
        if buses_mode:
            chosen.append(
                {"id": str(item.id), "name": item.name, "width": console.bus_width(item.mode)}
            )
        else:
            # a native stereo strip takes L and R: two adjacent sockets, like a stereo bus
            width = _strip_width(item)
            chosen.append({**_channel_dict(item), "width": width, "odd": width == 2})
    hardware = await console_service.job_hardware(db, job_id)
    sockets = console.audio_sockets(hardware)
    selected = {str(i) for i in ids}
    taken: set[str | None] = set()
    if payload.field == "dsp_source":
        if not payload.allow_shared:
            for channel in row.channels:
                if channel.dsp_source and str(channel.id) not in selected:
                    taken.update(_strip_keys(channel, channel.dsp_source))
    else:
        # output sockets are exclusive between channel direct outs and bus endpoints
        for channel in row.channels:
            if channel.direct_out and not (
                payload.field == "direct_out" and str(channel.id) in selected
            ):
                taken.update(_strip_keys(channel, channel.direct_out))
        for bus in row.outputs:
            replaced = buses_mode and str(bus.id) in selected and not payload.append
            if not replaced:
                for endpoint in bus.out_endpoints or []:
                    taken.update(console.endpoint_keys(endpoint))
    try:
        plan = console.soft_patch_plan(
            sockets,
            {k for k in taken if k},
            chosen,
            str(payload.device_id),
            payload.port_id,
            payload.start_socket,
            payload.skip_taken,
            "in" if payload.field == "dsp_source" else "out",
            "bus_id" if buses_mode else "channel_id",
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if not payload.dry_run:
        key = "bus_id" if buses_mode else "channel_id"
        freed: set[str] = set()
        nodes = await console_service.assign_many(
            db,
            job_id,
            [
                (
                    UUID(p[key]),
                    {"device_id": p["device_id"], "port_id": p["port_id"], "socket": p["socket"]},
                )
                for p in plan
            ],
            payload.field,
            (list_id, row),
            payload.append,
            move=move,
            freed=freed,
        )
        await db.commit()
        await _publish_channels(db, job_id, nodes)
        await patching.publish(db, job_id, freed - {str(n.id) for n in nodes})
    return {"plan": plan, "applied": not payload.dry_run}


def _strip_width(channel: Any) -> int:
    """L and R for a native stereo strip (``patching.strip_width``), one socket otherwise."""
    return patching.strip_width(
        {
            "stereo": getattr(channel, "stereo", False),
            "stereo_channel": getattr(channel, "stereo_channel", None),
        }
    )


def _strip_keys(channel: Any, ref: dict) -> list[str | None]:
    """The socket keys a channel's stored ref holds: the socket, and R after it when stereo."""
    first = int(ref.get("socket") or 1)
    return [console.socket_key({**ref, "socket": first + n}) for n in range(_strip_width(channel))]


def _ripple_row(node: Any, kind: str, order: dict[str, int]) -> ripple.Row:
    """A channel or bus for the planner. A bus is numbered by its place in the list's outputs,
    the order the list shows (bus positions are often all 0, so they cannot order on their own).
    """
    attrs = node.attributes or {}
    if kind == ripple.CHANNEL:
        return ripple.Row(
            id=str(node.id),
            label=patching.channel_label(node),
            number=int(attrs.get("channel_number") or 0),
            width=ripple.width_of_channel(attrs),
            points=attrs.get("points") or [],
            dsp_source=attrs.get("dsp_source"),
        )
    return ripple.Row(
        id=str(node.id),
        label=node.name or "",
        number=order.get(str(audio_native.public_id(node)), 0),
        width=ripple.width_of_bus(attrs),
        points=attrs.get("points") or [],
        out_endpoints=attrs.get("out_endpoints") or [],
    )


def _ripple_ports(occupancy: patching.Occupancy):
    def lookup(device_id: str, port_id: str) -> ripple.Port | None:
        device = occupancy.nodes.get(device_id)
        port = patching._port(device, port_id) if patching._is_gear(device) else None
        if port is None:
            return None
        return ripple.Port(
            int(port.get("channels") or 1), device.name or "", patching.port_label(port, port_id)
        )

    return lookup


def _refused(exc: ripple.Refused) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"code": "ripple_refused", "message": str(exc), "reasons": exc.reasons},
    )


def _plan_row(planned: dict) -> dict:
    """A planned row as the preview shows it: what it takes, not the points written."""
    return {k: v for k, v in planned.items() if k not in ("points", "dsp_source", "out_endpoints")}


@router.post("/{job_id}/channel-lists/{list_id}/ripple-patch")
async def ripple_patch(
    job_id: UUID,
    list_id: UUID,
    payload: RipplePatch,
    move: bool = Query(False, description="Free a taken socket instead of answering 409"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Step the template row's chain onto the chosen rows, one socket per row (issue #331).

    The rules are in ``ripple`` (refused with 422 ``ripple_refused`` and every reason). The
    plan is written, flushed and checked against the one socket rule like any patch: ``dry_run``
    then rolls it back and returns it with the sockets that are taken (``taken``, each with its
    occupant); a write answers 409 ``socket_in_use`` for them, or frees them with ``move``. When a
    port runs out, ``overflow`` names it and only the leading rows ``fit``: a write then needs
    ``fit_only`` (patch the rows that fit) or answers 409 ``ripple_overflow``. Sockets are never
    added to a device.
    """
    row = await _require_list(db, job_id, list_id)
    if (payload.template_channel_id is None) == (payload.template_bus_id is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Give a template_channel_id or a template_bus_id",
        )
    kind = ripple.CHANNEL if payload.template_channel_id else ripple.BUS
    template_id = payload.template_channel_id or payload.template_bus_id
    ids = payload.channel_ids if kind == ripple.CHANNEL else payload.bus_ids
    order = {
        str(c.id): n for n, c in enumerate(row.channels if kind == ripple.CHANNEL else row.outputs)
    }
    members = set(order)
    node_kind = audio_native.CHANNEL if kind == ripple.CHANNEL else audio_native.OUTPUT
    nodes = []
    for ident in [template_id, *ids]:
        # by node id or imported id (find_node takes both); the list knows it by its public id
        node = await audio_native.find_node(db, node_kind, ident, job_id)
        if node is None or str(audio_native.public_id(node)) not in members:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{ident} is not in this list")
        nodes.append(node)
    by_id = {str(n.id): n for n in nodes}
    occupancy = await patching.load(db, job_id)
    before = {patching.pair_id(a, b) for a, b in occupancy.clashes()}

    def planned(occ: patching.Occupancy, twins: dict[str, str] | None = None) -> dict:
        try:
            return ripple.plan(
                _ripple_row(nodes[0], kind, order),
                [_ripple_row(n, kind, order) for n in nodes[1:]],
                kind,
                _ripple_ports(occ),
                lambda device_id: getattr(occ.nodes.get(device_id), "name", None) or "A hop",
                twins,
            )
        except ripple.Refused as exc:
            raise _refused(exc) from exc

    plan = planned(occupancy)
    similar_made: list[dict] = []
    new_cables: list = []
    new_devices: list = []
    if payload.similar_device_ids:
        # #332: only a device this ripple runs out on gets a copy
        running_out = {o["device_id"] for o in plan["overflow"]}
        wanted = [str(i) for i in dict.fromkeys(payload.similar_device_ids)]
        if not set(wanted) <= running_out:
            raise _refused(
                ripple.Refused(["Add a device only where the ripple runs out of sockets"])
            )
        try:
            twins, new_cables, shown = await similar.add_similar(
                db, job_id, [occupancy.nodes[i] for i in wanted], occupancy
            )
        except ripple.Refused as exc:
            await db.rollback()
            raise _refused(exc) from exc
        new_devices = list(twins.values())
        similar_made = [
            {
                "original_id": original,
                "device_id": str(twin.id),
                "name": twin.name,
                "cables": [c for c in shown if twin.name in (c["from"] + c["to"])],
            }
            for original, twin in twins.items()
        ]
        occupancy = await patching.load(db, job_id)
        plan = planned(occupancy, {o: str(t.id) for o, t in twins.items()})
    if plan["overflow"] and not payload.dry_run and not payload.fit_only:
        first = plan["overflow"][0]
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "code": "ripple_overflow",
                "message": f"{first['label']} is {first['missing']} sockets short",
                "overflow": plan["overflow"],
                "fits": plan["fits"],
            },
        )
    writes = [r for r in plan["rows"] if r["fits"]]
    # the copied cables are this write's too: a clash of theirs is not someone else's
    touched = {r["id"] for r in writes} | {str(c.id) for c in new_cables}
    for r in writes:
        node = by_id[r["id"]]
        attrs = {**(node.attributes or {}), "points": r["points"]}
        if "dsp_source" in r:
            attrs["dsp_source"] = r["dsp_source"]
        if "out_endpoints" in r:
            if r["out_endpoints"]:
                attrs["out_endpoints"] = r["out_endpoints"]
            else:
                attrs.pop("out_endpoints", None)
        node.attributes = attrs
    await db.flush()
    after = await patching.load(db, job_id)
    try:
        blocking = patching.new_blocking(after, before, touched)
    except HTTPException as exc:
        # two of the rows on one socket (a side the template does not step, left where it was):
        # a write answers 409, a dry run still shows its plan with that socket as taken
        await db.rollback()
        if not payload.dry_run or not patching.is_in_use(exc):
            raise
        return {
            "rows": [_plan_row(r) for r in plan["rows"]],
            "overflow": plan["overflow"],
            "fits": plan["fits"],
            "similar": similar_made,
            "taken": exc.detail["sockets"],
            "applied": 0,
        }
    taken = [
        {
            "socket": patching.key_dict(o.key),
            "label": after.socket_text(o.key),
            "occupant": patching.occupant_dict(o),
        }
        for o in blocking
    ]
    result = {
        "rows": [_plan_row(r) for r in plan["rows"]],
        "overflow": plan["overflow"],
        "fits": plan["fits"],
        "similar": similar_made,
        "taken": taken,
    }
    if payload.dry_run:
        await db.rollback()
        return {**result, "applied": 0}
    if blocking and not move:
        exc = patching.in_use(after, blocking)
        await db.rollback()
        raise exc
    freed = await patching.guard(db, job_id, before, touched, move=move)
    await db.commit()
    changed = [by_id[r["id"]] for r in writes]
    await _publish_channels(db, job_id, changed)
    await patching.publish(db, job_id, freed - touched)
    # the added devices and their cables (#332)
    await audio_native.publish_nodes(db, job_id, [d.id for d in new_devices])
    for cable in new_cables:
        await db.refresh(cable)
        await publish_job_event(
            job_id,
            "graph.edge.upsert",
            graph_schemas.ConnectionEdgeRead.model_validate(cable).model_dump(mode="json"),
        )
    return {**result, "applied": len(writes)}


async def _bus_context(db: AsyncSession, job_id: Ctx, output_id: UUID):
    await _require_scope(db, job_id)
    bus = await service.get_output(db, output_id, job_id)
    if bus is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bus not found")
    return bus, await service.get_channel_list(db, bus.channel_list_id, job_id)


async def _bus_result(db: AsyncSession, job_id: Ctx, output_id: UUID, node) -> dict:
    await db.commit()
    await _publish_channels(db, job_id, [node])
    fresh = await service.get_output(db, output_id, job_id)
    return {
        "id": str(output_id),
        "out_socket": fresh.out_socket,
        "out_endpoints": fresh.out_endpoints or [],
    }


@router.put("/{job_id}/outputs/{output_id}/soft-patch")
async def set_bus_socket(
    job_id: UUID,
    output_id: UUID,
    payload: BusPatch | SocketRef | None = None,
    move: bool = Query(False, description="Free a taken socket instead of answering 409"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Set where a bus leaves from. A bus may have several endpoints (a stereo bus: L and R per
    endpoint). The body is ``{endpoints: [{refs: [...]}], append}``; a bare socket ref (one mono
    endpoint, or a stereo/LCR bus's first socket) and ``null`` (clear) are also accepted."""
    bus, row = await _bus_context(db, job_id, output_id)
    append = False
    if payload is None:
        endpoints: list[list[dict] | dict] = []
    elif isinstance(payload, SocketRef):
        endpoints = [[payload.model_dump()]]
    else:
        endpoints = [
            {"refs": [r.model_dump() for r in e.refs], "side": e.side}
            if e.side
            else [r.model_dump() for r in e.refs]
            for e in payload.endpoints
        ]
        append = payload.append
    freed: set[str] = set()
    node = await console_service.assign_output_endpoints(
        db,
        job_id,
        output_id,
        bus.channel_list_id,
        row,
        endpoints,
        append=append,
        move=move,
        freed=freed,
    )
    result = await _bus_result(db, job_id, output_id, node)
    await patching.publish(db, job_id, freed - {str(node.id)})
    return result


@router.delete("/{job_id}/outputs/{output_id}/soft-patch/{endpoint_id}")
async def remove_bus_endpoint(
    job_id: UUID, output_id: UUID, endpoint_id: str, db: AsyncSession = Depends(get_db)
) -> dict:
    """Remove one endpoint of a bus (the others stay)."""
    bus, row = await _bus_context(db, job_id, output_id)
    node = await console_service.remove_output_endpoint(
        db, job_id, output_id, bus.channel_list_id, row, endpoint_id
    )
    return await _bus_result(db, job_id, output_id, node)


@router.get("/{job_id}/channel-lists/{list_id}/expansion")
async def get_expansion(job_id: UUID, list_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Expansion ports the console offers (Stockwire, preset or typed in) and what is fitted."""
    row = await _require_list(db, job_id, list_id)
    profile = console_service.profile_of(row)
    return {
        "available": [p.model_dump() for p in profile.expansion_ports] if profile else [],
        "installed": row.expansion_installed or [],
    }


@router.put("/{job_id}/channel-lists/{list_id}/expansion")
async def set_expansion(
    job_id: UUID,
    list_id: UUID,
    payload: ExpansionSet,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Fit expansion cards: each becomes real sockets on the console device for the soft patch.

    The console device is created if the list has none yet. Removing a card that strips are patched
    through leaves those strips pointing at sockets that no longer exist; the next graph sync
    clears them (the chain is the source of truth), so the card cannot be removed from under a
    patch silently: it is refused with the channels it would orphan.
    """
    row = await _require_list(db, job_id, list_id)
    profile = console_service.profile_of(row)
    try:
        clean = console.validate_expansion(profile, [c.model_dump() for c in payload.installed])
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    node = await console_service.console_device(db, job_id, list_id, row)
    still_there = console_service.expansion_port_ids(node, clean)

    def uses_missing(ref: dict | None) -> bool:
        return (
            bool(ref)
            and str(ref.get("device_id")) == str(node.id)
            and (ref.get("port_id") not in still_there)
        )

    in_use = [
        f"Ch {c.channel_number}"
        for c in row.channels
        if uses_missing(c.dsp_source) or uses_missing(c.direct_out)
    ] + [
        f"bus {o.name}"
        for o in row.outputs
        if any(uses_missing(r) for e in o.out_endpoints or [] for r in e.get("refs") or [])
    ]
    if in_use:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ports still in use by " + ", ".join(in_use[:8]) + ": clear their patch first",
        )
    await console_service.apply_expansion(db, node, clean)
    updated = await service.update_channel_list(db, row, {"expansion_installed": clean or None})
    await db.commit()
    await audio_native.publish_nodes(
        db, job_id, [await audio_native.node_id_of(db, audio_native.LIST, list_id), node.id]
    )
    await publish_job_event(job_id, "list.upsert", schemas.ChannelListRead.model_validate(updated))
    return {"installed": clean, "device_id": str(node.id)}
