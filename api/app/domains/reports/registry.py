from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.models import ProductionJob
from app.domains.graph import audio_native, devices_native
from app.domains.graph.backfill import backfill_job
from app.domains.lighting import service as lighting_service
from app.domains.reports import console_context, graph_context
from app.domains.reports.cable_routing import routed_cable_paths_from_graph
from app.domains.reports.context import JobOrVenue, load_subject
from app.domains.reports.micplan_context import mic_plan_context
from app.domains.reports.models import ReportTemplate
from app.domains.reports.power_context import power_sheet_context
from app.domains.reports.schemas import ReportField, ReportTable, ReportTypeRead

DEFAULT_STAGE_PLOT_OPTIONS = {
    "view": "stage",
    "show_coverage": False,
    "show_camera_coverage": False,
    "show_projector_coverage": False,
    "camera_view_mode": "range",
    "show_cables": False,
    "show_cableways": False,
    "show_power": False,
    "show_rigging": False,
}


@dataclass(frozen=True)
class ReportDefinition:
    domain: str
    report_type: str
    name: str
    description: str
    default_html: str
    fields: tuple[ReportField, ...]
    tables: tuple[ReportTable, ...]
    context_builder: Callable[[AsyncSession, JobOrVenue], Awaitable[dict]]
    has_stage_plot: bool = False
    name_sv: str = ""
    description_sv: str = ""
    default_html_sv: str = ""
    fields_sv: tuple[ReportField, ...] = ()
    tables_sv: tuple[ReportTable, ...] = ()
    requires_patchpoint: bool = False
    # A wide report prints on landscape A4 (unless a letterhead sets its own page size).
    landscape: bool = False
    # Earlier default bodies of this report; a built-in still holding one is upgraded in place.
    previous_default_html: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return f"{self.domain}.{self.report_type}"

    def read(self, locale: str = "en") -> ReportTypeRead:
        is_swedish = locale == "sv"
        return ReportTypeRead(
            key=self.key,
            domain=self.domain,
            report_type=self.report_type,
            name=self.name_sv if is_swedish and self.name_sv else self.name,
            description=self.description_sv
            if is_swedish and self.description_sv
            else self.description,
            fields=list(self.fields_sv if is_swedish and self.fields_sv else self.fields),
            tables=list(self.tables_sv if is_swedish and self.tables_sv else self.tables),
            has_stage_plot=self.has_stage_plot,
            requires_patchpoint=self.requires_patchpoint,
        )


async def _load_job(db: AsyncSession, job_id: UUID) -> ProductionJob:
    result = await db.execute(select(ProductionJob).where(ProductionJob.id == job_id))
    job = result.scalars().first()
    if job is None:
        raise LookupError("Production job not found")
    return job


def _as_context(value: JobOrVenue | UUID) -> JobOrVenue:
    """A context builder accepts either a ``JobOrVenue`` or a bare job id (legacy callers/tests)."""
    return value if isinstance(value, JobOrVenue) else JobOrVenue.job(value)


async def _job_summary_context(db: AsyncSession, context: JobOrVenue | UUID) -> dict:
    return {"job": await load_subject(db, _as_context(context))}


async def _camera_specs(db: AsyncSession, devices: list, plot_elements) -> dict[str, dict]:
    from app.domains.audio.camera_specs import resolve_camera_specs
    from app.domains.audio.router import stockwire_product_fetcher

    devices = {
        str(device.id): {
            "id": str(device.id),
            "device_type": device.device_type,
            "stockwire_product_id": device.stockwire_product_id,
            "sensor_width_mm": device.sensor_width_mm,
            "focal_min_mm": device.focal_min_mm,
            "focal_max_mm": device.focal_max_mm,
            "max_distance_m": device.max_distance_m,
        }
        for device in devices
    }
    elements = [
        {
            "id": str(element.id),
            "linked_device_id": str(element.linked_device_id) if element.linked_device_id else None,
            "linked_lens_device_id": str(element.linked_lens_device_id)
            if element.linked_lens_device_id
            else None,
            "focal_mm": element.focal_mm,
        }
        for element in plot_elements
    ]
    fetch = await stockwire_product_fetcher(db)
    return await resolve_camera_specs(elements, devices, fetch)


REPORT_LEVEL_CELLS_PER_AXIS = 60


async def _speaker_levels(db: AsyncSession, context: JobOrVenue, subject) -> dict | None:
    """The speaker level map for the stage plot's coverage layer, or None without speakers or a
    venue size. Same model as the workspace's layer (``audio/acoustics.py``) and the same stored
    target level and listening height (set on the job, or on the venue for a base rig), on a
    coarse grid (a PDF does not need more)."""
    from app.domains.audio import acoustics_service
    from app.domains.audio.router import job_emitters

    if context.is_job:
        scope = acoustics_service.job_scope(subject)
        emitters = await job_emitters(db, subject)
    else:
        # ``subject`` of a venue is a job-shaped stand-in without the venue's own columns
        # (ceiling, target level, listening height), so the scope reads the real venue row
        from app.domains.venues import service as venue_service

        venue = await venue_service.get_venue(db, context.id)
        if venue is None:
            return None
        scope = acoustics_service.venue_scope(venue)
        emitters = await acoustics_service.venue_emitters(db, context.id, scope)
    if not (scope.width_cm > 0 and scope.height_cm > 0) or not emitters:
        return None
    cell = max(100.0, max(scope.width_cm, scope.height_cm) / REPORT_LEVEL_CELLS_PER_AXIS)
    return await acoustics_service.level_response(scope, emitters, cell)


async def _stage_plot_context(db: AsyncSession, context: JobOrVenue | UUID) -> dict:
    context = _as_context(context)
    # backfill is a job-only mirror/publish step; a venue rig is authored directly, so its
    # chains and patch points are already stored and need no recomputation.
    if context.is_job:
        await backfill_job(db, context.id)
    job = await load_subject(db, context)
    graph_devices, graph_edges, plot_elements = await graph_context.load_graph(db, context)
    audience = [(float(x), float(y)) for x, y in (job.audience_polygon or [])]
    cables = routed_cable_paths_from_graph(
        cable_plan=job.cable_plan,
        devices=graph_devices,
        edges=graph_edges,
        audience=audience,
        stage_offset=(float(job.stage_x_cm or 0), float(job.stage_y_cm or 0)),
    )
    rows = [
        {
            "label": element.label,
            "element_type": element.element_type,
            "x_cm": round(element.position_x, 1),
            "y_cm": round(element.position_y, 1),
            "width_cm": round(element.width_cm, 1),
            "depth_cm": round(element.depth_cm, 1),
            # the old column key, so a saved layout that picked it still fills in
            "height_cm": round(element.depth_cm, 1),
        }
        for element in plot_elements
    ]
    devices = await devices_native.load_devices(db, **context.as_kwargs())
    return {
        "job": job,
        # channel_lists is not referenced by the stage-plot template; jobs use the native loader
        # and venues pass an empty list (the rig's lists are already in graph_devices).
        "channel_lists": await audio_native.load_lists(db, context.id) if context.is_job else [],
        "elements": plot_elements,
        "stage_plot_elements": rows,
        "cables": cables,
        "audience": audience,
        # Camera coverage needs Stockwire enrichment; venues have no Stockwire job, so skip it.
        "cameras": await _camera_specs(db, devices, plot_elements) if context.is_job else {},
        "speaker_levels": await _speaker_levels(db, context, job),
        "devices_by_id": {str(device.id): device for device in devices},
        # the power tree (#382) and the rigging (#383) over the plot: evaluated only when the
        # show_power / show_rigging option is on (render.render_report_pdf, power_layer.attach,
        # rigging_layer.attach), not for every stage plot
        "layer_inputs": (graph_devices, graph_edges, context.as_kwargs()),
    }


