"""Live per-song mic names: pure rules, the offline cache and the local follow loop.

Everything runs against fakes (an Ontime on ``httpx.MockTransport``, an in-memory console): no
test opens a socket. The point of the feature is that none of it needs Stagewire to be reachable.
"""

import asyncio
import json

import httpx
import pytest

from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine
from stagewire_link.live_names import effective_names, managed_channels
from stagewire_link.ontime_client import OntimeClient, OntimeClientError
from stagewire_link.state import load_state, save_state

BASE = "http://ontime.test"

PLAN = {
    "job_id": "j1",
    "list_id": "l1",
    "enabled": True,
    "songs": {
        "s1": [{"channel_number": 1, "name": "Anna"}, {"channel_number": 2, "name": "Bo"}],
        "s2": [{"channel_number": 1, "name": "Cia"}],
    },
}
DEFAULTS = {1: "Mic 1", 2: "Mic 2", 3: "Kick"}


# --- pure rules ----------------------------------------------------------------------------


def test_the_running_song_names_its_mics_and_idle_managed_mics_show_their_default():
    names = effective_names(DEFAULTS, PLAN, "s2", set())
    assert names == {1: "Cia", 2: "Mic 2"}  # mic 2 is idle in song 2


def test_no_running_song_restores_every_managed_mic_to_its_default_name():
    assert effective_names(DEFAULTS, PLAN, None, set()) == {1: "Mic 1", 2: "Mic 2"}


def test_a_strip_outside_the_plan_is_never_touched():
    assert 3 not in effective_names(DEFAULTS, PLAN, "s1", set())
    assert managed_channels(PLAN) == {1, 2}


def test_a_song_the_plan_does_not_know_falls_back_to_defaults():
    assert effective_names(DEFAULTS, PLAN, "unknown", set()) == {1: "Mic 1", 2: "Mic 2"}


def test_a_disabled_plan_restores_strips_it_renamed_before():
    off = {**PLAN, "enabled": False, "songs": {}}
    assert effective_names(DEFAULTS, off, "s1", {1, 2}) == {1: "Mic 1", 2: "Mic 2"}


def test_a_strip_without_a_known_default_is_left_out_instead_of_blanked():
    assert effective_names({}, PLAN, None, set()) == {}


# --- the cache -----------------------------------------------------------------------------


def test_state_roundtrip_and_a_corrupt_file_reads_as_empty(tmp_path):
    path = tmp_path / "s.json"
    save_state({"a": 1}, path)
    assert load_state(path) == {"a": 1}
    path.write_text("{not json")
    assert load_state(path) == {}
    assert load_state(tmp_path / "missing.json") == {}


# --- the engine ----------------------------------------------------------------------------


class FakeConsole:
    def __init__(self, names=None, fail=False):
        self.names = dict(names or {})
        self.writes: list[tuple[str, str]] = []
        self.fail = fail
        self.on_get = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def check(self):
        if self.fail:
            raise ConnectionError("Mixing Station is off")
        return {}

    async def get_value(self, path):
        if self.on_get is not None:  # a hook to act "while a write is in flight"
            hook, self.on_get = self.on_get, None
            hook()
        return self.names.get(path)

    async def get_channel(self, index):  # what a full apply() reads first
        return {"name": self.names.get(f"ch.{index}.cfg.name", ""), "color": None}

    async def console_layout(self):
        return []

    async def routing_enums(self):
        return {}

    async def set_value(self, path, value, value_format):
        self.writes.append((path, value))
        self.names[path] = value


class FakeOntimeNow:
    """Serves only ``/api/poll``; ``event`` is what is running, ``down`` simulates no network."""

    def __init__(self):
        self.event: str | None = None
        self.down = False
        self.polls = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        # The running order and custom field labels (protocol 18) are read alongside the poll.
        if request.url.path == "/data/rundowns/current":
            return httpx.Response(200, json={"entries": {}, "flatOrder": []})
        if request.url.path == "/data/custom-fields":
            return httpx.Response(200, json={})
        self.polls += 1
        if self.down:
            raise httpx.ConnectError("no route")
        assert request.url.path == "/api/poll"
        return httpx.Response(
            200,
            json={"payload": {"eventNow": {"id": self.event} if self.event else None}},
        )

    def client(self):
        return OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(self.handler)))


