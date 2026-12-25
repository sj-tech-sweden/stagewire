"""The 3D model inside a GDTF file, for the fixture's body in the 3D view.

A GDTF describes the fixture as a tree of geometries (``<Geometries>``): a base, an ``Axis`` for
the yoke that pans, an ``Axis`` for the head that tilts, beams and so on, each with a ``Position``
matrix relative to its parent and an optional ``Model`` (``<Models>``: a size in metres and a mesh
file, ``models/gltf/<File>.glb``). Only glb meshes are kept (3ds is an old format the web view
can't read); a part with no glb is still kept for its position, so its children land right.

GDTF axes (the spec): X right, Y into the screen, Z up, the fixture drawn hanging, front towards
the viewer (-Y); a mesh is scaled to its model's Length (X), Width (Y) and Height (Z). The web view
(utils/gdtfModel.js) turns that into its own axes and size.

Which axis pans and which tilts comes from the DMX channels: a ``Pan`` / ``Tilt`` channel names
the geometry it turns. With none, the first ``Axis`` down the tree pans and the next one tilts.
"""

import re
from xml.etree import ElementTree

MAX_MODEL_BYTES = 4 * 1024 * 1024  # all meshes together; a default-detail GDTF mesh is far smaller
MAX_PARTS = 200
GEOMETRY_TAGS = {
    "Geometry",
    "Axis",
    "FilterBeam",
    "FilterColor",
    "FilterGobo",
    "FilterShaper",
    "Beam",
    "MediaServerLayer",
    "MediaServerCamera",
    "MediaServerMaster",
    "Display",
    "GeometryReference",
    "Laser",
    "WiringObject",
    "Inventory",
    "Structure",
    "Support",
    "Magnet",
}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _matrix(text: str | None) -> list[float]:
    """A GDTF matrix "{a,b,c,d}{...}{...}{...}" as 16 floats, row by row (identity when unset)."""
    rows = re.findall(r"\{([^}]*)\}", text or "")
    try:
        values = [float(v) for row in rows for v in row.split(",")]
    except ValueError:
        values = []
    if len(values) == 12:
        # some writers leave out the last row
        values += [0.0, 0.0, 0.0, 1.0]
    if len(values) != 16:
        return [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
    return values


def _float(value: str | None) -> float:
    try:
        return float(value or 0)
    except ValueError:
        return 0.0


def _axes_from_channels(fixture_type: ElementTree.Element) -> dict[str, str]:
    """Geometry name -> "pan" / "tilt", from the first DMX mode that turns it."""
    out: dict[str, str] = {}
    for channel in fixture_type.iter():
        if _local(channel.tag) != "DMXChannel":
            continue
        geometry = channel.get("Geometry")
        if not geometry:
            continue
        for logical in channel:
            attribute = (
                (logical.get("Attribute") or "") if _local(logical.tag) == "LogicalChannel" else ""
            )
            if attribute in ("Pan", "Tilt") and geometry not in out:
                out[geometry] = attribute.lower()
    return out


def extract_model(gdtf, root: ElementTree.Element) -> dict | None:
    """``{"parts": [...], "files": {name: glb bytes}}`` or None when the GDTF has no glb mesh.

    ``gdtf`` is the open GDTF zip, ``root`` its parsed description.xml. A part is ``{"name",
    "parent" (index or None), "matrix" (16 floats, GDTF's row order), "file" (or None), "size"
    [length, width, height] m, "axis" ("pan" / "tilt" / None)}``; parents come before children.
    """
    fixture_type = next((n for n in root.iter() if _local(n.tag) == "FixtureType"), None)
    if fixture_type is None:
        return None
    models = {
        m.get("Name"): m for m in fixture_type.iter() if _local(m.tag) == "Model" and m.get("Name")
    }
    members = {name.lower(): name for name in gdtf.namelist()}
    geometries = next((n for n in fixture_type if _local(n.tag) == "Geometries"), None)
    if geometries is None:
        return None
    turned = _axes_from_channels(fixture_type)
    parts: list[dict] = []
    files: dict[str, bytes] = {}
    total = 0

    def mesh(model_name: str | None) -> tuple[str | None, list[float]]:
        nonlocal total
        model = models.get(model_name or "")
        if model is None:
            return None, [0.0, 0.0, 0.0]
        size = [_float(model.get(k)) for k in ("Length", "Width", "Height")]
        file = (model.get("File") or "").strip()
        if not file:
            return None, size
        if file in files:
            return file, size
        member = members.get(f"models/gltf/{file}.glb".lower())
        if member is None:
            return None, size
        info = gdtf.getinfo(member)
        if total + info.file_size > MAX_MODEL_BYTES:
            return None, size
        files[file] = gdtf.read(member)
        total += info.file_size
        return file, size

    def walk(node: ElementTree.Element, parent: int | None, axis_depth: int) -> None:
        for child in node:
            tag = _local(child.tag)
            if tag not in GEOMETRY_TAGS or len(parts) >= MAX_PARTS:
                continue
            name = child.get("Name") or ""
            axis = None
            if tag == "Axis":
                axis = turned.get(name) or (
                    "pan" if axis_depth == 0 else "tilt" if axis_depth == 1 else None
                )
            file, size = mesh(child.get("Model"))
            parts.append(
                {
                    "name": name,
                    "parent": parent,
                    "matrix": _matrix(child.get("Position")),
                    "file": file,
                    "size": size,
                    "axis": axis,
                }
            )
            walk(child, len(parts) - 1, axis_depth + (1 if tag == "Axis" else 0))

    # the first top-level geometry is the fixture (a GDTF may list spare ones after it)
    top = next((n for n in geometries if _local(n.tag) in GEOMETRY_TAGS), None)
    if top is None:
        return None
    wrapper = ElementTree.Element("wrapper")
    wrapper.append(top)
    walk(wrapper, None, 0)
    if not files:
        return None
    return {"parts": parts, "files": files}
