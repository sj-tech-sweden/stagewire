"""Read a fixture patch from a CSV export or an MVR (My Virtual Rig) file.

Both readers return plain dicts shaped like ``FixtureCreate`` plus any rows that could not
be read as error messages. Nothing here touches the database.

CSV: the first line is the header. Headers are matched case-insensitively against the
aliases in ``CSV_HEADERS``; unknown columns are ignored. ``;`` or ``,`` may separate cells.

MVR: ``GeneralSceneDescription.xml`` lists the fixtures. A fixture's channel footprint and
fixture type come from the GDTF file it names (``GDTFSpec``), found in the same archive.
"""

import csv
import io
import os
import re
import shutil
import tempfile
import zipfile
from typing import IO, Any
from xml.etree import ElementTree

from app.domains.lighting import gdtf_extras, gdtf_models
from app.domains.lighting.schemas import MAX_UNIVERSE

CSV_HEADERS = {
    "name": "device_name",
    "device": "device_name",
    "device name": "device_name",
    "fixture name": "device_name",
    "universe": "universe",
    "address": "dmx_address",
    "dmx address": "dmx_address",
    "dmx": "dmx_address",
    "fixture type": "fixture_type",
    "type": "fixture_type",
    "channel mode": "channel_mode",
    "mode": "channel_mode",
    "footprint": "footprint",
    "channels": "footprint",
    "location": "location",
    "location/truss position": "location",
    "location / truss position": "location",
    "truss position": "location",
    "truss": "location",
    "gel": "gel",
    "gel/color": "gel",
    "gel / color": "gel",
    "color": "gel",
    "purpose": "purpose",
    "function": "purpose",
    "notes": "notes",
}
INT_KEYS = {"universe", "dmx_address", "footprint"}
DMX_CHANNELS_PER_UNIVERSE = 512


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _int(value: str) -> int:
    number = int(float(value))
    if number < 1:
        raise ValueError(value)
    return number


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def parse_csv(data: bytes) -> tuple[list[dict], list[str]]:
    try:
        return _parse_csv(data)
    except csv.Error as exc:
        # a cell past the csv module's 128 KB, a NUL byte ...: not a fixture list (was a 500)
        raise ValueError("This file is not a fixture list the import can read") from exc


def _parse_csv(data: bytes) -> tuple[list[dict], list[str]]:
    text = _decode(data)
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = next(reader)
    except StopIteration:
        return [], []
    keys = [CSV_HEADERS.get(re.sub(r"\s+", " ", _text(h)).lower()) for h in header]
    rows: list[dict] = []
    errors: list[str] = []
    for number, cells in enumerate(reader, start=2):
        if not any(_text(c) for c in cells):
            continue
        row: dict[str, Any] = {}
        try:
            for key, cell in zip(keys, cells, strict=False):
                value = _text(cell)
                if key is None or not value:
                    continue
                row[key] = _int(value) if key in INT_KEYS else value
        except ValueError:
            errors.append(f"Line {number}: a number is not valid")
            continue
        if not _in_range(row.get("universe"), MAX_UNIVERSE) or not _in_range(
            row.get("dmx_address"), DMX_CHANNELS_PER_UNIVERSE
        ):
            errors.append(f"Line {number}: the universe or DMX address is out of range")
            continue
        rows.append(row)
    return rows, errors


def _in_range(value, highest: int) -> bool:
    """Not given, or 1 to ``highest``."""
    return value is None or 1 <= value <= highest


def parse_address(text: str) -> tuple[int | None, int | None]:
    """``universe.address`` or an absolute DMX number (1 is universe 1, address 1). None for both
    when it is not an address a universe has."""
    text = _text(text)
    try:
        if "." in text:
            universe, address = (int(part) for part in text.split(".", 1))
        else:
            absolute = int(text)
            if absolute < 1:
                return None, None
            universe = (absolute - 1) // DMX_CHANNELS_PER_UNIVERSE + 1
            address = (absolute - 1) % DMX_CHANNELS_PER_UNIVERSE + 1
    except ValueError:
        return None, None
    if not (_in_range(universe, MAX_UNIVERSE) and _in_range(address, DMX_CHANNELS_PER_UNIVERSE)):
        return None, None
    return universe, address


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _child_text(node: ElementTree.Element, name: str) -> str:
    for child in node:
        if _local(child.tag) == name:
            return _text(child.text)
    return ""


def _translation_m(matrix: str) -> tuple[float, float, float] | None:
    groups = re.findall(r"\{([^}]*)\}", matrix)
    if len(groups) < 4:
        return None
    try:
        x, y, z = (float(v) for v in groups[3].split(",")[:3])
    except ValueError:
        return None
    return x / 1000, y / 1000, z / 1000


