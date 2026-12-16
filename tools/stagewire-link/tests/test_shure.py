"""Shure wireless integration (issue #198) tests for Stagewire Link.

Network is exercised two ways: a real local asyncio TCP server (start_server)
speaking CRLF-terminated ``< ... >`` frames for the client round-trips, and
fake clients / UDP endpoints (monkeypatched) for the plugin and discovery. No
test opens a real Shure device or UDP broadcast.
"""

from __future__ import annotations

import asyncio
from typing import ClassVar, Self

import pytest

from stagewire_link import shure_client, status
from stagewire_link.config import Config
from stagewire_link.plugins import get_plugin
from stagewire_link.plugins import shure as shure_plugin
from stagewire_link.plugins.base import PluginContext
from stagewire_link.plugins.shure import ShurePlugin
from stagewire_link.shure_client import (
    DISCOVERY_PROBE,
    MODEL_NAME_LIMITS,
    SHURE_PORT,
    ScanRangeError,
    ShureClientError,
    ShureReceiverClient,
    discover_receivers,
    fit_chan_name,
    parse_reply,
    parse_sample,
    parse_scan_ranges,
    probe_receiver,
    sweep_receivers,
)

# --- fit_chan_name ----------------------------------------------------------------------------


def test_fit_chan_name_transliterates_to_ascii() -> None:
    assert fit_chan_name("Björn") == "Bjorn"
    assert fit_chan_name("Röda") == "Roda"
    assert fit_chan_name("Öga") == "Oga"
    assert fit_chan_name("Åsa") == "Asa"


def test_fit_chan_name_truncates_to_the_model_limit() -> None:
    assert fit_chan_name("ABCDEFGHIJ", "ULXD4Q") == "ABCDEFGH"
    assert fit_chan_name("ABCDEFGHIJ", None) == "ABCDEFGH"
    assert fit_chan_name("  ABCDEFGHIJ  ") == "ABCDEFGH"


def test_fit_chan_name_strips_unsafe_characters_and_collapses_space() -> None:
    assert fit_chan_name("Vocal\x01Mic") == "VocalMic"
    assert fit_chan_name("A\tB") == "AB"
    assert fit_chan_name("Vo🎤cal") == "Vocal"
    assert fit_chan_name("A   B") == "A B"


def test_fit_chan_name_returns_empty_when_nothing_survives() -> None:
    assert fit_chan_name("日本語") == ""
    assert fit_chan_name("🎤") == ""
    assert fit_chan_name("   ") == ""


def test_fit_chan_name_uses_the_longest_matching_model_prefix(monkeypatch) -> None:
    monkeypatch.setattr(
        shure_client,
        "MODEL_NAME_LIMITS",
        {"ULXD": 6, "ULXD4Q": 3, "AD": 4, "AD4Q": 2, "default": 8},
    )
    assert fit_chan_name("ABCDEFGH", "ULXD4Q") == "ABC"  # ULXD4Q wins -> 3
    assert fit_chan_name("ABCDEFGH", "ULXD4") == "ABCDEF"  # ULXD -> 6
    assert fit_chan_name("ABCDEFGH", "AD4Q") == "AB"  # AD4Q -> 2
    assert fit_chan_name("ABCDEFGH", "QLXD4") == "ABCDEFGH"  # default -> 8
    assert fit_chan_name("ABCDEFGH", None) == "ABCDEFGH"


def test_model_name_limits_expose_a_default() -> None:
    assert MODEL_NAME_LIMITS["default"] == 8
    assert {"ULXD", "QLXD", "AD", "AD4Q", "SLXD", "SLXD4"} <= set(MODEL_NAME_LIMITS)


# --- parse_reply / parse_sample ---------------------------------------------------------------


def test_parse_reply_handles_braced_and_bare_values() -> None:
    assert parse_reply("< REP 1 CHAN_NAME {Vocal} >") == (1, "CHAN_NAME", "Vocal")
    assert parse_reply("< REP 0 MODEL ULXD4Q >") == (0, "MODEL", "ULXD4Q")
    assert parse_reply("< REP 2 CHAN_NAME {Vocal Mic} >") == (
        2,
        "CHAN_NAME",
        "Vocal Mic",
    )
    assert parse_reply("REP 3 RF_BAND H50") == (3, "RF_BAND", "H50")


def test_parse_reply_returns_none_for_non_rep_or_malformed_lines() -> None:
    assert parse_reply("< SAMPLE 1 AUDIO_LVL 42 RF_LVL 88 >") is None
    assert parse_reply("< SET 1 CHAN_NAME {V} >") is None
    assert parse_reply("< REP x CHAN_NAME {V} >") is None
    assert parse_reply("") is None
    assert parse_reply("garbage") is None


def test_parse_sample_handles_keyed_form() -> None:
    assert parse_sample("< SAMPLE 1 AUDIO_LVL 42 RF_LVL 88 >") == {
        "channel": 1,
        "audio_lvl": 42,
        "rf_lvl": 88,
    }


def test_parse_sample_handles_positional_form() -> None:
    assert parse_sample("< SAMPLE 2 10 90 >") == {
        "channel": 2,
        "audio_lvl": 10,
        "rf_lvl": 90,
    }