async def _fixture_patch_context(db: AsyncSession, context: JobOrVenue | UUID) -> dict:
    context = _as_context(context)
    job = await load_subject(db, context)
    fixtures = await lighting_service.list_fixtures(db, **context.as_kwargs())
    flags = lighting_service.dmx_flags(fixtures)
    names = {
        str(device.id): device.name
        for device in await devices_native.load_devices(db, **context.as_kwargs())
    }
    rows = []
    for fixture in fixtures:
        overlap, overflow = flags[fixture.id]
        checks = [label for label, hit in (("Overlap", overlap), ("> 512", overflow)) if hit]
        rows.append(
            {
                "universe": fixture.universe if fixture.universe is not None else "",
                "dmx_address": fixture.dmx_address if fixture.dmx_address is not None else "",
                "device_name": names.get(str(fixture.device_id), "") if fixture.device_id else "",
                "fixture_type": fixture.fixture_type,
                "channel_mode": fixture.channel_mode,
                "footprint": fixture.footprint if fixture.footprint is not None else "",
                "location": fixture.location,
                "gel": fixture.gel,
                "purpose": fixture.purpose,
                "check": " · ".join(checks),
            }
        )
    return {"job": job, "fixture_patch": rows}


async def _channel_list_context(db: AsyncSession, context: JobOrVenue | UUID) -> dict:
    context = _as_context(context)
    if context.is_job:
        await backfill_job(db, context.id)
    job = await load_subject(db, context)
    devices, edges, _ = await graph_context.load_graph(db, context)
    return {"job": job, "channels": graph_context.channel_rows(devices, edges)}


async def _patch_sheet_context(db: AsyncSession, context: JobOrVenue | UUID) -> dict:
    context = _as_context(context)
    if context.is_job:
        await backfill_job(db, context.id)
    job = await load_subject(db, context)
    devices, edges, _ = await graph_context.load_graph(db, context)
    return {"job": job, "patchpoint_sheets": graph_context.patch_sheets(devices, edges)}


async def _stage_patch_context(db: AsyncSession, context: JobOrVenue | UUID) -> dict:
    context = _as_context(context)
    if context.is_job:
        await backfill_job(db, context.id)
    job = await load_subject(db, context)
    devices, _, _ = await graph_context.load_graph(db, context)
    return {"job": job, "stage_patch": console_context.stage_patch_rows(devices)}


async def _console_dsp_context(db: AsyncSession, context: JobOrVenue | UUID) -> dict:
    context = _as_context(context)
    if context.is_job:
        await backfill_job(db, context.id)
    job = await load_subject(db, context)
    devices, _, _ = await graph_context.load_graph(db, context)
    return {"job": job, **console_context.console_sheet(devices)}


_STAGE_PATCH_COLUMNS = (
    ReportField(key="stagebox_socket", label="Stagebox socket"),
    ReportField(key="channel_number", label="Ch"),
    ReportField(key="source_label", label="Source"),
    ReportField(key="mic_di", label="Mic / DI"),
    ReportField(key="stand", label="Stand"),
    ReportField(key="stage_zone", label="Stage zone"),
    ReportField(key="notes", label="Notes"),
)
_STAGE_PATCH_COLUMNS_SV = (
    ReportField(key="stagebox_socket", label="Stageboxuttag"),
    ReportField(key="channel_number", label="Kanal"),
    ReportField(key="source_label", label="Källa"),
    ReportField(key="mic_di", label="Mikrofon / DI"),
    ReportField(key="stand", label="Stativ"),
    ReportField(key="stage_zone", label="Scenzon"),
    ReportField(key="notes", label="Anteckningar"),
)
_CONSOLE_DSP_COLUMNS = (
    ReportField(key="channel_number", label="Ch"),
    ReportField(key="source_label", label="Label"),
    ReportField(key="source", label="Source"),
    ReportField(key="signal_path", label="Signal path"),
    ReportField(key="input_socket", label="Input socket"),
    ReportField(key="phantom_power", label="48V"),
    ReportField(key="stereo_link", label="Stereo link"),
    ReportField(key="direct_out", label="Direct out"),
    ReportField(key="dca", label="DCA"),
    ReportField(key="fx_sends", label="FX sends"),
    ReportField(key="surface_location", label="Surface"),
    ReportField(key="notes", label="Notes"),
)
_CONSOLE_DSP_COLUMNS_SV = (
    ReportField(key="channel_number", label="Kanal"),
    ReportField(key="source_label", label="Namn"),
    ReportField(key="source", label="Källa"),
    ReportField(key="signal_path", label="Signalväg"),
    ReportField(key="input_socket", label="Ingångsuttag"),
    ReportField(key="phantom_power", label="48V"),
    ReportField(key="stereo_link", label="Stereolänk"),
    ReportField(key="direct_out", label="Direktut"),
    ReportField(key="dca", label="DCA"),
    ReportField(key="fx_sends", label="FX-sändningar"),
    ReportField(key="surface_location", label="Yta"),
    ReportField(key="notes", label="Anteckningar"),
)
_CONSOLE_SETUP_COLUMNS = (
    ReportField(key="item", label="Setting"),
    ReportField(key="value", label="Value"),
)
_CONSOLE_SETUP_COLUMNS_SV = (
    ReportField(key="item", label="Inställning"),
    ReportField(key="value", label="Värde"),
)
_CONSOLE_BUS_COLUMNS = (
    ReportField(key="bus", label="Bus"),
    ReportField(key="mode", label="Mode"),
    ReportField(key="role", label="Role"),
    ReportField(key="slots", label="Pool slots"),
    ReportField(key="outputs", label="Outputs"),
    ReportField(key="surface_location", label="Surface"),
    ReportField(key="notes", label="Notes"),
)
_CONSOLE_BUS_COLUMNS_SV = (
    ReportField(key="bus", label="Buss"),
    ReportField(key="mode", label="Läge"),
    ReportField(key="role", label="Roll"),
    ReportField(key="slots", label="Busspositioner"),
    ReportField(key="outputs", label="Utgångar"),
    ReportField(key="surface_location", label="Yta"),
    ReportField(key="notes", label="Anteckningar"),
)
_CONSOLE_DCA_COLUMNS = (
    ReportField(key="dca", label="DCA"),
    ReportField(key="name", label="Name"),
    ReportField(key="members", label="Members"),
    ReportField(key="surface_location", label="Surface"),
)
_CONSOLE_DCA_COLUMNS_SV = (
    ReportField(key="dca", label="DCA"),
    ReportField(key="name", label="Namn"),
    ReportField(key="members", label="Medlemmar"),
    ReportField(key="surface_location", label="Yta"),
)
_CONSOLE_FX_COLUMNS = (
    ReportField(key="fx", label="FX"),
    ReportField(key="type", label="Type"),
    ReportField(key="return", label="Return"),
    ReportField(key="sent_from", label="Sent from"),
    ReportField(key="surface_location", label="Surface"),
)
_CONSOLE_FX_COLUMNS_SV = (
    ReportField(key="fx", label="FX"),
    ReportField(key="type", label="Typ"),
    ReportField(key="return", label="Retur"),
    ReportField(key="sent_from", label="Skickas från"),
    ReportField(key="surface_location", label="Yta"),
)

