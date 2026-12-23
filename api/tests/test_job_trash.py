"""Deleting a job moves it to the trash (review 2026-12-23).

1. A deleted job leaves the job list and every job-scoped route (404, including routes found by a
   ``job_id`` query parameter and the crew share view), its socket refuses to open, and deleting
   records no undo entry. Its Link assignment and paired screen are cut loose, as a hard delete did.
2. The trash lists it (with who deleted it and when it goes for good); a viewer cannot restore it,
   a manager can, and the restored job has all its data back.
3. Only admins remove trashed jobs for good, one or all at once; a job older than 30 days in the
   trash is purged when the trash is read.
"""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_viewer_read_only import _user

from app.core import db as db_mod
from app.domains.audio.models import ProductionJob
from app.domains.display.models import DisplayScreen
from app.domains.graph.models import GraphDevice
from app.domains.history.models import HistoryEntry
from app.domains.sync.models import SyncAssignment, SyncUtility
from app.main import app

BASE = "/api/v1"


def _client(headers: dict) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=headers)


async def _job_with_data(c: AsyncClient, title: str) -> str:
    job = (await c.post(f"{BASE}/jobs", json={"title": title})).json()
    dev = await c.post(f"{BASE}/jobs/{job['id']}/devices", json={"name": "Stagebox A"})
    assert dev.status_code in (200, 201), dev.text
    return job["id"]


async def _attach_link_and_screen(job_id: str) -> None:
    async with db_mod.SessionLocal() as db:
        util = SyncUtility(name="Link", token_lookup=uuid.uuid4().hex, token_hash="x")
        db.add(util)
        await db.flush()
        db.add(SyncAssignment(utility_id=util.id, job_id=uuid.UUID(job_id), list_id=uuid.uuid4()))
        db.add(DisplayScreen(job_id=uuid.UUID(job_id), name="FOH"))
        await db.commit()


async def _count(model, job_id: str) -> int:
    async with db_mod.SessionLocal() as db:
        return (
            await db.scalar(
                select(func.count()).select_from(model).where(model.job_id == uuid.UUID(job_id))
            )
        ) or 0


async def test_trash_hides_and_restore_brings_back(auth_headers) -> None:
    manager = await _user("trash-manager@test.local", "manager")
    viewer = await _user("trash-viewer@test.local", "viewer")
    async with _client(manager) as m, _client(viewer) as v:
        job_id = await _job_with_data(m, "Trash me")
        await _attach_link_and_screen(job_id)
        share = (await m.post(f"{BASE}/jobs/{job_id}/share")).json()["token"]
        async with db_mod.SessionLocal() as db:
            before_history = await db.scalar(
                select(func.count())
                .select_from(HistoryEntry)
                .where(HistoryEntry.scope_id == uuid.UUID(job_id))
            )

        assert (await m.delete(f"{BASE}/jobs/{job_id}")).status_code == 204
        listed = [j["id"] for j in (await m.get(f"{BASE}/jobs")).json()]
        assert job_id not in listed
        gone = await m.get(f"{BASE}/jobs/{job_id}")
        assert gone.status_code == 404 and gone.json()["detail"] == "This job is in the trash"
        assert (await m.get(f"{BASE}/jobs/{job_id}/devices")).status_code == 404
        assert (
            await m.get(f"{BASE}/display/screens", params={"job_id": job_id})
        ).status_code == 404
        assert (await m.delete(f"{BASE}/jobs/{job_id}")).status_code == 404  # already trashed
        crew = await m.get(f"{BASE}/jobs/{job_id}/mobile-view", params={"token": share})
        assert crew.status_code == 404
        assert await _count(SyncAssignment, job_id) == 0
        assert await _count(DisplayScreen, job_id) == 0
        assert await _count(GraphDevice, job_id) > 0  # the data itself stays
        async with db_mod.SessionLocal() as db:
            after_history = await db.scalar(
                select(func.count())
                .select_from(HistoryEntry)
                .where(HistoryEntry.scope_id == uuid.UUID(job_id))
            )
        assert after_history == before_history  # trashing is not an undoable edit

        trash = (await v.get(f"{BASE}/jobs/trash")).json()
        row = next(t for t in trash if t["id"] == job_id)
        assert row["deleted_by"] == "Manager" and row["title"] == "Trash me"
        purge_after = datetime.fromisoformat(row["purge_after"])
        deleted_at = datetime.fromisoformat(row["deleted_at"])
        assert purge_after - deleted_at == timedelta(days=30)

        assert (await v.post(f"{BASE}/jobs/{job_id}/restore")).status_code == 403
        restored = await m.post(f"{BASE}/jobs/{job_id}/restore")
        assert restored.status_code == 200 and restored.json()["title"] == "Trash me"
        assert (await m.get(f"{BASE}/jobs/{job_id}")).status_code == 200
        assert len((await m.get(f"{BASE}/jobs/{job_id}/devices")).json()) >= 1
        assert job_id in [j["id"] for j in (await m.get(f"{BASE}/jobs")).json()]
        assert job_id not in [t["id"] for t in (await m.get(f"{BASE}/jobs/trash")).json()]
        # a live job cannot be "restored"
        assert (await m.post(f"{BASE}/jobs/{job_id}/restore")).status_code == 404


def test_trashed_job_socket_is_refused(auth_headers) -> None:
    token = auth_headers["Authorization"].split()[1]
    with TestClient(app) as client:
        job_id = client.post(f"{BASE}/jobs", json={"title": "Socket"}, headers=auth_headers).json()[
            "id"
        ]
        with client.websocket_connect(f"{BASE}/ws/jobs/{job_id}?token={token}"):
            pass
        assert client.delete(f"{BASE}/jobs/{job_id}", headers=auth_headers).status_code == 204
        try:
            with client.websocket_connect(f"{BASE}/ws/jobs/{job_id}?token={token}") as ws:
                ws.receive_text()
            raise AssertionError("socket opened for a trashed job")
        except WebSocketDisconnect as exc:
            assert exc.code == 1008


async def test_only_admins_purge_and_old_jobs_expire(auth_headers) -> None:
    manager = await _user("purge-manager@test.local", "manager")
    async with _client(manager) as m, _client(auth_headers) as admin:
        one = await _job_with_data(m, "Purge one")
        two = await _job_with_data(m, "Purge two")
        old = await _job_with_data(m, "Old one")
        for job_id in (one, two, old):
            assert (await m.delete(f"{BASE}/jobs/{job_id}")).status_code == 204

        assert (await m.delete(f"{BASE}/jobs/trash/{one}")).status_code == 403
        assert (await m.delete(f"{BASE}/jobs/trash")).status_code == 403
        assert (await admin.delete(f"{BASE}/jobs/trash/{one}")).status_code == 204
        async with db_mod.SessionLocal() as db:
            assert await db.get(ProductionJob, uuid.UUID(one)) is None
            # 31 days in the trash: gone the next time the trash is read
            row = await db.get(ProductionJob, uuid.UUID(old))
            row.deleted_at = datetime.now(UTC) - timedelta(days=31)
            await db.commit()
        trash = [t["id"] for t in (await m.get(f"{BASE}/jobs/trash")).json()]
        assert old not in trash and two in trash
        async with db_mod.SessionLocal() as db:
            assert await db.get(ProductionJob, uuid.UUID(old)) is None

        assert (await admin.delete(f"{BASE}/jobs/trash")).status_code == 204
        assert (await m.get(f"{BASE}/jobs/trash")).json() == []
        async with db_mod.SessionLocal() as db:
            assert await db.get(ProductionJob, uuid.UUID(two)) is None
