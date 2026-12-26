"""Lighting network check: compare what a Link heard on the lighting network with the job's plan.

Flow (Link protocol 34):

1. An editor asks for a check (``POST /jobs/{job_id}/lighting/network-check``). The API sends one
   Link a ``lighting.scan`` with the job's planned universes and a signed ``context``
   (job id, Art-Net numbering) and answers with the request id at once.
2. Link listens for a few seconds (``tools/stagewire-link/.../lighting_net.py``): one ArtPoll for
   the Art-Net nodes, Art-Net DMX on UDP 6454 and sACN on the planned universes' groups. It only
   listens; it never sends DMX.
3. Its ``lighting.scan.result`` comes back on the Link socket (any worker). ``sync/ws.py`` checks
   the signature, so a Link can only answer for a job someone asked it about, and calls ``report``,
   which reads the plan again and publishes ``lighting.network.result`` into the job room. Nothing
   is stored: the check is a snapshot and is simply run again.

Why the signature instead of a pending-request table: the result may reach a different API worker
than the request did, and AGENTS.md section 2 keeps no in-process state. An HMAC over the request
(with the server's JWT secret) is stateless and lets any worker trust the echoed job id.

What the report must never do (Samuel, 2026-12-15: a wrong automation is worse than none): call
something broken that the laptop simply could not hear. Art-Net DMX that a console unicasts to its
nodes never reaches the laptop, so "nothing heard" is reported as ``not_heard`` with that reason,
never as "no data". The numbers Link reports are raw (Art-Net port-address, sACN universe); the
Art-Net mapping is the job's choice (``artnet_base``: 1 means Art-Net 0 is Universe 1, the common
console default; 0 means Art-Net 1 is Universe 1), and the report shows both numbers.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.domains.graph import fixtures_native
from app.domains.graph.models import GraphDevice

DEFAULT_SECONDS = 3.0


class NetworkCheckBody(BaseModel):
    utility_id: uuid.UUID
    seconds: float = Field(default=DEFAULT_SECONDS, ge=1, le=10)
    # 1: Art-Net port-address 0 is Universe 1 (grandMA3, most consoles). 0: Art-Net 1 is Universe 1.
    artnet_base: Literal[0, 1] = 1


class RdmCheckBody(BaseModel):
    utility_id: uuid.UUID
    artnet_base: Literal[0, 1] = 1


class ScanSource(BaseModel):
    ip: str = ""
    name: str = ""
    priority: int | None = None
    fps: float = 0
    preview: bool = False


class ScanUniverse(BaseModel):
    port_address: int | None = None
    universe: int | None = None
    slots: int = Field(default=0, ge=0, le=512)
    active: list[list[int]] = Field(default_factory=list)
    sources: list[ScanSource] = Field(default_factory=list)


class ScanPort(BaseModel):
    index: int
    output: bool = False
    input: bool = False
    out_address: int | None = None
    in_address: int | None = None
    transmitting: bool = False
    sacn_output: bool = False


class ScanNode(BaseModel):
    ip: str
    short_name: str = ""
    long_name: str = ""
    mac: str = ""
    ports: list[ScanPort] = Field(default_factory=list)


class ScanResult(BaseModel):
    """``lighting.scan.result`` as Link sends it (unknown keys ignored)."""

    request_id: str = ""
    job_id: str = ""
    context: dict = Field(default_factory=dict)
    nodes: list[ScanNode] = Field(default_factory=list)
    artnet: list[ScanUniverse] = Field(default_factory=list)
    sacn: list[ScanUniverse] = Field(default_factory=list)
    sacn_sources: list[dict] = Field(default_factory=list)
    listened: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    error: str = ""


def _signature(request_id: str, job_id: str, utility_id: str, artnet_base: int) -> str:
    key = get_settings().jwt_secret_key.encode()
    message = f"lighting.scan|{request_id}|{job_id}|{utility_id}|{artnet_base}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def sign_context(
    request_id: str, job_id: uuid.UUID, utility_id: uuid.UUID, artnet_base: int
) -> dict:
    return {
        "job_id": str(job_id),
        "artnet_base": artnet_base,
        "sig": _signature(request_id, str(job_id), str(utility_id), artnet_base),
    }


def verified_context(
    result: ScanResult | RdmResult, utility_id: str
) -> tuple[uuid.UUID, int] | None:
    """(job id, artnet_base) when the echoed context is one this server signed for this Link."""
    context = result.context or {}
    job_id = str(context.get("job_id") or "")
    base = context.get("artnet_base")
    sig = str(context.get("sig") or "")
    if base not in (0, 1) or not job_id or not sig:
        return None
    expected = _signature(result.request_id, job_id, str(utility_id), base)
    if not hmac.compare_digest(expected, sig):
        return None
    try:
        return uuid.UUID(job_id), int(base)
    except ValueError:
        return None


async def plan(db: AsyncSession, job_id: uuid.UUID) -> dict:
    """The job's universes (nodes, with name and source) and fixtures with a patched address."""
    nodes = (
        await db.scalars(
            select(GraphDevice).where(
                GraphDevice.job_id == job_id, GraphDevice.kind == "dmx_universe"
            )
        )
    ).all()
    source_ids = {
        uuid.UUID(str(n.attributes.get("source_device_id")))
        for n in nodes
        if (n.attributes or {}).get("source_device_id")
    }
    sources = (
        {
            d.id: d.name
            for d in (
                await db.scalars(select(GraphDevice).where(GraphDevice.id.in_(source_ids)))
            ).all()
        }
        if source_ids
        else {}
    )
    universes: dict[int, dict] = {}
    for node in nodes:
        attrs = node.attributes or {}
        number = attrs.get("number")
        if not isinstance(number, int):
            continue
        source_id = attrs.get("source_device_id")
        universes[number] = {
            "number": number,
            "name": attrs.get("name") or "",
            "source": sources.get(uuid.UUID(str(source_id)), "") if source_id else "",
            "source_port": attrs.get("source_port") or "",
        }
    fixtures = []
    for f in await fixtures_native.load_fixtures(db, job_id):
        if not isinstance(f.universe, int) or not isinstance(f.dmx_address, int):
            continue
        footprint = f.footprint if isinstance(f.footprint, int) and f.footprint > 0 else 1
        label = " ".join(p for p in (f.fixture_type, f.location or f.purpose) if p) or "Fixture"
        fixtures.append(
            {
                "id": str(f.id),
                "label": label,
                "universe": f.universe,
                "address": f.dmx_address,
                "footprint": footprint,
            }
        )
        universes.setdefault(
            f.universe, {"number": f.universe, "name": "", "source": "", "source_port": ""}
        )
    return {"universes": universes, "fixtures": fixtures}


