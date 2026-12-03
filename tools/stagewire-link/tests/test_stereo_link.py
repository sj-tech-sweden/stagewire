"""Stereo link sync (sync_stereo / sync_stereo_copy).

The fake console reproduces what was measured on an offline Qu16 in Mixing Station: ``link.linked``
is a plain flag that flips *both* legs of a fixed odd/even pair (writing channel 2 pairs 1+2, never
2+3), it changes nothing else, and a channel preset made with the copy scopes touches only its
target channel.
"""

# NB: the copy runs when a pair is UNLINKED (so the secondary keeps its sound), never when linking.

from dataclasses import replace

import pytest

from stagewire_link.config import Config
from stagewire_link.console_caps import probe
from stagewire_link.engine import SyncEngine

SCOPES = [
    {"name": "Headamp", "bit": 1},
    {"name": "Config", "bit": 2},
    {"name": "Gate", "bit": 4},
    {"name": "Dyn", "bit": 8},
    {"name": "EQ", "bit": 16},
    {"name": "Sends", "bit": 32},
    {"name": "Routing", "bit": 64},
    {"name": "Delay", "bit": 128},
    {"name": "Main", "bit": 256},
    {"name": "Name", "bit": 512},
]
COPY_MASK = 4 | 8 | 16 | 128  # Gate | Dyn | EQ | Delay


