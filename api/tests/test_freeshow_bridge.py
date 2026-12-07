"""Issue #195 FreeShow bridge: typed video ports, planned bindings and the sync protocol.

Covers the server half of the contract in docs/freeshow-bridge.md:
  * graph Port accepts "both" + video signal metadata + per-connector FreeShow targets,
  * a planned ``attributes.freeshow`` binding is surfaced on every device read projection,
  * Link receives ``freeshow.assignment`` for jobs it serves that have planned endpoints,
  * a ``freeshow.status`` report becomes a realtime ``freeshow.readiness`` job event and a
    compact ``freeshow.status`` utility-observer event, scoped to the utility's own jobs.
"""

import asyncio
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from starlette.testclient import TestClient

from app.core import db as db_mod
from app.domains.graph.schemas import Port
from app.domains.graph.topology import connectors_compatible
from app.domains.sync.models import SyncAssignment, SyncUtility
from app.domains.sync.schemas import LATEST_LINK_PROTOCOL
from app.domains.sync.ws import (
    _freeshow_assignment_payloads,
    _freeshow_bindings,
)
from app.domains.sync.ws import (
    manager as utility_manager,
)
from app.main import app
from tests.test_sync import BASE, _receive_until, _seed_token

# asyncio_mode = "auto" (api/pyproject.toml) runs the ``async def`` cases; the TestClient
# socket cases below stay synchronous, as in tests/test_sync.py.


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


# --- Port schema ----------------------------------------------------------------------------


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
        freeshow_output_id="out-1",
        stage_layout="Stage",
    )
    dumped = port.model_dump(mode="json")
    assert dumped["direction"] == "both"
    assert dumped["protocol"] == "NDI"
    assert dumped["video_role"] == "pgm"
    assert dumped["freeshow_output_id"] == "out-1"
    # An old, plain port must not gain any of the new keys: the whole point of the wrap
    # serializer is that existing stored port shapes stay byte-identical on round-trip.
    plain = Port(id="in-xlr", direction="in", signal="audio", connector="xlr3").model_dump(
        mode="json"
    )
    for key in (
        "protocol",
        "resolution",
        "frame_rate",
        "video_role",
        "freeshow_output_id",
        "stage_layout",
        "role",
        "max_cable_m",
    ):
        assert key not in plain
    with pytest.raises(ValueError):
        Port(id="x", direction="sideways")  # type: ignore[arg-type]


def test_topology_accepts_the_new_video_transports():
    assert connectors_compatible("ndi", "rj45")
    assert connectors_compatible("srt", "ethercon")
    assert connectors_compatible("usb-c", "usb")
    assert connectors_compatible("displayport", "hdmi")
    assert connectors_compatible("sdi", "sdi")


# --- Device create / read projection --------------------------------------------------------


async def _client(auth_headers: dict) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    )


async def _job(client: AsyncClient) -> str:
    return (await client.post(f"{BASE}/jobs", json={"title": "FreeShow bridge"})).json()["id"]


async def test_device_create_surfaces_the_freeshow_binding(auth_headers: dict):
    client = await _client(auth_headers)
    job_id = await _job(client)
    try:
        res = await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices",
            json={
                "domain": "video",
                "kind": "freeshow_playback",
                "name": "Freeshow Machine",
                "attributes": {"freeshow": {"output_id": "PGM", "stage_layout": "Stage"}},
                "ports": [
                    {
                        "id": "out-pgm",
                        "direction": "both",
                        "signal": "video",
                        "connector": "ndi",
                        "protocol": "NDI",
                        "video_role": "pgm",
                        "freeshow_output_id": "PGM",
                    }
                ],
            },
        )
        assert res.status_code == 201, res.text
        body = res.json()
        # The response_model must not strip attributes-derived fields (regression: a plain ORM
        # return used to make a just-saved binding read back as null).
        assert body["freeshow"] == {"output_id": "PGM", "stage_layout": "Stage"}
        assert body["ports"][0]["direction"] == "both"
        assert body["ports"][0]["video_role"] == "pgm"
        assert body["ports"][0]["freeshow_output_id"] == "PGM"

        # And the same projection on a plain GET /graph.
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph")).json()
        assert graph["devices"][0]["freeshow"]["output_id"] == "PGM"
    finally:
        await client.delete(f"{BASE}/jobs/{job_id}")
        await client.aclose()


