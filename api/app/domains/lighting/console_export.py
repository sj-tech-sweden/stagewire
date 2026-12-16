"""Export a job's lighting patch for the console: MVR for grandMA3, a workspace for QLC+ 5.

Both read the same rows (``export_rows``): the job's fixtures in list order, with the fixture
type's maker. Stagewire universes are 1-based (Universe 1 is the first), as in MVR's
``Universe.Address`` form.

grandMA3 reads MVR (Patch > Import MVR, or Partial Show Read). Stagewire keeps no GDTF files, so
the archive holds only ``GeneralSceneDescription.xml``: each fixture names its type as
``GDTFSpec`` ("Maker@Type.gdtf") and its mode as ``GDTFMode``, and the console asks for a type
from its library. Fixture IDs are numbered in list order from ``first_id``; nothing in Stagewire
holds a console fixture ID yet.

QLC+ 5 imports neither MVR nor GDTF, nor a fixture list (.qxfl, QLC+ 4 only): it opens a .qxw
workspace. A fixture in a .qxw names Manufacturer, Model and Mode, and QLC+ looks those up in its
library; when it finds none it logs an error that QLC+ 5 does not show and leaves a fixture with
only a channel count. So a fixture is written as the real QLC+ fixture only when maker, model and
mode match the library exactly (case and spacing aside) and the mode has the fixture's channel
count. Everything else becomes QLC+'s Generic dimmer with the right channel count and is listed
in the report, so the user swaps it in QLC+. A near match is never guessed: a wrong fixture
definition patches the wrong channels, which is worse than a generic one the user can see.
The library index (``data/qlcplus_fixtures.json``) is rebuilt by ``scripts/make_qlcplus_index.py``.

QLC+ numbers universes and addresses from 0 in the file (Universe 1 address 1 is ``0``/``0``).
"""

import io
import json
import pathlib
import re
import uuid
import zipfile
from dataclasses import dataclass, field
from functools import lru_cache
from xml.etree import ElementTree

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.graph import fixtures_native
from app.domains.lighting.models import FixtureType

MVR_VERSION = ("1", "6")
PROVIDER = "Stagewire"
PROVIDER_VERSION = "1"
# Fixed so the same fixture gets the same MVR uuid on every export (MVR tracks objects by uuid
# between exports; a re-import then updates fixtures instead of adding copies).
_UUID_NS = uuid.UUID("6f1c3a4e-2b7d-4c55-9a7e-5d0b8e1f2a90")
_INDEX = pathlib.Path(__file__).resolve().parent / "data" / "qlcplus_fixtures.json"
GENERIC = "Generic"


@dataclass
class ExportRow:
    id: str
    label: str
    maker: str
    type_name: str
    mode: str
    footprint: int | None
    universe: int | None
    address: int | None
    location: str
    purpose: str


@dataclass
class ExportResult:
    filename: str
    media_type: str
    content: bytes
    # One line per fixture the user should look at (generic in QLC+, skipped, no mode ...)
    notes: list[dict] = field(default_factory=list)
    matched: int = 0
    total: int = 0


async def export_rows(db: AsyncSession, job_id: uuid.UUID) -> list[ExportRow]:
    fixtures = await fixtures_native.load_fixtures(db, job_id)
    type_ids = {f.fixture_type_id for f in fixtures if f.fixture_type_id}
    makers = (
        {
            t.id: t
            for t in (
                await db.scalars(select(FixtureType).where(FixtureType.id.in_(type_ids)))
            ).all()
        }
        if type_ids
        else {}
    )
    rows = []
    for f in fixtures:
        ftype = makers.get(f.fixture_type_id)
        type_name = f.fixture_type or (ftype.name if ftype else "")
        label = " ".join(p for p in (type_name, f.location or f.purpose) if p) or "Fixture"
        rows.append(
            ExportRow(
                id=str(f.id),
                label=label,
                maker=(ftype.manufacturer if ftype else "") or "",
                type_name=type_name,
                mode=f.channel_mode or "",
                footprint=f.footprint if isinstance(f.footprint, int) and f.footprint > 0 else None,
                universe=f.universe if isinstance(f.universe, int) and f.universe >= 1 else None,
                address=f.dmx_address
                if isinstance(f.dmx_address, int) and 1 <= f.dmx_address <= 512
                else None,
                location=f.location or "",
                purpose=f.purpose or "",
            )
        )
    return rows