class LinkConsole:
    """A Qu-like console with stereo-link switches on its first 8 strips."""

    def __init__(self, linked: set[int] | None = None, *, pairs_oddly: bool = False) -> None:
        self.linked = set(linked or ())  # 0-based strip indexes whose flag is on
        self.pairs_oddly = pairs_oddly  # a console that does NOT flip the partner
        self.writes: list[tuple] = []
        self.presets: list[tuple] = []
        # link writes and preset calls in order: the copy must happen BEFORE the link is removed
        self.events: list[tuple] = []
        self.scopes = SCOPES

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def check(self):
        return {"topState": "connected"}

    async def console_info(self):
        return {"manufacturer": "Allen&Heath", "currentModel": "Qu16", "firmwareVersion": "1.0"}

    async def parameter_tree(self):
        return {f"ch.{i}.link": ["linked"] for i in range(8)} | {"ch.0.headamp": ["gain"]}

    async def parameter_definition(self, path):
        return None

    async def preset_scopes(self):
        return self.scopes

    async def get_value(self, path):
        if path.endswith(".link.linked"):
            index = int(path.split(".")[1])
            return index in self.linked if index < 8 else None
        return None

    async def get_channel(self, index):
        return {"name": f"n{index}", "color": 0}

    async def name_constraints(self, path):
        return 6, True

    async def set_value(self, path, value, value_format):
        self.writes.append((path, value))
        if path.endswith(".link.linked"):
            index = int(path.split(".")[1])
            self.events.append(("link", index, value))
            legs = {index} if self.pairs_oddly else {index // 2 * 2, index // 2 * 2 + 1}
            self.linked = self.linked | legs if value else self.linked - legs

    async def create_channel_preset(self, index, scope):
        self.presets.append(("create", index, scope))
        self.events.append(("create", index))
        return {"data": {"eq": {}}, "scope": scope}

    async def apply_channel_preset(self, blob):
        self.presets.append(("apply", blob["channel"]["offset"], blob["scope"]))
        self.events.append(("apply", blob["channel"]["offset"]))

    async def routing_enums(self):
        return {}

    async def console_layout(self):
        return []

    @staticmethod
    def normalise_socket(label):
        return "".join(ch for ch in str(label).lower() if ch.isalnum())


def channel(number: int, role: str = "", partner: int = 0) -> dict:
    return {"name": "", "color": "", "stereo_role": role, "stereo_partner": partner}


async def run(monkeypatch, tmp_path, console, desired, **flags) -> tuple[SyncEngine, str]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    config = replace(Config("ws://x/ws", "token", "http://127.0.0.1:8080"), **flags)
    engine = SyncEngine(config)
    engine.desired = desired
    return engine, await engine.apply()


def link_writes(console: LinkConsole) -> list[tuple]:
    return [w for w in console.writes if w[0].endswith(".link.linked")]


async def test_a_stagewire_pair_is_linked_on_the_console(monkeypatch, tmp_path) -> None:
    console = LinkConsole()
    desired = {1: channel(1, "primary", 2), 2: channel(2, "secondary", 1), 3: channel(3)}
    _engine, error = await run(monkeypatch, tmp_path, console, desired, sync_stereo=True)
    assert error == ""
    assert link_writes(console) == [("ch.0.link.linked", True)]
    assert console.linked == {0, 1}
    assert console.presets == []  # copying is a separate option, off by default


async def test_linking_never_copies_even_with_the_copy_option(monkeypatch, tmp_path) -> None:
    console = LinkConsole()
    desired = {1: channel(1, "primary", 2), 2: channel(2, "secondary", 1)}
    _e, error = await run(
        monkeypatch, tmp_path, console, desired, sync_stereo=True, sync_stereo_copy=True
    )
    assert error == "" and console.linked == {0, 1}
    assert console.presets == []  # the console links the pair itself; nothing is overwritten


async def test_unlinking_first_copies_the_primarys_processing_so_the_secondary_keeps_its_sound(
    monkeypatch, tmp_path
) -> None:
    console = LinkConsole(linked={0, 1})
    desired = {1: channel(1), 2: channel(2)}  # Stagewire no longer has the pair
    _e, error = await run(
        monkeypatch, tmp_path, console, desired, sync_stereo=True, sync_stereo_copy=True
    )
    assert error == "" and console.linked == set()
    # ch1's EQ / dyn / gate / delay are read and recalled onto ch2 only (never headamp, config -
    # a Qu's input source and trim - routing, name, sends or main), and only THEN is the link
    # removed
    assert console.presets == [("create", 0, COPY_MASK), ("apply", 1, COPY_MASK)]
    assert console.events == [("create", 0), ("apply", 1), ("link", 0, False)]


async def test_unlinking_without_the_copy_option_changes_no_settings(
    monkeypatch, tmp_path
) -> None:
    console = LinkConsole(linked={0, 1})
    _e, error = await run(
        monkeypatch, tmp_path, console, {1: channel(1), 2: channel(2)}, sync_stereo=True
    )
    assert error == "" and console.linked == set() and console.presets == []


async def test_a_pair_is_left_linked_when_the_copy_cannot_be_made(monkeypatch, tmp_path) -> None:
    """Unlinking anyway would change the secondary's sound, which is what the option prevents."""
    console = LinkConsole(linked={0, 1})
    console.scopes = [{"name": "Headamp", "bit": 1}]  # no EQ / dynamics / gate / delay to copy
    _e, error = await run(
        monkeypatch,
        tmp_path,
        console,
        {1: channel(1), 2: channel(2)},
        sync_stereo=True,
        sync_stereo_copy=True,
    )
    assert console.linked == {0, 1} and link_writes(console) == []
    assert "cannot copy" in error and "left linked" in error


async def test_a_failed_copy_call_also_leaves_the_pair_linked(monkeypatch, tmp_path) -> None:
    console = LinkConsole(linked={0, 1})

    async def broken(index, scope):
        raise RuntimeError("Mixing Station timed out")

    console.create_channel_preset = broken
    _e, error = await run(
        monkeypatch,
        tmp_path,
        console,
        {1: channel(1), 2: channel(2)},
        sync_stereo=True,
        sync_stereo_copy=True,
    )
    assert console.linked == {0, 1} and "timed out" in error and "left linked" in error


async def test_an_already_linked_pair_is_left_alone_and_never_overwritten(
    monkeypatch, tmp_path
) -> None:
    console = LinkConsole(linked={0, 1})
    desired = {1: channel(1, "primary", 2), 2: channel(2, "secondary", 1)}
    _e, error = await run(
        monkeypatch, tmp_path, console, desired, sync_stereo=True, sync_stereo_copy=True
    )
    assert error == "" and link_writes(console) == [] and console.presets == []


async def test_a_pair_stagewire_no_longer_has_is_unlinked(monkeypatch, tmp_path) -> None:
    console = LinkConsole(linked={2, 3})
    desired = {3: channel(3), 4: channel(4)}
    _e, error = await run(monkeypatch, tmp_path, console, desired, sync_stereo=True)
    assert error == "" and link_writes(console) == [("ch.2.link.linked", False)]
    assert console.linked == set()


async def test_strips_stagewire_does_not_manage_are_never_touched(monkeypatch, tmp_path) -> None:
    console = LinkConsole(linked={4, 5})  # 5+6 linked by hand, not in Stagewire's list
    desired = {1: channel(1), 2: channel(2)}
    _e, error = await run(monkeypatch, tmp_path, console, desired, sync_stereo=True)
    assert error == "" and link_writes(console) == [] and console.linked == {4, 5}


async def test_a_pair_the_console_cannot_make_is_reported_not_linked_wrongly(
    monkeypatch, tmp_path
) -> None:
    """Stagewire pair 2+3: the console only pairs 1+2 and 3+4, so writing would link 1+2."""
    console = LinkConsole()
    desired = {1: channel(1), 2: channel(2, "primary", 3), 3: channel(3, "secondary", 2)}
    _e, error = await run(monkeypatch, tmp_path, console, desired, sync_stereo=True)
    assert link_writes(console) == [] and console.linked == set()
    assert "links 1+2, not 2+3" in error


async def test_a_console_that_pairs_differently_than_assumed_gets_the_write_undone(
    monkeypatch, tmp_path
) -> None:
    console = LinkConsole(pairs_oddly=True)  # writing ch1 does not flip ch2
    desired = {1: channel(1, "primary", 2), 2: channel(2, "secondary", 1)}
    _e, error = await run(
        monkeypatch, tmp_path, console, desired, sync_stereo=True, sync_stereo_copy=True
    )
    assert "did not link" in error
    assert console.linked == set()  # put back
    assert console.presets == []  # and nothing copied onto a pair that is not one


async def test_nothing_happens_unless_the_setting_is_on(monkeypatch, tmp_path) -> None:
    console = LinkConsole()
    desired = {1: channel(1, "primary", 2), 2: channel(2, "secondary", 1)}
    _e, error = await run(monkeypatch, tmp_path, console, desired)
    assert error == "" and link_writes(console) == []
    # and the copy option alone (without linking) does nothing either
    _e, error = await run(monkeypatch, tmp_path, console, desired, sync_stereo_copy=True)
    assert link_writes(console) == [] and console.presets == []


async def test_a_console_without_a_link_switch_is_skipped(monkeypatch, tmp_path) -> None:
    class Gld(LinkConsole):
        async def parameter_tree(self):
            return {"ch.0.headamp": ["gain", "+48v"]}  # a GLD: no ch.N.link

    console = Gld()
    desired = {1: channel(1, "primary", 2), 2: channel(2, "secondary", 1)}
    engine, error = await run(monkeypatch, tmp_path, console, desired, sync_stereo=True)
    assert error == "" and link_writes(console) == []
    assert engine.caps.stereo_link is False and engine.caps.summary()["stereo"] is False


async def test_probe_reports_stereo_linking() -> None:
    caps = await probe(LinkConsole(), {"currentModel": "Qu16"})
    assert caps.stereo_link is True and caps.summary()["stereo"] is True


def test_snapshot_ingest_keeps_the_stereo_fields() -> None:
    engine = SyncEngine(Config("ws://x/ws", "token", "http://127.0.0.1:8080"))
    engine._ingest_assignment(
        {
            "snapshot": {
                "channels": [
                    {"channel_number": 1, "name": "A", "color": "", "stereo_role": "primary", "stereo_partner": 2},
                    {"channel_number": 2, "name": "B", "color": ""},
                ]
            }
        }
    )
    assert engine.desired[1]["stereo_role"] == "primary" and engine.desired[1]["stereo_partner"] == 2
    assert engine.desired[2]["stereo_role"] == "" and engine.desired[2]["stereo_partner"] == 0


def test_the_settings_page_knows_the_new_checkboxes() -> None:
    from stagewire_link.settings_ui import DEFAULTS, SYNC_FLAGS

    assert {"sync_stereo", "sync_stereo_copy"} <= set(SYNC_FLAGS) <= set(DEFAULTS)


@pytest.mark.parametrize("env", ["SYNC_STEREO", "SYNC_STEREO_COPY"])
def test_the_new_settings_are_off_by_default(env, monkeypatch) -> None:
    monkeypatch.delenv(env, raising=False)
    config = Config("ws://x/ws", "token")
    assert config.sync_stereo is False and config.sync_stereo_copy is False