def _overlaps(runs: list[list[int]], first: int, last: int) -> bool:
    return any(len(r) == 2 and r[0] <= last and r[1] >= first for r in runs)


def _contention(sources: list[dict]) -> bool:
    """Two senders fight over one universe: two Art-Net senders, or two live sACN senders tied at
    the highest priority (a receiver then merges or flickers between them)."""
    art = [s for s in sources if s["protocol"] == "artnet"]
    acn = [s for s in sources if s["protocol"] == "sacn" and not s["preview"]]
    if len(art) > 1:
        return True
    if len(acn) > 1:
        top = max(s["priority"] or 0 for s in acn)
        return sum(1 for s in acn if (s["priority"] or 0) == top) > 1
    return False


def compare(planned: dict, scan: ScanResult, artnet_base: int) -> dict[str, Any]:
    """The report the Lights tab shows. Pure, so the rules are tested without a Link.

    Universe status, in order of precedence:
    ``conflict`` two sources compete (see ``_contention``) or both Art-Net and sACN carry it;
    ``short``    heard, but fewer slots than the last patched fixture needs;
    ``ok``       heard;
    ``not_heard`` nothing heard here (with ``reason`` saying what was listened to).
    """
    artnet = {u.port_address: u for u in scan.artnet if u.port_address is not None}
    sacn = {u.universe: u for u in scan.sacn if u.universe is not None}
    listened = scan.listened or {}
    joined = set(listened.get("sacn_universes") or [])

    def heard_on(number: int) -> tuple[list[dict], int, list[list[int]], set[str]]:
        sources: list[dict] = []
        slots = 0
        active: list[list[int]] = []
        protocols: set[str] = set()
        for protocol, entry in (
            ("artnet", artnet.get(number - artnet_base)),
            ("sacn", sacn.get(number)),
        ):
            if entry is None:
                continue
            protocols.add(protocol)
            slots = max(slots, entry.slots)
            active += entry.active
            sources += [{"protocol": protocol, **s.model_dump()} for s in entry.sources]
        return sources, slots, active, protocols

    nodes_out: dict[int, list[dict]] = {}
    nodes = []
    for node in scan.nodes:
        ports = []
        for port in node.ports:
            row = port.model_dump()
            row["universe"] = (
                port.out_address + artnet_base if port.out_address is not None else None
            )
            ports.append(row)
            if port.output and port.out_address is not None:
                nodes_out.setdefault(port.out_address + artnet_base, []).append(
                    {
                        "ip": node.ip,
                        "name": node.short_name or node.long_name or node.ip,
                        "port": port.index,
                        "transmitting": port.transmitting,
                    }
                )
        nodes.append({**node.model_dump(), "ports": ports})

    by_universe: dict[int, list[dict]] = {}
    for fixture in planned["fixtures"]:
        by_universe.setdefault(fixture["universe"], []).append(fixture)

    universes = []
    for number in sorted(planned["universes"]):
        info = planned["universes"][number]
        sources, slots, active, protocols = heard_on(number)
        heard = bool(sources)
        fixtures = []
        for f in sorted(by_universe.get(number, []), key=lambda f: f["address"]):
            last = f["address"] + f["footprint"] - 1
            fixtures.append(
                {
                    **f,
                    "last": last,
                    "beyond_slots": heard and last > slots,
                    "levels_seen": heard and _overlaps(active, f["address"], last),
                }
            )
        needed = max((f["last"] for f in fixtures), default=0)
        if heard and (_contention(sources) or len(protocols) > 1):
            state = "conflict"
        elif heard and needed > slots:
            state = "short"
        elif heard:
            state = "ok"
        else:
            state = "not_heard"
        reason = ""
        if not heard:
            parts = []
            if listened.get("artnet"):
                parts.append("no Art-Net broadcast")
            if number in joined:
                parts.append("no sACN")
            reason = ", ".join(parts)
        universes.append(
            {
                **info,
                "artnet_port_address": number - artnet_base if number - artnet_base >= 0 else None,
                "status": state,
                "reason": reason,
                "slots": slots,
                "needed_slots": needed,
                "protocols": sorted(protocols),
                "sources": sources,
                "nodes": nodes_out.get(number, []),
                "fixtures": fixtures,
            }
        )

    unplanned = []
    for address, entry in artnet.items():
        number = address + artnet_base
        if number not in planned["universes"]:
            unplanned.append(
                {
                    "number": number,
                    "protocol": "artnet",
                    "port_address": address,
                    "slots": entry.slots,
                    "sources": [s.model_dump() for s in entry.sources],
                }
            )
    for number, entry in sacn.items():
        if number not in planned["universes"]:
            unplanned.append(
                {
                    "number": number,
                    "protocol": "sacn",
                    "port_address": None,
                    "slots": entry.slots,
                    "sources": [s.model_dump() for s in entry.sources],
                }
            )
    unplanned.sort(key=lambda u: (u["number"], u["protocol"]))

    return {
        "artnet_base": artnet_base,
        "universes": universes,
        "unplanned": unplanned,
        "nodes": nodes,
        "sacn_sources": scan.sacn_sources,
        "listened": listened,
        "warnings": scan.warnings,
        "error": scan.error,
    }


