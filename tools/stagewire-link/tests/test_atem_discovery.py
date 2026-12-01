"""ATEM discovery tests: every socket is faked, no test touches the network."""

import asyncio

import pytest

from stagewire_link import atem_discovery as discovery

HEADER = bytes.fromhex("1014" + "00" * 10)


class FakeUdpEndpoint:
    """Minimal async UDP endpoint with scripted replies (FakeSocket-style)."""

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


def _reply(ip: str, payload: bytes = b"") -> tuple[bytes, tuple[str, int]]:
    # 12-byte ATEM header (hello/length word + zeroed session/sequence fields).
    return HEADER + payload, (ip, discovery.CONTROL_PORT)


async def _no_probe(endpoint, hosts, deadline, found) -> None:
    """Stand-in for the subnet fallback: never opens a socket in unit tests."""


async def test_discover_returns_shape_and_udp_source(monkeypatch) -> None:
    endpoint = FakeUdpEndpoint(
        [_reply("127.0.0.1", b"ATEM Mini Pro\x00studio-switcher.local\x00")]
    )
    monkeypatch.setattr(discovery, "_open_udp_endpoint", lambda: endpoint)
    monkeypatch.setattr(discovery, "_probe_subnet", _no_probe)

    devices = await discovery.discover(timeout=0.2, network="127.0.0.0/30")

    assert endpoint.closed
    assert devices == [
        {
            "identifier": "studio-switcher.local",
            "ip": "127.0.0.1",
            "hostname": "studio-switcher.local",
            "model": "ATEM Mini Pro",
            "source": "udp_response",
        }
    ]
    assert endpoint.sent
    assert all(data == discovery.HELLO_PACKET for data, _ in endpoint.sent)
    assert all(
        address[1] == discovery.ANNOUNCEMENT_PORT for _, address in endpoint.sent
    )


async def test_discover_deduplicates_by_ip_and_keeps_two_sources(monkeypatch) -> None:
    endpoint = FakeUdpEndpoint(
        [
            _reply("127.0.0.2", b"ATEM One\x00"),
            _reply("127.0.0.2", b"ATEM Two\x00"),
        ]
    )
    monkeypatch.setattr(discovery, "_open_udp_endpoint", lambda: endpoint)

    async def probe(endpoint, hosts, deadline, found) -> None:
        discovered = discovery._device_from_reply(
            HEADER + b"ATEM Three\x00", "127.0.0.2", "subnet_probe"
        )
        discovery._remember(found, discovered)
        discovery._remember(
            found,
            {
                "identifier": "127.0.0.3",
                "ip": "127.0.0.3",
                "hostname": "",
                "model": "",
                "source": "subnet_probe",
            },
        )

    monkeypatch.setattr(discovery, "_probe_subnet", probe)

    devices = await discovery.discover(timeout=0.2, network="127.0.0.1/30")

    assert [device["ip"] for device in devices] == ["127.0.0.2", "127.0.0.3"]
    assert devices[0]["model"] == "ATEM One"  # first observation wins
    assert devices[0]["source"] == "udp_response"
    assert devices[1]["source"] == "subnet_probe"


async def test_discover_returns_empty_result_when_nothing_answers(monkeypatch) -> None:
    endpoint = FakeUdpEndpoint([])
    monkeypatch.setattr(discovery, "_open_udp_endpoint", lambda: endpoint)
    monkeypatch.setattr(discovery, "_probe_subnet", _no_probe)

    assert await discovery.discover(timeout=0.05, network="127.0.0.1/32") == []
    assert endpoint.closed


async def test_discover_socket_open_failure_is_a_clean_empty_result(
    monkeypatch,
) -> None:
    def fail() -> None:
        raise OSError("no broadcast permission")

    monkeypatch.setattr(discovery, "_open_udp_endpoint", fail)

    assert await discovery.discover(timeout=0.05, network="127.0.0.1/32") == []


async def test_subnet_probe_sends_hello_to_control_port() -> None:
    endpoint = FakeUdpEndpoint([_reply("127.0.0.1", b"ATEM Mini\x00")])
    found: dict[str, dict] = {}

    deadline = asyncio.get_running_loop().time() + 0.2
    await discovery._probe_subnet(endpoint, ["127.0.0.1"], deadline, found)

    assert endpoint.sent == [
        (discovery.HELLO_PACKET, ("127.0.0.1", discovery.CONTROL_PORT))
    ]
    assert found["127.0.0.1"]["source"] == "subnet_probe"
    assert found["127.0.0.1"]["identifier"] == "127.0.0.1"


async def test_network_override_bounds_broadcasts_and_probe_hosts(monkeypatch) -> None:
    endpoint = FakeUdpEndpoint([])
    monkeypatch.setattr(discovery, "_open_udp_endpoint", lambda: endpoint)
    seen: dict[str, list[str]] = {}

    async def probe(endpoint, hosts, deadline, found) -> None:
        seen["hosts"] = list(hosts)

    monkeypatch.setattr(discovery, "_probe_subnet", probe)

    await discovery.discover(timeout=0.05, network="127.0.0.0/30")

    assert seen["hosts"] == ["127.0.0.1", "127.0.0.2"]
    assert [address for _, address in endpoint.sent] == [
        ("127.0.0.3", discovery.ANNOUNCEMENT_PORT),
        ("255.255.255.255", discovery.ANNOUNCEMENT_PORT),
    ]


@pytest.mark.parametrize(
    "payload,expected", [(b"", "127.0.0.1"), (b"ab\x00", "127.0.0.1")]
)
def test_parser_ignores_binary_noise_and_short_replies(
    payload: bytes, expected: str
) -> None:
    assert discovery._device_from_reply(b"too short", expected, "udp_response") is None
    data = HEADER + payload + b"\x00" * 8 + b"\xff\xfe\x00"
    device = discovery._device_from_reply(data, expected, "udp_response")
    assert device is not None
    assert device["identifier"] == expected
    assert device["hostname"] == "" and device["model"] == ""


def test_identifier_prefers_serial_then_hostname_then_ip() -> None:
    serial = discovery._device_from_reply(
        HEADER + b"ATEM Mini\x00switch.local\x00SN:AB123456\x00",
        "127.0.0.1",
        "udp_response",
    )
    assert serial is not None
    assert serial["identifier"] == "AB123456"
    assert serial["hostname"] == "switch.local"
    assert serial["model"] == "ATEM Mini"
    by_ip = discovery._device_from_reply(
        HEADER + b"\xff\x00" + b"\x00" * 8, "127.0.0.9", "subnet_probe"
    )
    assert by_ip is not None and by_ip["identifier"] == "127.0.0.9"
