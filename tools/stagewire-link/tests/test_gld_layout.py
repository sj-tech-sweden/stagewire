"""Bus / DCA strip placement against the layout of a real GLD-80 (issue #299 / #312).

``fixtures/gld80_console_information.json`` is Mixing Station's ``/console/information`` from a
GLD-80: 44 mono inputs, 2 stereo inputs listed under the misleading name "Aux" (type 1, mono parent
Input), 10 mono + 2 stereo mixes, 6 stereo FX sends, 2 stereo matrixes (and no mono ones), one stereo
main and 16 DCAs. The reported bug: stereo aux buses were written onto the stereo inputs (strips
45-46 / 47-48) because Link looked the role "aux" up by the name "Aux".
"""

import json
from pathlib import Path

import pytest

from stagewire_link.config import Config
from stagewire_link.engine import SyncEngine
from stagewire_link.plugins.mixing_station import StripAllocator

LAYOUT = json.loads((Path(__file__).parent / "fixtures" / "gld80_console_information.json").read_text())

# strip ranges of the GLD-80 layout (0-based indexes, as Mixing Station numbers them)
STEREO_INPUTS = {44, 45}
MIX = range(52, 62)
ST_MIX = range(62, 64)
ST_FX_SEND = range(64, 70)
ST_MATRIX = range(70, 72)
ST_MAIN = 72
DCA = range(73, 89)


def _bus(role, mode):
    return {"role": role, "mode": mode}


def test_the_fixture_is_the_whole_console() -> None:
    alloc = StripAllocator(LAYOUT["channelTypes"])
    assert alloc.total() == LAYOUT["totalChannels"] == 89


def test_a_stereo_aux_bus_goes_to_a_stereo_mix_never_onto_the_stereo_inputs() -> None:
    alloc = StripAllocator(LAYOUT["channelTypes"])
    placed = [alloc.allocate_bus(_bus("aux", "stereo")) for _ in range(3)]
    # the two stereo mixes, then nothing: the third stereo aux has no strip (it is not pushed on
    # to the next type, and above all not onto "Aux" = the stereo inputs 44-45)
    assert placed == [62, 63, None]
    assert not STEREO_INPUTS & {p for p in placed if p is not None}


def test_a_mono_aux_bus_goes_to_a_mono_mix() -> None:
    alloc = StripAllocator(LAYOUT["channelTypes"])
    placed = [alloc.allocate_bus(_bus("aux", "mono")) for _ in range(11)]
    assert placed[:10] == list(MIX)
    assert placed[10] is None


def test_mono_and_stereo_mixes_keep_their_own_cursors() -> None:
    alloc = StripAllocator(LAYOUT["channelTypes"])
    assert alloc.allocate_bus(_bus(None, "mono")) == 52
    assert alloc.allocate_bus(_bus(None, "stereo")) == 62
    assert alloc.allocate_bus(_bus(None, "mono")) == 53
    assert alloc.allocate_bus(_bus("aux", "stereo")) == 63


def test_stereo_matrixes_are_named_and_a_mono_matrix_has_no_strip() -> None:
    alloc = StripAllocator(LAYOUT["channelTypes"])
    assert [alloc.allocate_bus(_bus("matrix", "stereo")) for _ in range(3)] == [70, 71, None]
    # this console is set up with no mono matrixes at all, so there is nowhere to put one
    assert alloc.allocate_bus(_bus("matrix", "mono")) is None


def test_fx_sends_and_main_land_on_their_own_types() -> None:
    alloc = StripAllocator(LAYOUT["channelTypes"])
    assert [alloc.allocate_bus(_bus("fx_send", "stereo")) for _ in range(7)] == [
        *ST_FX_SEND,
        None,
    ]
    assert alloc.allocate_bus(_bus("main", "stereo")) == ST_MAIN


def test_dca_and_fx_return_types_are_found_by_name() -> None:
    alloc = StripAllocator(LAYOUT["channelTypes"])
    assert (alloc.single("dca")["offset"], alloc.single("dca")["count"]) == (73, 16)
    assert (alloc.single("fx return")["offset"], alloc.single("fx return")["count"]) == (46, 6)


def test_two_types_with_one_name_are_both_kept() -> None:
    """A mono and a stereo "Mix" must not overwrite each other (the old name-keyed dict did)."""
    layout = [
        {"name": "Mix", "offset": 0, "count": 2, "stereo": False, "type": 4},
        {"name": "Mix", "offset": 2, "count": 1, "stereo": True, "type": 4},
    ]
    alloc = StripAllocator(layout)
    assert alloc.allocate_bus(_bus(None, "mono")) == 0
    assert alloc.allocate_bus(_bus(None, "stereo")) == 2
    assert alloc.allocate_bus(_bus(None, "mono")) == 1


