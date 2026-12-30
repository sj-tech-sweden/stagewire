import uuid
from types import SimpleNamespace
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.graph import devices_native, fixtures_native
from app.domains.lighting.models import FixtureMode, FixtureType

FIXTURE_DEVICE_TYPE = "fixture"
DMX_CHANNELS_PER_UNIVERSE = 512
# A layout that an editor took away, apart from "never had any" ({}): known_layouts leaves it alone
CLEARED_VISUAL = {"channels": []}
TEXT_KEYS = (
    "fixture_type",
    "channel_mode",
    "location",
    "gel",
    "purpose",
    "notes",
    "power_connector",
)
FIELD_KEYS = {
    "fixture_type_id",
    "fixture_mode_id",
    "rigging_point_id",
    "power_node_id",
    "power_connector",
    "universe",
    "dmx_address",
    "footprint",
    "fixture_type",
    "channel_mode",
    "location",
    "gel",
    "purpose",
    "notes",
}
DEVICE_DEFAULT_KEYS = {
    "fixture_type": "fixture_type",
    "channel_mode": "channel_mode",
    "footprint": "footprint_channels",
    "gel": "default_gel",
}


def _scope(model, job_id, venue_id):
    """A fixture type (and its modes) is owned by exactly one context: a job or a venue.

    Returns the SQLAlchemy filter narrowing rows to that context. Passing both or neither is a
    programming error: a type can never belong to two scopes at once, so the query must be explicit.
    """
    if job_id is not None and venue_id is not None:
        raise ValueError("a fixture type cannot be scoped to both a job and a venue")
    if job_id is not None:
        return model.job_id == job_id
    if venue_id is not None:
        return model.venue_id == venue_id
    raise ValueError("a fixture type requires a job_id or venue_id")


async def list_fixtures(db: AsyncSession, job_id: UUID | None = None, venue_id: UUID | None = None):
    """The fixtures of a job or a venue base rig (graph-backed objects shaped like the old rows)."""
    return await fixtures_native.load_fixtures(db, job_id, venue_id)


async def list_types(
    db: AsyncSession, job_id: UUID | None = None, venue_id: UUID | None = None
) -> list[FixtureType]:
    result = await db.execute(
        select(FixtureType).where(_scope(FixtureType, job_id, venue_id)).order_by(FixtureType.name)
    )
    return list(result.scalars().all())


async def get_type(
    db: AsyncSession,
    job_id: UUID | None = None,
    type_id: UUID | None = None,
    *,
    venue_id: UUID | None = None,
) -> FixtureType | None:
    result = await db.execute(
        select(FixtureType).where(FixtureType.id == type_id, _scope(FixtureType, job_id, venue_id))
    )
    return result.scalars().first()


async def get_mode(
    db: AsyncSession,
    job_id: UUID | None = None,
    mode_id: UUID | None = None,
    *,
    venue_id: UUID | None = None,
) -> FixtureMode | None:
    result = await db.execute(
        select(FixtureMode)
        .join(FixtureType, FixtureMode.fixture_type_id == FixtureType.id)
        .where(FixtureMode.id == mode_id, _scope(FixtureType, job_id, venue_id))
    )
    return result.scalars().first()


async def find_type(
    db: AsyncSession,
    job_id: UUID | None = None,
    name: str | None = None,
    *,
    venue_id: UUID | None = None,
) -> FixtureType | None:
    result = await db.execute(
        select(FixtureType).where(
            _scope(FixtureType, job_id, venue_id),
            func.lower(FixtureType.name) == (name or "").lower(),
        )
    )
    return result.scalars().first()


async def find_or_create_type(
    db: AsyncSession,
    job_id: UUID | None = None,
    name: str | None = None,
    source: str = "manual",
    *,
    venue_id: UUID | None = None,
) -> FixtureType:
    found = await find_type(db, job_id, name, venue_id=venue_id)
    if found is not None:
        return found
    fixture_type = FixtureType(source=source, name=name or "", modes=[])
    if job_id is not None:
        fixture_type.job_id = job_id
    else:
        fixture_type.venue_id = venue_id
    db.add(fixture_type)
    await db.flush()
    return fixture_type