async def test_device_batch_surfaces_the_freeshow_binding(auth_headers: dict):
    """The template picker posts a batch; the store applies the response locally."""
    client = await _client(auth_headers)
    job_id = await _job(client)
    try:
        res = await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices/batch",
            json=[
                {
                    "domain": "video",
                    "kind": "freeShow",
                    "name": "Playback",
                    "attributes": {"freeshow": {"output_id": "AUX"}},
                    "ports": [{"id": "out", "direction": "out", "connector": "hdmi"}],
                },
                {"domain": "video", "kind": "camera", "name": "Cam 1"},
            ],
        )
        assert res.status_code == 201, res.text
        rows = res.json()
        assert rows[0]["freeshow"] == {"output_id": "AUX"}
        assert rows[1]["freeshow"] is None
    finally:
        await client.delete(f"{BASE}/jobs/{job_id}")
        await client.aclose()


def test_freeshow_bindings_promotes_a_port_only_target():
    """A template that binds only a specific port is still checked by Link."""
    from types import SimpleNamespace

    device = SimpleNamespace(
        id=UUID("11111111-1111-1111-1111-111111111111"),
        name="Confidence display",
        attributes={},
        ports=[{"id": "in", "freeshow_output_id": "confidence-1"}],
    )
    bindings = _freeshow_bindings([device])
    assert bindings == [
        {
            "device_id": "11111111-1111-1111-1111-111111111111",
            "name": "Confidence display",
            "output_id": "confidence-1",
            "stage_layout": "",
            "show_name": "",
        }
    ]


# --- Assignment payload (pure DB helper) ----------------------------------------------------


async def test_assignment_payloads_cover_only_served_jobs_with_bindings(auth_headers: dict):
    from app.domains.video.sync_models import VideoSyncAssignment

    client = await _client(auth_headers)
    job_a = await _job(client)
    job_b = await _job(client)
    job_c = await _job(client)  # has a binding but NO assignment -> not reported
    utility_id = (await client.post(f"{BASE}/sync/utilities", json={"name": "Laptop"})).json()["id"]
    for job_id, binding in (
        (job_a, {"output_id": "PGM"}),
        (job_b, {"stage_layout": "Stage"}),
        (job_c, {"output_id": "AUX"}),
    ):
        await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices",
            json={
                "domain": "video",
                "kind": "freeshow_playback",
                "name": f"Machine {job_id[:6]}",
                "attributes": {"freeshow": binding},
            },
        )
    # Only job_a is assigned to this utility.
    async with db_mod.SessionLocal() as db:
        db.add(VideoSyncAssignment(utility_id=UUID(utility_id), job_id=UUID(job_a)))
        await db.commit()
        payloads = await _freeshow_assignment_payloads(db, UUID(utility_id))
    try:
        assert len(payloads) == 1
        assert payloads[0]["job_id"] == job_a
        assert payloads[0]["bindings"][0]["output_id"] == "PGM"
        assert payloads[0]["bindings"][0]["stage_layout"] == ""
    finally:
        await client.delete(f"{BASE}/jobs/{job_a}")
        await client.delete(f"{BASE}/jobs/{job_b}")
        await client.delete(f"{BASE}/jobs/{job_c}")
        await client.aclose()


# --- Socket round-trip ----------------------------------------------------------------------


