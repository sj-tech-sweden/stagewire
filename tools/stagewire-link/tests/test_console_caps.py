"""Mixer-agnostic behaviour: Link reads what the console supports instead of assuming a GLD.

The CQ data below is what a live CQ-18T returned from Mixing Station (palette, routing sources,
parameter list); the GLD data follows the labels the existing routing tests assume.
"""

from dataclasses import replace

import pytest

from stagewire_link.colors import map_palette_colour
from stagewire_link.config import Config
from stagewire_link.console_caps import ConsoleCaps, probe
from stagewire_link.engine import SyncEngine

CQ_PALETTE = [
    {"name": n, "id": i}
    for i, n in enumerate(["White", "Red", "Orange", "Yellow", "Green", "Blue", "Purple"])
]
CQ_TREE = {
    **{f"headamp.{i}": ["gain", "+48v"] for i in range(16)},
    "ch.0.headamp": ["gain"],
    "ch.0.grp.dca": ["0", "1", "2", "3"],
    **{f"ch.0.mix.sends.{i}": ["lvl"] for i in range(9)},
}
CQ_DEFS = {
    "ch.0.cfg.color": {"enums": CQ_PALETTE},
    "ch.0.mix.sends.0.tap": {"enums": [{"name": "Pre Fader", "id": 4}, {"name": "Post Fader", "id": 5}]},
    "ch.0.routing.srcCfg.0": {"enums": [{"name": "Local - Analog", "id": 0}, {"name": "Local - SD/USB", "id": 1}]},
}
GLD_TREE = {
    "ch.0.headamp": ["gain", "+48v"],
    "ch.0.grp.dca": [str(i) for i in range(16)],
    **{f"ch.0.mix.sends.{i}": ["lvl"] for i in range(18)},
}
GLD_DEFS = {
    "ch.0.cfg.color": {"enums": [{"name": f"Colour {i}", "id": i} for i in range(8)]},
    "ch.0.routing.srcCfg.0": {
        "enums": [
            {"name": "None - None", "id": 0},
            {"name": "dSnake - dSnake 1", "id": 1},
            {"name": "dSnake - dSnake 2", "id": 2},
            {"name": "Local - Lcl 41", "id": 49},
            {"name": "Local - Lcl 42", "id": 50},
        ]
    },
}


class ProbeConsole:
    """Just the read calls ``probe`` makes."""

    def __init__(self, tree, definitions, *, info=None) -> None:
        self.tree, self.definitions, self.info = tree, definitions, info or {}

    async def parameter_tree(self):
        if self.tree is None:
            raise RuntimeError("old Mixing Station")
        return self.tree

    async def parameter_definition(self, path):
        return self.definitions.get(path)

    async def console_info(self):
        return self.info


CQ_INFO = {"manufacturer": "Allen&Heath", "currentModel": "CQ-18", "firmwareVersion": "1.2"}


async def test_cq_probe_reads_palette_48v_counts_and_no_patch_matrix() -> None:
    caps = await probe(ProbeConsole(CQ_TREE, CQ_DEFS), CQ_INFO)
    assert caps.model == "Allen&Heath CQ-18"
    assert caps.phantom == "headamp"
    assert caps.phantom_path(0) == "headamp.0.%2B48v"
    assert caps.phantom_path(16) is None  # a stereo strip has no preamp
    assert (caps.dca_count, caps.send_count) == (4, 9)
    assert caps.patch == "source"  # only Analog / SD-USB per channel
    # palette names decide the ids, not the GLD table: blue is 5 on a CQ, white is 0
    assert caps.color_id("#039be5") == 5
    assert caps.color_id("#ffffff") == 0
    assert caps.color_id("#f9a825") == 2  # amber -> Orange
    assert caps.color_id("#42a45c") == 4  # green exists on a CQ (the GLD table skipped it)
    assert caps.summary()["colors"][:2] == ["White", "Red"]