def checked_visual(visual: dict | None) -> dict:
    """A 3D view layout read from a fixture file, as schemas.FixtureVisual keeps it; {} (no layout,
    drawn dark) when it does not pass. Every stored layout is read back through FixtureVisual, so
    one that fails would break the whole fixture library of its job or venue."""
    from pydantic import ValidationError

    from app.domains.lighting.schemas import FixtureVisual

    if not visual:
        return {}
    visual = dict(visual)
    if len(visual.get("cells") or []) > 128:
        # more cells than a layout keeps (a big LED matrix): drawn as one beam instead
        visual.pop("cells")
    try:
        return FixtureVisual.model_validate(visual).model_dump(exclude_none=True)
    except ValidationError:
        return {}


async def ensure_mode(
    db: AsyncSession,
    fixture_type: FixtureType,
    name: str,
    footprint: int | None,
    visual: dict | None = None,
) -> FixtureMode | None:
    """The named mode of a type, created with its footprint when it does not exist yet.

    ``visual`` (the 3D view layout from a GDTF) fills a mode that has none yet; a layout an editor
    already set is never replaced by an import."""
    visual = checked_visual(visual)
    for mode in fixture_type.modes:
        if mode.name.lower() == name.lower():
            if visual and not (mode.visual or {}).get("channels"):
                mode.visual = visual
            return mode
    if footprint is None:
        return None
    mode = FixtureMode(
        fixture_type_id=fixture_type.id,
        name=name,
        footprint=footprint,
        position=len(fixture_type.modes),
        visual=visual or {},
    )
    db.add(mode)
    await db.flush()
    fixture_type.modes.append(mode)
    return mode


async def apply_type(
    db: AsyncSession,
    job_id: UUID | None = None,
    data: dict | None = None,
    *,
    venue_id: UUID | None = None,
) -> dict:
    """Resolve the fixture type and mode. A chosen type/mode sets the text and footprint; text
    from a CSV or MVR row creates the type and mode when they are missing.
    """
    data = data or {}
    type_modes = data.pop("type_modes", None) or {}
    type_visuals = data.pop("type_visuals", None) or {}
    type_model = data.pop("type_model", None)
    fixture_type = None
    if data.get("fixture_type_id"):
        fixture_type = await get_type(db, job_id, data["fixture_type_id"], venue_id=venue_id)
    elif data.get("fixture_mode_id"):
        mode = await get_mode(db, job_id, data["fixture_mode_id"], venue_id=venue_id)
        if mode is not None:
            fixture_type = await get_type(db, job_id, mode.fixture_type_id, venue_id=venue_id)
            data["fixture_type_id"] = fixture_type.id
    elif (data.get("fixture_type") or "").strip():
        fixture_type = await find_or_create_type(
            db,
            job_id,
            data["fixture_type"].strip(),
            "mvr" if type_modes else "manual",
            venue_id=venue_id,
        )
        data["fixture_type_id"] = fixture_type.id
    if fixture_type is None:
        return data
    data["fixture_type"] = fixture_type.name
    for name, footprint in type_modes.items():
        await ensure_mode(db, fixture_type, name, footprint, type_visuals.get(name))
    if type_model and not fixture_type.has_model:
        # an import fills a model the type lacks; it never replaces one (like the layouts)
        await set_model(db, fixture_type, type_model)

    mode = None
    if data.get("fixture_mode_id"):
        mode = await get_mode(db, job_id, data["fixture_mode_id"], venue_id=venue_id)
    elif (data.get("channel_mode") or "").strip():
        mode = await ensure_mode(
            db, fixture_type, data["channel_mode"].strip(), data.get("footprint")
        )
    if mode is not None:
        data["fixture_mode_id"] = mode.id
        data["channel_mode"] = mode.name
        data["footprint"] = mode.footprint
    elif "fixture_type_id" in data and "fixture_mode_id" not in data:
        data["fixture_mode_id"] = None
    return data


async def get_fixture(
    db: AsyncSession, job_id: UUID | None, fixture_id: UUID, venue_id: UUID | None = None
):
    return await fixtures_native.get_fixture(db, job_id, fixture_id, venue_id)


