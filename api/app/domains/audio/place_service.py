"""Placing a stage plot item together with its channels (issue #323).

One request does the whole add, so it is one undo step (the history middleware records one
entry per write request) and one realtime update:

1. the plot element is created (the same node ``POST graph/devices`` makes for a plot element);
2. each channel the item asks for (its template variant, minus the ones the user unticked) is put
   where ``channel_allocation.plan_allocation`` says: an *empty* channel of the chosen list is
   taken over, or a new one is added after the last; a stereo source takes a native stereo strip,
   an empty linked pair, or two channels it then links (``console_service.link_pair``, so the
   console's pairing rules are checked the same way as the Link button);
3. the element owns those channels (``linked_channel_ids``, in template order, both legs of a
   pair), so its cable starts at its first channel and a performer names all of them.

``dry_run`` answers the plan without writing (the dialog shows which numbers will be used).
With no channel list in the job yet, a list is created for the channels (``list_name``).

Duplicating an item uses the same request: the client sends the copy's node fields and the
channels of the original's variant, so a duplicate gets channels of its own (never the
original's) that start unpatched.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio import channel_allocation, channel_move, console_service
from app.domains.graph import audio_native, plot_native, scope
from app.domains.graph.backfill import job_lock
from app.domains.graph.ids import public_id
from app.domains.graph.models import GraphDevice
from app.domains.settings.channel_templates import TemplateChannel

# The names the mixer import (and a bare new row) give a channel: "" (shown as "Ch 12"),
# "Input 12" / "Input 12 L" from the stereo plan, "ST 1" for a native stereo strip. A channel that
# still has one of these has not been named by anyone, so it counts as empty.
IMPORT_LABEL = re.compile(r"^(?:ch|in|input|st)\s*\d+(?:\s*[lr])?$", re.IGNORECASE)


def is_empty(node: GraphDevice, linked: set[str]) -> bool:
    """A channel an item may take over: on no plot item, no name of its own, no patch, no mic."""
    a = node.attributes or {}
    if str(public_id(node)) in linked:
        return False
    label = str(a.get("source_label") or "").strip()
    if label and not IMPORT_LABEL.match(label):
        return False
    if a.get("points") or a.get("dsp_source"):
        return False  # patched (a stagebox input, a soft patch)
    if a.get("device") or a.get("source_device_id") or a.get("receiver_id"):
        return False  # a mic, a linked source device or a wireless receiver
    return not node.stockwire_product_id


def _slot(node: GraphDevice, linked: set[str]) -> channel_allocation.Slot:
    a = node.attributes or {}
    stereo = bool(a.get("stereo"))
    partner = a.get("stereo_channel") if stereo else None
    return channel_allocation.Slot(
        id=str(public_id(node)),
        number=int(a.get("channel_number") or 0),
        empty=is_empty(node, linked),
        native=stereo and not partner,
        partner=int(partner) if partner else None,
    )


def _channel_data(want: TemplateChannel, label: str) -> dict:
    """The channel fields a template channel sets (on a new channel or one taken over)."""
    data: dict[str, Any] = {
        "source_label": label,
        "input_type": want.input_type,
        "phantom_power": want.phantom_power,
    }
    if want.mic_name:
        data["device"] = want.mic_name
    if want.mic_product_id:
        data["stockwire_product_id"] = want.mic_product_id
        data["stockwire_product_name"] = want.mic_name or None
    return data


@dataclass
class Placed:
    """One requested channel and where it went (or would go)."""

    name: str
    kind: str  # mono / pair / native
    numbers: list[int]
    reused: list[bool]


@dataclass
class PlaceResult:
    channels: list[Placed] = field(default_factory=list)
    beyond: list[int] = field(default_factory=list)
    list_id: str | None = None
    created_list: bool = False
    element: GraphDevice | None = None
    # every node the write created or changed (to publish): element, list, channels
    changed: list[GraphDevice] = field(default_factory=list)


async def _channels_of(db: AsyncSession, list_node: GraphDevice) -> list[GraphDevice]:
    return [
        n
        for n in await audio_native.scope_nodes(db, list_node)
        if n.kind == audio_native.CHANNEL
        and (n.attributes or {}).get("list_id") == str(list_node.id)
    ]


async def place_item(
    db: AsyncSession,
    ctx: scope.Ctx,
    *,
    element: dict | None,
    list_id: uuid.UUID | None,
    list_name: str,
    wants: list[TemplateChannel],
    template: dict | None,
    dry_run: bool,
    element_id: uuid.UUID | None = None,
) -> PlaceResult:
    """Plan (and unless ``dry_run``, make) a plot item with its channels. See the module doc.

    With ``element_id`` the channels go to an item that already exists (issue #325): they are
    placed by the same rules and appended after the item's own channels, in one write.
    """
    await scope.require(db, ctx)
    job_id, venue_id = scope.split(ctx)
    result = PlaceResult()
    existing = None
    if element_id is not None:
        if element is not None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Send either element or element_id"
            )
        existing = await plot_native.host_of(db, job_id, element_id, venue_id)
        if existing is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Plot element not found")

    lists = sorted(
        (
            n
            for n in await audio_native.job_nodes(db, job_id, venue_id)
            if n.kind == audio_native.LIST
        ),
        key=lambda n: (n.position, n.created_at),
    )
    list_node = None
    if list_id is not None:
        list_node = await audio_native.find_node(db, audio_native.LIST, list_id, ctx)
        if list_node is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Channel list not found")
    elif lists:
        # no list named: the first one (the dialog always names one when the job has lists;
        # this keeps an API caller from getting a second "Inputs" list by leaving it out)
        list_node = lists[0]

    nodes = await _channels_of(db, list_node) if list_node is not None else []
    linked = {
        c
        for e in await plot_native.element_nodes(db, job_id, venue_id)
        for c in plot_native.channel_links(e.attributes)
    }
    slots = [_slot(n, linked) for n in nodes]
    profile = None
    mixer_inputs = None
    if list_node is not None:
        row = await console_service._list_row(db, public_id(list_node), ctx)
        profile = console_service.profile_of(row)
        mixer_inputs = row.mixer_inputs
    strips = [
        channel_move.Strip(
            s.id, s.number, stereo=s.native or bool(s.partner), stereo_channel=s.partner
        )
        for s in slots
    ]
    mono = profile.dsp_inputs.mono if profile else None
    plan = channel_allocation.plan_allocation(
        slots,
        [channel_allocation.Want(stereo=w.stereo) for w in wants],
        fixed=channel_move.fixed_numbers(
            strips, mono, profile.dsp_inputs.stereo if profile else None
        ),
        odd_even=(profile.input_pairing if profile else "odd_even") == "odd_even",
        limit=mono or mixer_inputs or None,
    )
    result.beyond = plan.beyond
    for want, assignment in zip(wants, plan.assignments, strict=True):
        result.channels.append(
            Placed(
                name=want.name,
                kind=assignment.kind,
                numbers=assignment.numbers,
                reused=[r is not None for r in assignment.reuse],
            )
        )
    result.list_id = str(public_id(list_node)) if list_node is not None else None
    if dry_run:
        return result

    # The list: a job with no channel list yet gets one for these channels.
    if list_node is None and wants:
        row = await audio_native.create_list(
            db, job_id, {"name": list_name, "position": len(lists)}, venue_id=venue_id
        )
        list_node = await audio_native.find_node(db, audio_native.LIST, row.id, ctx)
        result.list_id = str(public_id(list_node))
        result.created_list = True
        result.changed.append(list_node)

    by_id = {str(public_id(n)): n for n in nodes}
    owned: list[str] = []
    for want, assignment in zip(wants, plan.assignments, strict=True):
        labels = [want.name] if assignment.kind != "pair" else [f"{want.name} L", f"{want.name} R"]
        legs: list[GraphDevice] = []
        for number, reuse, label in zip(assignment.numbers, assignment.reuse, labels, strict=True):
            data = _channel_data(want, label)
            if reuse is not None:
                node = by_id[reuse]
                audio_native.apply_channel(node, data)
            else:
                node = audio_native.channel_node(
                    job_id, list_node, {**data, "channel_number": number}
                )
                db.add(node)
            legs.append(node)
        await db.flush()
        if assignment.kind == "pair" and not (legs[0].attributes or {}).get("is_stereo_linked"):
            # two mono channels (new, or empty ones side by side) become one stereo strip; an empty
            # pair that was already linked stays as it is
            await console_service.link_pair(
                db, ctx, public_id(list_node), public_id(legs[0]), public_id(legs[1])
            )
        owned.extend(str(public_id(n)) for n in legs)
        result.changed.extend(legs)

    if element is not None:
        fields = plot_native.normalize_new({**element, "kind": "plot_element"})
        attributes = dict(fields["attributes"])
        if template:
            # which variant made it, so a duplicate can offer the same one again
            attributes["channel_template"] = template
        fields["attributes"] = plot_native.with_channels(attributes, owned)
        node = GraphDevice(
            **scope.row_scope(ctx),
            **{k: v for k, v in fields.items() if k not in ("job_id", "venue_id")},
        )
        db.add(node)
        await db.flush()
        await plot_native.performer_to_channel(db, job_id, node, venue_id)
        result.element = node
        result.changed.insert(0, node)
    elif existing is not None and owned:
        # The item's channel list is read again under the job lock that the links route
        # (PUT plot-elements/{id}/links) writes it under, and committed before the lock is let go:
        # a reorder or unlink that landed while the channels were being placed is kept, never
        # overwritten by the list as it was when this request began.
        async with job_lock(job_id or venue_id):
            await db.refresh(existing, ["attributes"])
            attributes = dict(existing.attributes or {})
            if template and not attributes.get("channel_template"):
                attributes["channel_template"] = template
            # a new dict, so SQLAlchemy sees the JSON column change
            existing.attributes = plot_native.with_channels(
                attributes, [*plot_native.channel_links(attributes), *owned]
            )
            await db.flush()
            await plot_native.performer_to_channel(db, job_id, existing, venue_id)
            await db.commit()
        result.element = existing
        result.changed.insert(0, existing)
    await db.commit()
    return result
