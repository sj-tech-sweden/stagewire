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


def test_a_copied_cable_lands_on_a_free_socket_or_port_of_the_same_kind():
    desk = _device(
        "Desk",
        [
            {"id": "aes-a", "direction": "in", "signal": "audio", "connector": "ethercon"},
            {"id": "aes-b", "direction": "in", "signal": "audio", "connector": "ethercon"},
            {"id": "local", "direction": "in", "signal": "audio", "channels": 4},
            {"id": "multi", "direction": "in", "signal": "audio", "channels": 32},
        ],
    )
    box = _device("AR2412", [{"id": "aes", "direction": "out", "signal": "audio"}])
    uses = similar._Uses(
        {str(desk.id): desk, str(box.id): box},
        [
            _cable(box, "aes", desk, "aes-a"),  # a single-socket port, taken
            _cable(box, "aes", desk, "local", dst_socket=2),  # a chosen socket, taken
        ],
    )
    # a taken single-socket port: the first free one of the same kind
    assert similar._far_end(uses, desk, "aes-a", None) == ("aes-b", None)
    # a taken socket: the next free socket of the same port
    assert similar._far_end(uses, desk, "local", 2) == ("local", 3)
    # no socket chosen on a multi-socket port (a multicore): copied as is
    assert similar._far_end(uses, desk, "multi", None) == ("multi", None)
    # nothing left: None (the add is refused)
    uses.take(str(desk.id), "aes-b", None)
    uses.take(str(desk.id), "local", 3)
    uses.take(str(desk.id), "local", 4)
    assert similar._far_end(uses, desk, "aes-a", None) is None
    assert similar._far_end(uses, desk, "local", 2) is None