def dmx_flags(fixtures: list) -> dict[UUID, tuple[bool, bool]]:
    """Per fixture: (overlaps another fixture in its universe, runs past channel 512)."""
    flags: dict[UUID, list[bool]] = {f.id: [False, False] for f in fixtures}
    spans: dict[int, list[tuple[int, int, UUID]]] = {}
    for fixture in fixtures:
        if fixture.universe is None or fixture.dmx_address is None:
            continue
        end = fixture.dmx_address + (fixture.footprint or 1) - 1
        if end > DMX_CHANNELS_PER_UNIVERSE:
            flags[fixture.id][1] = True
        spans.setdefault(fixture.universe, []).append((fixture.dmx_address, end, fixture.id))
    for items in spans.values():
        for index, (start, end, first) in enumerate(items):
            for other_start, other_end, second in items[index + 1 :]:
                if start <= other_end and other_start <= end:
                    flags[first][0] = True
                    flags[second][0] = True
    return {key: (value[0], value[1]) for key, value in flags.items()}


async def find_or_create_device(
    db: AsyncSession, job_id: UUID | None, name: str, defaults: dict, venue_id: UUID | None = None
) -> tuple[SimpleNamespace, bool]:
    for device in await devices_native.load_devices(db, job_id, venue_id):
        if (
            device.device_type == FIXTURE_DEVICE_TYPE
            and (device.name or "").lower() == name.lower()
        ):
            return device, False
    device = await devices_native.create_device(
        db,
        job_id,
        {
            "name": name,
            "device_type": FIXTURE_DEVICE_TYPE,
            "fixture_type": defaults.get("fixture_type") or None,
            "channel_mode": defaults.get("channel_mode") or None,
            "footprint_channels": defaults.get("footprint"),
            "default_gel": defaults.get("gel") or None,
        },
        venue_id,
    )
    return device, True


async def apply_device(
    db: AsyncSession, job_id: UUID | None, data: dict, venue_id: UUID | None = None
) -> tuple[dict, bool]:
    """Turn ``device_name`` into ``device_id``; empty profile fields come from the device.

    Returns the cleaned data and whether a new fixture device was created.
    """
    if "device_name" not in data:
        return data, False
    name = (data.pop("device_name") or "").strip()
    if not name:
        data["device_id"] = None
        return data, False
    device, created = await find_or_create_device(db, job_id, name, data, venue_id)
    data["device_id"] = device.id
    for key, attr in DEVICE_DEFAULT_KEYS.items():
        if data.get(key) in (None, "") and getattr(device, attr) not in (None, ""):
            data[key] = getattr(device, attr)
    return data, created


def _clean(data: dict) -> dict:
    cleaned = {k: v for k, v in data.items() if k in FIELD_KEYS or k == "device_id"}
    for key in TEXT_KEYS:
        if key in cleaned and cleaned[key] is None:
            cleaned[key] = ""
    return cleaned


def first_free_address(
    fixtures: list, universe: int, footprint: int, exclude_id: UUID | None = None
) -> int | None:
    """The lowest DMX address where a fixture of this footprint fits in the universe."""
    taken = [False] * (DMX_CHANNELS_PER_UNIVERSE + 1)
    for fixture in fixtures:
        if fixture.id == exclude_id or fixture.universe != universe or fixture.dmx_address is None:
            continue
        last = min(DMX_CHANNELS_PER_UNIVERSE, fixture.dmx_address + (fixture.footprint or 1) - 1)
        for channel in range(fixture.dmx_address, last + 1):
            taken[channel] = True
    width = min(max(footprint, 1), DMX_CHANNELS_PER_UNIVERSE)
    for start in range(1, DMX_CHANNELS_PER_UNIVERSE - width + 2):
        if not any(taken[start : start + width]):
            return start
    return None


async def _device_node_ready(
    db: AsyncSession, job_id: UUID | None, data: dict, venue_id: UUID | None = None
) -> None:
    """A fixture on a device lives on the device's graph node, which the sync makes: sync first
    when the device is new (the sync runs inside the job lock when the caller already holds it)."""
    if data.get("device_id") and job_id is not None:
        from app.domains.graph.backfill import backfill_job

        await db.flush()
        await backfill_job(db, job_id)