_CONSOLE_SHEET_HTML = (
    "<h1>{{job.title}} — Console setup sheet</h1>"
    "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
    "<h2>Console</h2>{{table:console_setup}}"
    "<h2>Inputs and patch</h2>{{table:console_dsp}}"
    "<h2>Buses and outputs</h2>{{table:console_buses}}"
    "<h2>DCAs</h2>{{table:console_dcas}}"
    "<h2>FX</h2>{{table:console_fx}}"
)
_CONSOLE_SHEET_HTML_SV = (
    "<h1>{{job.title}} — Mixerinställningar</h1>"
    "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
    "<h2>Mixer</h2>{{table:console_setup}}"
    "<h2>Ingångar och patch</h2>{{table:console_dsp}}"
    "<h2>Bussar och utgångar</h2>{{table:console_buses}}"
    "<h2>DCA</h2>{{table:console_dcas}}"
    "<h2>FX</h2>{{table:console_fx}}"
)
# What earlier versions shipped as the default body; an untouched built-in with one of these is
# upgraded to the full setup sheet (see ensure_default_templates).
_CONSOLE_SHEET_PREVIOUS = (
    "<h1>{{job.title}} — Console DSP &amp; fader sheet</h1>"
    "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
    "<h2>DSP channels</h2>{{table:console_dsp}}",
    "<h1>{{job.title}} — Mixerblad (DSP &amp; fadrar)</h1>"
    "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
    "<h2>DSP-kanaler</h2>{{table:console_dsp}}",
)

_CHANNEL_COLUMNS = (
    ReportField(key="list_name", label="List"),
    ReportField(key="channel_number", label="Ch"),
    ReportField(key="source_label", label="Source"),
    ReportField(key="input_type", label="Type"),
    ReportField(key="device", label="Device"),
    ReportField(key="input_details", label="Input details"),
    ReportField(key="wireless_details", label="Wireless details"),
    ReportField(key="phantom_power", label="48V"),
    ReportField(key="notes", label="Notes"),
)

_FIXTURE_COLUMNS = (
    ReportField(key="universe", label="Universe"),
    ReportField(key="dmx_address", label="Address"),
    ReportField(key="device_name", label="Device"),
    ReportField(key="fixture_type", label="Fixture type"),
    ReportField(key="channel_mode", label="Mode"),
    ReportField(key="footprint", label="Footprint"),
    ReportField(key="location", label="Location / truss"),
    ReportField(key="gel", label="Gel / colour"),
    ReportField(key="purpose", label="Purpose"),
    ReportField(key="check", label="Check"),
)

_FIXTURE_COLUMNS_SV = (
    ReportField(key="universe", label="Universum"),
    ReportField(key="dmx_address", label="Adress"),
    ReportField(key="device_name", label="Enhet"),
    ReportField(key="fixture_type", label="Armaturtyp"),
    ReportField(key="channel_mode", label="Läge"),
    ReportField(key="footprint", label="Kanaler"),
    ReportField(key="location", label="Plats / truss"),
    ReportField(key="gel", label="Filter / färg"),
    ReportField(key="purpose", label="Användning"),
    ReportField(key="check", label="Kontroll"),
)

_STAGE_COLUMNS = (
    ReportField(key="label", label="Label"),
    ReportField(key="element_type", label="Type"),
    ReportField(key="x_cm", label="X (cm)"),
    ReportField(key="y_cm", label="Y (cm)"),
    ReportField(key="width_cm", label="Width (cm)"),
    ReportField(key="depth_cm", label="Depth (cm)"),
)

_CHANNEL_COLUMNS_SV = (
    ReportField(key="list_name", label="Lista"),
    ReportField(key="channel_number", label="Kanal"),
    ReportField(key="source_label", label="Källa"),
    ReportField(key="input_type", label="Typ"),
    ReportField(key="device", label="Enhet"),
    ReportField(key="input_details", label="Ingångsdetaljer"),
    ReportField(key="wireless_details", label="Trådlös information"),
    ReportField(key="phantom_power", label="48 V"),
    ReportField(key="notes", label="Anteckningar"),
)

_STAGE_COLUMNS_SV = (
    ReportField(key="label", label="Namn"),
    ReportField(key="element_type", label="Typ"),
    ReportField(key="x_cm", label="X (cm)"),
    ReportField(key="y_cm", label="Y (cm)"),
    ReportField(key="width_cm", label="Bredd (cm)"),
    ReportField(key="depth_cm", label="Djup (cm)"),
)

_PATCH_SHEET_COLUMNS = (
    ReportField(key="channel_number", label="Ch / dir."),
    ReportField(key="source_label", label="Signal"),
    ReportField(key="instrument_group", label="Group"),
    ReportField(key="device", label="Microphone / device"),
    ReportField(key="stand_type", label="Stand"),
    ReportField(key="phantom_power", label="48V"),
    ReportField(key="bus_connector", label="Bus"),
    ReportField(key="patch_assignment", label="From → to"),
    ReportField(key="patch_label", label="Patch"),
    ReportField(key="connector", label="Connector"),
    ReportField(key="notes", label="Notes"),
)