async def report(db: AsyncSession, job_id: uuid.UUID, scan: ScanResult, artnet_base: int) -> dict:
    return compare(await plan(db, job_id), scan, artnet_base)


# --- RDM patch check (Link protocol 35) -------------------------------------------------------
#
# Link reads every RDM device the nodes report on the job's universes (lighting_rdm.py) and this
# compares them with the patch. The rule, again, is never to guess: a device is tied to a fixture
# ONLY when it starts at the fixture's exact universe/address. Everything else is reported as what
# it is ("no RDM device at 1/101", "RDM device at 1/121 is not in the patch"), and the operator
# decides whether that is the same fixture set wrong. A fixture with no RDM answer is a grey hint:
# many fixtures have no RDM, or have it switched off, or sit behind a non-RDM splitter.


class RdmStatusMessage(BaseModel):
    type: str = ""
    id: int = 0
    text: str = ""
    data: list[int] = Field(default_factory=list)


class RdmDevice(BaseModel):
    uid: str
    node_ip: str = ""
    port_address: int
    manufacturer: str = ""
    model: str = ""
    label: str = ""
    address: int | None = None
    footprint: int | None = None
    personality: int | None = None
    personality_count: int | None = None
    personality_name: str = ""
    # Health (protocol 38): None / empty where the device does not report it or Link is older.
    device_hours: int | None = None
    lamp_hours: int | None = None
    lamp_strikes: int | None = None
    lamp_state: str = ""
    status_messages: list[RdmStatusMessage] = Field(default_factory=list)
    error: str = ""