def _safe_filename(text: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "", text).strip().replace(" ", "_")
    return cleaned or fallback


# --- MVR (grandMA3) --------------------------------------------------------------------------


def _gdtf_spec(row: ExportRow) -> str:
    """``Maker@Type.gdtf``, as GDTF Share names files; only portable filename characters."""
    maker = re.sub(r"[^A-Za-z0-9_ -]+", "", row.maker).strip() or "Generic"
    name = re.sub(r"[^A-Za-z0-9_ -]+", "", row.type_name).strip() or "Fixture"
    return f"{maker}@{name}.gdtf"


def build_mvr(rows: list[ExportRow], job_name: str, first_id: int = 1) -> ExportResult:
    root = ElementTree.Element(
        "GeneralSceneDescription",
        verMajor=MVR_VERSION[0],
        verMinor=MVR_VERSION[1],
        provider=PROVIDER,
        providerVersion=PROVIDER_VERSION,
    )
    scene = ElementTree.SubElement(root, "Scene")
    aux = ElementTree.SubElement(scene, "AUXData")
    layers = ElementTree.SubElement(scene, "Layers")
    layer = ElementTree.SubElement(
        layers,
        "Layer",
        uuid=str(uuid.uuid5(_UUID_NS, f"layer:{job_name}")).upper(),
        name=job_name or "Lighting",
    )
    children = ElementTree.SubElement(layer, "ChildList")

    positions: dict[str, str] = {}
    notes = []
    for number, row in enumerate(rows, start=first_id):
        fixture = ElementTree.SubElement(
            children,
            "Fixture",
            uuid=str(uuid.uuid5(_UUID_NS, row.id)).upper(),
            name=row.label,
        )
        ElementTree.SubElement(fixture, "GDTFSpec").text = _gdtf_spec(row)
        ElementTree.SubElement(fixture, "GDTFMode").text = row.mode
        if row.location:
            if row.location not in positions:
                positions[row.location] = str(uuid.uuid5(_UUID_NS, f"pos:{row.location}")).upper()
                ElementTree.SubElement(
                    aux, "Position", uuid=positions[row.location], name=row.location
                )
            ElementTree.SubElement(fixture, "Position").text = positions[row.location]
        if row.purpose:
            ElementTree.SubElement(fixture, "Function").text = row.purpose
        ElementTree.SubElement(fixture, "FixtureID").text = str(number)
        ElementTree.SubElement(fixture, "FixtureIDNumeric").text = str(number)
        ElementTree.SubElement(fixture, "UnitNumber").text = str(number)
        if row.universe is not None and row.address is not None:
            addresses = ElementTree.SubElement(fixture, "Addresses")
            ElementTree.SubElement(
                addresses, "Address", attrib={"break": "0"}
            ).text = f"{row.universe}.{row.address}"
        else:
            notes.append({"id": row.id, "label": row.label, "issue": "unpatched"})
        if not row.mode:
            notes.append({"id": row.id, "label": row.label, "issue": "no_mode"})
    if not len(aux):
        scene.remove(aux)

    xml = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("GeneralSceneDescription.xml", xml)
    return ExportResult(
        filename=f"{_safe_filename(job_name, 'lighting')}.mvr",
        media_type="application/octet-stream",
        content=buffer.getvalue(),
        notes=notes,
        matched=len(rows),
        total=len(rows),
    )


# --- QLC+ 5 workspace ------------------------------------------------------------------------


def _key(text: str) -> str:
    return " ".join(text.split()).casefold()