_PATCH_SHEET_COLUMNS_SV = (
    ReportField(key="channel_number", label="Kanal / riktning"),
    ReportField(key="source_label", label="Signal"),
    ReportField(key="instrument_group", label="Grupp"),
    ReportField(key="device", label="Mikrofon / enhet"),
    ReportField(key="stand_type", label="Stativ"),
    ReportField(key="phantom_power", label="48 V"),
    ReportField(key="bus_connector", label="Buss"),
    ReportField(key="patch_assignment", label="Från → till"),
    ReportField(key="patch_label", label="Patch"),
    ReportField(key="connector", label="Kontakt"),
    ReportField(key="notes", label="Anteckningar"),
)

_PATCH_WIRELESS_COLUMNS = (
    ReportField(key="channel_number", label="Channel #"),
    ReportField(key="performer_name", label="Actor / presenter"),
    ReportField(key="wireless_pack", label="Bodypack / beltpack"),
    ReportField(key="wireless_frequency_mhz", label="Frequency (MHz)"),
    ReportField(key="wireless_group", label="Group"),
    ReportField(key="wireless_channel", label="Channel"),
)

_PATCH_WIRELESS_COLUMNS_SV = (
    ReportField(key="channel_number", label="Kanal #"),
    ReportField(key="performer_name", label="Artist / presentatör"),
    ReportField(key="wireless_pack", label="Fick- / bältespaket"),
    ReportField(key="wireless_frequency_mhz", label="Frekvens (MHz)"),
    ReportField(key="wireless_group", label="Grupp"),
    ReportField(key="wireless_channel", label="Kanal"),
)

_POWER_TREE_COLUMNS = (
    ReportField(key="name", label="Node"),
    ReportField(key="kind", label="Kind"),
    ReportField(key="fed_from", label="Fed from"),
    ReportField(key="connector", label="Feed connector"),
    ReportField(key="rating_amps", label="Rating (A)"),
    ReportField(key="load_w", label="Load (W)"),
    ReportField(key="peak_amps", label="Peak (A/phase)"),
    ReportField(key="length_m", label="Cable (m)"),
    ReportField(key="status", label="Status"),
)
_POWER_LOAD_COLUMNS = (
    ReportField(key="device", label="Device"),
    ReportField(key="type", label="Type"),
    ReportField(key="inlet", label="Power inlet"),
    ReportField(key="plugged_into", label="Plugged into"),
    ReportField(key="connector", label="Outlet"),
    ReportField(key="power_w", label="Power (W)"),
    ReportField(key="cable", label="Cable"),
    ReportField(key="length_m", label="Length (m)"),
)
_POWER_CORD_COLUMNS = (
    ReportField(key="name", label="Extension cord"),
    ReportField(key="from", label="From"),
    ReportField(key="to", label="To"),
    ReportField(key="connector", label="Connector"),
    ReportField(key="length_m", label="Length (m)"),
    ReportField(key="product", label="Stockwire product"),
)
_POWER_CABLE_COLUMNS = (
    ReportField(key="cable", label="Cable"),
    ReportField(key="count", label="Count"),
)
_POWER_TREE_COLUMNS_SV = (
    ReportField(key="name", label="Nod"),
    ReportField(key="kind", label="Typ"),
    ReportField(key="fed_from", label="Matas från"),
    ReportField(key="connector", label="Matningskontakt"),
    ReportField(key="rating_amps", label="Märkström (A)"),
    ReportField(key="load_w", label="Last (W)"),
    ReportField(key="peak_amps", label="Topp (A/fas)"),
    ReportField(key="length_m", label="Kabel (m)"),
    ReportField(key="status", label="Status"),
)
_POWER_LOAD_COLUMNS_SV = (
    ReportField(key="device", label="Enhet"),
    ReportField(key="type", label="Typ"),
    ReportField(key="inlet", label="Strömintag"),
    ReportField(key="plugged_into", label="Inkopplad i"),
    ReportField(key="connector", label="Uttag"),
    ReportField(key="power_w", label="Effekt (W)"),
    ReportField(key="cable", label="Kabel"),
    ReportField(key="length_m", label="Längd (m)"),
)
_POWER_CORD_COLUMNS_SV = (
    ReportField(key="name", label="Skarvsladd"),
    ReportField(key="from", label="Från"),
    ReportField(key="to", label="Till"),
    ReportField(key="connector", label="Kontakt"),
    ReportField(key="length_m", label="Längd (m)"),
    ReportField(key="product", label="Stockwire-produkt"),
)
_POWER_CABLE_COLUMNS_SV = (
    ReportField(key="cable", label="Kabel"),
    ReportField(key="count", label="Antal"),
)

_MIC_SONG_COLUMNS = (
    ReportField(key="song", label="Song"),
    ReportField(key="person", label="Person"),
    ReportField(key="mic", label="Mic"),
    ReportField(key="channel_number", label="Ch"),
    ReportField(key="wireless_pack", label="Wireless pack"),
    ReportField(key="wireless_frequency", label="Frequency"),
)
_MIC_SONG_COLUMNS_SV = (
    ReportField(key="song", label="Låt"),
    ReportField(key="person", label="Person"),
    ReportField(key="mic", label="Mikrofon"),
    ReportField(key="channel_number", label="Kanal"),
    ReportField(key="wireless_pack", label="Trådlös sändare"),
    ReportField(key="wireless_frequency", label="Frekvens"),
)
# An empty "From" is a person joining an idle mic; an empty "To" is a mic that is left free.
_MIC_CHANGE_COLUMNS = (
    ReportField(key="song", label="Before song"),
    ReportField(key="mic", label="Mic"),
    ReportField(key="channel_number", label="Ch"),
    ReportField(key="from_person", label="From"),
    ReportField(key="to_person", label="To"),
)
_MIC_CHANGE_COLUMNS_SV = (
    ReportField(key="song", label="Före låt"),
    ReportField(key="mic", label="Mikrofon"),
    ReportField(key="channel_number", label="Kanal"),
    ReportField(key="from_person", label="Från"),
    ReportField(key="to_person", label="Till"),
)
_MIC_PATCH_COLUMNS = (
    ReportField(key="channel_number", label="Ch"),
    ReportField(key="source", label="Source"),
    ReportField(key="source_label", label="Label"),
)
_MIC_PATCH_COLUMNS_SV = (
    ReportField(key="channel_number", label="Kanal"),
    ReportField(key="source", label="Källa"),
    ReportField(key="source_label", label="Namn"),
)

# The job summary before customer and location were added (#293); an untouched built-in with one of
# these is upgraded to the current default (see ensure_default_templates).
_JOB_SUMMARY_PREVIOUS = (
    "<h1>{{job.title}}</h1><p><strong>Venue:</strong> {{job.venue_name}}</p>"
    "<p><strong>Event date:</strong> {{job.event_date}}</p>"
    "<h2>Production notes</h2><p>{{job.notes}}</p>",
    "<h1>{{job.title}}</h1><p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
    "<p><strong>Evenemangsdatum:</strong> {{job.event_date}}</p>"
    "<h2>Produktionsanteckningar</h2><p>{{job.notes}}</p>",
)

