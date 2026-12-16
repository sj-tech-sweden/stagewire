"""The console is written only by a Send to utility, or by a mic plan while it runs (protocol 33)."""

from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine


class Socket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)


def _engine(tmp_path, monkeypatch) -> tuple[SyncEngine, list[str]]:
    monkeypatch.chdir(tmp_path)
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080"))
    applied: list[str] = []

    async def fake_apply() -> str:
        applied.append("apply")
        return ""

    monkeypatch.setattr(engine, "apply", fake_apply)
    return engine, applied


def _assignment(replay: bool, revision: int = 7) -> dict:
    payload = {
        "assignment_id": "a",
        "job_id": "j",
        "list_id": "L",
        "snapshot": {
            "revision": revision,
            "channels": [{"channel_number": 13, "name": "Voc Gtr"}],
        },
    }
    if replay:
        payload["replay"] = True
    return {"type": "sync.assignment", "payload": payload}


async def test_a_replayed_list_is_adopted_but_not_written(tmp_path, monkeypatch) -> None:
    engine, applied = _engine(tmp_path, monkeypatch)
    engine.revision = 3
    socket = Socket()
    await engine._handle(socket, _assignment(replay=True, revision=99))
    assert applied == []  # a reconnect never writes the console
    assert engine.desired[13]["name"] == "Voc Gtr"  # kept, so the console check can compare
    assert engine.revision == 3  # the revision last sent is not claimed as applied
    assert socket.sent == []


async def test_a_send_to_utility_still_writes_and_reports(tmp_path, monkeypatch) -> None:
    engine, applied = _engine(tmp_path, monkeypatch)
    socket = Socket()
    await engine._handle(socket, _assignment(replay=False, revision=8))
    assert applied == ["apply"]
    assert engine.revision == 8
    assert "sync.status" in socket.sent[-1]


async def test_an_edit_in_stagewire_is_staged_until_the_next_send(tmp_path, monkeypatch) -> None:
    engine, applied = _engine(tmp_path, monkeypatch)
    engine.assignment_id = "a"
    await engine._handle(
        Socket(),
        {
            "type": "channel.upsert",
            "payload": {"channel_number": 13, "source_label": "Voc 15", "color_code": ""},
        },
    )
    assert applied == []
    assert engine.desired[13]["name"] == "Voc 15"


async def test_live_names_are_not_written_when_no_mic_plan_is_running(tmp_path, monkeypatch) -> None:
    engine, _applied = _engine(tmp_path, monkeypatch)
    engine.default_names = {13: "Voc Gtr"}
    writes: list[dict] = []

    async def fake_write(names: dict) -> bool:
        writes.append(names)
        return True

    monkeypatch.setattr(engine, "_write_names", fake_write)
    assert await engine._apply_live_names() is True
    assert writes == []  # nothing running and nothing renamed by a show: the console keeps its name


async def test_a_rename_on_the_console_after_the_send_is_reported(tmp_path, monkeypatch) -> None:
    """The reported case: the list was sent, the console renamed afterwards, and the check must say
    so (not "matches") even after the Link reconnected in between."""
    import json

    from stagewire_link.console_caps import ConsoleCaps
    from tests.test_console_drift import DriftConsole

    engine, _applied = _engine(tmp_path, monkeypatch)
    engine.caps = ConsoleCaps(phantom=None, probed=True)  # no 48 V path in this fake: names only
    await engine._handle(Socket(), _assignment(replay=True, revision=7))  # reconnect: adopt only
    await engine._handle(Socket(), _assignment(replay=False, revision=8))  # Send: applied
    console = DriftConsole({"ch.12.cfg.name": "Voc 15"})
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *a, **k: console)
    socket = Socket()
    await engine._report_drift(socket, {"request_id": "r1"})
    payload = json.loads(socket.sent[-1])["payload"]
    # the console's 6-character limit cuts "Voc Gtr" to "Voc Gt" on the desk, so the row compares that
    assert payload["items"] == [{"number": 13, "field": "name", "stagewire": "Voc Gt", "console": "Voc 15"}]
    assert payload["unchecked"] == []
