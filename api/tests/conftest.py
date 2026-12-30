import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test_stagewire.db")
os.environ.setdefault("APP_ENV", "test")

import pytest  # noqa: E402
from sqlalchemy import delete, event  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core import db as db_mod  # noqa: E402
from app.domains.auth.models import APIKey, User, UserRole, UserSession  # noqa: E402
from app.domains.auth.security import (  # noqa: E402
    create_access_token,
    hash_password,
)


@pytest.fixture(scope="session", autouse=True)
async def _setup_db():
    # Import every domain model so the full metadata (with cross-domain FKs) is
    # registered before create_all, regardless of which test file triggered the
    # session. Mirrors migrations/env.py. The unified graph domain owns the device
    # and connection models; rigging/video no longer carry their own models module.
    import app.domains.audio.models  # noqa: F401
    import app.domains.auth.models  # noqa: F401
    import app.domains.connectors.models  # noqa: F401
    import app.domains.display.models  # noqa: F401  (display screens and presets)
    import app.domains.graph.models  # noqa: F401
    import app.domains.history.models  # noqa: F401
    import app.domains.lighting.models  # noqa: F401
    import app.domains.micplan.models  # noqa: F401
    import app.domains.readiness.models  # noqa: F401
    import app.domains.reports.label_designs  # noqa: F401
    import app.domains.reports.models  # noqa: F401
    import app.domains.share.models  # noqa: F401  (revocable share links)
    import app.domains.shure.models  # noqa: F401  (global receiver presets)
    import app.domains.sync.models  # noqa: F401
    import app.domains.venues.models  # noqa: F401
    import app.domains.video.models  # noqa: F401  (register models)
    import app.domains.video.sync_models  # noqa: F401  (video sync protocol)

    # NullPool: every session opens (and closes) its own connection. The suite runs on several event
    # loops (pytest-asyncio's per-test loop plus one per TestClient websocket test), and a pooled
    # aiosqlite connection carried from one loop into another could leave a task unable to finish
    # when the TestClient's loop was torn down, hanging the run (seen as the suite freezing at
    # tests/test_sync.py::test_assignment_is_replayed_to_a_reconnecting_utility).
    db_mod.engine = create_async_engine(
        db_mod.settings.database_url, future=True, poolclass=NullPool
    )

    # WAL, so a leaked idle reader can never block the next test's commit. In SQLite's default
    # journal mode a connection that has read something and not committed holds a shared lock,
    # and every other connection's COMMIT then waits for it and fails with "database is locked"
    # after the 5 s busy timeout. The websocket tests (TestClient runs the app on its own loop
    # and thread) can leave exactly such a session behind when a slow machine tears the loop
    # down before the handler has closed its long-lived session (seen in CI as the *next* test
    # failing in the auth_headers fixture). In WAL mode readers and the writer do not block each
    # other. NORMAL sync is plenty for a throwaway test database and makes commits cheaper.
    if db_mod.engine.dialect.name == "sqlite":

        @event.listens_for(db_mod.engine.sync_engine, "connect")
        def _wal(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

    db_mod.SessionLocal = async_sessionmaker(
        db_mod.engine, class_=db_mod.DerivingSession, expire_on_commit=False
    )

    async with db_mod.engine.begin() as conn:
        await conn.run_sync(db_mod.Base.metadata.create_all)
    yield
    async with db_mod.engine.begin() as conn:
        await conn.run_sync(db_mod.Base.metadata.drop_all)
    await db_mod.engine.dispose()
    # WAL mode keeps a -wal and a -shm file next to the database
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(f"./test_stagewire.db{suffix}")
        except OSError:
            pass


@pytest.fixture(autouse=True)
def _reset_realtime_managers():
    """Drop every socket left registered by a TestClient that tore its own event loop down.

    A websocket from an earlier TestClient can still sit in the in-process registries. Sending to
    it from a later test's loop never completes (its portal thread is gone), which hangs that
    TestClient's shutdown at thread.join() -- the freeze described in _setup_db. No test relies
    on these registries surviving between tests, so clear them unconditionally afterwards.
    """
    yield
    from app.domains.auth import ratelimit

    ratelimit.reset_local()  # failed-login counts are per test, like the sockets
    from app.domains.auth import devices

    devices._local_counts.clear()  # and so are the device-code asks
    from app.domains.audio.ws import instance_manager, venue_manager
    from app.domains.audio.ws import manager as job_manager
    from app.domains.display.ws import manager as display_manager
    from app.domains.sync.ws import manager as utility_manager

    display_manager.paired.clear()
    display_manager.pending.clear()
    utility_manager.connections.clear()
    utility_manager.job_rooms.clear()
    utility_manager.observers.clear()
    job_manager.rooms.clear()
    venue_manager.rooms.clear()
    instance_manager.rooms.clear()


@pytest.fixture
async def auth_headers():
    async with db_mod.SessionLocal() as db:
        await db.execute(delete(UserSession))
        await db.execute(delete(UserRole))
        await db.execute(delete(APIKey))
        await db.execute(delete(User))
        user = User(
            email="admin@test.local",
            password_hash=hash_password("adminpass"),
            first_name="Admin",
            last_name="User",
            full_name="Admin User",
            role="admin",
            is_active=True,
            is_admin=True,
            auth_source="local",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    token = create_access_token(user.id, user.email, user.role)
    return {"Authorization": f"Bearer {token}"}