def _snapshot():
    return {
        "assignment_id": "a1",
        "job_id": "j1",
        "list_id": "l1",
        "snapshot": {
            "revision": 5,
            "channels": [
                {"channel_number": 1, "name": "Mic 1"},
                {"channel_number": 2, "name": "Mic 2"},
                {"channel_number": 3, "name": "Kick"},
            ],
        },
    }


@pytest.fixture
def setup(monkeypatch):
    config = Config(
        "ws://x", "t", ontime_base_url=BASE, ontime_now_poll_seconds=1, plugins=["mixing_station"]
    )
    engine = SyncEngine(config)
    ontime, console = FakeOntimeNow(), FakeConsole()
    monkeypatch.setattr(engine, "_ontime_client", ontime.client)
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    # Collapse the loop's sleep so a few ticks run instantly.
    real_sleep = asyncio.sleep

    async def fast(_seconds):
        await real_sleep(0)

    monkeypatch.setattr("stagewire_link.engine.asyncio.sleep", fast)
    return engine, ontime, console


async def _ticks(n=30):
    for _ in range(n):
        await asyncio.sleep(0)


async def _live(engine, ontime, console, event):
    """Run the loop until it has applied ``event``'s names."""
    ontime.event = event
    task = asyncio.create_task(engine._live_loop())
    try:
        await _ticks()
    finally:
        task.cancel()


async def test_the_running_song_renames_only_the_mics_that_change(setup):
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    await _live(engine, ontime, console, "s1")
    assert console.names == {"ch.0.cfg.name": "Anna", "ch.1.cfg.name": "Bo"}
    assert "ch.2.cfg.name" not in console.names  # the kick is not the plan's strip

    console.writes.clear()
    await _live(engine, ontime, console, "s2")  # a new loop: Anna's mic -> Cia, Bo's -> default
    assert dict(console.writes) == {"ch.0.cfg.name": "Cia", "ch.1.cfg.name": "Mic 2"}


async def test_nothing_is_rewritten_when_the_console_already_shows_the_name(setup):
    engine, ontime, console = setup
    console.names = {"ch.0.cfg.name": "Anna", "ch.1.cfg.name": "Bo"}
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    await _live(engine, ontime, console, "s1")
    assert console.writes == []


async def test_stopping_the_show_puts_the_default_names_back(setup):
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    await _live(engine, ontime, console, "s1")
    await _live(engine, ontime, console, None)
    assert console.names == {"ch.0.cfg.name": "Mic 1", "ch.1.cfg.name": "Mic 2"}


async def test_ontime_going_away_mid_show_keeps_the_names_instead_of_resetting_them(setup):
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    task = asyncio.create_task(engine._live_loop())
    try:
        ontime.event = "s1"
        await _ticks()
        before = dict(console.names)
        ontime.down = True  # unreachable is not "the show stopped"
        await _ticks()
    finally:
        task.cancel()
    assert console.names == before == {"ch.0.cfg.name": "Anna", "ch.1.cfg.name": "Bo"}


async def test_a_console_that_is_off_is_retried_instead_of_dropping_the_change(setup, monkeypatch):
    engine, ontime, console = setup
    console.fail = True
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    clock = {"now": 0.0}
    monkeypatch.setattr("stagewire_link.engine.time.monotonic", lambda: clock["now"])
    ontime.event = "s1"
    task = asyncio.create_task(engine._live_loop())
    try:
        await _ticks()
        assert console.writes == [] and engine._live_dirty is True
        console.fail = False
        clock["now"] = 10.0  # past the retry back-off
        await _ticks()
    finally:
        task.cancel()
    assert console.names == {"ch.0.cfg.name": "Anna", "ch.1.cfg.name": "Bo"}
    assert engine._live_dirty is False