# The overview matrix: one row per song, then one column per mic that carries someone. Those mic
# columns are added from the data (``mic_matrix__columns``), so only the leading one is listed.
_MIC_MATRIX_COLUMNS = (ReportField(key="song", label="Song / cue"),)
_MIC_MATRIX_COLUMNS_SV = (ReportField(key="song", label="Låt / cue"),)
# One row per shared mic; the first row of each mic type carries the "Handheld · 10 people ·
# 5 mics" header (worded by the renderer, see ``render._localized_cell_value``).
_MIC_POOL_COLUMNS = (
    ReportField(key="mic_type", label="Mic pool"),
    ReportField(key="mic_no", label="Mic"),
    ReportField(key="people", label="Shared by"),
)
_MIC_POOL_COLUMNS_SV = (
    ReportField(key="mic_type", label="Mikpool"),
    ReportField(key="mic_no", label="Mikrofon"),
    ReportField(key="people", label="Delas av"),
)

REPORT_DEFINITIONS = (
    ReportDefinition(
        domain="audio",
        report_type="job-summary",
        name="Production job summary",
        description="Event details, venue, date, and production notes.",
        default_html=(
            "<h1>{{job.title}}</h1><p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<p><strong>Location in venue:</strong> {{job.location_in_venue}}</p>"
            "<p><strong>Customer:</strong> {{job.company_name}}</p>"
            "<p><strong>Event date:</strong> {{job.event_date}}</p>"
            "<h2>Production notes</h2><p>{{job.notes}}</p>"
        ),
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
            ReportField(key="job.location_in_venue", label="Location in venue"),
            ReportField(key="job.company_name", label="Customer"),
            ReportField(key="job.contact_name", label="Customer contact"),
            ReportField(key="job.event_date", label="Event date"),
            ReportField(key="job.notes", label="Job notes"),
        ),
        tables=(),
        context_builder=_job_summary_context,
        previous_default_html=_JOB_SUMMARY_PREVIOUS,
        name_sv="Produktionssammanfattning",
        description_sv="Evenemangsdetaljer, lokal, datum och produktionsanteckningar.",
        default_html_sv=(
            "<h1>{{job.title}}</h1><p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<p><strong>Plats i lokalen:</strong> {{job.location_in_venue}}</p>"
            "<p><strong>Kund:</strong> {{job.company_name}}</p>"
            "<p><strong>Evenemangsdatum:</strong> {{job.event_date}}</p>"
            "<h2>Produktionsanteckningar</h2><p>{{job.notes}}</p>"
        ),
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
            ReportField(key="job.location_in_venue", label="Plats i lokalen"),
            ReportField(key="job.company_name", label="Kund"),
            ReportField(key="job.contact_name", label="Kontaktperson"),
            ReportField(key="job.event_date", label="Evenemangsdatum"),
            ReportField(key="job.notes", label="Jobbanteckningar"),
        ),
    ),
    ReportDefinition(
        domain="audio",
        report_type="channel-list",
        name="Audio channel list",
        description="Inputs and patch details from every channel list in the job.",
        default_html=(
            "<h1>{{job.title}} — Audio channel list</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<p><strong>Event date:</strong> {{job.event_date}}</p>"
            "<h2>Channels</h2>{{table:channels}}"
        ),
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
            ReportField(key="job.event_date", label="Event date"),
        ),
        tables=(
            ReportTable(key="channels", label="Audio channels", columns=list(_CHANNEL_COLUMNS)),
        ),
        context_builder=_channel_list_context,
        name_sv="Ljudkanallista",
        description_sv="Ingångar och patchinformation från jobbets alla kanallistor.",
        default_html_sv=(
            "<h1>{{job.title}} — Ljudkanallista</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<p><strong>Evenemangsdatum:</strong> {{job.event_date}}</p>"
            "<h2>Kanaler</h2>{{table:channels}}"
        ),
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
            ReportField(key="job.event_date", label="Evenemangsdatum"),
        ),
        tables_sv=(
            ReportTable(key="channels", label="Ljudkanaler", columns=list(_CHANNEL_COLUMNS_SV)),
        ),
    ),
    ReportDefinition(
        domain="audio",
        report_type="patch-sheet",
        name="Patch sheet",
        description="Inputs and outputs assigned to a selected device patchpoint.",
        default_html=(
            "<h1>{{job.title}} — {{patchpoint.name}}</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<h2>Patch points</h2>{{table:patchpoint_channels}}"
            "<h2>Wireless assignments</h2>{{table:patchpoint_wireless}}"
        ),
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
            ReportField(key="patchpoint.name", label="Patchpoint"),
            ReportField(key="patchpoint.type", label="Type"),
        ),
        tables=(
            ReportTable(
                key="patchpoint_channels",
                label="Patch points",
                columns=list(_PATCH_SHEET_COLUMNS),
            ),
            ReportTable(
                key="patchpoint_wireless",
                label="Wireless assignments",
                columns=list(_PATCH_WIRELESS_COLUMNS),
            ),
        ),
        context_builder=_patch_sheet_context,
        name_sv="Patchblad",
        description_sv="Ingångar och utgångar för vald enhet/patchpunkt.",
        default_html_sv=(
            "<h1>{{job.title}} — {{patchpoint.name}}</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<h2>Patchpunkter</h2>{{table:patchpoint_channels}}"
            "<h2>Trådlösa tilldelningar</h2>{{table:patchpoint_wireless}}"
        ),
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
            ReportField(key="patchpoint.name", label="Patchpunkt"),
            ReportField(key="patchpoint.type", label="Typ"),
        ),
        tables_sv=(
            ReportTable(
                key="patchpoint_channels",
                label="Patchpunkter",
                columns=list(_PATCH_SHEET_COLUMNS_SV),
            ),
            ReportTable(
                key="patchpoint_wireless",
                label="Trådlösa tilldelningar",
                columns=list(_PATCH_WIRELESS_COLUMNS_SV),
            ),
        ),
        requires_patchpoint=True,
    ),
    ReportDefinition(
        domain="audio",
        report_type="stage-patch-sheet",
        name="Stage patch sheet",
        description="For stage techs: sources sorted by stagebox socket and cable run.",
        default_html=(
            "<h1>{{job.title}} — Stage patch sheet</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<h2>Stagebox patch</h2>{{table:stage_patch}}"
        ),
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
        ),
        tables=(
            ReportTable(
                key="stage_patch", label="Stagebox patch", columns=list(_STAGE_PATCH_COLUMNS)
            ),
        ),
        context_builder=_stage_patch_context,
        name_sv="Scenpatchblad",
        description_sv="För scentekniker: källor sorterade efter stageboxuttag och kabel.",
        default_html_sv=(
            "<h1>{{job.title}} — Scenpatchblad</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<h2>Stageboxpatch</h2>{{table:stage_patch}}"
        ),
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
        ),
        tables_sv=(
            ReportTable(
                key="stage_patch", label="Stageboxpatch", columns=list(_STAGE_PATCH_COLUMNS_SV)
            ),
        ),
    ),
    ReportDefinition(
        domain="audio",
        report_type="console-dsp-sheet",
        name="Console setup sheet",
        description=(
            "Everything to set up the console: inputs with their whole signal path and sockets, "
            "buses and their outputs, DCAs, FX and fader positions."
        ),
        default_html=_CONSOLE_SHEET_HTML,
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
        ),
        tables=(
            ReportTable(key="console_setup", label="Console", columns=list(_CONSOLE_SETUP_COLUMNS)),
            ReportTable(
                key="console_dsp", label="Inputs and patch", columns=list(_CONSOLE_DSP_COLUMNS)
            ),
            ReportTable(
                key="console_buses", label="Buses and outputs", columns=list(_CONSOLE_BUS_COLUMNS)
            ),
            ReportTable(key="console_dcas", label="DCAs", columns=list(_CONSOLE_DCA_COLUMNS)),
            ReportTable(key="console_fx", label="FX", columns=list(_CONSOLE_FX_COLUMNS)),
        ),
        context_builder=_console_dsp_context,
        landscape=True,
        previous_default_html=_CONSOLE_SHEET_PREVIOUS,
        name_sv="Mixerinställningar",
        description_sv=(
            "Allt för att ställa in mixern: ingångar med hela signalvägen och uttag, bussar och "
            "deras utgångar, DCA, FX och fadrarnas placering."
        ),
        default_html_sv=_CONSOLE_SHEET_HTML_SV,
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
        ),
        tables_sv=(
            ReportTable(
                key="console_setup", label="Mixer", columns=list(_CONSOLE_SETUP_COLUMNS_SV)
            ),
            ReportTable(
                key="console_dsp", label="Ingångar och patch", columns=list(_CONSOLE_DSP_COLUMNS_SV)
            ),
            ReportTable(
                key="console_buses",
                label="Bussar och utgångar",
                columns=list(_CONSOLE_BUS_COLUMNS_SV),
            ),
            ReportTable(key="console_dcas", label="DCA", columns=list(_CONSOLE_DCA_COLUMNS_SV)),
            ReportTable(key="console_fx", label="FX", columns=list(_CONSOLE_FX_COLUMNS_SV)),
        ),
    ),
    ReportDefinition(
        domain="audio",
        report_type="stage-plot",
        name="Stage plot",
        description="Scaled stage layout with a printable element schedule.",
        default_html=(
            "<h1>{{job.title}} — Stage plot</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "{{stage_plot}}<h2>Stage elements</h2>{{table:stage_plot_elements}}"
        ),
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
            ReportField(key="job.stage_width_cm", label="Stage width (cm)", kind="number"),
            ReportField(key="job.stage_height_cm", label="Stage depth (cm)", kind="number"),
        ),
        tables=(
            ReportTable(
                key="stage_plot_elements",
                label="Stage elements",
                columns=list(_STAGE_COLUMNS),
            ),
        ),
        context_builder=_stage_plot_context,
        has_stage_plot=True,
        name_sv="Scenritning",
        description_sv="Skalenlig scenlayout med en utskrivbar lista över scenelement.",
        default_html_sv=(
            "<h1>{{job.title}} — Scenritning</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "{{stage_plot}}<h2>Scenelement</h2>{{table:stage_plot_elements}}"
        ),
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
            ReportField(key="job.stage_width_cm", label="Scenbredd (cm)", kind="number"),
            ReportField(key="job.stage_height_cm", label="Scendjup (cm)", kind="number"),
        ),
        tables_sv=(
            ReportTable(
                key="stage_plot_elements",
                label="Scenelement",
                columns=list(_STAGE_COLUMNS_SV),
            ),
        ),
    ),
    ReportDefinition(
        domain="lighting",
        report_type="fixture-patch",
        name="Fixture patch",
        description=(
            "DMX universe and address, fixture type, mode, footprint, location, gel and purpose "
            "for each fixture."
        ),
        default_html=(
            "<h1>{{job.title}} — Fixture patch</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<h2>Fixtures</h2>{{table:fixture_patch}}"
        ),
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
        ),
        tables=(
            ReportTable(
                key="fixture_patch",
                label="Fixtures",
                columns=list(_FIXTURE_COLUMNS),
            ),
        ),
        context_builder=_fixture_patch_context,
        name_sv="Armaturpatch",
        description_sv=(
            "DMX-universum och adress, armaturtyp, läge, kanaler, plats, filter och användning "
            "för varje armatur."
        ),
        default_html_sv=(
            "<h1>{{job.title}} — Armaturpatch</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<h2>Armaturer</h2>{{table:fixture_patch}}"
        ),
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
        ),
        tables_sv=(
            ReportTable(
                key="fixture_patch",
                label="Armaturer",
                columns=list(_FIXTURE_COLUMNS_SV),
            ),
        ),
    ),
    ReportDefinition(
        domain="power",
        report_type="power-sheet",
        name="Power & cables",
        description=(
            "The power tree with its load, every device with its power inlet and the cable it "
            "needs, the extension cords and a count of the power cables to pack."
        ),
        default_html=(
            "<h1>{{job.title}} — Power</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<h2>Power tree</h2>{{table:power_tree}}"
            "<h2>Devices</h2>{{table:power_loads}}"
            "<h2>Extension cords</h2>{{table:power_cords}}"
            "<h2>Cables to pack</h2>{{table:power_cables}}"
        ),
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
        ),
        tables=(
            ReportTable(key="power_tree", label="Power tree", columns=list(_POWER_TREE_COLUMNS)),
            ReportTable(key="power_loads", label="Devices", columns=list(_POWER_LOAD_COLUMNS)),
            ReportTable(
                key="power_cords", label="Extension cords", columns=list(_POWER_CORD_COLUMNS)
            ),
            ReportTable(
                key="power_cables", label="Cables to pack", columns=list(_POWER_CABLE_COLUMNS)
            ),
        ),
        context_builder=power_sheet_context,
        name_sv="Ström och kablar",
        description_sv=(
            "Strömträdet med last, varje enhet med strömintag och kabeln den behöver, "
            "skarvsladdarna och en sammanställning av strömkablar att packa."
        ),
        default_html_sv=(
            "<h1>{{job.title}} — Ström</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<h2>Strömträd</h2>{{table:power_tree}}"
            "<h2>Enheter</h2>{{table:power_loads}}"
            "<h2>Skarvsladdar</h2>{{table:power_cords}}"
            "<h2>Kablar att packa</h2>{{table:power_cables}}"
        ),
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
        ),
        tables_sv=(
            ReportTable(key="power_tree", label="Strömträd", columns=list(_POWER_TREE_COLUMNS_SV)),
            ReportTable(key="power_loads", label="Enheter", columns=list(_POWER_LOAD_COLUMNS_SV)),
            ReportTable(
                key="power_cords", label="Skarvsladdar", columns=list(_POWER_CORD_COLUMNS_SV)
            ),
            ReportTable(
                key="power_cables", label="Kablar att packa", columns=list(_POWER_CABLE_COLUMNS_SV)
            ),
        ),
    ),
    ReportDefinition(
        domain="audio",
        report_type="mic-plan",
        name="Mic plan",
        description=(
            "Who is on which mic in every song, the changeovers between songs and the channel "
            "patch of the mics in use. Built from the accepted mic plan."
        ),
        default_html=(
            "<h1>{{job.title}} — Mic plan</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<h2>Mics per song</h2>{{table:mic_songs}}"
            "<h2>Changeovers</h2>{{table:mic_changes}}"
            "<h2>Channel patch</h2>{{table:mic_patch}}"
        ),
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
        ),
        tables=(
            ReportTable(key="mic_songs", label="Mics per song", columns=list(_MIC_SONG_COLUMNS)),
            ReportTable(key="mic_changes", label="Changeovers", columns=list(_MIC_CHANGE_COLUMNS)),
            ReportTable(key="mic_patch", label="Channel patch", columns=list(_MIC_PATCH_COLUMNS)),
        ),
        context_builder=mic_plan_context,
        landscape=True,
        name_sv="Mikplan",
        description_sv=(
            "Vem som står på vilken mikrofon i varje låt, mikbytena mellan låtarna och "
            "kanalpatchen för de mikrofoner som används. Byggd på den godkända mikplanen."
        ),
        default_html_sv=(
            "<h1>{{job.title}} — Mikplan</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<h2>Mikrofoner per låt</h2>{{table:mic_songs}}"
            "<h2>Mikbyten</h2>{{table:mic_changes}}"
            "<h2>Kanalpatch</h2>{{table:mic_patch}}"
        ),
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
        ),
        tables_sv=(
            ReportTable(
                key="mic_songs", label="Mikrofoner per låt", columns=list(_MIC_SONG_COLUMNS_SV)
            ),
            ReportTable(key="mic_changes", label="Mikbyten", columns=list(_MIC_CHANGE_COLUMNS_SV)),
            ReportTable(key="mic_patch", label="Kanalpatch", columns=list(_MIC_PATCH_COLUMNS_SV)),
        ),
    ),
    ReportDefinition(
        domain="audio",
        report_type="mic-plan-overview",
        name="Mic plan overview",
        description=(
            "The whole mic plan on one landscape page: one row per song with a column per mic, "
            "switches marked, and a summary of which people share which mic. Built from the "
            "accepted mic plan."
        ),
        default_html=(
            "<h1>{{job.title}} — Mic plan overview</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<h2>Mics per song</h2>"
            "<p>» before a name: the mic changes hands or is picked up before the song.</p>"
            "{{table:mic_matrix}}"
            # The pool summary always starts its own page, however long the matrix is.
            "<pagebreak></pagebreak>"
            "<h2>Who uses which mic</h2>{{table:mic_pool}}"
        ),
        fields=(
            ReportField(key="job.title", label="Job title"),
            ReportField(key="job.venue_name", label="Venue"),
        ),
        tables=(
            ReportTable(key="mic_matrix", label="Mics per song", columns=list(_MIC_MATRIX_COLUMNS)),
            ReportTable(
                key="mic_pool", label="Who uses which mic", columns=list(_MIC_POOL_COLUMNS)
            ),
        ),
        context_builder=mic_plan_context,
        landscape=True,
        name_sv="Mikplan – översikt",
        description_sv=(
            "Hela mikplanen på en liggande sida: en rad per låt med en kolumn per mikrofon, "
            "byten markerade och en sammanställning av vilka som delar vilken mikrofon. Byggd "
            "på den godkända mikplanen."
        ),
        default_html_sv=(
            "<h1>{{job.title}} — Mikplan, översikt</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<h2>Mikrofoner per låt</h2>"
            "<p>» före ett namn: mikrofonen byter hand eller hämtas före låten.</p>"
            "{{table:mic_matrix}}"
            "<pagebreak></pagebreak>"
            "<h2>Vem använder vilken mikrofon</h2>{{table:mic_pool}}"
        ),
        # The first version had no page break before the pool summary; upgrade it in place.
        previous_default_html=(
            "<h1>{{job.title}} — Mic plan overview</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<h2>Mics per song</h2>"
            "<p>» before a name: the mic changes hands or is picked up before the song.</p>"
            "{{table:mic_matrix}}"
            "<h2>Who uses which mic</h2>{{table:mic_pool}}",
            "<h1>{{job.title}} — Mikplan, översikt</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<h2>Mikrofoner per låt</h2>"
            "<p>» före ett namn: mikrofonen byter hand eller hämtas före låten.</p>"
            "{{table:mic_matrix}}"
            "<h2>Vem använder vilken mikrofon</h2>{{table:mic_pool}}",
        ),
        fields_sv=(
            ReportField(key="job.title", label="Jobbtitel"),
            ReportField(key="job.venue_name", label="Spelplats"),
        ),
        tables_sv=(
            ReportTable(
                key="mic_matrix", label="Mikrofoner per låt", columns=list(_MIC_MATRIX_COLUMNS_SV)
            ),
            ReportTable(
                key="mic_pool",
                label="Vem använder vilken mikrofon",
                columns=list(_MIC_POOL_COLUMNS_SV),
            ),
        ),
    ),
)