def test_parse_sample_is_tolerant_of_partial_and_missing_levels() -> None:
    assert parse_sample("< SAMPLE 3 AUDIO_LVL 7 >") == {
        "channel": 3,
        "audio_lvl": 7,
        "rf_lvl": None,
    }
    assert parse_sample("< SAMPLE >") == {
        "channel": 0,
        "audio_lvl": None,
        "rf_lvl": None,
    }


def test_parse_sample_returns_none_for_non_sample_lines() -> None:
    assert parse_sample("< REP 1 CHAN_NAME {Vocal} >") is None
    assert parse_sample("") is None
    assert parse_sample("garbage") is None


# --- ShureReceiverClient (real local TCP server) -----------------------------------------------


class FakeShureServer:
    """A CRLF line-framed Shure TCP server used by the client round-trips."""

    def __init__(
        self,
        replies: dict[str, str] | None = None,
        samples: list[str] | None = None,
        drop: set[str] | None = None,
        silent: bool = False,
    ) -> None:
        self.replies = dict(replies or {})
        self.samples = list(samples or [])
        self.drop = set(drop or [])
        self.silent = silent
        self.frames: list[bytes] = []
        self._server: asyncio.AbstractServer | None = None

    @property
    def port(self) -> int:
        assert self._server is not None
        return self._server.sockets[0].getsockname()[1]

    async def __aenter__(self) -> Self:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        return self

    async def __aexit__(self, *args) -> None:
        assert self._server is not None
        self._server.close()
        await self._server.wait_closed()

    async def _handle(self, reader, writer) -> None:
        try:
            while True:
                try:
                    frame = await asyncio.wait_for(reader.readline(), 2.0)
                except (TimeoutError, asyncio.IncompleteReadError):
                    break
                if not frame:
                    break
                self.frames.append(frame)
                if self.silent:
                    continue
                text = frame.decode("ascii", errors="replace").strip()
                if text in self.drop:
                    continue
                reply = self.replies.get(text) or self._generic_reply(text)
                if reply is not None:
                    writer.write(reply.encode("ascii") + b"\r\n")
                    await writer.drain()
                if "METER_RATE" in text:
                    for line in self.samples:
                        writer.write(line.encode("ascii") + b"\r\n")
                        await writer.drain()
                    self.samples.clear()
        finally:
            writer.close()

    @staticmethod
    def _generic_reply(text: str) -> str | None:
        inner = text.strip().strip("<>").strip()
        tokens = inner.split()
        if len(tokens) >= 3 and tokens[0].upper() in ("GET", "SET"):
            return f"< REP {tokens[1]} {tokens[2]} {' '.join(tokens[3:])} >"
        return None


async def test_client_sends_get_frame_and_parses_reply() -> None:
    server = FakeShureServer(
        replies={"< GET 1 CHAN_NAME >": "< REP 1 CHAN_NAME {Vocal} >"}
    )
    async with server, ShureReceiverClient("127.0.0.1", server.port) as client:
        assert await client.get(1, "CHAN_NAME") == "Vocal"
    assert server.frames == [b"< GET 1 CHAN_NAME >\r\n"]


async def test_client_set_chan_name_sends_exact_braced_bytes() -> None:
    server = FakeShureServer(
        replies={"< SET 1 CHAN_NAME {Vocal} >": "< REP 1 CHAN_NAME {Vocal} >"}
    )
    async with server, ShureReceiverClient("127.0.0.1", server.port) as client:
        assert await client.set_chan_name(1, "Vocal") is True
    assert server.frames == [b"< SET 1 CHAN_NAME {Vocal} >\r\n"]
    assert server.frames[0].decode().strip() == "< SET 1 CHAN_NAME {Vocal} >"


async def test_set_chan_name_empty_fitted_name_writes_nothing() -> None:
    server = FakeShureServer()
    async with server, ShureReceiverClient("127.0.0.1", server.port) as client:
        assert await client.set_chan_name(1, "日本語") is False
    assert server.frames == []


async def test_command_does_not_double_wrap_an_already_framed_text() -> None:
    server = FakeShureServer(replies={"< GET 0 MODEL >": "< REP 0 MODEL ULXD4Q >"})
    async with server, ShureReceiverClient("127.0.0.1", server.port) as client:
        assert await client.get(0, "MODEL") == "ULXD4Q"
        assert await client.command("< GET 0 MODEL >") == "< REP 0 MODEL ULXD4Q >"
    assert server.frames == [b"< GET 0 MODEL >\r\n", b"< GET 0 MODEL >\r\n"]


async def test_get_channel_status_collects_all_params_and_converts_khz() -> None:
    replies = {
        "< GET 1 AUDIO_LVL >": "< REP 1 AUDIO_LVL 42 >",
        "< GET 1 RF_LVL >": "< REP 1 RF_LVL 88 >",
        "< GET 1 BATT_BARS >": "< REP 1 BATT_BARS 4 >",
        "< GET 1 FREQUENCY >": "< REP 1 FREQUENCY 512250 >",
        "< GET 1 GROUP_CHAN >": "< REP 1 GROUP_CHAN G:12 >",
        "< GET 1 CHAN_NAME >": "< REP 1 CHAN_NAME {Vocal} >",
        "< GET 1 ENCRYPTION >": "< REP 1 ENCRYPTION OFF >",
        "< GET 1 DANTE >": "< REP 1 DANTE ON >",
    }
    server = FakeShureServer(replies=replies)
    async with server, ShureReceiverClient("127.0.0.1", server.port) as client:
        result = await client.get_channel_status(1)
    assert result == {
        "channel": 1,
        "audio_lvl": 42,
        "rf_lvl": 88,
        "battery_bars": 4,
        "frequency_mhz": 512.25,
        "group_channel": "G:12",
        "chan_name": "Vocal",
        "encryption": "OFF",
        "dante": "ON",
    }