async def test_disabling_live_names_restores_defaults_even_after_a_restart(setup, monkeypatch):
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    await _live(engine, ontime, console, "s1")
    # restart: a fresh engine knows only what the cache holds
    again = SyncEngine(engine.config)
    monkeypatch.setattr(again, "_ontime_client", ontime.client)
    again._load_cache()
    await again._handle_ontime_live({**PLAN, "enabled": False, "songs": {}})
    task = asyncio.create_task(again._live_loop())
    try:
        await _ticks()
    finally:
        task.cancel()
    assert console.names == {"ch.0.cfg.name": "Mic 1", "ch.1.cfg.name": "Mic 2"}


async def test_a_restart_with_no_internet_still_follows_the_song_from_the_cache(setup, monkeypatch):
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    engine._save_cache()
    await engine._handle_ontime_live(PLAN)  # also persists the table
    # a new process: no websocket, nothing from Stagewire, only the cache and Ontime
    offline = SyncEngine(engine.config)
    monkeypatch.setattr(offline, "_ontime_client", ontime.client)
    offline._load_cache()
    assert offline._ws is None
    ontime.event = "s2"
    task = asyncio.create_task(offline._live_loop())
    try:
        await _ticks()
    finally:
        task.cancel()
    assert console.names == {"ch.0.cfg.name": "Cia", "ch.1.cfg.name": "Mic 2"}


async def test_a_full_apply_does_not_reset_the_running_songs_names(setup):
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    engine.live_event_id = "s1"
    engine._overlay_live()
    # what a full re-sync would write for channels 1-2 is the live name, not the default
    assert engine.desired[1]["name"] == "Anna" and engine.desired[2]["name"] == "Bo"
    assert engine.desired[3]["name"] == "Kick"


async def test_a_plan_that_is_no_longer_watched_is_dropped_and_its_strips_restored(setup):
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    engine.live_event_id = "s1"
    engine._overlay_live()
    await engine._handle_ontime_watch(None, {"watches": []})
    assert engine.live_plans == {}
    assert engine.desired[1]["name"] == "Mic 1" and engine._live_dirty is True


async def test_the_running_song_is_reported_to_stagewire_best_effort(setup):
    engine, ontime, console = setup

    class Socket:
        def __init__(self):
            self.sent = []

        async def send(self, text):
            self.sent.append(json.loads(text))

    socket = Socket()
    engine._ws = socket
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    await _live(engine, ontime, console, "s2")
    reports = [m["payload"] for m in socket.sent if m["type"] == "ontime.now"]
    assert reports and reports[-1] == {"job_id": "j1", "list_id": "l1", "event_id": "s2"}
    # a dead socket must never break the console path
    engine._ws = type("Dead", (), {"send": staticmethod(_boom)})()
    await engine._report_now()


async def _boom(_text):
    raise ConnectionError("gone")


async def test_the_client_reads_the_running_event_from_poll():
    def handler(request):
        return httpx.Response(200, json={"payload": {"eventNow": {"id": "abc"}}})

    client = OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await client.running_event() == "abc"

    def stopped(request):
        return httpx.Response(200, json={"payload": {"eventNow": None}})

    client = OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(stopped)))
    assert await client.running_event() is None

    def broken(request):
        return httpx.Response(500, text="x")

    client = OntimeClient(BASE, httpx.AsyncClient(transport=httpx.MockTransport(broken)))
    with pytest.raises(OntimeClientError):
        await client.running_event()


# --- names the console accepts ---------------------------------------------------------------

from stagewire_link.console_names import fit_name, parse_constraints  # noqa: E402
from stagewire_link.engine import LINK_PROTOCOL  # noqa: E402


def test_the_gld_constraints_are_read_from_the_definition_text():
    assert parse_constraints(["ASCII text", "Max length 8"]) == (8, True)
    assert parse_constraints([]) == (None, False)
    assert parse_constraints(None) == (None, False)


