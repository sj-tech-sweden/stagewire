"""Typed video ports, and an older Link's FreeShow messages after the bridge was removed (#385).

The port metadata (``both`` direction, protocol, resolution, frame rate, role) and the extra
video transports came with the FreeShow bridge (#195) but are generic and stay. The bridge itself
is gone: a Link built before #385 may still send ``freeshow.status`` / ``freeshow.live``, and the
server must ignore them without dropping the socket.
"""

import pytest
from sqlalchemy import delete

from app.core import db as db_mod
from app.domains.graph.schemas import Port
from app.domains.graph.topology import connectors_compatible
from app.domains.sync.models import SyncAssignment, SyncUtility
from app.domains.sync.schemas import LATEST_LINK_PROTOCOL
from app.domains.sync.ws import manager as utility_manager
from app.domains.sync.ws import sync_utility_ws
from tests.live_socket import LiveSocket
from tests.test_sync import _seed_token


@pytest.fixture(autouse=True)
async def _clean_sync_rows():
    """Keep the sync registry empty between tests (mirrors tests/test_sync.py)."""
    async with db_mod.SessionLocal() as db:
        await db.execute(delete(SyncAssignment))
        await db.execute(delete(SyncUtility))
        await db.commit()
    yield
    utility_manager.connections.clear()
    utility_manager.job_rooms.clear()


def test_port_accepts_bidirectional_direction_and_video_metadata():
    port = Port(
        id="out-pgm",
        direction="both",
        signal="video",
        connector="ndi",
        protocol="NDI",
        resolution="1080p",
        frame_rate="50",
        video_role="pgm",
    )
    dumped = port.model_dump(mode="json")
    assert dumped["direction"] == "both"
    assert dumped["protocol"] == "NDI"
    assert dumped["video_role"] == "pgm"
    # An old, plain port must not gain any of the optional keys: the wrap serializer keeps stored
    # port shapes byte-identical on round-trip.
    plain = Port(id="in-xlr", direction="in", signal="audio", connector="xlr3").model_dump(
        mode="json"
    )
    for key in ("protocol", "resolution", "frame_rate", "video_role", "role", "max_cable_m"):
        assert key not in plain
    # The FreeShow keys are gone from the schema: a stored port that still has them reads without
    # them, so they disappear on the next save even where the #385 migration did not run.
    legacy = Port.model_validate(
        {"id": "o", "direction": "out", "freeshow_output_id": "1", "stage_layout": "Stage"}
    ).model_dump(mode="json")
    assert "freeshow_output_id" not in legacy and "stage_layout" not in legacy
    with pytest.raises(ValueError):
        Port(id="x", direction="sideways")  # type: ignore[arg-type]


def test_topology_accepts_the_video_transports():
    assert connectors_compatible("ndi", "rj45")
    assert connectors_compatible("srt", "ethercon")
    assert connectors_compatible("usb-c", "usb")
    assert connectors_compatible("displayport", "hdmi")
    assert connectors_compatible("sdi", "sdi")


async def test_an_older_links_freeshow_messages_are_ignored():
    raw, _headers = await _seed_token()
    link = LiveSocket(token=raw)
    link.start(sync_utility_ws)
    await link.wait_for("sync.settings")

    # What a pre-#385 Link sends: a status report, a malformed one and a live slide.
    await link.send("freeshow.status", {"reachable": True})
    await link.send("freeshow.status", {"job_id": "not-a-uuid", "warnings": "nope"})
    await link.send("freeshow.live", {"job_id": "x", "slide_text": "Hallelujah"})

    # The receive loop survived: a hello still gets its ready.
    await link.send(
        "sync.hello", {"capabilities": {"protocol": LATEST_LINK_PROTOCOL, "freeshow": True}}
    )
    await link.wait_for("sync.ready")
    assert not [t for t in link.types() if t.startswith("freeshow.")]
    await link.finish()