class RdmPort(BaseModel):
    node_ip: str = ""
    port_address: int
    devices: int = 0


class RdmResult(BaseModel):
    """``lighting.rdm.result`` as Link sends it."""

    request_id: str = ""
    job_id: str = ""
    context: dict = Field(default_factory=dict)
    devices: list[RdmDevice] = Field(default_factory=list)
    ports: list[RdmPort] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str = ""


def _device_view(device: RdmDevice, universe: int) -> dict:
    last = (
        device.address + device.footprint - 1
        if device.address is not None and device.footprint
        else device.address
    )
    return {**device.model_dump(), "universe": universe, "last": last}


def compare_rdm(planned: dict, rdm: RdmResult, artnet_base: int) -> dict[str, Any]:
    """Per planned universe: each fixture's RDM state and the devices that match no fixture.

    Fixture status: ``match`` (a device starts at its address with the same footprint),
    ``footprint`` (a device starts there but uses another footprint, so another mode),
    ``duplicate`` (two devices start there), ``missing`` (no RDM device starts there).
    Device status: ``matched``, ``unpatched`` (starts where no fixture starts), ``duplicate``
    (another device starts at the same address), ``overlap`` (matched, but its channels also run
    into another fixture), ``unread`` (it did not answer).
    """
    by_universe: dict[int, list[dict]] = {}
    for device in rdm.devices:
        universe = device.port_address + artnet_base
        by_universe.setdefault(universe, []).append(_device_view(device, universe))
    ports_by_universe: dict[int, list[dict]] = {}
    for port in rdm.ports:
        ports_by_universe.setdefault(port.port_address + artnet_base, []).append(port.model_dump())
    fixtures_by_universe: dict[int, list[dict]] = {}
    for fixture in planned["fixtures"]:
        fixtures_by_universe.setdefault(fixture["universe"], []).append(fixture)

    universes = []
    for number in sorted(set(planned["universes"]) | set(by_universe)):
        devices = by_universe.get(number, [])
        starts: dict[int, list[dict]] = {}
        for device in devices:
            if device["address"] is not None and not device["error"]:
                starts.setdefault(device["address"], []).append(device)
        fixtures = []
        matched: set[str] = set()
        for f in sorted(fixtures_by_universe.get(number, []), key=lambda f: f["address"]):
            last = f["address"] + f["footprint"] - 1
            here = starts.get(f["address"], [])
            row = {**f, "last": last, "device": None, "status": "missing"}
            if len(here) == 1:
                device = here[0]
                matched.add(device["uid"])
                row["device"] = device
                same = device["footprint"] in (None, f["footprint"])
                row["status"] = "match" if same else "footprint"
            elif len(here) > 1:
                row["status"] = "duplicate"
                row["devices"] = here
            fixtures.append(row)

        device_rows = []
        for device in devices:
            if device["error"]:
                state = "unread"
            elif device["address"] is not None and len(starts.get(device["address"], [])) > 1:
                state = "duplicate"
            elif device["uid"] in matched:
                state = "matched"
            else:
                state = "unpatched"
            overlaps = []
            if device["address"] is not None and device["last"] is not None and not device["error"]:
                overlaps = [
                    f["label"]
                    for f in fixtures
                    if f["address"] <= device["last"]
                    and f["last"] >= device["address"]
                    and (f.get("device") or {}).get("uid") != device["uid"]
                ]
            if state == "matched" and overlaps:
                state = "overlap"
            device_rows.append({**device, "status": state, "overlaps": overlaps})
        device_rows.sort(key=lambda d: (d["address"] is None, d["address"] or 0, d["uid"]))

        info = planned["universes"].get(number) or {
            "number": number,
            "name": "",
            "source": "",
            "source_port": "",
        }
        universes.append(
            {
                **info,
                "planned": number in planned["universes"],
                "artnet_port_address": number - artnet_base if number - artnet_base >= 0 else None,
                "ports": ports_by_universe.get(number, []),
                "fixtures": fixtures,
                "devices": device_rows,
            }
        )

    return {
        "artnet_base": artnet_base,
        "universes": universes,
        "warnings": rdm.warnings,
        "error": rdm.error,
    }


