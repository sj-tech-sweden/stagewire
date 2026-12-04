"""Guards the test database setup (tests/conftest.py), not the application.

A leaked idle reader once made the NEXT test fail in its fixture with "database is locked": the
websocket tests run the app on their own loop and thread, and a slow CI runner could tear that loop
down before the handler closed its long-lived session. The conftest therefore opens the test
database in WAL mode; this proves a reader that never commits no longer blocks anybody's commit.
"""

import sqlite3

from sqlalchemy import delete

from app.core import db as db_mod
from app.domains.auth.models import UserSession


async def test_an_idle_open_reader_does_not_block_another_connections_commit(auth_headers):
    leaked = sqlite3.connect(db_mod.engine.url.database, isolation_level=None)
    try:
        # what a socket handler's long-lived session looks like: it read, and never committed
        leaked.execute("BEGIN")
        leaked.execute("select count(*) from users").fetchall()
        async with db_mod.SessionLocal() as db:
            await db.execute(delete(UserSession))
            await db.commit()  # in the default journal mode this waits 5 s and then fails
    finally:
        leaked.close()


async def test_the_test_database_runs_in_wal_mode():
    async with db_mod.engine.connect() as conn:
        mode = (await conn.exec_driver_sql("PRAGMA journal_mode")).scalar()
    assert str(mode).lower() == "wal"
