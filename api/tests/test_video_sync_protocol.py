"""Video Link protocol: assignment snapshots, telemetry and sync-back proposals.

A written row with no event is a latent bug, and a proposal that can write
itself is worse than no proposal at all. These tests pin both properties:
telemetry is read-only until explicitly approved, and the snapshot sent to a
utility carries keys while every browser-facing copy does not.
"""

import asyncio
import json
from datetime import UTC, datetime
from uuid import UUID

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core import db as db_mod
from app.domains.sync.ws import SyncUtilityManager, sync_utility_ws
from app.domains.sync.ws import manager as utility_manager
from app.domains.video import integration
from app.domains.video.sync_models import VideoSyncAssignment
from app.domains.video.sync_schemas import TelemetryDevice, VideoTelemetryIngest, strip_secrets
from app.domains.video.sync_service import ingest_telemetry
from app.main import app

BASE = "/api/v1"


async def _seed(auth_headers: dict) -> tuple[AsyncClient, str, str, str]:
    client = AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    )
    job = await client.post(f"{BASE}/jobs", json={"title": "Video link"})
    job_id = job.json()["id"]
    utility = await client.post(f"{BASE}/sync/utilities", json={"name": "Stagewire Link video"})
    utility_id = utility.json()["id"]
    batch = await client.post(
        f"{BASE}/jobs/{job_id}/graph/devices/batch",
        json=[{"domain": "video", "kind": "switcher", "name": "ATEM"}],
    )
    device_id = batch.json()[0]["id"]
    await client.put(
        f"{BASE}/jobs/{job_id}/video/devices/{device_id}/streaming/primary",
        json={
            "platform": "youtube",
            "protocol": "rtmp",
            "primary_url": "rtmp://ingest.example/live",
            "active": True,
            "secret": "stream-key-abc",
        },
    )
    await client.patch(
        f"{BASE}/jobs/{job_id}/video/devices/{device_id}/config",
        json={
            "role": "switcher",
            "system_standard": "1080p50",
            "multiviews": [
                {
                    "id": "1",
                    "layout": "2x2",
                    "windows": [{"index": 0, "label": "", "source": None}],
                }
            ],
        },
    )
    return client, job_id, utility_id, device_id


async def test_assignment_snapshot_separates_secret_from_stored_shape(auth_headers: dict) -> None:
    client, job_id, utility_id, _ = await _seed(auth_headers)
    try:
        response = await client.post(
            f"{BASE}/sync/video/assignments", json={"utility_id": utility_id, "job_id": job_id}
        )
        assert response.status_code == 200, response.text
        assert response.json()["device_count"] == 1

        async with db_mod.SessionLocal() as db:
            row = (
                await db.scalars(
                    select(VideoSyncAssignment).where(VideoSyncAssignment.job_id == UUID(job_id))
                )
            ).one()
            stored = row.last_snapshot
            assert "secret" not in stored["devices"][0]["streaming"][0]

        # Pushing twice reuses the same row rather than creating a duplicate.
        again = await client.post(
            f"{BASE}/sync/video/assignments", json={"utility_id": utility_id, "job_id": job_id}
        )
        assert again.json()["id"] == response.json()["id"]

        listed = await client.get(f"{BASE}/sync/video/assignments?job_id={job_id}")
        assert len(listed.json()) == 1
    finally:
        await client.delete(f"{BASE}/jobs/{job_id}")
        await client.aclose()


async def test_utility_only_messages_never_reach_ui_observers() -> None:
    sent: list[dict] = []

    class FakeSocket:
        async def send_text(self, text: str) -> None:
            sent.append({"type": "observer", "text": text})

    manager = SyncUtilityManager()
    manager.add_observer(FakeSocket())  # type: ignore[arg-type]
    await manager.broadcast(
        "utility-1",
        {"type": "video.assignment", "utility_only": True, "payload": {"secret": "key"}},
    )
    assert sent == []


