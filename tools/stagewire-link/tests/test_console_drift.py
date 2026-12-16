"""Console drift report (issue #345): where the console differs from Stagewire, read only."""

import json

from stagewire_link.config import Config
from stagewire_link.console_caps import ConsoleCaps
from stagewire_link.engine import SyncEngine
from stagewire_link.plugins.mixing_station import drift


class DriftConsole:
    """A console holding values; it records any write so the test can prove there are none."""

    def __init__(self, values: dict, routing: dict[int, str] | None = None) -> None:
        self.values = values
        self.routing = routing or {}
        self.writes: list = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def check(self):
        return {}

    async def get_value(self, path):
        return self.values.get(path)

    async def set_value(self, *args):
        self.writes.append(args)
        self.values[args[0]] = args[1]

    async def get_channel(self, index):
        return {"name": self.values.get(f"ch.{index}.cfg.name")}

    async def name_constraints(self, path):
        return 6, True  # six ASCII characters, as a small desk might allow

    async def routing_enums(self):
        return {self.normalise_socket(label): enum_id for enum_id, label in self.routing.items()}

    async def routing_names(self):
        return dict(self.routing)

    @staticmethod
    def normalise_socket(label):
        return "".join(ch for ch in str(label).lower() if ch.isalnum())


def _engine(caps: ConsoleCaps, channels: list[dict]) -> SyncEngine:
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    engine.caps = caps
    engine._ingest_assignment(
        {"assignment_id": "a", "job_id": "j", "list_id": "L", "snapshot": {"channels": channels}}
    )
    return engine


async def test_names_48v_and_patch_that_differ_are_reported_and_nothing_is_written():
    caps = ConsoleCaps(patch="matrix", phantom="ch", probed=True)
    engine = _engine(
        caps,
        [
            # matches once fitted to the console's six characters: not reported
            {"channel_number": 1, "name": "Kick In", "phantom_power": False, "patch": "dSnake 1"},
            # a different name, 48V off on the desk, patched to another socket
            {"channel_number": 2, "name": "Snare", "phantom_power": True, "patch": "dSnake 2"},
            # Stagewire names nothing and patches nothing here: only 48V is compared
            {"channel_number": 3, "name": "", "phantom_power": False},
        ],
    )
    console = DriftConsole(
        {
            "ch.0.cfg.name": "Kick I",
            "ch.0.headamp.%2B48v": False,
            "ch.0.routing.srcCfg.0": 1,
            "ch.1.cfg.name": "Tom",
            "ch.1.headamp.%2B48v": False,
            "ch.1.routing.srcCfg.0": 3.0,
            "ch.2.cfg.name": "Old",
            "ch.2.headamp.%2B48v": True,
        },
        routing={1: "dSnake 1", 2: "dSnake 2", 3: "Local 1"},
    )
    items = await drift(engine, console)
    assert items == [
        {"number": 2, "field": "name", "stagewire": "Snare", "console": "Tom"},
        {"number": 2, "field": "phantom", "stagewire": True, "console": False},
        {"number": 2, "field": "patch", "stagewire": "dSnake 2", "console": "Local 1"},
        {"number": 3, "field": "phantom", "stagewire": False, "console": True},
    ]
    assert console.writes == []


async def test_a_placeholder_on_a_native_stereo_input_is_not_drift_and_is_never_written():
    # GLD-80: ST 1 is strip 44 (channels 45/46); the engineer named it "Playback" on the desk
    caps = ConsoleCaps(mono_inputs=44, stereo_inputs=(44, 45), phantom=None, probed=True)
    engine = _engine(caps, [{"channel_number": 45, "name": "ST 1"}])
    console = DriftConsole({"ch.44.cfg.name": "Playbk"})
    assert await drift(engine, console) == []
    from stagewire_link.plugins.mixing_station import fix_drift

    assert "no name" in await fix_drift(engine, console, 45, "name")
    assert console.writes == []


async def test_values_the_console_does_not_answer_are_skipped_not_guessed():
    engine = _engine(ConsoleCaps(phantom="headamp", headamps=frozenset({0}), probed=True), [
        {"channel_number": 1, "name": "Vox", "phantom_power": True},
        {"channel_number": 2, "name": "Gtr", "phantom_power": True},  # strip 1 has no preamp
    ])
    console = DriftConsole({"headamp.0.%2B48v": True})  # names unreadable
    unchecked: list[dict] = []
    assert await drift(engine, console, unchecked) == []
    # not reported as matching: the page says these were not checked (protocol 32)
    assert {"number": 1, "field": "name"} in unchecked
    assert {"number": 2, "field": "name"} in unchecked


async def test_a_drift_request_is_answered_with_the_report_or_an_error(monkeypatch, tmp_path):
    sent: list[dict] = []

    class Socket:
        async def send(self, text):
            sent.append(json.loads(text))

    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    # no list assigned: said so, nothing read
    await engine._report_drift(Socket(), {"request_id": "r1"})
    assert sent[-1]["type"] == "sync.drift.result"
    assert sent[-1]["payload"]["request_id"] == "r1"
    assert "no channel list" in sent[-1]["payload"]["error"]

    engine.caps = ConsoleCaps(phantom="ch", probed=True)
    engine._ingest_assignment(
        {
            "assignment_id": "a",
            "job_id": "j",
            "list_id": "L",
            "snapshot": {"list_name": "FOH", "channels": [{"channel_number": 1, "name": "Vox"}]},
        }
    )
    console = DriftConsole({"ch.0.cfg.name": "Gtr", "ch.0.headamp.%2B48v": False})
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *a, **k: console)
    await engine._report_drift(Socket(), {"request_id": "r2"})
    assert sent[-1]["payload"] == {
        "request_id": "r2",
        "job_id": "j",
        "list_id": "L",
        "items": [{"number": 1, "field": "name", "stagewire": "Vox", "console": "Gtr"}],
        "list_name": "FOH",
        "channels": 1,
        "unchecked": [],
        "error": "",
    }

    # "Use Stagewire" on a row writes that one field and nothing else, then answers.
    monkeypatch.chdir(tmp_path)  # the local safety snapshot is written to the working directory
    await engine._fix_drift(Socket(), {"request_id": "f1", "number": 1, "field": "name"})
    assert sent[-1] == {
        "type": "sync.drift.fixed",
        "payload": {"request_id": "f1", "number": 1, "field": "name", "error": ""},
    }
    assert console.writes == [("ch.0.cfg.name", "Vox", "string")]
    assert (tmp_path / "stagewire-sync-snapshot.json").exists()
    # 48V is written as Stagewire has it (off), whatever the sync switches say
    await engine._fix_drift(Socket(), {"request_id": "f2", "number": 1, "field": "phantom"})
    assert console.writes[-1] == ("ch.0.headamp.%2B48v", False, "bool")
    # refused, not guessed: no patch in Stagewire, a channel not in the list, an unknown field
    for number, field, why in (
        (1, "patch", "no patch"),
        (9, "name", "not in the assigned list"),
        (1, "colour", "unknown field"),
    ):
        await engine._fix_drift(Socket(), {"request_id": "x", "number": number, "field": field})
        assert why in sent[-1]["payload"]["error"]
    assert len(console.writes) == 2
    # a dry-run Link writes nothing
    engine.dry_run = True
    await engine._fix_drift(Socket(), {"request_id": "f3", "number": 1, "field": "name"})
    assert "dry-run" in sent[-1]["payload"]["error"] and len(console.writes) == 2