REPORT_DEFINITIONS_BY_KEY = {definition.key: definition for definition in REPORT_DEFINITIONS}


def _default_layout(definition: ReportDefinition, locale: str, body_html: str) -> list[dict]:
    is_swedish = locale == "sv"
    if definition.report_type == "job-summary":
        # Same lines as the job-summary default_html: venue, location in it and customer (#293).
        header = (
            "<h1>{{job.title}}</h1><p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<p><strong>Plats i lokalen:</strong> {{job.location_in_venue}}</p>"
            "<p><strong>Kund:</strong> {{job.company_name}}</p>"
            "<p><strong>Evenemangsdatum:</strong> {{job.event_date}}</p>"
            if is_swedish
            else "<h1>{{job.title}}</h1><p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<p><strong>Location in venue:</strong> {{job.location_in_venue}}</p>"
            "<p><strong>Customer:</strong> {{job.company_name}}</p>"
            "<p><strong>Event date:</strong> {{job.event_date}}</p>"
        )
        notes = (
            "<h2>Produktionsanteckningar</h2><p>{{job.notes}}</p>"
            if is_swedish
            else "<h2>Production notes</h2><p>{{job.notes}}</p>"
        )
        blocks = [
            {"id": "header", "x": 5, "y": 4, "width": 90, "height": 35, "html": header},
            {"id": "notes", "x": 5, "y": 44, "width": 90, "height": 50, "html": notes},
        ]
    elif definition.report_type == "channel-list":
        header = (
            "<h1>{{job.title}} — Ljudkanallista</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            "<p><strong>Evenemangsdatum:</strong> {{job.event_date}}</p>"
            if is_swedish
            else "<h1>{{job.title}} — Audio channel list</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
            "<p><strong>Event date:</strong> {{job.event_date}}</p>"
        )
        blocks = [
            {"id": "header", "x": 5, "y": 4, "width": 90, "height": 23, "html": header},
            {
                "id": "channels",
                "x": 5,
                "y": 30,
                "width": 90,
                "height": 66,
                "html": "<h2>Kanaler</h2>{{table:channels}}"
                if is_swedish
                else "<h2>Channels</h2>{{table:channels}}",
            },
        ]
    elif definition.report_type == "stage-plot":
        header = (
            "<h1>{{job.title}} — Scenritning</h1>"
            "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
            if is_swedish
            else "<h1>{{job.title}} — Stage plot</h1>"
            "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
        )
        blocks = [
            {"id": "header", "page": 0, "x": 5, "y": 1, "width": 90, "height": 10, "html": header},
            {
                "id": "stage-plot",
                "x": 5,
                "y": 12,
                "width": 90,
                "height": 86,
                "html": "{{stage_plot}}",
                "stage_plot_scale": "fit",
            },
            {
                "id": "stage-elements",
                "x": 5,
                "page": 1,
                "y": 5,
                "width": 90,
                "height": 90,
                "html": "<h2>Scenelement</h2>{{table:stage_plot_elements}}"
                if is_swedish
                else "<h2>Stage elements</h2>{{table:stage_plot_elements}}",
            },
        ]
    else:
        blocks = [{"id": "body", "x": 5, "y": 5, "width": 90, "height": 90, "html": body_html}]
    for block in blocks:
        block.setdefault("stage_plot_scale", "fit")
    return blocks