def _seed_socket_job(headers: dict) -> tuple[str, str]:
    """Create a job + FreeShow device + video assignment for a utility; return (job, utility)."""

    async def seed() -> tuple[str, str, str]:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", headers=headers
        ) as client:
            job_id = await _job(client)
            utilities = (await client.get(f"{BASE}/sync/utilities")).json()
            utility_id = utilities[0]["id"]
            await client.post(
                f"{BASE}/jobs/{job_id}/graph/devices",
                json={
                    "domain": "video",
                    "kind": "freeshow_playback",
                    "name": "Freeshow Machine",
                    "attributes": {"freeshow": {"output_id": "PGM", "show_name": "Sunday"}},
                },
            )
            pushed = await client.post(
                f"{BASE}/sync/video/assignments",
                json={"utility_id": utility_id, "job_id": job_id},
            )
            assert pushed.status_code == 200, pushed.text
            return job_id, utility_id, ""

    return asyncio.run(seed())[:2]


def test_socket_sends_assignment_and_ingests_status():
    raw, headers = _seed_token()
    jwt = headers["Authorization"].split(" ", 1)[1]
    job_id, utility_id = _seed_socket_job(headers)

    with TestClient(app) as client:
        with client.websocket_connect(f"{BASE}/ws/sync-utilities?token={jwt}") as observer:
            with client.websocket_connect(f"{BASE}/ws/jobs/{job_id}?token={jwt}") as job_room:
                with client.websocket_connect(f"{BASE}/ws/sync-utilities?token={raw}") as link:
                    # Greeting replay: planned endpoints for the assigned job.
                    assignment = _receive_until(link, "freeshow.assignment")
                    assert assignment["utility_only"] is True
                    payload = assignment["payload"]
                    assert payload["job_id"] == job_id
                    assert payload["bindings"][0]["output_id"] == "PGM"
                    assert payload["bindings"][0]["show_name"] == "Sunday"

                    # A FreeShow-capable hello re-sends the assignment idempotently.
                    link.send_json(
                        {
                            "type": "sync.hello",
                            "payload": {
                                "capabilities": {
                                    "protocol": LATEST_LINK_PROTOCOL,
                                    "freeshow": True,
                                }
                            },
                        }
                    )
                    again = _receive_until(link, "freeshow.assignment")
                    assert again["payload"]["job_id"] == job_id

                    # A malformed/partial report must be logged and skipped, not tear down the
                    # receive loop. Send it first: the valid report below still has to be ingested
                    # and published, which proves the socket survived. (Kept here rather than in a
                    # separate TestClient test — an extra single-socket portal teardown races with
                    # aiosqlite's connection reset on slow CI runners.)
                    link.send_json({"type": "freeshow.status", "payload": {"reachable": True}})

                    # Link reports health + a missing planned output.
                    link.send_json(
                        {
                            "type": "freeshow.status",
                            "payload": {
                                "job_id": job_id,
                                "reachable": True,
                                "transport": "http",
                                "shows": [{"id": "s1", "name": "Sunday"}],
                                "outputs": [{"id": "PGM", "present": False}],
                                "variables": 3,
                                "warnings": [
                                    {
                                        "code": "missing_output",
                                        "message": "PGM not found",
                                        "device_id": payload["bindings"][0]["device_id"],
                                    }
                                ],
                                "error": "",
                            },
                        }
                    )
                    readiness = _receive_until(job_room, "freeshow.readiness")
                    assert readiness["payload"]["utility_id"] == utility_id
                    assert readiness["payload"]["warnings"][0]["code"] == "missing_output"
                    assert readiness["payload"]["updated_at"] > 0

                    badge = None
                    for _ in range(12):
                        event = observer.receive_json()
                        if event["type"] == "freeshow.status":
                            badge = event["payload"]
                            break
                    assert badge is not None, "utilities observer never got freeshow.status"
                    assert badge["reachable"] is True
                    assert badge["warning_count"] == 1
                    # The job-room event must NOT leak to the utilities observer: observers get
                    # the compact badge, never the full report with shows / planned devices.
                # socket teardown order: link, job_room, observer