async def create_fixture(
    db: AsyncSession, job_id: UUID | None, data: dict, venue_id: UUID | None = None
):
    data = await apply_type(db, job_id, dict(data), venue_id=venue_id)
    data, _ = await apply_device(db, job_id, data, venue_id)
    if data.get("dmx_address") is None:
        universe = data.get("universe") or 1
        data["universe"] = universe
        data["dmx_address"] = first_free_address(
            await list_fixtures(db, job_id, venue_id), universe, data.get("footprint") or 1
        )
    await _device_node_ready(db, job_id, data, venue_id)
    fixture = await fixtures_native.create_fixture(db, job_id, _clean(data), venue_id)
    await db.commit()
    return fixture


async def update_fixture(
    db: AsyncSession, job_id: UUID | None, fixture, data: dict, venue_id: UUID | None = None
):
    data = await apply_type(db, job_id, dict(data), venue_id=venue_id)
    data, _ = await apply_device(db, job_id, data, venue_id)
    cleaned = _clean(data)
    if "device_id" in cleaned and cleaned["device_id"] != fixture.device_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A fixture's device cannot be changed; make a new fixture",
        )
    cleaned.pop("device_id", None)
    updated = await fixtures_native.update_fixture(db, job_id, fixture.id, cleaned, venue_id)
    await db.commit()
    return updated


async def delete_fixture(db: AsyncSession, fixture, venue_id: UUID | None = None) -> None:
    await fixtures_native.delete_fixture(db, fixture.job_id, fixture.id, venue_id)
    await db.commit()


async def import_rows(
    db: AsyncSession,
    job_id: UUID | None = None,
    rows: list[dict] | None = None,
    clear_imported: bool = True,
    *,
    venue_id: UUID | None = None,
) -> tuple[int, int, int]:
    """Insert parsed rows as one import batch. Returns (created, devices created, cleared)."""
    rows = rows or []
    cleared = 0
    if clear_imported and job_id is not None:
        for fixture in await list_fixtures(db, job_id):
            if fixture.import_batch_id is not None:
                await fixtures_native.delete_fixture(db, job_id, fixture.id)
                cleared += 1
    batch = uuid.uuid4()
    devices_created = 0
    for row in rows:
        data = await apply_type(db, job_id, dict(row), venue_id=venue_id)
        data, created = await apply_device(db, job_id, data)
        devices_created += int(created)
        await _device_node_ready(db, job_id, data)
        await fixtures_native.create_fixture(db, job_id, {**_clean(data), "import_batch_id": batch})
    await db.commit()
    return len(rows), devices_created, cleared


async def create_type(
    db: AsyncSession,
    job_id: UUID | None = None,
    data: dict | None = None,
    *,
    venue_id: UUID | None = None,
) -> FixtureType:
    data = data or {}
    fixture_type = FixtureType(source="manual", modes=[], **data)
    if job_id is not None:
        fixture_type.job_id = job_id
    else:
        fixture_type.venue_id = venue_id
    db.add(fixture_type)
    await db.commit()
    await db.refresh(fixture_type)
    return fixture_type


async def update_type(db: AsyncSession, fixture_type: FixtureType, data: dict) -> FixtureType:
    for key, value in data.items():
        setattr(fixture_type, key, value)
    await db.commit()
    await db.refresh(fixture_type)
    return fixture_type


async def delete_type(db: AsyncSession, fixture_type: FixtureType) -> None:
    await db.delete(fixture_type)
    await db.commit()


async def create_mode(db: AsyncSession, fixture_type: FixtureType, data: dict) -> FixtureMode:
    mode = FixtureMode(fixture_type_id=fixture_type.id, position=len(fixture_type.modes), **data)
    db.add(mode)
    await db.commit()
    await db.refresh(mode)
    return mode


async def update_mode(db: AsyncSession, mode: FixtureMode, data: dict) -> tuple[FixtureMode, list]:
    """The mode, and the fixtures' graph nodes that took its new channel count
    (``follow_mode_footprint``). Raises ValueError when an identify or 3D view channel lies past
    the mode's footprint."""
    footprint = data.get("footprint") or mode.footprint
    channels = data.get("identify_channels")
    if channels is None:
        channels = mode.identify_channels or []
    if any(int(c["offset"]) > footprint for c in channels):
        raise ValueError("An identify channel lies past the mode's channel count")
    if "identify_channels" in data and data["identify_channels"] is None:
        data = {**data, "identify_channels": []}
    if "visual" in data:
        data = {**data, "visual": data["visual"] or dict(CLEARED_VISUAL)}
    visual = data.get("visual", mode.visual) or {}
    offsets = [c["offset"] for c in visual.get("channels") or []]
    offsets += [c["offset"] for cell in visual.get("cells") or [] for c in cell]
    if any(int(o) > footprint for o in offsets):
        raise ValueError("A 3D view channel lies past the mode's channel count")
    for key, value in data.items():
        setattr(mode, key, value)
    nodes = await follow_mode_footprint(db, mode)
    await db.commit()
    await db.refresh(mode)
    return mode, nodes


