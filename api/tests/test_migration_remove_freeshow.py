"""The #385 migration strips the FreeShow bridge's data from JSON columns.

Runs the revision's upgrade() on a hand-made SQLite schema holding only the columns it touches:
device bindings and port targets go, other attributes and port keys stay; ``freeshow`` leaves a
Link's domains; ``freeshow_context`` tiles leave saved layouts, and a layout left empty falls back
(a screen's custom layout is cleared, a job preset gets a clock).
"""

import importlib.util
import json
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

MIGRATION_PATH = (
    Path(__file__).parents[1] / "migrations" / "versions" / "zz_f5r6e7e8s9h0_remove_freeshow.py"
)
MIGRATION_SPEC = importlib.util.spec_from_file_location("remove_freeshow", MIGRATION_PATH)
assert MIGRATION_SPEC is not None and MIGRATION_SPEC.loader is not None
MIGRATION = importlib.util.module_from_spec(MIGRATION_SPEC)
MIGRATION_SPEC.loader.exec_module(MIGRATION)


def _grid(*types: str) -> str:
    return json.dumps({"widgets": [{"type": t, "span": 1} for t in types]})


def test_upgrade_strips_freeshow_data() -> None:
    engine = sa.create_engine("sqlite://")
    with engine.begin() as c:
        c.execute(
            sa.text(
                "CREATE TABLE graph_devices (id INTEGER PRIMARY KEY, attributes JSON, ports JSON)"
            )
        )
        c.execute(sa.text("CREATE TABLE sync_utilities (id INTEGER PRIMARY KEY, settings JSON)"))
        c.execute(
            sa.text(
                "CREATE TABLE display_screens (id INTEGER PRIMARY KEY, custom_layout_json JSON)"
            )
        )
        c.execute(
            sa.text("CREATE TABLE screen_presets (id INTEGER PRIMARY KEY, grid_config_json JSON)")
        )
        bound = json.dumps({"freeshow": {"output_id": "PGM"}, "video_list_id": "v1"})
        ports = json.dumps(
            [
                {"id": "o", "direction": "both", "protocol": "NDI", "freeshow_output_id": "1"},
                {"id": "s", "direction": "out", "stage_layout": "Stage"},
            ]
        )
        plain = json.dumps([{"id": "i", "direction": "in", "connector": "xlr3"}])
        c.execute(
            sa.text("INSERT INTO graph_devices VALUES (1, :a, :p), (2, :b, :q)"),
            {"a": bound, "p": ports, "b": json.dumps({"label": "freeshow-ish name"}), "q": plain},
        )
        c.execute(
            sa.text("INSERT INTO sync_utilities VALUES (1, :s), (2, :t)"),
            {
                "s": json.dumps({"domains": ["audio", "freeshow", "video"], "log_level": "INFO"}),
                "t": json.dumps({"domains": ["audio"]}),
            },
        )
        c.execute(
            sa.text("INSERT INTO display_screens VALUES (1, :a), (2, :b), (3, :c)"),
            {"a": _grid("clock", "freeshow_context"), "b": _grid("freeshow_context"), "c": "{}"},
        )
        c.execute(
            sa.text("INSERT INTO screen_presets VALUES (1, :a), (2, :b)"),
            {"a": _grid("freeshow_context", "mic_board"), "b": _grid("freeshow_context")},
        )

        with Operations.context(MigrationContext.configure(c)):
            MIGRATION.upgrade()

        def rows(table: str, column: str) -> dict:
            return {
                i: json.loads(v)
                for i, v in c.execute(sa.text(f"SELECT id, {column} FROM {table}")).all()
            }

        devices = rows("graph_devices", "attributes")
        assert devices == {1: {"video_list_id": "v1"}, 2: {"label": "freeshow-ish name"}}
        assert rows("graph_devices", "ports") == {
            1: [
                {"id": "o", "direction": "both", "protocol": "NDI"},
                {"id": "s", "direction": "out"},
            ],
            2: json.loads(plain),
        }
        assert rows("sync_utilities", "settings") == {
            1: {"domains": ["audio", "video"], "log_level": "INFO"},
            2: {"domains": ["audio"]},
        }
        assert rows("display_screens", "custom_layout_json") == {
            1: {"widgets": [{"type": "clock", "span": 1}]},
            2: {},
            3: {},
        }
        assert rows("screen_presets", "grid_config_json") == {
            1: {"widgets": [{"type": "mic_board", "span": 1}]},
            2: {"widgets": [{"type": "clock", "span": 1}]},
        }