def test_names_are_transliterated_to_ascii_and_cut_to_the_console_limit():
    assert fit_name("Voc Drums", 8, True) == "Voc Drum"
    assert fit_name("Björn", 8, True) == "Bjorn"
    assert fit_name("Åsa Öhman", 8, True) == "Asa Ohma"
    assert fit_name("Mikael", 8, True) == "Mikael"
    assert fit_name("Östen", None, False) == "Östen"  # no constraint: left alone
    assert fit_name("Cut Off  ", 6, True) == "Cut Of"  # never ends in a space


class LimitedConsole(FakeConsole):
    """A console like the user's GLD: ASCII, 8 characters, and a refusal for anything else."""

    def __init__(self, names=None, refuse=()):
        super().__init__(names)
        self.refuse = set(refuse)

    async def name_constraints(self, path):
        return 8, True

    async def set_value(self, path, value, value_format):
        if value in self.refuse:
            raise ValueError("Mixing Station rejected the value: Invalid text")
        await super().set_value(path, value, value_format)


async def test_live_names_are_fitted_before_they_are_written(setup, monkeypatch):
    engine, ontime, _ = setup
    console = LimitedConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    snap = _snapshot()
    snap["snapshot"]["channels"][1]["name"] = "Voc Drums"  # a default longer than the console takes
    engine._ingest_assignment(snap)
    await engine._handle_ontime_live(PLAN)
    await _live(engine, ontime, console, "s2")  # mic 2 is idle: shows its default
    assert console.names["ch.1.cfg.name"] == "Voc Drum"
    assert console.names["ch.0.cfg.name"] == "Cia"


async def test_a_name_the_console_still_refuses_is_logged_once_not_retried_forever(
    setup, monkeypatch, caplog
):
    engine, ontime, _ = setup
    console = LimitedConsole(refuse={"Cia"})
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    ontime.event = "s2"
    task = asyncio.create_task(engine._live_loop())
    try:
        await _ticks(60)
    finally:
        task.cancel()
    assert sum("rejected the value" in r.message for r in caplog.records) == 1
    assert engine._live_dirty is False  # settled: nothing left to retry
    assert console.names["ch.1.cfg.name"] == "Mic 2"  # the other strip was still handled


def test_link_reports_a_protocol_number_for_the_outdated_check():
    assert isinstance(LINK_PROTOCOL, int) and LINK_PROTOCOL >= 2


# --- review findings: edge cases around a running show ---------------------------------------


class Socket:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(json.loads(text))


async def test_editing_a_channel_during_a_song_keeps_the_singers_name_and_updates_the_default(setup):
    """Regression: channel.upsert wrote the bare default over the live name until the next song."""
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    await _live(engine, ontime, console, "s1")
    assert console.names["ch.0.cfg.name"] == "Anna"
    console.writes.clear()

    await engine._handle(
        Socket(),
        {"type": "channel.upsert", "payload": {"channel_number": 1, "source_label": "Lead Voc"}},
    )
    assert ("ch.0.cfg.name", "Lead Voc") not in console.writes  # the singer was never replaced
    assert console.names["ch.0.cfg.name"] == "Anna"
    assert engine.default_names[1] == "Lead Voc"  # the edit is the strip's new default
    # ...and the cached snapshot follows, so a restart without Stagewire restores the new default
    cached = {c["channel_number"]: c["name"] for c in engine._cached_assignment["snapshot"]["channels"]}
    assert cached[1] == "Lead Voc"

    await _live(engine, ontime, console, None)  # the song ends: the NEW default comes back
    assert console.names["ch.0.cfg.name"] == "Lead Voc"


async def test_unassigning_a_list_puts_the_default_names_back_and_stops_following_ontime(setup):
    """Regression: after sync.unassign the singer's name stayed on the strip for good."""
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    await _live(engine, ontime, console, "s1")
    assert console.names == {"ch.0.cfg.name": "Anna", "ch.1.cfg.name": "Bo"}

    await engine._handle(Socket(), {"type": "sync.unassign", "payload": {}})
    assert console.names == {"ch.0.cfg.name": "Mic 1", "ch.1.cfg.name": "Mic 2"}
    assert engine.live_touched == set() and engine.live_plans == {}
    # nothing left to follow, so the loop no longer polls Ontime
    ontime.polls = 0
    task = asyncio.create_task(engine._live_loop())
    try:
        await _ticks()
    finally:
        task.cancel()
    assert ontime.polls == 0