async def test_telemetry_is_read_only_until_a_human_approves(auth_headers: dict) -> None:
    client, job_id, utility_id, device_id = await _seed(auth_headers)
    try:
        pushed = await client.post(
            f"{BASE}/sync/video/assignments", json={"utility_id": utility_id, "job_id": job_id}
        )
        assignment_id = pushed.json()["id"]

        telemetry = VideoTelemetryIngest(
            assignment_id=UUID(assignment_id),
            revision=1,
            devices=[
                TelemetryDevice(
                    identifier="192.168.1.10",
                    device_id=UUID(device_id),
                    transport="idle",
                    stream_status="online",
                    streaming=[
                        {
                            "slot": "primary",
                            "platform": "vimeo",
                            "secret": "should-not-be-stored",
                        }
                    ],
                    labels={"mv/1/0": "Cam 1"},
                    config={"system_standard": "2160p50"},
                )
            ],
        )
        # The WebSocket passes the id as a string; ownership checks must work
        # for both that path and UUID-based REST callers.
        async with db_mod.SessionLocal() as db:
            proposals = await ingest_telemetry(db, utility_id, telemetry)

        assert len(proposals) == 3  # streaming, label, config
        assert {p.kind for p in proposals} == {"streaming", "label", "config"}

        rows = await client.get(f"{BASE}/sync/video/proposals?job_id={job_id}&status=pending")
        assert len(rows.json()) == 3
        assert "should-not-be-stored" not in str(rows.json())

        telemetry_rows = await client.get(f"{BASE}/sync/video/telemetry?job_id={job_id}")
        assert "should-not-be-stored" not in str(telemetry_rows.json())

        # Before approval Stagewire's config is untouched.
        before = await client.get(f"{BASE}/jobs/{job_id}/video/devices/{device_id}/config")
        assert before.json()["system_standard"] == "1080p50"

        seen: list[dict] = []

        class Observer:
            async def send_text(self, text):
                seen.append(json.loads(text))

        observer = Observer()
        utility_manager.add_observer(observer)  # type: ignore[arg-type]
        try:
            config_proposal = next(p for p in proposals if p.kind == "config")
            approved = await client.post(
                f"{BASE}/sync/video/proposals/{config_proposal.id}/approve"
            )
            assert approved.status_code == 200, approved.text
            assert approved.json()["status"] == "approved"
            after = await client.get(f"{BASE}/jobs/{job_id}/video/devices/{device_id}/config")
            assert after.json()["system_standard"] == "2160p50"
            assert any(msg["type"] == "video.sync.proposal" for msg in seen)
        finally:
            utility_manager.remove_observer(observer)  # type: ignore[arg-type]

        streaming_proposal = next(p for p in proposals if p.kind == "streaming")
        rejected = await client.post(f"{BASE}/sync/video/proposals/{streaming_proposal.id}/reject")
        assert rejected.json()["status"] == "rejected"
        profiles = await client.get(f"{BASE}/jobs/{job_id}/video/devices/{device_id}/streaming")
        assert profiles.json()[0]["platform"] == "youtube"

        # Resolved changes are adopted into the baseline: re-observing the exact
        # same state must not raise the same prompt again on the next poll.
        async with db_mod.SessionLocal() as db:
            await ingest_telemetry(db, UUID(utility_id), telemetry)
        pending = await client.get(f"{BASE}/sync/video/proposals?job_id={job_id}&status=pending")
        assert [row["kind"] for row in pending.json()] == ["label"]
    finally:
        await client.delete(f"{BASE}/jobs/{job_id}")
        await client.aclose()


async def test_telemetry_from_a_foreign_utility_is_rejected(auth_headers: dict) -> None:
    client, job_id, utility_id, device_id = await _seed(auth_headers)
    try:
        pushed = await client.post(
            f"{BASE}/sync/video/assignments", json={"utility_id": utility_id, "job_id": job_id}
        )
        other = await client.post(f"{BASE}/sync/utilities", json={"name": "Other utility"})
        payload = VideoTelemetryIngest(
            assignment_id=UUID(pushed.json()["id"]),
            devices=[
                TelemetryDevice(identifier="192.168.1.10", device_id=UUID(device_id), config={})
            ],
        )
        async with db_mod.SessionLocal() as db:
            try:
                await ingest_telemetry(db, UUID(other.json()["id"]), payload)
            except LookupError:
                pass
            else:
                raise AssertionError("foreign utility was allowed to report telemetry")
        rows = await client.get(f"{BASE}/sync/video/telemetry?job_id={job_id}")
        assert rows.json() == []
    finally:
        await client.delete(f"{BASE}/jobs/{job_id}")
        await client.aclose()


