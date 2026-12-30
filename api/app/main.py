import asyncio
import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.core.body_limit import BodyLimitMiddleware
from app.core.config import get_settings
from app.core.db import init_db
from app.core.logging import configure_logging
from app.core.security import UploadStaticFiles, add_cors
from app.domains.audio.console_router import router as console_router
from app.domains.audio.router import router as audio_router
from app.domains.audio.venue_console import router as venue_console_router
from app.domains.audio.ws import router as audio_ws_router
from app.domains.auth.devices import router as auth_devices_router
from app.domains.auth.router import router as auth_router
from app.domains.auth.sessions import router as auth_sessions_router
from app.domains.connectors.router import router as connectors_router
from app.domains.display.router import display_error_handler
from app.domains.display.router import public_router as display_public_router
from app.domains.display.router import router as display_router
from app.domains.display.service import DisplayError
from app.domains.display.ws import router as display_ws_router
from app.domains.graph.elements import router as graph_elements_router
from app.domains.graph.lists import router as graph_lists_router
from app.domains.graph.lists import venue_router as graph_lists_venue_router
from app.domains.graph.rigging import router as graph_rigging_router
from app.domains.graph.rigging import venue_router as graph_rigging_venue_router
from app.domains.graph.router import router as graph_router
from app.domains.graph.router import venue_router as graph_router_venue_router
from app.domains.graph.venue_graph import router as graph_venue_router
from app.domains.history.middleware import HistoryMiddleware
from app.domains.history.router import router as history_router
from app.domains.lighting.checks import router as lighting_checks_router
from app.domains.lighting.console_sync import router as lighting_console_sync_router
from app.domains.lighting.known_layouts import router as lighting_known_layouts_router
from app.domains.lighting.live_console import router as lighting_live_console_router
from app.domains.lighting.looks import router as lighting_looks_router
from app.domains.lighting.network_router import router as lighting_network_router
from app.domains.lighting.own_fixtures import router as lighting_own_fixtures_router
from app.domains.lighting.recordings import router as lighting_recordings_router
from app.domains.lighting.router import router as lighting_router
from app.domains.micplan.router import router as micplan_router
from app.domains.netbox.router import public_router as netbox_public_router
from app.domains.netbox.router import router as netbox_router
from app.domains.readiness.router import router as readiness_router
from app.domains.reports.label_designs import router as label_designs_router
from app.domains.reports.router import router as reports_router
from app.domains.rigging.router import router as rigging_router
from app.domains.rigging.router import venue_router as rigging_venue_router
from app.domains.settings.channel_templates import router as channel_templates_router
from app.domains.settings.router import router as settings_router
from app.domains.share.router import router as share_router
from app.domains.shure.router import router as shure_router
from app.domains.stockwire.models3d import router as stockwire_models3d_router
from app.domains.stockwire.router import public_router as stockwire_public_router
from app.domains.stockwire.router import router as stockwire_router
from app.domains.sync.router import router as sync_router
from app.domains.sync.ws import router as sync_ws_router
from app.domains.uploads.router import router as uploads_router
from app.domains.venues.router import router as venues_router
from app.domains.video.router import router as video_router
from app.domains.video.sync_router import router as video_sync_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    # Cross-worker realtime fan-out over Valkey (no-op in the test environment).
    from app.domains.audio.ws import start_realtime_bus, stop_realtime_bus

    await start_realtime_bus()
    try:
        yield
    finally:
        await stop_realtime_bus()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    # The interactive API docs are for development; a production instance does not publish its
    # whole API surface to anyone who finds it (set APP_ENV to something else to get them back).
    docs = not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    add_cors(app)
    app.add_exception_handler(DisplayError, display_error_handler)
    # Records every write request's row changes so it can be undone (see domains/history).
    app.add_middleware(HistoryMiddleware)
    # Added last, so it wraps the others: no body is read past its limit (core/body_limit.py).
    app.add_middleware(
        BodyLimitMiddleware,
        default_bytes=settings.max_request_bytes,
        upload_bytes=settings.max_fixture_import_bytes,
    )

    app.include_router(audio_router, prefix="/api/v1")
    app.include_router(console_router, prefix="/api/v1")
    # the same console / list handlers for a venue's base rig (#267)
    app.include_router(venue_console_router, prefix="/api/v1")
    app.include_router(history_router, prefix="/api/v1")
    app.include_router(audio_ws_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(auth_devices_router, prefix="/api/v1")
    app.include_router(auth_sessions_router, prefix="/api/v1")
    app.include_router(connectors_router, prefix="/api/v1")
    app.include_router(graph_router, prefix="/api/v1")
    app.include_router(graph_router_venue_router, prefix="/api/v1")
    app.include_router(graph_lists_router, prefix="/api/v1")
    app.include_router(graph_venue_router, prefix="/api/v1")
    app.include_router(graph_rigging_venue_router, prefix="/api/v1")
    app.include_router(graph_lists_venue_router, prefix="/api/v1")
    app.include_router(graph_elements_router, prefix="/api/v1")
    app.include_router(graph_rigging_router, prefix="/api/v1")
    app.include_router(lighting_router, prefix="/api/v1")
    app.include_router(lighting_network_router, prefix="/api/v1")
    app.include_router(lighting_checks_router, prefix="/api/v1")
    app.include_router(lighting_live_console_router, prefix="/api/v1")
    app.include_router(lighting_console_sync_router, prefix="/api/v1")
    app.include_router(lighting_looks_router, prefix="/api/v1")
    app.include_router(lighting_known_layouts_router, prefix="/api/v1")
    app.include_router(lighting_own_fixtures_router, prefix="/api/v1")
    app.include_router(lighting_recordings_router, prefix="/api/v1")
    app.include_router(readiness_router, prefix="/api/v1")
    app.include_router(reports_router, prefix="/api/v1")
    app.include_router(label_designs_router, prefix="/api/v1")
    app.include_router(rigging_router, prefix="/api/v1")
    app.include_router(rigging_venue_router, prefix="/api/v1")
    app.include_router(settings_router, prefix="/api/v1")
    app.include_router(channel_templates_router, prefix="/api/v1")
    app.include_router(share_router, prefix="/api/v1")
    app.include_router(display_router, prefix="/api/v1")
    app.include_router(display_public_router, prefix="/api/v1")
    app.include_router(display_ws_router, prefix="/api/v1")
    app.include_router(shure_router, prefix="/api/v1")
    app.include_router(stockwire_router, prefix="/api/v1")
    app.include_router(stockwire_public_router, prefix="/api/v1")
    app.include_router(stockwire_models3d_router, prefix="/api/v1")
    app.include_router(sync_router, prefix="/api/v1")
    app.include_router(micplan_router, prefix="/api/v1")
    app.include_router(sync_ws_router, prefix="/api/v1")
    app.include_router(netbox_router, prefix="/api/v1")
    app.include_router(netbox_public_router, prefix="/api/v1")
    app.include_router(uploads_router, prefix="/api/v1")
    app.include_router(venues_router, prefix="/api/v1")
    app.include_router(video_router, prefix="/api/v1")
    app.include_router(video_sync_router, prefix="/api/v1")

    settings = get_settings()
    try:
        os.makedirs(settings.upload_dir, exist_ok=True)
        app.mount("/static", UploadStaticFiles(directory=settings.upload_dir), name="static")
    except OSError:
        # Non-fatal: the upload directory is not writable (e.g. a read-only
        # filesystem in some environments). The upload endpoint still validates
        # and writes, and will report the error if it is actually used.
        pass

    @app.get("/api/v1/health/live")
    async def health_live() -> dict:
        return {"status": "ok", "version": settings.app_version}

    @app.get("/api/v1/health/ready")
    async def health_ready() -> JSONResponse:
        """Ready only when PostgreSQL answers and, where Valkey is in use, Valkey does too.

        A worker that cannot reach the database cannot serve a request, and one that cannot reach
        Valkey misses other workers' realtime events and Link presence, so the orchestrator should
        route around it (503). ``live`` stays a plain "the process runs" check, so a database outage
        makes pods unready rather than restarting them all. In the test environment the Valkey bus
        is off and reported as ``disabled``.
        """
        from sqlalchemy import text

        from app.core import db as db_mod
        from app.domains.audio.ws import realtime_bus

        checks: dict[str, str] = {}
        try:
            async with db_mod.engine.connect() as conn:
                await asyncio.wait_for(conn.execute(text("SELECT 1")), timeout=3)
            checks["database"] = "ok"
        except Exception:  # noqa: BLE001 - any failure is "not ready", reported, never raised
            checks["database"] = "unavailable"
        valkey = await realtime_bus.ping()
        checks["valkey"] = "disabled" if valkey is None else ("ok" if valkey else "unavailable")
        ready = "unavailable" not in checks.values()
        return JSONResponse(
            {"status": "ok" if ready else "unavailable", "checks": checks},
            status_code=200 if ready else 503,
        )

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=get_settings().app_host,
        port=get_settings().app_port,
        reload=not get_settings().is_production,
    )