# Decompression limits, so a crafted MVR (a "zip bomb") cannot fill the API's memory or disk.
# They are sized for real rigs: a GDTF with detailed 3D models and wheel images is usually a few MB
# to some tens of MB, rarely more than 100 MB, so 1 GiB per GDTF and 4 GiB in all leave a wide
# margin. Only the XML is ever parsed, and those files are small (a scene with thousands of
# fixtures is a few MB). The *upload* size is its own setting, MAX_FIXTURE_IMPORT_BYTES.
MAX_XML_BYTES = 128 * 1024 * 1024
MAX_GDTF_BYTES = 1024 * 1024 * 1024
MAX_TOTAL_GDTF_BYTES = 4 * 1024 * 1024 * 1024
# a nested GDTF is unpacked to a temp file; up to this size it stays in memory
_SPOOL_IN_MEMORY = 32 * 1024 * 1024


def _read_xml(archive: zipfile.ZipFile, member: str) -> bytes:
    """Read an XML member, refusing one whose (declared) size is past MAX_XML_BYTES.

    zipfile never returns more than the size the member declares (it stops there and checks the
    CRC), so checking the declared size bounds what is decompressed.
    """
    if archive.getinfo(member).file_size > MAX_XML_BYTES:
        raise ValueError(f"{os.path.basename(member)} is too large to read")
    return archive.read(member)


# GDTF attribute names (GDTF 1.1, plus the 1.0 ColorRGB_* spellings) -> the 3D view's attributes
# (schemas.VisualAttribute). Only the first channel of each attribute is kept; a pixel fixture's
# repeated colour channels become its cells (gdtf_extras).
GDTF_VISUAL_ATTRIBUTES = {
    "Dimmer": "dimmer",
    "ColorAdd_R": "red",
    "ColorRGB_Red": "red",
    "ColorAdd_G": "green",
    "ColorRGB_Green": "green",
    "ColorAdd_B": "blue",
    "ColorRGB_Blue": "blue",
    "ColorAdd_W": "white",
    "ColorAdd_WW": "white",
    "ColorAdd_CW": "white",
    "ColorAdd_RY": "amber",
    "ColorAdd_A": "amber",
    "ColorAdd_GY": "lime",
    "ColorAdd_UV": "uv",
    "ColorSub_C": "cyan",
    "ColorSub_M": "magenta",
    "ColorSub_Y": "yellow",
    "Pan": "pan",
    "Tilt": "tilt",
    "Zoom": "zoom",
    "CTC": "color_temp",
    "CTO": "color_temp",
}
FINE_OF = {"dimmer": "dimmer_fine", "pan": "pan_fine", "tilt": "tilt_fine"}


