import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import app.domains.audio.models  # noqa: F401  (register models)
import app.domains.auth.models  # noqa: F401  (register models)
import app.domains.connectors.models  # noqa: F401  (register models)
import app.domains.display.models  # noqa: F401  (register models)
import app.domains.graph.models  # noqa: F401  (register models)
import app.domains.history.models  # noqa: F401  (register models)
import app.domains.lighting.models  # noqa: F401  (register models)
import app.domains.micplan.models  # noqa: F401  (register models)
import app.domains.readiness.models  # noqa: F401  (register models)
import app.domains.reports.label_designs  # noqa: F401  (register models)
import app.domains.reports.models  # noqa: F401  (register models)
import app.domains.share.models  # noqa: F401  (register models)
import app.domains.shure.models  # noqa: F401  (register models)
import app.domains.sync.models  # noqa: F401  (register models)
import app.domains.venues.models  # noqa: F401  (register models)
import app.domains.video.models  # noqa: F401  (register models)
import app.domains.video.sync_models  # noqa: F401  (video sync protocol)
from app.core.config import get_settings
from app.core.db import Base

config = context.config
settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


# Every API container runs `alembic upgrade head` when it starts (docker-entrypoint.sh). With more
# than one container starting at once (a scaled-out deploy, a rolling update), two upgrades would
# run the same DDL side by side and one fails half-way. A Postgres advisory lock makes them take
# turns: the second waits, then finds the schema already at head and does nothing. The key is
# arbitrary but fixed ("stgwire" in hex) so every container uses the same one.
MIGRATION_LOCK_KEY = 0x737467776972


def do_run_migrations(connection: Connection) -> None:
    locked = connection.dialect.name == "postgresql"
    if locked:
        # A session lock (not a transaction lock): it must outlive the transaction Alembic opens.
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
        connection.commit()
    try:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    finally:
        if locked:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY})
            connection.commit()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