async def test_get_channel_status_collects_partial_when_a_param_fails() -> None:
    replies = {
        "< GET 1 AUDIO_LVL >": "< REP 1 AUDIO_LVL 42 >",
        "< GET 1 RF_LVL >": "< REP 1 RF_LVL 88 >",
        "< GET 1 GROUP_CHAN >": "< REP 1 GROUP_CHAN G:12 >",
        "< GET 1 CHAN_NAME >": "< REP 1 CHAN_NAME {Vocal} >",
        "< GET 1 ENCRYPTION >": "< REP 1 ENCRYPTION OFF >",
        "< GET 1 DANTE >": "< REP 1 DANTE ON >",
    }
    server = FakeShureServer(replies=replies, drop={"< GET 1 FREQUENCY >"})
    async with (
        server,
        ShureReceiverClient("127.0.0.1", server.port, timeout=0.1) as client,
    ):
        result = await client.get_channel_status(1)
    assert result["channel"] == 1
    assert result["audio_lvl"] == 42
    assert result["rf_lvl"] == 88
    assert result["frequency_mhz"] is None  # dropped param, no raise
    assert result["group_channel"] == "G:12"  # later params still collected


async def test_device_info_reads_identity_fields() -> None:
    replies = {
        "< GET 0 MODEL >": "< REP 0 MODEL ULXD4Q >",
        "< GET 0 FW_VER >": "< REP 0 FW_VER 1.2.3 >",
        "< GET 0 RF_BAND >": "< REP 0 RF_BAND H50 >",
        "< GET 0 SERIAL_NUM >": "< REP 0 SERIAL_NUM SN123 >",
    }
    server = FakeShureServer(replies=replies)
    async with server, ShureReceiverClient("127.0.0.1", server.port) as client:
        info = await client.device_info()
    assert info == {
        "model": "ULXD4Q",
        "firmware": "1.2.3",
        "rf_band": "H50",
        "serial": "SN123",
    }


async def test_enable_metering_then_read_sample() -> None:
    server = FakeShureServer(
        replies={"< SET 0 METER_RATE 100 >": "< REP 0 METER_RATE 100 >"},
        samples=["< SAMPLE 1 AUDIO_LVL 55 RF_LVL 66 >"],
    )
    async with server, ShureReceiverClient("127.0.0.1", server.port) as client:
        await client.enable_metering(100)
        sample = await client.read_sample()
    assert sample == {"channel": 1, "audio_lvl": 55, "rf_lvl": 66}
    assert server.frames == [b"< SET 0 METER_RATE 100 >\r\n"]


async def test_command_raises_shure_client_error_on_timeout() -> None:
    server = FakeShureServer(silent=True)
    async with (
        server,
        ShureReceiverClient("127.0.0.1", server.port, timeout=0.05) as client,
    ):
        with pytest.raises(ShureClientError):
            await client.get(1, "CHAN_NAME")


async def test_close_is_idempotent() -> None:
    server = FakeShureServer()
    async with server:
        client = ShureReceiverClient("127.0.0.1", server.port)
        await client.connect()
        await client.close()
        await client.close()  # second close must not raise


# --- discover_receivers (fake UDP endpoint) ----------------------------------------------------


class FakeUdpEndpoint:
    """Minimal async UDP endpoint with scripted replies (atem_discovery style)."""

    def __init__(
        self, replies: list[tuple[bytes, tuple[str, int]]] | None = None
    ) -> None:
        self.replies = list(replies or [])
        self.sent: list[tuple[bytes, tuple[str, int]]] = []
        self.closed = False

    async def sendto(self, data: bytes, address: tuple[str, int]) -> None:
        self.sent.append((data, address))

    async def recvfrom(self) -> tuple[bytes, tuple[str, int]]:
        if not self.replies:
            raise TimeoutError
        return self.replies.pop(0)

    def close(self) -> None:
        self.closed = True


def _discovery_line(
    ip: str, model: str, band: str, fw: str, count: int
) -> tuple[bytes, tuple[str, int]]:
    payload = (
        f"< REP 0 MODEL {model} RF_BAND {band} FW_VER {fw} CHANNEL_COUNT {count} >"
    )
    return payload.encode("ascii"), (ip, SHURE_PORT)


async def test_discover_receivers_parses_replies_and_dedupes_by_ip() -> None:
    first = _discovery_line("192.168.1.10", "ULXD4Q", "H50", "1.2.3", 4)
    second = _discovery_line("192.168.1.11", "QLXD4", "G50", "2.0", 1)
    endpoint = FakeUdpEndpoint([first, first, second])
    devices = await discover_receivers(timeout=0.2, endpoint_factory=lambda: endpoint)
    assert endpoint.closed
    assert devices == [
        {
            "identifier": "192.168.1.10",
            "ip": "192.168.1.10",
            "model": "ULXD4Q",
            "rf_band": "H50",
            "channel_count": 4,
            "firmware": "1.2.3",
        },
        {
            "identifier": "192.168.1.11",
            "ip": "192.168.1.11",
            "model": "QLXD4",
            "rf_band": "G50",
            "channel_count": 1,
            "firmware": "2.0",
        },
    ]
    assert (DISCOVERY_PROBE, ("<broadcast>", SHURE_PORT)) in endpoint.sent
    assert (DISCOVERY_PROBE, ("255.255.255.255", SHURE_PORT)) in endpoint.sent


