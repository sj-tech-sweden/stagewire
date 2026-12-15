"""Adding a device like another one, wired like it (issue #332): the naming and where a copied
cable's far end lands. The whole flow through the ripple route is in ``test_ripple``."""

import uuid

from app.domains.graph import similar
from app.domains.graph.models import ConnectionEdge, GraphDevice


def test_the_copy_is_named_with_the_next_free_number():
    assert similar.next_name("AR2412", {"AR2412"}) == "AR2412 (2)"
    assert similar.next_name("AR2412", {"AR2412", "AR2412 (2)"}) == "AR2412 (3)"
    assert similar.next_name("AR2412 (2)", {"AR2412 (2)"}) == "AR2412 (3)"


def _device(name, ports):
    return GraphDevice(id=uuid.uuid4(), domain="audio", kind="console", name=name, ports=ports)


def _cable(src, src_port, dst, dst_port, **attrs):
    return ConnectionEdge(
        id=uuid.uuid4(),
        signal="audio",
        src_device_id=src.id,
        src_port=src_port,
        dst_device_id=dst.id,
        dst_port=dst_port,
        attributes=attrs,
    )


def test_a_copied_cable_lands_on_a_free_port_of_the_same_kind_or_nowhere():
    desk = _device(
        "Desk",
        [
            {"id": "aes-a", "direction": "in", "signal": "audio", "connector": "ethercon"},
            {"id": "aes-b", "direction": "in", "signal": "audio", "connector": "ethercon"},
            {"id": "aes-c", "direction": "in", "signal": "audio", "connector": "ethercon"},
            {"id": "local", "direction": "in", "signal": "audio", "channels": 4},
            {"id": "multi", "direction": "in", "signal": "audio", "channels": 32},
        ],
    )
    box = _device("AR2412", [{"id": "aes", "direction": "out", "signal": "audio"}])
    uses = similar._Uses(
        {str(desk.id): desk, str(box.id): box},
        [
            _cable(box, "aes", desk, "aes-a"),  # a single-socket port, taken (no socket named)
            _cable(box, "aes", desk, "aes-b", dst_socket=1),  # taken too, socket 1 named
            _cable(box, "aes", desk, "local", dst_socket=2),  # a chosen socket, taken
        ],
    )
    # a taken single-socket port, however its cable names the socket: the first free one of the
    # same kind (aes-b is taken by a cable that names socket 1)
    assert not uses.free(str(desk.id), "aes-b", None)
    assert similar._far_end(uses, desk, "aes-a", None) == ("aes-c", None)
    assert similar._far_end(uses, desk, "aes-b", 1) == ("aes-c", None)
    # a taken chosen socket is not shifted to another one (it would contradict the patch)
    assert similar._far_end(uses, desk, "local", 2) is None
    assert similar._far_end(uses, desk, "local", 3) == ("local", 3)
    # no socket chosen on a multi-socket port (a multicore): copied as is
    assert similar._far_end(uses, desk, "multi", None) == ("multi", None)
    # nothing left: None (the add is refused)
    uses.take(str(desk.id), "aes-c", 1)
    assert similar._far_end(uses, desk, "aes-a", None) is None


def test_only_the_cables_of_the_device_as_a_whole_are_copied():
    box = _device(
        "AR2412",
        [
            {"id": "in", "direction": "in", "signal": "audio", "channels": 24},
            {"id": "aes", "direction": "out", "signal": "audio"},
        ],
    )
    # a mic into In 3 is one row's patch: never copied
    assert similar.per_channel(box, "in", 3)
    # a whole port (a single socket, or a multicore with no socket chosen) is the device's own
    assert not similar.per_channel(box, "aes", 1)
    assert not similar.per_channel(box, "in", None)
    # the cables the power sync draws are derived: a copy would be deleted by the next sync
    mic = _device("Kick", [])
    assert similar.is_derived(_cable(mic, "x", box, "aes", power_feed="primary"))
    assert similar.is_derived(_cable(mic, "x", box, "aes", fixture_power="f1"))
    assert not similar.is_derived(_cable(mic, "x", box, "aes"))