async def test_qu16_source_switch_is_not_a_patch_matrix() -> None:
    """Real Qu-16 routing: Local / dSnake / USB, no numbered sockets (read from an offline Qu16)."""
    defs = {
        **CQ_DEFS,
        "ch.0.routing.srcCfg.0": {
            "enums": [
                {"name": "Local - Local", "id": 0},
                {"name": "dSnake - dSnake", "id": 1},
                {"name": "USB - USB", "id": 2},
            ]
        },
        # the Qu palette also has inverted variants and extra colours
        "ch.0.cfg.color": {
            "enums": [{"name": "Red", "id": 1}, {"name": "Blue", "id": 4}, {"name": "Red Inv", "id": 9}, {"name": "Orange", "id": 17}]
        },
    }
    caps = await probe(ProbeConsole({"ch.0.headamp": ["gain", "+48v"], "ch.0.grp.dca": list("0123")}, defs))
    assert caps.patch == "source" and caps.sockets == {}
    assert caps.color_id("#f9a825") == 17  # Orange exists on a Qu
    assert caps.color_id("#e53935") == 1  # plain Red, not "Red Inv"
    assert caps.phantom_path(0) == "ch.0.headamp.%2B48v"


async def test_gld_probe_keeps_the_gld_behaviour() -> None:
    caps = await probe(ProbeConsole(GLD_TREE, GLD_DEFS), {"manufacturer": "Allen&Heath", "currentModel": "GLD"})
    assert caps.phantom_path(3) == "ch.3.headamp.%2B48v"
    assert (caps.dca_count, caps.send_count) == (16, 18)
    assert caps.patch == "matrix"
    # unnamed palette ("Colour 3") falls back to the confirmed GLD ids
    assert caps.color_id("#e53935") == 1 and caps.color_id("#039be5") == 4
    # the local offset is detected from the labels (first Lcl is 41 -> offset 40), not configured
    assert caps.resolve_socket("Local", 1) == 49
    assert caps.resolve_socket("dSnake", 2) == 2
    assert caps.resolve_socket("Local", 9) is None


async def test_probe_never_raises_and_falls_back_to_legacy_values() -> None:
    caps = await probe(ProbeConsole(None, {}), {})
    legacy = ConsoleCaps()
    assert (caps.phantom, caps.dca_count, caps.send_count) == (legacy.phantom, 16, 18)
    assert caps.color_id("#e53935") == 1  # old GLD table


def test_palette_colour_skips_colours_the_console_does_not_have() -> None:
    reduced = [("White", 0), ("Red", 1)]
    assert map_palette_colour("#e53935", reduced) == 1
    assert map_palette_colour("#039be5", reduced) is None  # no blue: leave the strip alone


class CQConsole:
    """Applies against a CQ: records writes, serves the probe data."""

    def __init__(self) -> None:
        self.writes: list[tuple] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def check(self):
        return {"topState": "connected"}

    async def console_info(self):
        return CQ_INFO

    async def parameter_tree(self):
        return CQ_TREE

    async def parameter_definition(self, path):
        return CQ_DEFS.get(path)

    async def get_value(self, path):
        return False if path.endswith("%2B48v") or ".grp.dca." in path else None

    async def get_channel(self, index):
        return {"name": "", "color": 0}

    async def name_constraints(self, path):
        return 6, True

    async def set_value(self, path, value, value_format):
        self.writes.append((path, value))

    async def routing_enums(self):  # must not be asked for on a console without a patch matrix
        raise AssertionError("patch sync must be skipped on a CQ")

    async def console_layout(self):
        return []

    async def console_information(self):
        return {"channelTypes": [], "dbfsOffset": 18.0}  # as the CQ-18 fixture reports it

    @staticmethod
    def normalise_socket(label):
        return "".join(ch for ch in str(label).lower() if ch.isalnum())