async def test_discover_receivers_infers_channel_count_when_omitted() -> None:
    payload = b"< REP 0 MODEL AD4Q RF_BAND G57 FW_VER 3.0 >"
    endpoint = FakeUdpEndpoint([(payload, ("10.0.0.5", SHURE_PORT))])
    devices = await discover_receivers(timeout=0.05, endpoint_factory=lambda: endpoint)
    assert devices[0]["model"] == "AD4Q"
    assert devices[0]["channel_count"] == 4


async def test_discover_receivers_returns_empty_when_nothing_answers() -> None:
    endpoint = FakeUdpEndpoint([])
    assert (
        await discover_receivers(timeout=0.05, endpoint_factory=lambda: endpoint) == []
    )
    assert endpoint.closed


async def test_discover_receivers_never_raises_on_endpoint_failure() -> None:
    def fail() -> None:
        raise OSError("no broadcast permission")

    assert await discover_receivers(timeout=0.05, endpoint_factory=fail) == []


# --- ShurePlugin (fake client, no network) -----------------------------------------------------


class FakeReceiverClient:
    """Engine-level stand-in: records writes, never touches the network."""

    instances: ClassVar[list[FakeReceiverClient]] = []
    fail_writes = False
    connect_fail = False

    def __init__(self, host: str, port: int = SHURE_PORT, timeout: float = 2.0) -> None:
        self.host = host
        self.port = port
        self.writes: list[tuple[int, str, str | None]] = []
        self.meter_rates: list[int] = []
        self.instances.append(self)

    async def __aenter__(self) -> Self:
        if type(self).connect_fail:
            raise ShureClientError("unreachable")
        return self

    async def __aexit__(self, *args) -> None:
        return None

    async def set_chan_name(
        self, channel: int, name: str, model: str | None = None
    ) -> bool:
        if type(self).fail_writes:
            raise ShureClientError("write failed")
        self.writes.append((channel, name, model))
        return True

    async def device_info(self) -> dict:
        return {
            "model": "ULXD4Q",
            "firmware": "1.2.3",
            "rf_band": "H50",
            "serial": "SN1",
        }

    async def get_channel_status(self, channel: int) -> dict:
        return {
            "channel": channel,
            "audio_lvl": 42,
            "rf_lvl": 88,
            "frequency_mhz": 512.25,
            "group_channel": "G:12",
            "chan_name": "Vocal",
            "encryption": "OFF",
            "dante": "ON",
        }

    async def enable_metering(self, rate_ms: int = 100) -> None:
        self.meter_rates.append(rate_ms)

    async def read_sample(self) -> dict | None:
        return {"channel": 1, "audio_lvl": 55, "rf_lvl": 66}


@pytest.fixture
def fake_client(monkeypatch):
    FakeReceiverClient.instances = []
    FakeReceiverClient.fail_writes = False
    FakeReceiverClient.connect_fail = False
    monkeypatch.setattr(shure_plugin, "ShureReceiverClient", FakeReceiverClient)
    return FakeReceiverClient


def _assignment(receivers: list[dict], channels: list[dict], live_names: bool = False):
    return {
        "job_id": "job-1",
        "receivers": receivers,
        "channels": channels,
        "live_names": live_names,
    }


def test_plugin_is_registered_with_the_right_contract() -> None:
    plugin = get_plugin("shure")
    assert isinstance(plugin, ShurePlugin)
    assert plugin.key == "shure"
    assert plugin.label == "Shure wireless"
    assert plugin.capabilities == ("name", "status", "discovery")
    assert plugin.drives_console is False


async def test_apply_and_clear_stale_are_noops() -> None:
    plugin = ShurePlugin()
    context = PluginContext(engine=None, console=None)
    assert await plugin.apply(context) is False
    assert await plugin.clear_stale(context) == 0


def test_set_assignment_overwrites_on_replay_and_drop_cleans_state() -> None:
    plugin = ShurePlugin()
    plugin.set_assignment(_assignment([{"device_id": "r1"}], []))
    plugin.set_assignment(_assignment([{"device_id": "r2"}], []))
    assert plugin.assignments()["job-1"]["receivers"] == [{"device_id": "r2"}]
    assert len(plugin.assignments()) == 1  # replay overwrote, did not append
    plugin._applied_names[("job-1", "r2", 1)] = "Vocal"
    plugin.drop_assignment("job-1")
    assert plugin.assignments() == {}
    assert plugin._applied_names == {}