def test_socket_ignores_a_status_for_a_job_the_utility_does_not_serve(monkeypatch):
    """One venue's Link must not mark another venue's job ready.

    ``publish_job_event`` is patched at the module the receive loop resolves it from, so we can
    assert exactly which job rooms were written to without a second websocket that would need a
    non-blocking receive.
    """
    from app.domains.sync import ws as sync_ws

    published: list[tuple[str, dict]] = []

    async def _capture(job_id, event_type, payload):
        published.append((str(job_id), {"type": event_type, "payload": payload}))

    monkeypatch.setattr(sync_ws, "publish_job_event", _capture)

    raw, headers = _seed_token()
    _job_id, _utility_id = _seed_socket_job(headers)
    other_job = asyncio.run(_job_with_headers(headers))

    with TestClient(app) as client:
        with client.websocket_connect(f"{BASE}/ws/sync-utilities?token={raw}") as link:
            _receive_until(link, "freeshow.assignment")
            link.send_json(
                {
                    "type": "freeshow.status",
                    "payload": {
                        "job_id": other_job,
                        "reachable": True,
                        "warnings": [],
                        "shows": [],
                        "outputs": [],
                        "variables": 0,
                        "error": "",
                    },
                }
            )
            # A hello after the bad frame proves the receive loop is still alive; its reply also
            # gives the loop a turn to process the status before the socket closes.
            link.send_json(
                {
                    "type": "sync.hello",
                    "payload": {"capabilities": {"protocol": LATEST_LINK_PROTOCOL}},
                }
            )
            assert _receive_until(link, "sync.ready")["type"] == "sync.ready"
    assert published == [], "a Link reported readiness for a job it was never assigned"


async def _job_with_headers(headers: dict) -> str:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as client:
        return await _job(client)


async def test_pushing_a_video_assignment_sends_the_planned_bindings(
    auth_headers: dict, monkeypatch
):
    """A push creates the served-job relationship, so bindings must go out immediately.

    Patch the broadcast in the video router (the same helper the greeting uses) so the test can
    assert the exact message without a live utility socket; monkeypatch restores it afterwards.
    """
    import app.domains.video.sync_router as video_sync_router

    sent: list[dict] = []

    async def _capture(utility_id, message):
        sent.append(message)

    monkeypatch.setattr(video_sync_router, "publish_utility_event", _capture)

    client = await _client(auth_headers)
    job_id = await _job(client)
    try:
        utility_id = (await client.post(f"{BASE}/sync/utilities", json={"name": "Laptop"})).json()[
            "id"
        ]
        await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices",
            json={
                "domain": "video",
                "kind": "freeshow_playback",
                "name": "Playback",
                "attributes": {"freeshow": {"output_id": "PGM"}},
            },
        )
        pushed = await client.post(
            f"{BASE}/sync/video/assignments",
            json={"utility_id": utility_id, "job_id": job_id},
        )
        assert pushed.status_code == 200, pushed.text
        assignment = next(m for m in sent if m["type"] == "freeshow.assignment")
        assert assignment["utility_only"] is True
        assert assignment["payload"]["job_id"] == job_id
        assert assignment["payload"]["bindings"][0]["output_id"] == "PGM"
    finally:
        await client.delete(f"{BASE}/jobs/{job_id}")
        await client.aclose()


def test_invalid_freeshow_status_is_rejected_by_validation():
    """A partial report has no job_id, so the ws handler logs it and skips it (see the socket
    test above, which sends one and then proves the loop still ingests a valid report).

    Pure validation here on purpose: a second single-socket TestClient lifecycle races with
    aiosqlite's connection reset during portal shutdown on slow CI runners.
    """
    from pydantic import ValidationError

    from app.domains.sync.schemas import FreeShowStatusIngest

    with pytest.raises(ValidationError):
        FreeShowStatusIngest.model_validate({"reachable": True})
    # A valid report with extra fields a newer Link adds still parses (extra="allow").
    parsed = FreeShowStatusIngest.model_validate(
        {"job_id": "11111111-1111-1111-1111-111111111111", "reachable": True, "future_flag": 1}
    )
    assert parsed.reachable is True
    assert parsed.warnings == []