@lru_cache(maxsize=1)
def qlcplus_library() -> dict[tuple[str, str], tuple[str, str, dict[str, int]]]:
    """(maker, model) folded -> (maker, model, modes) as QLC+ spells them."""
    raw = json.loads(_INDEX.read_text(encoding="utf-8"))
    return {
        (_key(maker), _key(model)): (maker, model, modes)
        for maker, models in raw.items()
        for model, modes in models.items()
    }


def qlcplus_match(row: ExportRow) -> tuple[str, str, str] | None:
    """QLC+'s (manufacturer, model, mode) for this fixture, or None unless it is certain.

    Certain means: maker and model equal a library entry, the mode name equals one of its modes
    and that mode has exactly the fixture's channel count. Without a maker on the fixture type,
    the type name must equal "Maker Model" of exactly one entry.
    """
    if not row.mode or row.footprint is None:
        return None
    library = qlcplus_library()
    entry = None
    if row.maker:
        entry = library.get((_key(row.maker), _key(row.type_name)))
    else:
        name = _key(row.type_name)
        hits = [v for (m, mo), v in library.items() if f"{m} {mo}" == name]
        entry = hits[0] if len(hits) == 1 else None
    if entry is None:
        return None
    maker, model, modes = entry
    mode = next((m for m in modes if _key(m) == _key(row.mode)), None)
    if mode is None or modes[mode] != row.footprint:
        return None
    return maker, model, mode


def build_qlcplus(rows: list[ExportRow], job_name: str) -> ExportResult:
    ns = "http://www.qlcplus.org/Workspace"
    root = ElementTree.Element("Workspace", xmlns=ns, CurrentWindow="FIXANDFUNC")
    creator = ElementTree.SubElement(root, "Creator")
    ElementTree.SubElement(creator, "Name").text = "Q Light Controller Plus"
    ElementTree.SubElement(creator, "Version").text = "5.0.0"
    ElementTree.SubElement(creator, "Author").text = PROVIDER
    engine = ElementTree.SubElement(root, "Engine")

    notes = []
    matched = 0
    qlc_id = 0
    for row in rows:
        if row.universe is None or row.address is None:
            notes.append({"id": row.id, "label": row.label, "issue": "unpatched"})
            continue
        match = qlcplus_match(row)
        channels = row.footprint or 1
        if match is None:
            maker, model, mode = GENERIC, GENERIC, GENERIC
            notes.append(
                {
                    "id": row.id,
                    "label": row.label,
                    "issue": "generic" if row.footprint else "generic_no_footprint",
                }
            )
        else:
            maker, model, mode = match
            matched += 1
        if row.address + channels - 1 > 512:
            # QLC+ moves such a fixture to address 1; say so rather than let it happen quietly.
            notes.append({"id": row.id, "label": row.label, "issue": "past_512"})
        fixture = ElementTree.SubElement(engine, "Fixture")
        ElementTree.SubElement(fixture, "Manufacturer").text = maker
        ElementTree.SubElement(fixture, "Model").text = model
        ElementTree.SubElement(fixture, "Mode").text = mode
        ElementTree.SubElement(fixture, "ID").text = str(qlc_id)
        ElementTree.SubElement(fixture, "Name").text = row.label
        ElementTree.SubElement(fixture, "Universe").text = str(row.universe - 1)
        ElementTree.SubElement(fixture, "Address").text = str(row.address - 1)
        ElementTree.SubElement(fixture, "Channels").text = str(channels)
        qlc_id += 1

    ElementTree.indent(root, " ")
    xml = ElementTree.tostring(root, encoding="unicode")
    content = f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE Workspace>\n{xml}\n'
    return ExportResult(
        filename=f"{_safe_filename(job_name, 'lighting')}.qxw",
        media_type="application/xml",
        content=content.encode("utf-8"),
        notes=notes,
        matched=matched,
        total=len(rows),
    )


FORMATS = ("mvr", "qlcplus")


def build(fmt: str, rows: list[ExportRow], job_name: str, first_id: int = 1) -> ExportResult:
    if fmt == "mvr":
        return build_mvr(rows, job_name, first_id)
    return build_qlcplus(rows, job_name)