async def test_sync_names_all_modes_and_one_connection_per_receiver(
    fake_client,
) -> None:
    plugin = ShurePlugin()
    plugin.set_assignment(
        _assignment(
            [
                {
                    "device_id": "r1",
                    "ip": "10.0.0.1",
                    "port": SHURE_PORT,
                    "model": "ULXD4Q",
                    "channel_count": 4,
                }
            ],
            [
                {
                    "channel_number": 1,
                    "receiver_id": "r1",
                    "receiver_channel": 1,
                    "name_mode": "disabled",
                    "static_label": "HH 1",
                },
                {
                    "channel_number": 2,
                    "receiver_id": "r1",
                    "receiver_channel": 2,
                    "name_mode": "static_patch",
                    "static_label": "BP 2",
                },
                {
                    "channel_number": 3,
                    "receiver_id": "r1",
                    "receiver_channel": 3,
                    "name_mode": "dynamic_performer",
                    "static_label": "HH 3",
                },
            ],
            live_names=True,
        )
    )
    results = await plugin.sync_names("job-1", {3: "Lisa"})
    assert [r["status"] for r in results] == ["disabled", "written", "written"]
    assert [r["name"] for r in results] == ["", "BP 2", "Lisa"]
    assert len(fake_client.instances) == 1  # ONE connection for r1's two writes
    client = fake_client.instances[0]
    assert client.host == "10.0.0.1"
    assert client.writes == [(2, "BP 2", "ULXD4Q"), (3, "Lisa", "ULXD4Q")]


async def test_sync_names_dynamic_performer_falls_back_to_static_label(
    fake_client,
) -> None:
    plugin = ShurePlugin()
    plugin.set_assignment(
        _assignment(
            [{"device_id": "r1", "ip": "10.0.0.1", "model": "ULXD4Q"}],
            [
                {
                    "channel_number": 1,
                    "receiver_id": "r1",
                    "receiver_channel": 1,
                    "name_mode": "dynamic_performer",
                    "static_label": "HH 1",
                }
            ],
        )
    )
    results = await plugin.sync_names("job-1", {})  # no live name -> static label
    assert results[0]["name"] == "HH 1"
    assert results[0]["status"] == "written"


async def test_sync_names_replay_is_unchanged_and_opens_no_new_connection(
    fake_client,
) -> None:
    plugin = ShurePlugin()
    plugin.set_assignment(
        _assignment(
            [{"device_id": "r1", "ip": "10.0.0.1", "model": "ULXD4Q"}],
            [
                {
                    "channel_number": 1,
                    "receiver_id": "r1",
                    "receiver_channel": 1,
                    "name_mode": "static_patch",
                    "static_label": "HH 1",
                }
            ],
        )
    )
    assert (await plugin.sync_names("job-1", {}))[0]["status"] == "written"
    assert (await plugin.sync_names("job-1", {}))[0]["status"] == "unchanged"
    assert len(fake_client.instances) == 1  # no connection on the replay
    assert fake_client.instances[0].writes == [(1, "HH 1", "ULXD4Q")]


async def test_sync_names_opens_one_connection_per_receiver(fake_client) -> None:
    plugin = ShurePlugin()
    plugin.set_assignment(
        _assignment(
            [
                {"device_id": "r1", "ip": "10.0.0.1", "model": "ULXD4Q"},
                {"device_id": "r2", "ip": "10.0.0.2", "model": "QLXD4"},
            ],
            [
                {
                    "channel_number": 1,
                    "receiver_id": "r1",
                    "receiver_channel": 1,
                    "name_mode": "static_patch",
                    "static_label": "A",
                },
                {
                    "channel_number": 2,
                    "receiver_id": "r1",
                    "receiver_channel": 2,
                    "name_mode": "static_patch",
                    "static_label": "B",
                },
                {
                    "channel_number": 3,
                    "receiver_id": "r2",
                    "receiver_channel": 1,
                    "name_mode": "static_patch",
                    "static_label": "C",
                },
            ],
        )
    )
    results = await plugin.sync_names("job-1", {})
    assert [r["status"] for r in results] == ["written", "written", "written"]
    assert len(fake_client.instances) == 2  # one per receiver, not one per channel


async def test_sync_names_skips_channels_with_unknown_receiver(fake_client) -> None:
    plugin = ShurePlugin()
    plugin.set_assignment(
        _assignment(
            [],
            [
                {
                    "channel_number": 1,
                    "receiver_id": "ghost",
                    "receiver_channel": 1,
                    "name_mode": "static_patch",
                    "static_label": "HH 1",
                }
            ],
        )
    )
    results = await plugin.sync_names("job-1", {})
    assert results[0]["status"] == "error"
    assert results[0]["name"] == "HH 1"
    assert fake_client.instances == []  # never open a connection for a ghost


async def test_sync_names_reports_empty_when_nothing_survives_fitting(
    fake_client,
) -> None:
    plugin = ShurePlugin()
    plugin.set_assignment(
        _assignment(
            [{"device_id": "r1", "ip": "10.0.0.1", "model": "ULXD4Q"}],
            [
                {
                    "channel_number": 1,
                    "receiver_id": "r1",
                    "receiver_channel": 1,
                    "name_mode": "static_patch",
                    "static_label": "日本語",
                }
            ],
        )
    )
    results = await plugin.sync_names("job-1", {})
    assert results[0]["status"] == "empty"
    assert fake_client.instances == []


async def test_sync_names_reports_error_on_client_error(fake_client) -> None:
    fake_client.fail_writes = True
    plugin = ShurePlugin()
    plugin.set_assignment(
        _assignment(
            [{"device_id": "r1", "ip": "10.0.0.1", "model": "ULXD4Q"}],
            [
                {
                    "channel_number": 1,
                    "receiver_id": "r1",
                    "receiver_channel": 1,
                    "name_mode": "static_patch",
                    "static_label": "HH 1",
                }
            ],
        )
    )
    results = await plugin.sync_names("job-1", {})
    assert results[0]["status"] == "error"