async def test_disabling_live_names_stops_the_polling_once_defaults_are_back(setup):
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    await _live(engine, ontime, console, "s1")
    await engine._handle_ontime_live({**PLAN, "enabled": False, "songs": {}})
    await _live(engine, ontime, console, "s1")
    assert console.names == {"ch.0.cfg.name": "Mic 1", "ch.1.cfg.name": "Mic 2"}
    assert engine.live_touched == set()  # restored, so no reason to keep following Ontime


async def test_a_table_that_arrives_during_a_write_is_not_lost(setup):
    """Regression: the loop set the dirty flag to False after the write, wiping a newer request."""
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    await engine._handle_ontime_live(PLAN)
    ontime.event = "s1"
    # while the first write is in flight, Stagewire pushes a new table (the flag is raised again)
    console.on_get = lambda: setattr(engine, "_live_dirty", True)
    state = {"client": None, "url": ""}
    await engine._live_tick(state)
    assert engine._live_dirty is True  # still owed: the next tick applies the new table
    await engine._live_tick(state)
    assert engine._live_dirty is False


async def test_one_malformed_table_does_not_kill_the_live_loop(setup):
    """Regression: any error other than an Ontime error ended the task silently, for good."""
    engine, ontime, console = setup
    engine._ingest_assignment(_snapshot())
    engine.live_plans["l1"] = {"enabled": True, "songs": {"s1": ["not a dict"]}}  # poisoned
    ontime.event = "s1"
    task = asyncio.create_task(engine._live_loop())
    try:
        await _ticks()
        assert not task.done()  # survived the bad iteration
        await engine._handle_ontime_live(PLAN)  # a good table arrives later
        await _ticks()
    finally:
        task.cancel()
    assert console.names == {"ch.0.cfg.name": "Anna", "ch.1.cfg.name": "Bo"}


def test_a_name_with_no_usable_characters_fits_to_empty_so_callers_can_skip_it():
    assert fit_name("Дмитрий", 8, True) == ""
    assert fit_name("Дмитрий", 8, False) == "Дмитрий"


async def test_a_name_the_console_cannot_show_is_skipped_not_written_blank(setup, monkeypatch):
    engine, ontime, _ = setup
    console = LimitedConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine._ingest_assignment(_snapshot())
    plan = {**PLAN, "songs": {"s1": [{"channel_number": 1, "name": "Дмитрий"}]}}
    await engine._handle_ontime_live(plan)
    await _live(engine, ontime, console, "s1")
    assert "ch.0.cfg.name" not in console.names  # the strip was left alone, not blanked


async def test_a_full_apply_does_not_rewrite_a_name_the_console_already_shortened(
    setup, monkeypatch, tmp_path
):
    """Regression: 'Voc Drums' (9) never equalled the console's 'Voc Drum' (8), so every full apply
    rewrote it."""
    engine, ontime, _ = setup
    monkeypatch.chdir(tmp_path)
    console = LimitedConsole(names={"ch.0.cfg.name": "Voc Drum"})
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine.desired = {1: {"name": "Voc Drums", "color": ""}}
    assert await engine.apply() == ""
    assert console.writes == []


# --- the names flag: a plan can be accepted without renaming any strip ------------------------------


def test_a_table_with_names_off_renames_nothing_but_still_lists_the_mics_for_presets():
    from stagewire_link.live_names import renames

    off = {**PLAN, "names": False}
    assert renames(PLAN) is True  # an older Stagewire sends no flag: renames, as before
    assert renames(off) is False
    assert managed_channels(off) == set()
    assert managed_channels(off, any_names=True) == {1, 2}  # presets still need to know these mics
    assert effective_names(DEFAULTS, off, "s1", set()) == {}
    # and a strip renamed earlier goes back to its default once names are switched off
    assert effective_names(DEFAULTS, off, "s1", {1, 2}) == {1: "Mic 1", 2: "Mic 2"}
