from collections.abc import AsyncGenerator

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    echo=settings.sql_echo,
    future=True,
)


class DerivingSession(AsyncSession):
    """A session that derives a job's graph edges in the same transaction as its commit (#377).

    Only a request session on a ``DeriveEdgesRoute`` write has ``info["derive_job"]`` (set by
    ``get_db``); every other session commits plainly. See ``app/domains/graph/derive.py``.
    """

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        event.listen(self.sync_session, "after_begin", _lock_derive_job)
        event.listen(self.sync_session, "after_flush", _mark_written)

    async def commit(self) -> None:
        job_id = self.info.get("derive_job")
        written = self.info.pop("written", False) or bool(self.new or self.dirty or self.deleted)
        if job_id is None or self.info.get("in_derive") or not written:
            # not a job write, the derive's own commit, or a commit that wrote nothing
            await super().commit()
            return
        from app.domains.graph.derive import commit_with_derive

        await commit_with_derive(self, job_id, super().commit)


def _lock_derive_job(session, _transaction, connection) -> None:
    """Take the job's advisory lock as each transaction of a job write begins (#377).

    Taken before the handler's first statement, so a write never holds row locks while it
    waits for another worker's derive of the same job (that would deadlock). It is
    transaction-scoped and re-entrant, so the derive's own lock call returns at once.
    """
    job_id = session.info.get("derive_job")
    if job_id is not None and connection.dialect.name == "postgresql":
        key = job_id.int & 0x7FFFFFFFFFFFFFFF
        connection.execute(text("select pg_advisory_xact_lock(:key)"), {"key": key})


def _mark_written(session, _flush_context) -> None:
    session.info["written"] = True


SessionLocal = async_sessionmaker(engine, class_=DerivingSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    from app.domains.graph.derive import derive_job

    async with SessionLocal() as session:
        session.info["derive_job"] = derive_job.get()
        yield session


async def init_db() -> None:
    import app.domains.audio.models  # noqa: F401  (register models on metadata)
    import app.domains.auth.models  # noqa: F401
    import app.domains.connectors.models  # noqa: F401
    import app.domains.display.models  # noqa: F401  (display screens and presets)
    import app.domains.graph.models  # noqa: F401
    import app.domains.history.models  # noqa: F401
    import app.domains.lighting.models  # noqa: F401
    import app.domains.micplan.models  # noqa: F401
    import app.domains.readiness.models  # noqa: F401  (acknowledged warnings, #379)
    import app.domains.reports.models  # noqa: F401
    import app.domains.share.models  # noqa: F401  (revocable share links)
    import app.domains.shure.models  # noqa: F401  (global receiver presets)
    import app.domains.sync.models  # noqa: F401
    import app.domains.venues.models  # noqa: F401
    import app.domains.video.models  # noqa: F401  (register models)
    import app.domains.video.sync_models  # noqa: F401  (video sync protocol)

    # Only create tables directly for the sqlite test suite. In every other
    # (containerised) environment the schema is owned by Alembic and applied
    # by the API container's entrypoint via `alembic upgrade head`.
    if settings.database_url.startswith("sqlite"):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    from app.domains.reports.registry import ensure_default_templates

    async with SessionLocal() as session:
        await ensure_default_templates(session)