def test_secret_stripping_is_recursive() -> None:
    value = {
        "platform": "youtube",
        "secret": "abc",
        "nested": [{"STREAM_KEY": "xyz", "ok": 1}],
    }
    assert strip_secrets(value) == {
        "platform": "youtube",
        "nested": [{"ok": 1}],
    }
    assert integration.decrypt_secret("not-encrypted") == ""


async def test_utility_ws_processes_video_telemetry(auth_headers: dict) -> None:
    """The socket path must validate string ids and create a live proposal.

    This pins the handler end-to-end: a utility reports a change, the backend stages it, and the
    observer socket receives the prompt without polling.
    """
    from app.domains.sync.ws import manager as manager
    from tests.live_socket import LiveSocket

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as client:
        job = (await client.post(f"{BASE}/jobs", json={"title": "Video WS"})).json()
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "WS video"})).json()
        device = (
            await client.post(
                f"{BASE}/jobs/{job['id']}/graph/devices/batch",
                json=[{"domain": "video", "kind": "switcher", "name": "ATEM"}],
            )
        ).json()[0]
        await client.patch(
            f"{BASE}/jobs/{job['id']}/video/devices/{device['id']}/config",
            json={"role": "switcher", "system_standard": "1080p50"},
        )
        assignment = (
            await client.post(
                f"{BASE}/sync/video/assignments",
                json={"utility_id": utility["id"], "job_id": job["id"]},
            )
        ).json()

        seen: list[dict] = []

        class Observer:
            async def send_text(self, text):
                seen.append(json.loads(text))

        observer = Observer()
        manager.add_observer(observer)  # type: ignore[arg-type]
        try:
            socket = LiveSocket(token=utility["token"])
            socket.start(sync_utility_ws)
            await socket.send(
                "video.telemetry",
                {
                    "assignment_id": assignment["id"],
                    "revision": 1,
                    "devices": [
                        {
                            "identifier": "192.168.1.10",
                            "device_id": device["id"],
                            "config": {"system_standard": "2160p50"},
                        }
                    ],
                },
            )
            proposals = []
            for _ in range(200):
                proposals = (
                    await client.get(f"{BASE}/sync/video/proposals", params={"job_id": job["id"]})
                ).json()
                if proposals:
                    break
                await asyncio.sleep(0.05)
            assert len(proposals) == 1
            assert proposals[0]["kind"] == "config"
            assert any(msg["type"] == "video.sync.proposal" for msg in seen)
            await socket.finish()
        finally:
            manager.remove_observer(observer)  # type: ignore[arg-type]
            await client.delete(f"{BASE}/sync/utilities/{utility['id']}")
            await client.delete(f"{BASE}/jobs/{job['id']}")


async def test_a_resolved_change_is_not_proposed_again_on_the_same_socket(
    auth_headers: dict,
) -> None:
    client, job_id, utility_id, device_id = await _seed(auth_headers)
    try:
        pushed = await client.post(
            f"{BASE}/sync/video/assignments", json={"utility_id": utility_id, "job_id": job_id}
        )
        telemetry = VideoTelemetryIngest(
            assignment_id=UUID(pushed.json()["id"]),
            revision=1,
            devices=[
                TelemetryDevice(
                    identifier="ATEM",
                    device_id=UUID(device_id),
                    streaming=[{"slot": "primary", "primary_url": "rtmp://venue.example/live"}],
                    observed_at=datetime.now(UTC),
                )
            ],
        )
        # The socket uses one session for as long as it is open, and still holds what it sent.
        async with db_mod.SessionLocal() as db:
            sent = await db.get(VideoSyncAssignment, telemetry.assignment_id)
            (proposal,) = await ingest_telemetry(db, utility_id, telemetry)
            await client.post(f"{BASE}/sync/video/proposals/{proposal.id}/reject")
            assert await ingest_telemetry(db, utility_id, telemetry) == []
            listed = await client.get(f"{BASE}/sync/video/telemetry?job_id={job_id}")
            assert [(row["job_id"], row["utility_id"]) for row in listed.json()] == [
                (job_id, utility_id)
            ]
            assert sent.last_snapshot["devices"][0]["streaming"][0]["primary_url"] == (
                "rtmp://venue.example/live"
            )
    finally:
        await client.delete(f"{BASE}/jobs/{job_id}")
        await client.aclose()