def _offsets(channel: ElementTree.Element) -> list[int]:
    """A DMXChannel's slots (``Offset="1,2"`` = 16-bit, coarse first); [] for a virtual one."""
    out = []
    for part in (channel.get("Offset") or "").split(","):
        part = part.strip()
        if part.isdigit() and 1 <= int(part) <= 512:
            out.append(int(part))
    return out


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def gdtf_modes(root: ElementTree.Element) -> tuple[dict[str, int], dict[str, dict]]:
    """Every DMX mode of a GDTF description: name -> footprint, and name -> the 3D view layout
    (schemas.FixtureVisual as a dict; {} when no channel is one the view knows).

    The footprint is the highest slot of the mode's first DMX break (a 16-bit channel takes two
    slots, so counting DMXChannel elements would come out short). Physical ranges are only taken
    when they look real: a GDTF that leaves PhysicalFrom/To at their defaults (0 to 1) says nothing.
    """
    beam = next(
        (
            _float(n.get("BeamAngle"))
            for n in root.iter()
            if _local(n.tag) == "Beam" and _float(n.get("BeamAngle"))
        ),
        None,
    )
    modes: dict[str, int] = {}
    visuals: dict[str, dict] = {}
    for mode in root.iter():
        if _local(mode.tag) != "DMXMode" or not mode.get("Name"):
            continue
        channels = [c for c in mode.iter() if _local(c.tag) == "DMXChannel"]
        breaks = sorted({c.get("DMXBreak", "1") for c in channels if _offsets(c)})
        first = breaks[0] if breaks else "1"
        footprint = max(
            (max(_offsets(c)) for c in channels if _offsets(c) and c.get("DMXBreak", "1") == first),
            default=len(channels),
        )
        if not footprint:
            continue
        modes[mode.get("Name")] = footprint
        found: dict[str, int] = {}
        visual: dict = {}
        for channel in channels:
            offsets = _offsets(channel)
            if not offsets or channel.get("DMXBreak", "1") != first:
                continue
            logical = next((n for n in channel if _local(n.tag) == "LogicalChannel"), None)
            if logical is None:
                continue
            attribute = GDTF_VISUAL_ATTRIBUTES.get(logical.get("Attribute") or "")
            if attribute is None or attribute in found:
                continue
            found[attribute] = offsets[0]
            fine = FINE_OF.get(attribute)
            if fine and len(offsets) > 1:
                found[fine] = offsets[1]
            function = next((n for n in logical if _local(n.tag) == "ChannelFunction"), None)
            if function is None:
                continue
            low = _float(function.get("PhysicalFrom"))
            high = _float(function.get("PhysicalTo"))
            if low is None or high is None:
                continue
            if attribute in ("pan", "tilt") and 10 <= abs(high - low) <= 720:
                visual[f"{attribute}_deg"] = abs(high - low)
            if attribute == "zoom" and min(low, high) >= 0.5 and abs(high - low) >= 1:
                visual["beam_deg"] = min(low, 180.0)
                visual["beam_full_deg"] = min(high, 180.0)
            if attribute == "color_temp" and min(low, high) >= 1000 and max(low, high) <= 20000:
                # GDTF gives a CTC channel's physical range in kelvin
                visual["ctc_from_k"] = round(low)
                visual["ctc_to_k"] = round(high)
        extras = gdtf_extras.mode_extras(
            root,
            [c for c in channels if c.get("DMXBreak", "1") == first],
            lambda c: (_offsets(c) or [None])[0],
        )
        if extras["cells"]:
            # a pixel fixture: the cells' channels are drawn per cell, not as the whole fixture's
            fine_of = {v: k for k, v in FINE_OF.items()}
            found = {
                a: o
                for a, o in found.items()
                if o not in extras["cell_offsets"]
                and not (a in fine_of and found.get(fine_of[a]) in extras["cell_offsets"])
            }
            visual["cells"] = extras["cells"]
        found.update(extras["channels"])
        if extras["ranges"]:
            visual["ranges"] = extras["ranges"]
        if not found and not extras["cells"]:
            visuals[mode.get("Name")] = {}
            continue
        visual["channels"] = [
            {"offset": offset, "attribute": attribute}
            for attribute, offset in sorted(found.items(), key=lambda kv: kv[1])
        ]
        if "beam_deg" not in visual and beam:
            visual["beam_deg"] = min(beam, 180.0)
        visuals[mode.get("Name")] = visual
    return modes, visuals


def parse_gdtf(data: bytes) -> dict:
    """One .gdtf file: {"name", "manufacturer", "modes": {name: footprint}, "visuals": {name:
    layout}, "model": its 3D model (gdtf_models.extract_model) or None}. ValueError when it is
    not a GDTF or its description is too large."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as gdtf:
            description = next((n for n in gdtf.namelist() if n.lower() == "description.xml"), None)
            if description is None:
                raise ValueError("Not a GDTF file (no description.xml)")
            root = ElementTree.fromstring(_read_xml(gdtf, description))
            model = gdtf_models.extract_model(gdtf, root)
    except (zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise ValueError("Not a GDTF file") from exc
    node = next((n for n in root.iter() if _local(n.tag) == "FixtureType"), None)
    if node is None:
        raise ValueError("Not a GDTF file (no FixtureType)")
    modes, visuals = gdtf_modes(root)
    return {
        "name": node.get("LongName") or node.get("Name") or "",
        "manufacturer": node.get("Manufacturer") or "",
        "modes": modes,
        "visuals": visuals,
        "model": model,
    }


class _GdtfLookup:
    """Fixture type name and every DMX mode (name to channel footprint) of a GDTF file,
    read from the MVR archive."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self._archive = archive
        self._members = {os.path.basename(n).lower(): n for n in archive.namelist()}
        self._cache: dict[str, tuple[str | None, dict[str, int]]] = {}
        # spec -> mode name -> the 3D view layout (gdtf_modes), filled as each GDTF is read
        self.visuals: dict[str, dict[str, dict]] = {}
        # spec -> the GDTF's 3D model (gdtf_models.extract_model), or None
        self.models: dict[str, dict | None] = {}
        self._unpacked = 0
        # GDTF files that were skipped for their size: the import reports them
        self.too_large: list[str] = []

    def _member(self, spec: str) -> str | None:
        base = spec.lower()
        return self._members.get(base) or self._members.get(f"{base}.gdtf")

    def lookup(self, spec: str) -> tuple[str | None, dict[str, int]]:
        if spec not in self._cache:
            self._cache[spec] = self._read(spec)
        return self._cache[spec]

    def _read(self, spec: str) -> tuple[str | None, dict[str, int]]:
        member = self._member(spec) if spec else None
        if member is None:
            return None, {}
        size = self._archive.getinfo(member).file_size
        if size > MAX_GDTF_BYTES or self._unpacked + size > MAX_TOTAL_GDTF_BYTES:
            self.too_large.append(os.path.basename(member))
            return None, {}
        self._unpacked += size
        try:
            # Streamed to a spooled temp file rather than read whole: a big GDTF then costs disk
            # for a moment, not RAM. The nested zip needs a seekable file to read its directory.
            with tempfile.SpooledTemporaryFile(max_size=_SPOOL_IN_MEMORY) as spool:
                with self._archive.open(member) as source:
                    shutil.copyfileobj(source, spool, 1024 * 1024)
                spool.seek(0)
                with zipfile.ZipFile(spool) as gdtf:
                    description = next(
                        (n for n in gdtf.namelist() if n.lower() == "description.xml"), None
                    )
                    if description is None:
                        return None, {}
                    root = ElementTree.fromstring(_read_xml(gdtf, description))
                    self.models[spec] = gdtf_models.extract_model(gdtf, root)
        except ValueError:
            self.too_large.append(os.path.basename(member))
            return None, {}
        except (zipfile.BadZipFile, ElementTree.ParseError, KeyError):
            return None, {}
        types = (n for n in root.iter() if _local(n.tag) == "FixtureType" and n.get("Name"))
        fixture_type = next((n.get("Name") for n in types), None)
        modes, visuals = gdtf_modes(root)
        self.visuals[spec] = visuals
        return fixture_type, modes