def fit_mode_to_footprint(mode: FixtureMode, footprint: int) -> None:
    """Give a mode another channel count when what it holds is not the editor's to fix by hand
    (an own fixture taken in again with a corrected count). Identify and 3D view channels past the
    new count are dropped: they name channels this fixture no longer has, and identify would
    otherwise send to the next fixture's channels on a real rig."""
    mode.footprint = footprint
    identify = [c for c in mode.identify_channels or [] if int(c["offset"]) <= footprint]
    if identify != list(mode.identify_channels or []):
        mode.identify_channels = identify
    if mode.visual:
        mode.visual = _trim_visual(mode.visual, footprint)


async def follow_mode_footprint(db: AsyncSession, mode: FixtureMode) -> list:
    """Give the fixtures patched with this mode its channel count; the graph nodes that changed.

    A fixture keeps its own copy of the count (``attributes.footprint``, set when the mode was
    chosen), which the overlap and past-512 checks, Ready for show and the console exports read. So
    when a mode's count is corrected, the fixtures on it follow. Their addresses never move: a
    fixture that now overlaps another is shown as a conflict, and the person re-patches it. (A
    ripple patch done by a machine has to be fully right or not done at all.)
    """
    fixture_type = await db.get(FixtureType, mode.fixture_type_id)
    if fixture_type is None:
        return []
    changed = []
    nodes = await fixtures_native.host_nodes(db, fixture_type.job_id, fixture_type.venue_id)
    for node in nodes.values():
        attributes = node.attributes or {}
        if attributes.get("fixture_mode_id") != str(mode.id):
            continue
        if attributes.get("footprint") == mode.footprint:
            continue
        node.attributes = {**attributes, "footprint": mode.footprint}
        changed.append(node)
    return changed


async def delete_mode(db: AsyncSession, mode: FixtureMode) -> None:
    await db.delete(mode)
    await db.commit()


async def import_stockwire_type(
    db: AsyncSession,
    job_id: UUID | None = None,
    product_id: str | None = None,
    values: dict | None = None,
    *,
    venue_id: UUID | None = None,
) -> FixtureType:
    """Create or refresh the type for a Stockwire product, with the product's modes."""
    values = values or {}
    result = await db.execute(
        select(FixtureType).where(
            _scope(FixtureType, job_id, venue_id),
            FixtureType.stockwire_product_id == product_id,
        )
    )
    fixture_type = result.scalars().first()
    if fixture_type is None:
        fixture_type = FixtureType(source="stockwire", stockwire_product_id=product_id, modes=[])
        if job_id is not None:
            fixture_type.job_id = job_id
        else:
            fixture_type.venue_id = venue_id
        db.add(fixture_type)
        await db.flush()
    fixture_type.name = values["name"]
    fixture_type.manufacturer = values["manufacturer"]
    fixture_type.category = values["category"]
    fixture_type.weight_kg = values["weight_kg"]
    fixture_type.power_watts = values["power_watts"]
    for item in values["modes"]:
        mode = next((m for m in fixture_type.modes if m.name == item["name"]), None)
        if mode is None:
            mode = FixtureMode(
                fixture_type_id=fixture_type.id,
                name=item["name"],
                footprint=item["footprint"],
                position=len(fixture_type.modes),
            )
            db.add(mode)
            fixture_type.modes.append(mode)
        else:
            mode.footprint = item["footprint"]
    await db.commit()
    await db.refresh(fixture_type)
    return fixture_type