def test_a_real_aux_type_is_still_used_on_a_console_that_has_one() -> None:
    """The input-family guard is by type, not name: an "Aux" bus type is a normal target."""
    layout = [
        {"name": "Input", "offset": 0, "count": 8, "stereo": False, "type": 0},
        {"name": "Aux", "offset": 8, "count": 4, "stereo": False, "type": 1},
    ]
    assert StripAllocator(layout).allocate_bus(_bus("aux", "mono")) == 8


class _GldConsole:
    """A console reporting the GLD-80 layout; records every write."""

    def __init__(self) -> None:
        self.writes: list[tuple] = []
        self.names = {44: "ST1", 45: "ST2"}  # what the engineer named the stereo inputs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def check(self):
        return {"topState": "connected"}

    async def console_info(self):
        return {"currentModel": "GLD", "manufacturer": "Allen&Heath"}

    async def console_layout(self):
        return LAYOUT["channelTypes"]

    async def get_value(self, path):
        return self.names.get(int(path.split(".")[1]), "")

    async def set_value(self, path, value, value_format):
        self.writes.append(("param", path, value))

    async def routing_enums(self):
        return {}

    @staticmethod
    def normalise_socket(label):
        return "".join(ch for ch in str(label).lower() if ch.isalnum())

    async def get_channel(self, index):
        return {"name": "", "color": ""}

    async def set_name(self, index, name):
        self.writes.append(("name", index, name))

    async def set_color(self, index, color_id):
        self.writes.append(("color", index, color_id))


@pytest.fixture
def config() -> Config:
    return Config("ws://localhost/api/v1/ws/sync-utilities", "token", "http://127.0.0.1:8080")