async def test_apply_on_a_cq_uses_its_palette_48v_path_and_skips_patch(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    console = CQConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    config = replace(
        Config("ws://localhost/api/v1/ws/sync-utilities", "token", "http://127.0.0.1:8080"),
        sync_48v=True,
        sync_dca=True,
        sync_patch=True,
    )
    engine = SyncEngine(config)
    engine.desired = {
        1: {"name": "Kick", "color": "#039be5", "phantom_power": True, "dca": [1], "patch": "xlr3"},
    }
    assert await engine.apply() == ""
    assert ("ch.0.cfg.color", 5) in console.writes  # Blue on a CQ, not the GLD id 4 (green)
    assert ("headamp.0.%2B48v", True) in console.writes  # not ch.0.headamp
    assert ("ch.0.grp.dca.1", True) in console.writes
    assert not any(path.startswith("ch.0.grp.dca.4") for path, _ in console.writes)  # only 4 DCAs
    assert engine.caps.patch == "source"
    assert engine.caps.dbfs_offset == 18.0  # full scale for the clip warning (issue #347)


async def test_a_second_apply_does_not_probe_again_but_a_new_mixer_does(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    console = CQConsole()
    calls = []
    original = console.parameter_tree

    async def counting():
        calls.append(1)
        return await original()

    console.parameter_tree = counting
    engine = SyncEngine(Config("ws://x/ws", "token", "http://127.0.0.1:8080"))
    assert await engine._ensure_caps(console) is True
    assert await engine._ensure_caps(console) is False
    assert len(calls) == 1
    console.console_info = lambda: _async({**CQ_INFO, "currentModel": "CQ-20"})
    assert await engine._ensure_caps(console) is True
    assert len(calls) == 2


async def _async(value):
    return value


def test_hello_reports_console_capabilities_and_protocol_8() -> None:
    engine = SyncEngine(Config("ws://x/ws", "token", "http://127.0.0.1:8080"))
    payload = engine._hello_payload("Allen&Heath CQ-18")
    from stagewire_link.engine import LINK_PROTOCOL

    assert payload["capabilities"]["protocol"] == LINK_PROTOCOL
    # the version shown on the Link utilities page is the protocol number, not a fixed 0.1.0
    assert payload["version"] == str(LINK_PROTOCOL)
    assert set(payload["capabilities"]["console"]) >= {"model", "colors", "phantom", "dca", "sends", "patch"}


@pytest.mark.parametrize("prefix,number,expected", [("dSnake", 1, 1), ("Local", 2, 50)])
def test_route_id_prefers_the_labels_the_console_lists(prefix, number, expected) -> None:
    engine = SyncEngine(Config("ws://x/ws", "token", "http://127.0.0.1:8080", routing_prefix="Elsewhere", routing_local_offset=7))
    from stagewire_link.console_caps import _parse_sockets

    kind, sockets = _parse_sockets(GLD_DEFS["ch.0.routing.srcCfg.0"]["enums"])
    engine.caps = ConsoleCaps(patch=kind, sockets=sockets, probed=True)
    wanted = {"patch_family": prefix, "patch_label": f"In {number}", "patch": f"x{number}"}
    # the configured prefix/offset (Elsewhere, 7) are ignored when the console lists its sockets
    assert engine._route_id(CQConsole(), {}, wanted) == expected


QU_DEFS = {
    **CQ_DEFS,
    "ch.0.routing.srcCfg.0": {
        "enums": [
            {"name": "Local - Local", "id": 0},
            {"name": "dSnake - dSnake", "id": 1},
            {"name": "USB - USB", "id": 2},
        ]
    },
}


class QuConsole(CQConsole):
    """A Qu-16: Local / dSnake / USB per input, 48V on ch.N.headamp."""

    def __init__(self, source: float = 0.0) -> None:
        super().__init__()
        self.source = source

    async def parameter_tree(self):
        return {"ch.0.headamp": ["gain", "+48v"], "ch.0.grp.dca": list("0123")}

    async def parameter_definition(self, path):
        return QU_DEFS.get(path)

    async def console_info(self):
        return {"manufacturer": "Allen&Heath", "currentModel": "Qu16", "firmwareVersion": "1.0"}

    async def get_value(self, path):
        return self.source if path.endswith("srcCfg.0") else False


async def _apply_on_qu(monkeypatch, tmp_path, wanted: dict, source: float = 0.0) -> QuConsole:
    monkeypatch.chdir(tmp_path)
    console = QuConsole(source)
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    engine = SyncEngine(replace(Config("ws://x/ws", "token", "http://127.0.0.1:8080"), sync_patch=True, sync_48v=False, sync_dca=False))
    engine.desired = {1: {"name": "", "color": "", **wanted}}
    assert await engine.apply() == ""
    return console


async def test_qu_input_switches_to_dsnake_when_stagewire_cables_it_there(monkeypatch, tmp_path) -> None:
    console = await _apply_on_qu(monkeypatch, tmp_path, {"patch": "xlr3", "patch_family": "dSnake"})
    assert ("ch.0.routing.srcCfg.0", 1) in console.writes


async def test_qu_input_switches_back_to_local_for_a_local_connector(monkeypatch, tmp_path) -> None:
    console = await _apply_on_qu(monkeypatch, tmp_path, {"patch": "xlr1", "patch_family": "Local"}, source=1.0)
    assert ("ch.0.routing.srcCfg.0", 0) in console.writes


async def test_qu_device_name_decides_when_no_cable_is_drawn(monkeypatch, tmp_path) -> None:
    console = await _apply_on_qu(monkeypatch, tmp_path, {"patch": "xlr3", "patch_device": "AR2412"})
    assert ("ch.0.routing.srcCfg.0", 1) in console.writes


async def test_qu_input_is_left_alone_when_the_patch_origin_is_unknown(monkeypatch, tmp_path) -> None:
    """No family and no recognisable device: do not guess (the config default is dSnake)."""
    console = await _apply_on_qu(monkeypatch, tmp_path, {"patch": "xlr3", "patch_label": "In 3"}, source=2.0)
    assert not any(path.endswith("srcCfg.0") for path, _ in console.writes)


async def test_qu_probe_lists_the_source_choices_for_the_ui() -> None:
    caps = await probe(ProbeConsole({"ch.0.headamp": ["+48v"]}, QU_DEFS))
    assert caps.summary()["sources"] == ["Local", "dSnake", "USB"]
    assert caps.resolve_source("dsnakeexp") == 1 and caps.resolve_source("local") == 0
    assert caps.resolve_source("usb") is None  # playback is never chosen from a patch


async def test_cq_local_connector_maps_to_analog_not_sd_usb() -> None:
    caps = await probe(ProbeConsole(CQ_TREE, CQ_DEFS), CQ_INFO)
    assert caps.resolve_source("local") == 0  # "Local - Analog"
    assert caps.resolve_source("dsnake") is None  # a CQ has no dSnake input


class GLDConsole(CQConsole):
    """A GLD-like console: preamps belong to the patched socket, so ``ch.N.headamp`` follows routing."""

    async def parameter_tree(self):
        return GLD_TREE

    async def parameter_definition(self, path):
        return GLD_DEFS.get(path)

    async def console_info(self):
        return {"manufacturer": "Allen&Heath", "currentModel": "GLD", "firmwareVersion": "1.0"}

    async def get_value(self, path):
        if path.endswith("srcCfg.0"):
            return 1.0
        return False

    async def routing_enums(self):
        return {"dsnake02": 2}


async def test_patch_is_written_before_48v(monkeypatch, tmp_path) -> None:
    """Regression (found on a live offline GLD): 48V written before the patch landed on the old socket."""
    monkeypatch.chdir(tmp_path)
    console = GLDConsole()
    monkeypatch.setattr("stagewire_link.engine.MixingStationClient", lambda *_a, **_k: console)
    config = replace(
        Config("ws://x/ws", "token", "http://127.0.0.1:8080"), sync_48v=True, sync_dca=False, sync_patch=True
    )
    engine = SyncEngine(config)
    engine.desired = {
        1: {"name": "", "color": "", "phantom_power": True, "patch": "xlr2", "patch_label": "In 2", "patch_family": "dSnake"}
    }
    assert await engine.apply() == ""
    paths = [path for path, _ in console.writes]
    assert paths.index("ch.0.routing.srcCfg.0") < paths.index("ch.0.headamp.%2B48v")


async def test_failed_probe_is_not_cached_and_reports_unprobed() -> None:
    """A transient failure must be retried on the next apply, not freeze the GLD defaults."""
    console = CQConsole()
    fail = {"on": True}
    original = console.parameter_tree

    async def flaky():
        if fail["on"]:
            raise RuntimeError("Mixing Station busy")
        return await original()

    console.parameter_tree = flaky
    engine = SyncEngine(Config("ws://x/ws", "token", "http://127.0.0.1:8080"))
    await engine._ensure_caps(console)
    assert engine.caps.probed is False and engine.caps.summary()["probed"] is False
    fail["on"] = False
    assert await engine._ensure_caps(console) is True  # retried for the same mixer
    assert engine.caps.probed is True and engine.caps.phantom == "headamp"
    assert await engine._ensure_caps(console) is False  # now cached