async def rdm_report(db: AsyncSession, job_id: uuid.UUID, rdm: RdmResult, artnet_base: int) -> dict:
    return compare_rdm(await plan(db, job_id), rdm, artnet_base)


def planned_port_addresses(planned: dict, artnet_base: int) -> list[int]:
    """The Art-Net port-addresses of the planned universes (what Link asks the nodes about)."""
    return sorted(n - artnet_base for n in planned["universes"] if 0 <= n - artnet_base <= 0x7FFF)


# --- Setting one device's address (protocol 36) ----------------------------------------------
#
# The editor picks an RDM device and the fixture it should be, and confirms. Stagewire sends the
# fixture's own patch address (never a typed number), so the device can only be set to where the
# patch already says a fixture is. The context signs every value the result is trusted for (uid,
# address, fixture), so a reply can't be replayed against another fixture or address.


class RdmSetBody(BaseModel):
    utility_id: uuid.UUID
    uid: str = Field(pattern=r"^[0-9a-fA-F]{4}:[0-9a-fA-F]{8}$")
    # Raw Art-Net port-address the device was reported on (as in the RDM report).
    port_address: int = Field(ge=0, le=0x7FFF)
    fixture_id: uuid.UUID
    artnet_base: int = Field(1, ge=0, le=1)


class RdmSetResult(BaseModel):
    """``lighting.rdm.set.result`` as Link sends it."""

    request_id: str = ""
    job_id: str = ""
    context: dict = Field(default_factory=dict)
    uid: str = ""
    ok: bool = False
    previous: int | None = None
    address: int | None = None
    footprint: int | None = None
    node_ip: str = ""
    error: str = ""


def _set_signature(request_id: str, job_id: str, utility_id: str, values: dict) -> str:
    key = get_settings().jwt_secret_key.encode()
    message = "|".join(
        [
            "lighting.rdm.set",
            request_id,
            job_id,
            utility_id,
            str(values["uid"]).lower(),
            str(values["port_address"]),
            str(values["address"]),
            str(values["fixture_id"]),
            str(values["label"]),
        ]
    ).encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def sign_set_context(
    request_id: str, job_id: uuid.UUID, utility_id: uuid.UUID, values: dict
) -> dict:
    return {
        "job_id": str(job_id),
        **values,
        "sig": _set_signature(request_id, str(job_id), str(utility_id), values),
    }


def verified_set_context(result: RdmSetResult, utility_id: str) -> tuple[uuid.UUID, dict] | None:
    """(job id, signed values) when the echoed context is one this server signed for this Link
    and the reply is about the device it was asked to change."""
    context = result.context or {}
    keys = ("uid", "port_address", "address", "fixture_id", "label")
    if any(k not in context for k in keys) or not context.get("job_id") or not context.get("sig"):
        return None
    values = {k: context[k] for k in keys}
    expected = _set_signature(result.request_id, str(context["job_id"]), str(utility_id), values)
    if not hmac.compare_digest(expected, str(context["sig"])):
        return None
    if result.uid.lower() != str(values["uid"]).lower():
        return None
    try:
        return uuid.UUID(str(context["job_id"])), values
    except ValueError:
        return None


