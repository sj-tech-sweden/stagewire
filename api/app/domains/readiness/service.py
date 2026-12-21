"""The "Ready for show" findings of a job (issue #379).

One read-only list of every known problem across sound, lights, video, power, rigging and
bookings, each pointing at the place where it is fixed. Nothing here writes: a wrong automation is
worse than manual work, so a fix always happens by a person, where it always did.

The checks reuse the rules the editors already apply, so the page and the tab never disagree:

- connections and sockets used twice: ``GET /graph/validate`` (``topology.validate_edge`` and
  ``patching.conflict_issues``) - blockers;
- phase load: ``GET /graph/power-load`` with the thresholds the workspace header uses
  (``phaseStatus`` in ``web/src/utils/workspace/core.js``: over the limit = blocker, from 80 % =
  warning, imbalance over 30 % = warning);
- power tree and rigging: ``GET /rigging/summary`` (node over its rating = blocker, from 80 % =
  warning, a load on an unpowered node = blocker, a point over its capacity = blocker, a point
  trimmed into the roof = warning, tree errors = blockers);
- DMX: ``lighting.service.dmx_flags``, the server copy of the Lights tab's ``dmxFlags`` (same
  rule; both are tested) - overlap and past channel 512 are blockers;
- video formats: ``GET /video/validate``; its warnings are warnings (its "info" lines, mixed
  formats a per-input scaler handles, are not problems);
- bookings: a device with a Stockwire product that Stockwire reports as not booked
  (``stockwire_booked is False``, the rule the workspace's "unbooked" count uses), or whose
  request failed. Warnings, as decided in #379, and only while the Stockwire integration is on.
- channels with no input patch and outputs with no destination (new rules, warnings). They only
  look at rows someone has *used*, so an empty row from a mixer import never shows up:
  - a channel counts when it has a name of its own (not an import label such as "Ch 3"), a
    source (mic, device, wireless receiver, Stockwire product) or a plot item; it is patched when
    its chain has a hop or it has a soft patch source (``points`` / ``dsp_source``, the same
    fields ``place_service.is_empty`` reads), or a hand-made cable runs into it. FX returns are
    internal and skipped, and so is the second leg of a linked stereo pair (the pair is patched
    from its first leg).
  - an output counts when it has a name of its own (not the "Aux 3" / "Out 2" / "Main" a mixer
    import gives it) and is not an FX send; it has a destination when it has a soft patch
    endpoint, a chain hop past the console, or any cable from it.

Each finding has a ``key`` (``code:target``) under which a warning can be acknowledged
(``models.ReadinessAck``). The last console check Link ran for the job is reported beside the
findings (``console_check``) but never run from here.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.graph import audio_native, fixtures_native, plot_native
from app.domains.graph.ids import public_id
from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.readiness.models import ReadinessAck
from app.domains.readiness.schemas import (
    ConsoleCheck,
    Finding,
    FindingAck,
    FindingTarget,
    ReadinessRead,
)

# the checks in the order the page lists them (the web translates each name)
CHECKS = (
    "connections",
    "phases",
    "power_tree",
    "rigging",
    "dmx",
    "video_formats",
    "bookings",
    "channel_patch",
    "output_destinations",
)

PHASE_WARN_AT = 0.8
IMBALANCE_WARN_PCT = 30.0

# The names a mixer import gives an output (``consolePlans.js``: "Out 3", "Aux 2", "Group 1",
# "Matrix 4", "Main", "FX Send 2"). An output still named like that was never named by anyone.
OUTPUT_IMPORT_LABEL = re.compile(
    r"^(?:out|output|aux|mix|bus|group|grp|matrix|mtx|main|fx send|fx)(?:\s*\d+)?(?:\s*[lr])?$",
    re.IGNORECASE,
)
# FX returns are fed inside the console, so they have no input socket to patch.
INTERNAL_INPUT_TYPES = {"fxreturn", "fx_return"}

CONSOLE_CHECK_TTL = 30 * 24 * 60 * 60


def _key(job_id: UUID | str) -> str:
    return f"stagewire:readiness:console-check:{job_id}"


def _mode_for(device: GraphDevice | None) -> str:
    """The workspace mode where a device is edited."""
    if device is None:
        return "devices"
    if device.kind in (audio_native.CHANNEL, audio_native.OUTPUT):
        return "lists"
    return {"lighting": "lights", "video": "video", "power": "power"}.get(
        device.domain or "", "devices"
    )


def _finding(
    domain: str,
    severity: str,
    code: str,
    target_id: Any,
    mode: str,
    params: dict | None = None,
    key_extra: str = "",
) -> Finding:
    target = str(target_id) if target_id is not None else None
    return Finding(
        key=":".join(p for p in (code, target or "job", key_extra) if p)[:255],
        domain=domain,
        severity=severity,
        code=code,
        message=f"readiness.finding.{code}",
        params=params or {},
        target=FindingTarget(mode=mode, id=target),
    )


async def _graph_findings(db: AsyncSession, job_id: UUID, by_id: dict) -> list[Finding]:
    from app.domains.graph import router as graph_router

    out = []
    edges = {str(e.id): e for e in await graph_router._all_edges(db, job_id)}
    for index, issue in enumerate(await graph_router.validate_graph(job_id=job_id, db=db)):
        edge = edges.get(issue.edge_id or "")
        device_id = issue.device_id or (str(edge.src_device_id) if edge is not None else None)
        device = by_id.get(device_id or "")
        domain = {"lighting": "lights", "video": "video", "power": "power"}.get(
            (device.domain if device else "") or "", "sound"
        )
        out.append(
            _finding(
                domain,
                "blocker",
                "socket_conflict" if issue.code == "socket_conflict" else "connection",
                device_id,
                _mode_for(device),
                {"detail": issue.message, "name": device.name if device else ""},
                key_extra=f"{issue.edge_id or ''}:{issue.code}:{index}",
            )
        )
    return out


async def _power_findings(db: AsyncSession, job_id: UUID) -> list[Finding]:
    from app.domains.graph import router as graph_router
    from app.domains.rigging import router as rigging_router

    out: list[Finding] = []
    loads = await graph_router.power_load(job_id=job_id, db=db)
    limit = loads.limit_w
    for phase in ("L1", "L2", "L3"):
        watts = getattr(loads, phase)
        if watts > limit:
            out.append(
                _finding(
                    "power", "blocker", "phase_over", None, "power",
                    {"phase": phase, "watts": round(watts), "limit": round(limit)},
                    key_extra=phase,
                )
            )  # fmt: skip
        elif watts > limit * PHASE_WARN_AT:
            out.append(
                _finding(
                    "power", "warning", "phase_high", None, "power",
                    {"phase": phase, "watts": round(watts), "limit": round(limit)},
                    key_extra=phase,
                )
            )  # fmt: skip
    if loads.imbalance_pct > IMBALANCE_WARN_PCT:
        out.append(
            _finding(
                "power", "warning", "phase_imbalance", None, "power",
                {"percent": loads.imbalance_pct},
            )
        )  # fmt: skip

    summary = await rigging_router.rigging_summary(job_id=job_id, venue_id=None, db=db)
    for node in summary["nodes"]:
        params = {"name": node["name"], "percent": node.get("percent")}
        if node["status"] == "over":
            out.append(_finding("power", "blocker", "node_over", node["id"], "power", params))
        elif node["status"] == "warn":
            out.append(_finding("power", "warning", "node_high", node["id"], "power", params))
    for load in summary["loads"]:
        if load["power_node_id"] and load["power_status"] == "unpowered":
            out.append(
                _finding(
                    "power", "blocker", "load_unpowered", load["device_id"] or load["id"],
                    "power", {"name": load["label"]},
                )
            )  # fmt: skip
    for index, error in enumerate(summary["errors"]):
        out.append(
            _finding(
                "power", "blocker", "power_tree_error", None, "power",
                {"detail": str(error)}, key_extra=str(index),
            )
        )  # fmt: skip
    for point in summary["points"]:
        if point.get("over"):
            out.append(
                _finding(
                    "rigging", "blocker", "point_over", point["id"], "power",
                    {
                        "name": point["name"],
                        "kg": point.get("load_kg"),
                        "capacity": point.get("weight_capacity_kg"),
                    },
                )
            )  # fmt: skip
    for roof in summary["roof_points"]:
        out.append(
            _finding(
                "rigging", "warning", "point_headroom", roof["id"], "power",
                {"detail": roof["message"], "name": roof["name"]},
            )
        )  # fmt: skip
    return out


async def _dmx_findings(db: AsyncSession, job_id: UUID) -> list[Finding]:
    from app.domains.lighting import service as lighting_service

    hosts = await fixtures_native.host_nodes(db, job_id, None)
    fixtures = await lighting_service.list_fixtures(db, job_id)
    flags = lighting_service.dmx_flags(fixtures)
    out = []
    for fixture in fixtures:
        overlap, overflow = flags[fixture.id]
        host = hosts.get(fixture.id)
        target = host.id if host is not None else fixture.id
        params = {
            "name": host.name if host is not None else "",
            "universe": fixture.universe,
            "address": fixture.dmx_address,
        }
        if overlap:
            out.append(_finding("lights", "blocker", "dmx_overlap", target, "lights", params))
        if overflow:
            out.append(_finding("lights", "blocker", "dmx_overflow", target, "lights", params))
    return out


async def _video_findings(db: AsyncSession, job_id: UUID) -> list[Finding]:
    from app.domains.video import integration

    validation = await integration.validate_formats(db, job_id)
    out = []
    for issue in validation.issues:
        if issue.severity != "warning":
            continue
        out.append(
            _finding(
                "video",
                "warning",
                "video_format",
                issue.source_device_id,
                "video",
                {"detail": issue.message, "expected": issue.expected, "actual": issue.actual},
                key_extra=f"{issue.target_device_id}:{issue.target_port}",
            )
        )
    return out


async def _booking_findings(db: AsyncSession, nodes: list[GraphDevice]) -> list[Finding]:
    from app.domains.stockwire.config import load_integration_config

    if not (await load_integration_config(db)).get("enabled"):
        return []
    out = []
    for node in nodes:
        if not node.stockwire_product_id:
            continue
        params = {"name": node.name, "product": node.stockwire_product_name or ""}
        if node.stockwire_request_status == "failed":
            out.append(_finding("bookings", "warning", "booking_failed", node.id, "list", params))
        elif node.stockwire_booked is False:
            out.append(_finding("bookings", "warning", "not_booked", node.id, "list", params))
    return out


def _channel_in_use(node: GraphDevice, linked: set[str]) -> bool:
    """Has anyone used this row? (``place_service.is_empty`` without its patch test.)"""
    from app.domains.audio.place_service import IMPORT_LABEL

    a = node.attributes or {}
    label = str(a.get("source_label") or "").strip()
    return bool(
        str(public_id(node)) in linked
        or (label and not IMPORT_LABEL.match(label))
        or a.get("device")
        or a.get("source_device_id")
        or a.get("receiver_id")
        or node.stockwire_product_id
    )


def _sound_findings(nodes: list[GraphDevice], edges: list[ConnectionEdge]) -> list[Finding]:
    linked = {
        str(cid)
        for n in nodes
        if n.kind == "plot_element"
        for cid in ((n.attributes or {}).get(plot_native.CHANNELS) or [])
    }
    lists = {str(public_id(n)): n.name for n in nodes if n.kind == "channel_list"}
    leaving = {str(e.src_device_id) for e in edges}
    # a hand-made cable into a channel (drawn in the inspector or the patch drawer) patches it too;
    # derived chain edges are left out (``patching.Occupancy._cable``): their points are read above
    cabled_in = {
        str(e.dst_device_id)
        for e in edges
        if e.signal == "audio"
        and not (e.attributes or {}).get("legacy_ref")
        and not (e.attributes or {}).get("chain")
    }
    out = []
    for node in nodes:
        a = node.attributes or {}
        list_name = lists.get(str(a.get("list_id")), "")
        if node.kind == audio_native.CHANNEL:
            if str(a.get("input_type") or "").lower() in INTERNAL_INPUT_TYPES:
                continue
            if a.get("stereo_link_role") == "secondary":
                continue
            if not _channel_in_use(node, linked):
                continue
            if a.get("points") or a.get("dsp_source") or str(node.id) in cabled_in:
                continue
            out.append(
                _finding(
                    "sound", "warning", "channel_unpatched", public_id(node), "lists",
                    {
                        "number": a.get("channel_number"),
                        "name": a.get("source_label") or "",
                        "list": list_name,
                    },
                )
            )  # fmt: skip
        elif node.kind == audio_native.OUTPUT:
            name = (node.name or "").strip()
            if not name or OUTPUT_IMPORT_LABEL.match(name) or a.get("role") == "fx_send":
                continue
            if a.get("out_endpoints") or len(a.get("points") or []) > 1:
                continue
            if str(node.id) in leaving:
                continue
            out.append(
                _finding(
                    "sound", "warning", "output_no_destination", public_id(node), "lists",
                    {"name": name, "list": list_name},
                )
            )  # fmt: skip
    return out


async def console_check(job_id: UUID | str) -> ConsoleCheck | None:
    from app.domains.display.live import _realtime

    raw = await _realtime().cache_get(_key(job_id))
    if not raw:
        return None
    try:
        return ConsoleCheck.model_validate(json.loads(raw))
    except ValueError:
        return None


async def store_console_check(utility_id: str, drift: Any) -> None:
    """Keep a summary of a console check Link reported (``sync.drift.result``) for its job.

    Only counts and the time are kept (not the rows: those belong to the dialog that asked), for
    ``CONSOLE_CHECK_TTL``, in Valkey so every API worker sees it. Open readiness pages hear
    ``readiness.console_check`` and show it.
    """
    from app.domains.audio.ws import publish_job_event
    from app.domains.display.live import _realtime

    if not drift.job_id:
        return
    try:
        job_id = UUID(drift.job_id)
    except ValueError:
        return
    check = ConsoleCheck(
        at=datetime.now(UTC),
        utility_id=utility_id,
        list_name=drift.list_name,
        channels=drift.channels,
        differences=len(drift.items),
        unchecked=len(drift.unchecked),
        error=drift.error,
    )
    await _realtime().cache_set(_key(job_id), check.model_dump_json(), CONSOLE_CHECK_TTL)
    await publish_job_event(job_id, "readiness.console_check", check.model_dump(mode="json"))


async def readiness(db: AsyncSession, job_id: UUID) -> ReadinessRead:
    nodes = await audio_native.job_nodes(db, job_id)
    edges = list(
        (await db.scalars(select(ConnectionEdge).where(ConnectionEdge.job_id == job_id))).all()
    )
    by_id = {str(n.id): n for n in nodes}
    findings = [
        *await _graph_findings(db, job_id, by_id),
        *await _power_findings(db, job_id),
        *await _dmx_findings(db, job_id),
        *await _video_findings(db, job_id),
        *await _booking_findings(db, nodes),
        *_sound_findings(nodes, edges),
    ]
    acks = {
        a.key: a
        for a in (await db.scalars(select(ReadinessAck).where(ReadinessAck.job_id == job_id))).all()
    }
    for finding in findings:
        ack = acks.get(finding.key)
        if ack is not None and finding.severity == "warning":
            finding.ack = FindingAck.model_validate(ack)
    order = {"blocker": 0, "warning": 1}
    findings.sort(key=lambda f: (order[f.severity], f.ack is not None))
    return ReadinessRead(
        findings=findings, checks=list(CHECKS), console_check=await console_check(job_id)
    )