def _validate_swedish_definition(definition: ReportDefinition) -> None:
    if (
        not definition.name_sv
        or not definition.description_sv
        or not definition.default_html_sv
        or {field.key for field in definition.fields_sv}
        != {field.key for field in definition.fields}
        or {table.key for table in definition.tables_sv}
        != {table.key for table in definition.tables}
    ):
        raise RuntimeError(
            f"Report definition '{definition.key}' must provide complete Swedish defaults"
        )


async def ensure_default_templates(db: AsyncSession) -> None:
    result = await db.execute(select(ReportTemplate))
    templates = list(result.scalars().all())
    added = False
    for definition in REPORT_DEFINITIONS:
        for locale in ("en", "sv"):
            is_swedish = locale == "sv"
            if is_swedish:
                _validate_swedish_definition(definition)
            matches = [
                template
                for template in templates
                if (template.domain, template.report_type, template.locale)
                == (definition.domain, definition.report_type, locale)
            ]
            has_default = any(template.is_default for template in matches)
            builtin = next((template for template in matches if template.is_builtin), None)
            if builtin is None:
                body_html = (
                    definition.default_html_sv
                    if is_swedish and definition.default_html_sv
                    else definition.default_html
                )
                layout = _default_layout(definition, locale, body_html)
                builtin = ReportTemplate(
                    domain=definition.domain,
                    report_type=definition.report_type,
                    locale=locale,
                    name=definition.name_sv
                    if is_swedish and definition.name_sv
                    else definition.name,
                    description=(
                        definition.description_sv
                        if is_swedish and definition.description_sv
                        else definition.description
                    ),
                    body_html=body_html,
                    layout_json=layout,
                    page_count=max(
                        (int(item.get("page", 0)) for item in layout),
                        default=0,
                    )
                    + 1,
                    stage_plot_options=(
                        DEFAULT_STAGE_PLOT_OPTIONS.copy() if definition.has_stage_plot else None
                    ),
                    is_default=not has_default,
                    is_builtin=True,
                )
                db.add(builtin)
                templates.append(builtin)
                has_default = builtin.is_default
                added = True
            elif (
                definition.report_type == "patch-sheet"
                and builtin.body_html
                == (
                    "<h1>{{job.title}} — {{patchpoint.name}}</h1>"
                    "<p><strong>Venue:</strong> {{job.venue_name}}</p>"
                    "<h2>Patch points</h2>{{table:patchpoint_channels}}"
                    if not is_swedish
                    else "<h1>{{job.title}} — {{patchpoint.name}}</h1>"
                    "<p><strong>Spelplats:</strong> {{job.venue_name}}</p>"
                    "<h2>Patchpunkter</h2>{{table:patchpoint_channels}}"
                )
                and builtin.layout_json == _default_layout(definition, locale, builtin.body_html)
            ):
                builtin.body_html = (
                    definition.default_html_sv if is_swedish else definition.default_html
                )
                builtin.layout_json = _default_layout(definition, locale, builtin.body_html)
                added = True
            elif (
                definition.previous_default_html
                and builtin.body_html in definition.previous_default_html
            ):
                # an untouched built-in of an older default: bring it to the current one
                builtin.body_html = (
                    definition.default_html_sv if is_swedish else definition.default_html
                )
                builtin.layout_json = _default_layout(definition, locale, builtin.body_html)
                builtin.name = (
                    definition.name_sv if is_swedish and definition.name_sv else definition.name
                )
                builtin.description = (
                    definition.description_sv
                    if is_swedish and definition.description_sv
                    else definition.description
                )
                added = True
            elif definition.has_stage_plot:
                changed = False
                if builtin.stage_plot_options is None:
                    builtin.stage_plot_options = DEFAULT_STAGE_PLOT_OPTIONS.copy()
                    changed = True
                if not builtin.layout_json:
                    # a built-in made before layouts existed has only its HTML body: give it the
                    # default layout (header and plot on page 1, the element table on page 2)
                    builtin.layout_json = _default_layout(definition, locale, builtin.body_html)
                    builtin.page_count = 2
                    changed = True
                elif builtin.page_count == 1:
                    object_ids = {
                        item.get("id") for item in builtin.layout_json if isinstance(item, dict)
                    }
                    if object_ids == {"header", "stage-plot", "stage-elements"} and all(
                        "page" not in item for item in builtin.layout_json
                    ):
                        builtin.layout_json = _default_layout(
                            definition,
                            locale,
                            builtin.body_html,
                        )
                        builtin.page_count = 2
                        changed = True
                added = added or changed
            if not has_default:
                builtin.is_default = True
                added = True
    if added:
        await db.commit()