def set_target(planned: dict, body: RdmSetBody) -> dict:
    """The fixture's patch address for the device, or ValueError with a reason for the user.

    The fixture must be on the universe the device was reported on (with the chosen Art-Net
    numbering): a device is only ever moved within its own universe.
    """
    fixture = next((f for f in planned["fixtures"] if f["id"] == str(body.fixture_id)), None)
    if fixture is None:
        raise ValueError("That fixture has no universe and address in the patch")
    if fixture["universe"] - body.artnet_base != body.port_address:
        raise ValueError("That fixture is patched on another universe than the device")
    return {
        "uid": body.uid.lower(),
        "port_address": body.port_address,
        "address": fixture["address"],
        "fixture_id": fixture["id"],
        "label": fixture["label"],
    }


# --- Identify (protocol 37) ------------------------------------------------------------------
#
# An editor taps a fixture with identify on; the job's linked Link flashes that fixture's mode's
# identify channels over sACN at a priority above the console's, repeating the console's frame for
# everything else. Link is the source of truth for whether output is running: every change comes
# back as ``lighting.identify.status``, is cached per job (so a page opened later sees it) and goes
# to the job room. The context signs job, Link, fixture, label and who started it.

IDENTIFY_MAX_MINUTES = 30


class IdentifyBody(BaseModel):
    utility_id: uuid.UUID
    fixture_id: uuid.UUID
    minutes: float = Field(10, gt=0, le=IDENTIFY_MAX_MINUTES)
    artnet_base: int = Field(1, ge=0, le=1)


class IdentifyStopBody(BaseModel):
    utility_id: uuid.UUID


class IdentifyStatus(BaseModel):
    """``lighting.identify.status`` as Link sends it."""

    request_id: str = ""
    job_id: str = ""
    context: dict = Field(default_factory=dict)
    active: bool = False
    universe: int | None = None
    address: int | None = None
    until: float | None = None
    mirrored: str = ""
    error: str = ""
    ended: str = ""


_IDENTIFY_KEYS = ("fixture_id", "label", "by")


def _identify_signature(request_id: str, job_id: str, utility_id: str, values: dict) -> str:
    key = get_settings().jwt_secret_key.encode()
    message = "|".join(
        ["lighting.identify", request_id, job_id, utility_id]
        + [str(values.get(k, "")) for k in _IDENTIFY_KEYS]
    ).encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def sign_identify_context(
    request_id: str, job_id: uuid.UUID, utility_id: uuid.UUID, values: dict
) -> dict:
    values = {k: str(values.get(k, "")) for k in _IDENTIFY_KEYS}
    return {
        "job_id": str(job_id),
        **values,
        "sig": _identify_signature(request_id, str(job_id), str(utility_id), values),
    }


def verified_identify_context(
    status: IdentifyStatus, utility_id: str
) -> tuple[uuid.UUID, dict] | None:
    context = status.context or {}
    if not context.get("job_id") or not context.get("sig"):
        return None
    values = {k: str(context.get(k, "")) for k in _IDENTIFY_KEYS}
    expected = _identify_signature(
        status.request_id, str(context["job_id"]), str(utility_id), values
    )
    if not hmac.compare_digest(expected, str(context["sig"])):
        return None
    try:
        return uuid.UUID(str(context["job_id"])), values
    except ValueError:
        return None


async def identify_target(db: AsyncSession, job_id: uuid.UUID, body: IdentifyBody) -> dict:
    """What Link drives for this fixture, or ValueError with a reason for the user.

    The fixture needs a universe and address and a mode with identify channels; a channel past
    the fixture's own footprint is dropped (it would be another fixture's channel).
    """
    from app.domains.lighting.models import FixtureMode

    fixture = next(
        (f for f in await fixtures_native.load_fixtures(db, job_id) if f.id == body.fixture_id),
        None,
    )
    if fixture is None:
        raise LookupError("Fixture not found")
    if not isinstance(fixture.universe, int) or not isinstance(fixture.dmx_address, int):
        raise ValueError("The fixture has no universe and address in the patch")
    mode = await db.get(FixtureMode, fixture.fixture_mode_id) if fixture.fixture_mode_id else None
    if mode is None:
        raise ValueError("Pick the fixture's type and mode first, so identify knows its channels")
    footprint = fixture.footprint if isinstance(fixture.footprint, int) else mode.footprint
    levels = [
        {"offset": int(c["offset"]), "value": int(c["value"])}
        for c in mode.identify_channels or []
        if 1 <= int(c["offset"]) <= footprint
    ]
    if not levels:
        raise ValueError("Set the identify channel for this mode first")
    port = fixture.universe - body.artnet_base
    label = " ".join(p for p in (fixture.fixture_type, fixture.location or fixture.purpose) if p)
    return {
        "universe": fixture.universe,
        "address": fixture.dmx_address,
        "artnet_port_address": port if 0 <= port <= 0x7FFF else None,
        "levels": levels,
        "label": label or "Fixture",
        "fixture_id": str(fixture.id),
        "mode_id": str(mode.id),
    }