async def test_apply_names_the_right_strips_on_a_gld(config, monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    console = _GldConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine = SyncEngine(config)
    engine.buses = [
        {"position": 0, "name": "Wedge 1", "role": "aux", "mode": "stereo", "color": ""},
        {"position": 1, "name": "Wedge 2", "role": "aux", "mode": "stereo", "color": ""},
        {"position": 2, "name": "Fill", "role": "aux", "mode": "mono", "color": ""},
        {"position": 3, "name": "Delay", "role": "matrix", "mode": "stereo", "color": ""},
    ]
    engine.dcas = [{"index": 1, "name": "Drums", "color": ""}]
    await engine.apply()
    written = {
        int(w[1].split(".")[1]): w[2] for w in console.writes if w[1].endswith("cfg.name")
    }
    assert written == {62: "Wedge 1", 63: "Wedge 2", 52: "Fill", 70: "Delay", 73: "Drums"}
    assert not STEREO_INPUTS & set(written)


def _pair_engine(*, stereo_link: bool, second_name: str = ""):
    """A fake engine holding one Stagewire stereo pair (ch 1 primary, ch 2 secondary)."""
    from types import SimpleNamespace

    desired = {
        1: {"name": "Keys", "stereo_role": "primary", "stereo_partner": 2},
        2: {"name": second_name, "stereo_role": "secondary", "stereo_partner": 1},
        3: {"name": "", "stereo_role": "", "stereo_partner": 0},
    }
    return SimpleNamespace(desired=desired, caps=SimpleNamespace(stereo_link=stereo_link))


def test_a_ganged_pair_gets_its_name_on_both_strips_when_the_console_cannot_link() -> None:
    from stagewire_link.plugins.mixing_station import _strip_name

    engine = _pair_engine(stereo_link=False)
    assert _strip_name(engine, 1, engine.desired[1]) == "Keys"
    assert _strip_name(engine, 2, engine.desired[2]) == "Keys"  # borrowed from the primary
    assert _strip_name(engine, 3, engine.desired[3]) == ""  # an unpaired blank stays blank


def test_a_name_given_to_the_second_leg_wins_and_a_linking_console_borrows_nothing() -> None:
    from stagewire_link.plugins.mixing_station import _strip_name

    own = _pair_engine(stereo_link=False, second_name="Keys R")
    assert _strip_name(own, 2, own.desired[2]) == "Keys R"
    linking = _pair_engine(stereo_link=True)  # the console shares the name itself
    assert _strip_name(linking, 2, linking.desired[2]) == ""


async def test_buses_with_no_strip_are_reported_in_the_error_line(config, monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    console = _GldConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine = SyncEngine(config)
    # the GLD has two stereo mixes and no mono matrixes, so the third stereo aux and the mono
    # matrix have nowhere to go
    engine.buses = [
        {"position": 0, "name": "Wedge 1", "role": "aux", "mode": "stereo", "color": ""},
        {"position": 1, "name": "Wedge 2", "role": "aux", "mode": "stereo", "color": ""},
        {"position": 2, "name": "Wedge 3", "role": "aux", "mode": "stereo", "color": ""},
        {"position": 3, "name": "Sub", "role": "matrix", "mode": "mono", "color": ""},
    ]
    error = await engine.apply()
    assert "2 bus(es) have no free strip" in error
    assert "Wedge 3" in error and "Sub" in error
    assert "Wedge 1" not in error


def test_native_stereo_inputs_take_two_channel_numbers_but_one_strip() -> None:
    """Stagewire numbers a GLD-80's ST 1 as 45/46 and ST 2 as 47/48 (as the desk labels them),
    while Mixing Station has one strip per stereo input (indexes 44 and 45)."""
    from stagewire_link.console_caps import ConsoleCaps, _parse_inputs

    caps = ConsoleCaps(**_parse_inputs(LAYOUT["channelTypes"]))
    assert (caps.mono_inputs, caps.stereo_inputs) == (44, (44, 45))
    assert [caps.strip_index(n) for n in (1, 44, 45, 46, 47, 48, 49)] == [0, 43, 44, None, 45, None, None]
    # a layout with no stereo input type (or an unprobed console) keeps channel N = strip N-1
    plain = ConsoleCaps(**_parse_inputs([{"name": "Input", "type": 0, "offset": 0, "count": 16}]))
    assert [plain.strip_index(n) for n in (1, 17, 18)] == [0, 16, 17]
    assert ConsoleCaps().strip_index(47) == 46
    # meters and mutes: both legs of a stereo input read its strip; past the last one, nothing
    assert [caps.input_strip(n) for n in (1, 44, 45, 46, 47, 48, 49)] == [0, 43, 44, 44, 45, 45, None]
    assert [plain.input_strip(n) for n in (1, 17)] == [0, 16]


async def test_apply_names_st1_and_st2_on_the_gld_stereo_input_strips(config, monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    console = _GldConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine = SyncEngine(config)
    engine.desired = {
        1: {"name": "Kick", "color": ""},
        45: {"name": "Playback", "color": ""},
        47: {"name": "Laptop", "color": ""},
    }
    await engine.apply()
    written = {
        int(w[1].split(".")[1]): w[2] for w in console.writes if w[1].endswith("cfg.name")
    }
    # ST 1 (45) and ST 2 (47) land on the two stereo input strips; index 46 is an FX return and
    # must never get a channel name
    assert written == {0: "Kick", 44: "Playback", 45: "Laptop"}


async def test_clear_stale_keeps_names_typed_on_the_stereo_inputs(config, monkeypatch, tmp_path) -> None:
    """Issue #312: ST 1 / ST 2 keep the names the engineer typed on the desk unless the channel
    list names them, and an unprobed engine still finds them from the layout."""
    monkeypatch.chdir(tmp_path)
    console = _GldConsole()
    console.names = {0: "Kick", 3: "Old", 44: "ST1", 45: "ST2", 52: "Old mix"}
    engine = SyncEngine(config)
    assert not engine.caps.stereo_inputs  # never probed
    engine.desired = {1: {"name": "Kick", "color": ""}}
    cleared = await engine.clear_stale(console)
    blanked = {int(w[1].split(".")[1]) for w in console.writes if w[2] == ""}
    assert blanked == {3, 52}
    assert cleared == 2


async def test_a_stereo_input_the_list_names_is_written_not_cleared(config, monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    console = _GldConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine = SyncEngine(config)
    engine.desired = {45: {"name": "Playback", "color": ""}}
    await engine.apply()
    console.writes.clear()
    await engine.clear_stale(console)
    assert not [w for w in console.writes if w[1] in ("ch.44.cfg.name", "ch.45.cfg.name")]


async def test_an_st_placeholder_never_replaces_the_name_typed_on_the_desk(config, monkeypatch, tmp_path) -> None:
    """A row the list made for ST 1 keeps "ST 1" until someone names it; Link must not write that
    over "Playback" on the desk. A real name is written, and a mono strip still gets "Ch 3"."""
    monkeypatch.chdir(tmp_path)
    console = _GldConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine = SyncEngine(config)
    engine.desired = {
        3: {"name": "Ch 3", "color": ""},
        45: {"name": "ST 1", "color": ""},
        47: {"name": "Laptop", "color": ""},
    }
    await engine.apply()
    written = {
        int(w[1].split(".")[1]): w[2] for w in console.writes if w[1].endswith("cfg.name")
    }
    assert written == {2: "Ch 3", 45: "Laptop"}
