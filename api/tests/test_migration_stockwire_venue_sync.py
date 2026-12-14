"""The #293 migration aligns existing jobs' venue_name with their linked venue.

Runs the revision's upgrade() on a hand-made SQLite schema holding just the columns it touches:
a job whose venue_name was typed over (or whose venue was renamed) gets the venue's name, a job
without a venue keeps its free text, and the new columns arrive with their "" defaults.
"""

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

MIGRATION_PATH = (
    Path(__file__).parents[1]
    / "migrations"
    / "versions"
    / "zz_s3w4v5e6n7u8_stockwire_venue_sync.py"
)
MIGRATION_SPEC = importlib.util.spec_from_file_location("stockwire_venue_sync", MIGRATION_PATH)
assert MIGRATION_SPEC is not None and MIGRATION_SPEC.loader is not None
MIGRATION = importlib.util.module_from_spec(MIGRATION_SPEC)
MIGRATION_SPEC.loader.exec_module(MIGRATION)


def test_upgrade_aligns_venue_name_and_adds_columns() -> None:
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE venues (id VARCHAR(32) PRIMARY KEY, name TEXT)"))
        connection.execute(
            sa.text(
                "CREATE TABLE production_jobs (id INTEGER PRIMARY KEY, "
                "venue_id VARCHAR(32), venue_name VARCHAR(255))"
            )
        )
        connection.execute(sa.text("INSERT INTO venues VALUES ('v1', 'Cirkus')"))
        connection.execute(
            sa.text(
                "INSERT INTO production_jobs (id, venue_id, venue_name) VALUES "
                "(1, 'v1', 'Cirkus (old name)'), (2, NULL, 'A field somewhere'), "
                "(3, 'gone', 'Kept')"
            )
        )

        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()

        rows = dict(connection.execute(sa.text("SELECT id, venue_name FROM production_jobs")).all())
        defaults = connection.execute(
            sa.text(
                "SELECT company_name, contact_name, location_in_venue, stockwire_status, "
                "stockwire_synced_at FROM production_jobs WHERE id = 1"
            )
        ).one()
        venue_columns = {c["name"] for c in sa.inspect(connection).get_columns("venues")}

    assert rows == {1: "Cirkus", 2: "A field somewhere", 3: "Kept"}
    assert tuple(defaults) == ("", "", "", "", None)
    assert "stockwire_venue_id" in venue_columns
    engine.dispose()
