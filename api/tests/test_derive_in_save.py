"""#377: a write on the job routes derives the job's edges inside its own transaction.

- The derived edges match the nodes when the response comes back (a deleted channel's patch
  edges are gone).
- A failing derive fails the request and rolls the write back, instead of being logged after the
  write had already committed.
- Sessions that are not a job write's request session commit plainly (no derive).
"""

import pytest
from audio_seed import seed_channel, seed_device, seed_list, seed_point
from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.audio.models import ProductionJob
from app.domains.graph import backfill
from app.domains.graph.backfill import backfill_job
from app.main import app

BASE = "/api/v1"


async def _seed():
    async with db_mod.SessionLocal() as db:
        job = ProductionJob(title="Derive")
        db.add(job)
        await db.flush()
        box = await seed_device(db, job.id, name="Stagebox", device_type="analog_stagebox")
        await db.commit()
        lst = await seed_list(db, job.id, name="FOH")
        ids = []
        for number, label in ((1, "Kick"), (2, "Snare")):
            ch = await seed_channel(db, lst, channel_number=number, source_label=label)
            await seed_point(db, ch, position=0, device_id=box.id)
            ids.append(ch.id)
        await db.commit()
        await backfill_job(db, job.id)
        return job.id, ids


async def _graph(client, headers, job_id):
    return (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=headers)).json()


def _edges_of(graph, label):
    ids = {d["id"] for d in graph["devices"] if d["kind"] == "channel" and d["name"] == label}
    return [e for e in graph["edges"] if e["src_device_id"] in ids or e["dst_device_id"] in ids]


@pytest.mark.asyncio
async def test_a_job_write_derives_its_edges_in_the_same_save(auth_headers):
    job_id, (kick, _snare) = await _seed()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        before = await _graph(client, auth_headers, job_id)
        assert _edges_of(before, "Kick") and _edges_of(before, "Snare")
        lists = (
            await client.get(f"{BASE}/jobs/{job_id}/channel-lists", headers=auth_headers)
        ).json()
        revision = next(c for c in lists[0]["channels"] if c["id"] == str(kick))["revision"]
        res = await client.delete(
            f"{BASE}/jobs/{job_id}/channels/{kick}",
            params={"expected_revision": revision},
            headers=auth_headers,
        )
        assert res.status_code in (200, 204), res.text
        after = await _graph(client, auth_headers, job_id)
        assert not _edges_of(after, "Kick")
        assert len(_edges_of(after, "Snare")) == len(_edges_of(before, "Snare"))


@pytest.mark.asyncio
async def test_a_failing_derive_rolls_the_write_back(auth_headers, monkeypatch):
    job_id, (kick, _) = await _seed()

    async def broken(db, job):
        raise RuntimeError("derive failed")

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        lists = (
            await client.get(f"{BASE}/jobs/{job_id}/channel-lists", headers=auth_headers)
        ).json()
        channel = next(c for c in lists[0]["channels"] if c["id"] == str(kick))
        monkeypatch.setattr(backfill, "derive_job_edges", broken)
        res = await client.patch(
            f"{BASE}/jobs/{job_id}/channels/{kick}",
            json={"source_label": "Kick In", "expected_revision": channel["revision"]},
            headers=auth_headers,
        )
        assert res.status_code == 500
        monkeypatch.undo()
        lists = (
            await client.get(f"{BASE}/jobs/{job_id}/channel-lists", headers=auth_headers)
        ).json()
        labels = [c["source_label"] for c in lists[0]["channels"]]
        assert "Kick In" not in labels and "Kick" in labels


@pytest.mark.asyncio
async def test_overlapping_writes_to_one_job_both_land(auth_headers):
    """Two edits to one job at once queue on the job's locks instead of deadlocking."""
    import asyncio

    job_id, (kick, snare) = await _seed()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        lists = (
            await client.get(f"{BASE}/jobs/{job_id}/channel-lists", headers=auth_headers)
        ).json()
        rev = {c["id"]: c["revision"] for c in lists[0]["channels"]}

        async def rename(ch, label):
            return await client.patch(
                f"{BASE}/jobs/{job_id}/channels/{ch}",
                json={"source_label": label, "expected_revision": rev[str(ch)]},
                headers=auth_headers,
            )

        results = await asyncio.wait_for(
            asyncio.gather(rename(kick, "Kick In"), rename(snare, "Snare Top")), timeout=30
        )
        assert [r.status_code for r in results] == [200, 200], [r.text for r in results]
        after = await _graph(client, auth_headers, job_id)
        assert _edges_of(after, "Kick In") and _edges_of(after, "Snare Top")


@pytest.mark.asyncio
async def test_other_sessions_commit_without_deriving(monkeypatch):
    calls = []

    async def spy(db, job):
        calls.append(job)
        return backfill.BackfillResult()

    monkeypatch.setattr(backfill, "derive_job_edges", spy)
    async with db_mod.SessionLocal() as db:
        db.add(ProductionJob(title="Plain"))
        await db.commit()
    assert calls == []


@pytest.mark.asyncio
async def test_the_full_rebuild_is_an_admin_repair_tool(auth_headers):
    """``POST /graph/backfill`` stays for repairing old data, for admins only."""
    from app.domains.auth.models import User
    from app.domains.auth.security import create_access_token, hash_password

    job_id, _ = await _seed()
    async with db_mod.SessionLocal() as db:
        editor = User(
            email="editor@test.local",
            password_hash=hash_password("editorpass"),
            first_name="Ed",
            last_name="Itor",
            full_name="Ed Itor",
            role="manager",
            is_active=True,
            is_admin=False,
            auth_source="local",
        )
        db.add(editor)
        await db.commit()
        await db.refresh(editor)
    headers = {
        "Authorization": f"Bearer {create_access_token(editor.id, editor.email, editor.role)}"
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        denied = await client.post(f"{BASE}/jobs/{job_id}/graph/backfill", headers=headers)
        assert denied.status_code == 403
        allowed = await client.post(f"{BASE}/jobs/{job_id}/graph/backfill", headers=auth_headers)
        assert allowed.status_code == 200, allowed.text


async def test_job_lock_is_reentrant_for_its_task():
    """A job write holds the job lock for the whole request; handlers inside take it again."""
    import asyncio
    import uuid

    from app.domains.graph.backfill import job_lock

    lock = job_lock(uuid.uuid4())
    async with lock:
        async with lock:  # would hang if not re-entrant
            assert lock.locked()
        assert lock.locked()  # the outer hold is still there
    assert not lock.locked()

    # another task still waits for it
    order: list[str] = []

    async def other() -> None:
        async with lock:
            order.append("other")

    async with lock:
        task = asyncio.create_task(other())
        await asyncio.sleep(0)
        order.append("first")
    await task
    assert order == ["first", "other"]