async def apply_qlcplus(db: AsyncSession, fixture_type: FixtureType, entry: dict) -> FixtureType:
    """Fill a type's 3D layouts from a QLC+ library fixture (qlcplus.find), on an editor's ask."""
    from app.domains.lighting import qlcplus

    modes = {
        name: (library_visual["footprint"], qlcplus.mode_visual(library_visual))
        for name, library_visual in entry["modes"].items()
    }
    return await apply_library(db, fixture_type, entry["manufacturer"], modes)


async def apply_gdtf(db: AsyncSession, fixture_type: FixtureType, parsed: dict) -> FixtureType:
    """Fill a type's 3D layouts from a GDTF file (importers.parse_gdtf), on an editor's ask."""
    modes = {
        name: (footprint, parsed["visuals"].get(name) or {})
        for name, footprint in parsed["modes"].items()
    }
    if parsed.get("model"):
        # the editor picked this GDTF: its body replaces the type's model
        await set_model(db, fixture_type, parsed["model"])
    return await apply_library(db, fixture_type, parsed["manufacturer"], modes)


async def set_model(db: AsyncSession, fixture_type: FixtureType, model: dict) -> None:
    """Store a GDTF's 3D model (gdtf_models.extract_model) as the type's body (not committed)."""
    import io
    import zipfile

    from app.domains.lighting.models import FixtureTypeModel

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, data in model["files"].items():
            bundle.writestr(f"{name}.glb", data)
    files = buffer.getvalue()
    row = await db.scalar(
        select(FixtureTypeModel).where(FixtureTypeModel.fixture_type_id == fixture_type.id)
    )
    if row is None:
        row = FixtureTypeModel(fixture_type_id=fixture_type.id)
        db.add(row)
    row.parts = model["parts"]
    row.files = files
    row.size_bytes = len(files)
    fixture_type.has_model = True
    await db.flush()


async def get_model(db: AsyncSession, fixture_type: FixtureType) -> dict | None:
    """The type's 3D model as the web view reads it: {parts, files: {name: base64 glb}}."""
    import base64
    import io
    import zipfile

    from sqlalchemy.orm import undefer

    from app.domains.lighting.models import FixtureTypeModel

    row = await db.scalar(
        select(FixtureTypeModel)
        .options(undefer(FixtureTypeModel.files))
        .where(FixtureTypeModel.fixture_type_id == fixture_type.id)
    )
    if row is None:
        return None
    with zipfile.ZipFile(io.BytesIO(row.files)) as bundle:
        files = {
            name.removesuffix(".glb"): base64.b64encode(bundle.read(name)).decode()
            for name in bundle.namelist()
        }
    return {"parts": row.parts, "files": files}


async def apply_library(
    db: AsyncSession, fixture_type: FixtureType, manufacturer: str, modes: dict[str, tuple]
) -> FixtureType:
    """Set a type's modes' 3D layouts from a fixture profile: {mode name: (footprint, layout)}.

    Every profile mode lands on the type's mode of the same name (case ignored), created with the
    profile's channel count when the type has none of that name. The layout is replaced: the editor
    picked this profile, so it wins over an earlier layout. A mode the profile does not have is left
    as it is. The maker is filled only when the type has none.
    """
    if not fixture_type.manufacturer and manufacturer:
        fixture_type.manufacturer = manufacturer
    for name, (footprint, profile_visual) in modes.items():
        visual = checked_visual(profile_visual)
        mode = next((m for m in fixture_type.modes if m.name.lower() == name.lower()), None)
        if mode is None:
            mode = await ensure_mode(db, fixture_type, name, footprint)
        if mode.footprint < footprint:
            # the type's own mode is shorter than the profile says: keep its count, drop the rest
            visual = _trim_visual(visual, mode.footprint)
        mode.visual = visual
    await db.commit()
    await db.refresh(fixture_type)
    return fixture_type


def _trim_visual(visual: dict, footprint: int) -> dict:
    visual = dict(visual)
    visual["channels"] = [c for c in visual.get("channels") or [] if c["offset"] <= footprint]
    if visual.get("cells"):
        visual["cells"] = [
            [c for c in cell if c["offset"] <= footprint] for cell in visual["cells"]
        ]
        visual["cells"] = [cell for cell in visual["cells"] if cell]
    if visual.get("ranges"):
        kept = {c["attribute"] for c in visual["channels"]}
        visual["ranges"] = {a: r for a, r in visual["ranges"].items() if a in kept}
    return visual