async def test_sync_names_without_assignment_returns_empty(fake_client) -> None:
    assert await ShurePlugin().sync_names("missing", {}) == []


async def test_collect_status_builds_receiver_rows_and_overlays_metering(
    fake_client,
) -> None:
    plugin = ShurePlugin()
    plugin.set_assignment(
        _assignment(
            [
                {
                    "device_id": "r1",
                    "ip": "10.0.0.1",
                    "port": SHURE_PORT,
                    "model": "ULXD4Q",
                    "rf_band": "H50",
                    "channel_count": 2,
                }
            ],
            [],
        )
    )
    payload = await plugin.collect_status("job-1", meter_rate_ms=250)
    assert payload["job_id"] == "job-1"
    assert payload["error"] == ""
    assert len(payload["receivers"]) == 1
    row = payload["receivers"][0]
    assert row["device_id"] == "r1"
    assert row["ip"] == "10.0.0.1"
    assert row["reachable"] is True
    assert row["error"] == ""
    assert row["model"] == "ULXD4Q"
    assert row["rf_band"] == "H50"
    assert row["firmware"] == "1.2.3"
    assert len(row["channels"]) == 2
    assert row["channels"][0]["frequency_mhz"] == 512.25
    assert row["channels"][0]["group_channel"] == "G:12"
    assert row["channels"][0]["chan_name"] == "Vocal"
    assert row["channels"][0]["encryption"] == "OFF"
    assert row["channels"][0]["dante"] == "ON"
    assert row["channels"][0]["audio_lvl"] == 55  # metering SAMPLE overlay
    assert row["channels"][0]["rf_lvl"] == 66
    assert row["channels"][1]["audio_lvl"] == 42  # no SAMPLE for channel 2
    assert len(fake_client.instances) == 1
    # SAMPLE metering is subscribed with the operator's configured rate, not a hardcoded one.
    assert fake_client.instances[0].meter_rates == [250]


async def test_collect_status_reports_offline_receiver(fake_client) -> None:
    fake_client.connect_fail = True
    plugin = ShurePlugin()
    plugin.set_assignment(
        _assignment([{"device_id": "r1", "ip": "10.0.0.1", "channel_count": 2}], [])
    )
    payload = await plugin.collect_status("job-1")
    row = payload["receivers"][0]
    assert row["reachable"] is False
    assert row["error"] == "unreachable"
    assert row["channels"] == []


async def test_collect_status_without_assignment_is_empty() -> None:
    assert await ShurePlugin().collect_status("missing") == {
        "job_id": "missing",
        "receivers": [],
        "error": "",
    }


async def test_discover_auto_merges_broadcast_and_sweep_of_local_networks(monkeypatch) -> None:
    """No range typed: broadcast AND a sweep of the laptop's own /24, merged by IP, with progress.

    Covers: the operator-local broadcast timeout is forwarded, the sweep covers the local
    network's hosts, a receiver seen by both keeps the broadcast's channel count and gains the
    probe's firmware, progress starts at 0 and names the scanned range, and the result echoes it.
    """
    import ipaddress

    broadcast_device = {
        "identifier": "10.0.0.9",
        "ip": "10.0.0.9",
        "model": "AD4Q",
        "rf_band": "G57",
        "channel_count": 4,
        "firmware": "",
    }
    seen: dict = {}

    async def fake_discover(timeout: float = 2.0):
        seen["timeout"] = timeout
        return [broadcast_device]

    async def fake_sweep(hosts, on_progress=None, **_):
        seen["hosts"] = hosts
        await on_progress(len(hosts), len(hosts), 2)
        return [
            {**broadcast_device, "channel_count": 1, "firmware": "3.0"},
            {"identifier": "10.0.0.10", "ip": "10.0.0.10", "model": "ULXD4", "channel_count": 1},
        ]

    monkeypatch.setattr(shure_plugin, "discover_receivers", fake_discover)
    monkeypatch.setattr(shure_plugin, "sweep_receivers", fake_sweep)
    monkeypatch.setattr(
        shure_plugin, "local_networks", lambda _net: [ipaddress.IPv4Network("10.0.0.0/24")]
    )
    progress: list[dict] = []

    async def on_progress(update: dict) -> None:
        progress.append(update)

    result = await ShurePlugin().discover("req-1", timeout=0.5, on_progress=on_progress)
    assert seen["timeout"] == 0.5  # operator-local discovery timeout is forwarded
    assert len(seen["hosts"]) == 254 and seen["hosts"][0] == "10.0.0.1"
    assert result["ranges"] == ["10.0.0.0/24"]
    assert result["total"] == 254 and result["scanned"] == 254
    assert result["error"] == ""
    assert [d["ip"] for d in result["devices"]] == ["10.0.0.9", "10.0.0.10"]  # numeric order
    merged = result["devices"][0]
    assert merged["channel_count"] == 4 and merged["firmware"] == "3.0"
    assert progress[0] == {
        "request_id": "req-1",
        "kind": "shure",
        "ranges": ["10.0.0.0/24"],
        "scanned": 0,
        "total": 254,
        "found": 0,
    }
    assert progress[-1]["scanned"] == 254 and progress[-1]["found"] == 2