def parse_mvr(data: bytes | IO[bytes]) -> tuple[list[dict], list[str]]:
    """``data`` is the archive's bytes or a seekable file holding it (the spooled upload)."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data) if isinstance(data, bytes | bytearray) else data)
    except zipfile.BadZipFile as exc:
        raise ValueError("The file is not an MVR archive") from exc
    with archive:
        scene = next(
            (n for n in archive.namelist() if n.lower() == "generalscenedescription.xml"),
            None,
        )
        if scene is None:
            raise ValueError("The MVR archive has no GeneralSceneDescription.xml")
        try:
            root = ElementTree.fromstring(_read_xml(archive, scene))
        except ElementTree.ParseError as exc:
            raise ValueError("GeneralSceneDescription.xml is not valid XML") from exc
        positions = {
            node.get("uuid"): node.get("name")
            for node in root.iter()
            if _local(node.tag) == "Position" and node.get("name")
        }
        gdtf = _GdtfLookup(archive)
        rows = [
            _fixture_row(node, positions, gdtf)
            for node in root.iter()
            if _local(node.tag) == "Fixture"
        ]
    errors = [
        f"{name}: the GDTF file is too large to read, so its fixtures have no mode footprint"
        for name in dict.fromkeys(gdtf.too_large)
    ]
    return rows, errors


def _fixture_row(node: ElementTree.Element, positions: dict[str, str], gdtf: _GdtfLookup) -> dict:
    spec = _child_text(node, "GDTFSpec")
    mode = _child_text(node, "GDTFMode")
    fixture_type, modes = gdtf.lookup(spec) if spec else (None, {})
    visuals = gdtf.visuals.get(spec, {}) if spec else {}
    model = gdtf.models.get(spec) if spec else None
    footprint = modes.get(mode)

    addresses = [
        a for c in node if _local(c.tag) == "Addresses" for a in c if _local(a.tag) == "Address"
    ]
    primary = next((a for a in addresses if a.get("break", "0") == "0"), None)
    if primary is None and addresses:
        primary = addresses[0]
    universe, dmx_address = parse_address(primary.text if primary is not None else "")

    position_ref = _child_text(node, "Position")
    matrix = _child_text(node, "Matrix")
    location = positions.get(position_ref, "")
    if not location and matrix:
        point = _translation_m(matrix)
        if point is not None:
            location = "x {:.2f} y {:.2f} z {:.2f} m".format(*point)

    name = _text(node.get("name")) or _child_text(node, "FixtureID") or spec
    row = {
        "type_modes": modes,
        "type_visuals": {name: v for name, v in visuals.items() if v},
        "type_model": model,
        "device_name": name,
        "universe": universe,
        "dmx_address": dmx_address,
        "fixture_type": fixture_type or spec,
        "channel_mode": mode,
        "footprint": footprint,
        "location": location,
        "purpose": _child_text(node, "Function"),
    }
    return {key: value for key, value in row.items() if value not in (None, "", {})}