def identify_cache_key(job_id: uuid.UUID | str) -> str:
    return f"stagewire:lighting:identify:{job_id}"


# --- Live DMX monitor (Link protocol 39, #399) ----------------------------------------------------
# Link listens to a few universes while someone has the view open and sends the levels as they
# change (``lighting.monitor.frame``). Frames are not stored: the job room gets them as they come.
# The context is signed for the job and the Link, so a frame can only reach the job room of the job
# that asked that Link; it carries no request id, since one watch is renewed many times.

# A Link before protocol 40 keeps at most 4 universes (the DMX monitor table); from 40 it keeps 16,
# so the 3D view can follow a whole small or medium rig. The router refuses more than a Link keeps
# rather than let it drop the rest without a word.
MONITOR_MAX_UNIVERSES = 16
MONITOR_OLD_MAX_UNIVERSES = 4


class MonitorBody(BaseModel):
    utility_id: uuid.UUID
    universes: list[int] = Field(min_length=1, max_length=MONITOR_MAX_UNIVERSES)
    artnet_base: int = Field(default=1, ge=0, le=1)
    # How long Link keeps listening unless the view renews it; the web renews every 10 s.
    seconds: int = Field(default=30, ge=5, le=60)
    # Updates a second the watcher wants (the 3D view: what its device can draw). Sent on to Link,
    # which honours it from protocol 41 (up to 30) and keeps 10 a second before that.
    rate: int | None = Field(default=None, ge=1, le=30)
    # Which open view this is (a random id per DMX monitor table or 3D view): a stop from one view
    # then leaves alone the universes another view still watches (monitor_watchers_key).
    watcher: str | None = Field(default=None, max_length=64)


class MonitorStopBody(BaseModel):
    utility_id: uuid.UUID
    universes: list[int] = Field(default_factory=list, max_length=MONITOR_MAX_UNIVERSES)
    watcher: str | None = Field(default=None, max_length=64)


def monitor_watchers_key(utility_id: uuid.UUID | str) -> str:
    """Valkey: ``{universe: {watcher: until (epoch s)}}`` for one Link's monitor, so a stop only
    reaches Link for the universes nobody else still watches. Link itself keeps one timer per
    universe, so without this one view's stop would cut every other view off until it renews."""
    return f"stagewire:lighting:monitor:watchers:{utility_id}"


class MonitorSource(BaseModel):
    kind: str = ""
    name: str = ""
    ip: str = ""
    priority: int | None = None


class MonitorFrame(BaseModel):
    """``lighting.monitor.frame`` as Link sends it: the whole universe or the changed channels."""

    job_id: str = ""
    context: dict = Field(default_factory=dict)
    universe: int = Field(ge=1, le=63999)
    sources: list[MonitorSource] = Field(default_factory=list)
    fight: bool = False
    levels: list[int] | None = Field(default=None, max_length=512)
    changes: list[list[int]] | None = Field(default=None, max_length=512)


def _monitor_signature(job_id: str, utility_id: str) -> str:
    key = get_settings().jwt_secret_key.encode()
    message = "|".join(["lighting.monitor", job_id, utility_id]).encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def sign_monitor_context(job_id: uuid.UUID, utility_id: uuid.UUID) -> dict:
    return {"job_id": str(job_id), "sig": _monitor_signature(str(job_id), str(utility_id))}


def verified_monitor_job(frame: MonitorFrame, utility_id: str) -> uuid.UUID | None:
    context = frame.context or {}
    if not context.get("job_id") or not context.get("sig"):
        return None
    expected = _monitor_signature(str(context["job_id"]), str(utility_id))
    if not hmac.compare_digest(expected, str(context["sig"])):
        return None
    try:
        return uuid.UUID(str(context["job_id"]))
    except ValueError:
        return None