async def test_discover_typed_range_sweeps_only_those_hosts_without_broadcast(monkeypatch) -> None:
    """A typed range (the "check this IP" of a manual add) never broadcasts or lists others."""

    async def no_broadcast(timeout: float = 2.0):
        raise AssertionError("a typed range must not broadcast")

    async def fake_sweep(hosts, on_progress=None, **_):
        return [{"identifier": h, "ip": h, "model": "ULXD4"} for h in hosts]

    monkeypatch.setattr(shure_plugin, "discover_receivers", no_broadcast)
    monkeypatch.setattr(shure_plugin, "sweep_receivers", fake_sweep)
    result = await ShurePlugin().discover("req-3", ranges="192.168.5.20")
    assert result["ranges"] == ["192.168.5.20"]
    assert [d["ip"] for d in result["devices"]] == ["192.168.5.20"]

    bad = await ShurePlugin().discover("req-4", ranges="10.0.0.0/8")
    assert bad["devices"] == [] and "too big" in bad["error"]


async def test_discover_never_raises_on_failure(monkeypatch) -> None:
    async def boom(*_args, **_kwargs):
        raise OSError("no network")

    monkeypatch.setattr(shure_plugin, "discover_receivers", boom)
    monkeypatch.setattr(shure_plugin, "sweep_receivers", boom)
    monkeypatch.setattr(shure_plugin, "local_networks", lambda _net: [])
    result = await ShurePlugin().discover("req-2", timeout=0.5)
    assert result["request_id"] == "req-2" and result["devices"] == []
    assert result["error"] == "no network"


async def test_engine_scan_runs_off_the_socket_loop_with_throttled_progress(monkeypatch) -> None:
    """`shure.discover` returns at once; progress is throttled; ONE result; a re-scan cancels.

    Covers: the typed `ranges` reach the plugin, the first and last progress frames always go
    out while the ones in between are throttled, the result follows the progress, and a new
    request cancels a scan still in flight (only the new one answers).
    """
    import json

    from stagewire_link.engine import SyncEngine

    sent: list[dict] = []

    class Socket:
        async def send(self, text: str) -> None:
            sent.append(json.loads(text))

    release = asyncio.Event()
    seen: list[str] = []

    async def fake_discover(self, request_id, timeout=2.0, ranges="", on_progress=None):
        seen.append(ranges)
        if request_id == "slow":
            await release.wait()  # never released: cancelled by the next request
        for scanned in range(0, 11):
            await on_progress({"request_id": request_id, "scanned": scanned, "total": 10})
        return {"request_id": request_id, "kind": "shure", "devices": [], "ranges": [ranges]}

    monkeypatch.setattr(ShurePlugin, "discover", fake_discover)
    engine = SyncEngine(Config("ws://x", "t", "http://127.0.0.1:8080", plugins=["shure"]))
    socket_ = Socket()
    assert await engine._handle(socket_, {"type": "shure.discover", "payload": {"request_id": "slow"}}) is False
    await asyncio.sleep(0)
    slow = engine._shure_discover_task
    await engine._handle(
        socket_,
        {"type": "shure.discover", "payload": {"request_id": "r1", "ranges": "10.0.0.0/28"}},
    )
    await engine._shure_discover_task
    assert slow is not None and slow.cancelled()
    assert seen == ["", "10.0.0.0/28"]
    progress = [m["payload"]["scanned"] for m in sent if m["type"] == "shure.discover.progress"]
    assert progress == [0, 10]  # first and last; the 9 in between fell inside the throttle
    assert sent[-1]["type"] == "shure.discover.result"
    assert [m["payload"]["request_id"] for m in sent if m["type"] == "shure.discover.result"] == ["r1"]
    assert sent[-1]["payload"]["ranges"] == ["10.0.0.0/28"]


# --- IP range sweep ---------------------------------------------------------------------------


def test_parse_scan_ranges_accepts_ips_subnets_and_ranges() -> None:
    labels, hosts = parse_scan_ranges("192.168.1.10-12, 10.0.0.5 - 10.0.0.6 172.16.0.0/30 8.8.8.8")
    assert labels == ["192.168.1.10-12", "10.0.0.5-10.0.0.6", "172.16.0.0/30", "8.8.8.8"]
    assert hosts == [
        "192.168.1.10",
        "192.168.1.11",
        "192.168.1.12",
        "10.0.0.5",
        "10.0.0.6",
        "172.16.0.1",
        "172.16.0.2",
        "8.8.8.8",
    ]
    assert parse_scan_ranges("") == ([], [])
    assert parse_scan_ranges("10.0.0.1, 10.0.0.1")[1] == ["10.0.0.1"]  # de-duplicated
    assert parse_scan_ranges("10.0.0.7/32")[1] == ["10.0.0.7"]


@pytest.mark.parametrize(
    "text",
    ["10.0.0.0/8", "10.0.0.300", "printer", "10.0.0.40-10", "10.0.0.1-10.0.9.255", "10.0.0.1-300"],
)
def test_parse_scan_ranges_rejects_bad_or_huge_ranges(text: str) -> None:
    with pytest.raises(ScanRangeError):
        parse_scan_ranges(text)


async def test_probe_receiver_identifies_a_shure_and_ignores_other_services() -> None:
    replies = {
        "< GET 0 MODEL >": "< REP 0 MODEL {ULXD4Q    } >",
        "< GET 0 RF_BAND >": "< REP 0 RF_BAND H50 >",
        "< GET 0 FW_VER >": "< REP 0 FW_VER 2.4.1 >",
    }
    async with FakeShureServer(replies=replies) as server:
        device = await probe_receiver("127.0.0.1", server.port, timeout=0.5)
    assert device == {
        "identifier": "127.0.0.1",
        "ip": "127.0.0.1",
        "model": "ULXD4Q",
        "rf_band": "H50",
        "firmware": "2.4.1",
        "channel_count": 4,
    }
    # Accepts the connection but never answers like a Shure: not a receiver.
    async with FakeShureServer(silent=True) as server:
        assert await probe_receiver("127.0.0.1", server.port, timeout=0.2) is None
        closed_port = server.port
    # Nothing listening at all (the server is closed again): refused, no exception.
    assert await probe_receiver("127.0.0.1", closed_port, timeout=0.2) is None


async def test_sweep_receivers_probes_each_host_once_and_reports_progress() -> None:
    hosts = [f"10.0.0.{n}" for n in range(1, 11)]
    probed: list[str] = []

    async def fake_probe(ip: str, port: int, timeout: float):
        probed.append(ip)
        await asyncio.sleep(0)
        return {"ip": ip, "model": "QLXD4"} if ip in ("10.0.0.10", "10.0.0.2") else None

    progress: list[tuple[int, int, int]] = []

    async def on_progress(scanned: int, total: int, found: int) -> None:
        progress.append((scanned, total, found))
        if scanned == 3:
            raise RuntimeError("a broken progress callback must not stop the sweep")

    devices = await sweep_receivers(hosts, concurrency=4, on_progress=on_progress, probe=fake_probe)
    assert sorted(probed) == sorted(hosts) and len(probed) == len(hosts)
    assert [d["ip"] for d in devices] == ["10.0.0.2", "10.0.0.10"]
    assert [p[0] for p in progress] == list(range(1, 11))
    assert progress[-1] == (10, 10, 2)
    assert await sweep_receivers([], probe=fake_probe) == []


# --- config / status --------------------------------------------------------------------------


def test_config_shure_defaults() -> None:
    cfg = Config("ws://x", "t")
    assert cfg.shure_enabled is False
    assert cfg.shure_poll_seconds == 5
    assert cfg.shure_discovery_timeout == 2.0
    assert cfg.shure_meter_rate_ms == 100


def test_config_loads_shure_settings_from_env(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("STAGEWIRE_WS_URL", "ws://stagewire.test/ws")
    monkeypatch.setenv("STAGEWIRE_UTILITY_TOKEN", "token")
    monkeypatch.setenv("SHURE_ENABLED", "true")
    monkeypatch.setenv("SHURE_POLL_SECONDS", "9")
    monkeypatch.setenv("SHURE_DISCOVERY_TIMEOUT", "1.5")
    monkeypatch.setenv("SHURE_METER_RATE_MS", "250")
    cfg = Config.load()
    assert cfg.shure_enabled is True
    assert cfg.shure_poll_seconds == 9
    assert cfg.shure_discovery_timeout == 1.5
    assert cfg.shure_meter_rate_ms == 250


def test_config_seeds_shure_defaults_when_file_and_env_omit_them(
    monkeypatch, tmp_path
) -> None:
    # settings_ui.DEFAULTS (updated separately, out of scope here) has no
    # shure_* keys yet: load() must not KeyError on an absent field.
    monkeypatch.setenv("STAGEWIRE_SYNC_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("STAGEWIRE_WS_URL", "ws://stagewire.test/ws")
    monkeypatch.setenv("STAGEWIRE_UTILITY_TOKEN", "token")
    for var in (
        "SHURE_ENABLED",
        "SHURE_POLL_SECONDS",
        "SHURE_DISCOVERY_TIMEOUT",
        "SHURE_METER_RATE_MS",
    ):
        monkeypatch.delenv(var, raising=False)
    cfg = Config.load()
    assert cfg.shure_enabled is False
    assert cfg.shure_poll_seconds == 5
    assert cfg.shure_discovery_timeout == 2.0
    assert cfg.shure_meter_rate_ms == 100


def test_config_from_env_reads_shure_settings(monkeypatch) -> None:
    monkeypatch.setenv("STAGEWIRE_WS_URL", "ws://stagewire.test/ws")
    monkeypatch.setenv("STAGEWIRE_UTILITY_TOKEN", "token")
    monkeypatch.setenv("SHURE_ENABLED", "yes")
    monkeypatch.setenv("SHURE_POLL_SECONDS", "3")
    monkeypatch.setenv("SHURE_DISCOVERY_TIMEOUT", "4.5")
    monkeypatch.setenv("SHURE_METER_RATE_MS", "50")
    cfg = Config.from_env()
    assert cfg.shure_enabled is True
    assert cfg.shure_poll_seconds == 3
    assert cfg.shure_discovery_timeout == 4.5
    assert cfg.shure_meter_rate_ms == 50


def test_status_snapshot_includes_shure() -> None:
    status.update(shure="connected")
    assert status.snapshot()["shure"] == "connected"
    status.update(shure="unknown")
