"""Sync utility registry, assignment push and utility WebSocket.

The utility connects out to Stagewire, so these tests cover both halves: the REST
surface a logged-in user uses to register a utility and push a channel list, and
the socket a utility uses to receive that push plus live job events.
"""

import asyncio
import json
import time
import uuid
from collections.abc import Callable
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.core import db as db_mod
from app.domains.audio.ws import SENDER_ID
from app.domains.audio.ws import manager as job_manager
from app.domains.auth.models import User
from app.domains.auth.security import create_access_token, hash_password
from app.domains.sync import service, token
from app.domains.sync.models import SyncAssignment, SyncUtility
from app.domains.sync.ws import deliver_cross_worker, sync_utility_ws
from app.domains.sync.ws import manager as utility_manager
from app.main import app
from tests.live_socket import LiveSocket

BASE = "/api/v1"


@pytest.fixture(autouse=True)
async def _clean_sync_rows():
    async with db_mod.SessionLocal() as db:
        await db.execute(delete(SyncAssignment))
        await db.execute(delete(SyncUtility))
        await db.commit()
    yield
    utility_manager.connections.clear()
    utility_manager.job_rooms.clear()


def test_input_capacity_drives_expansion_base() -> None:
    from types import SimpleNamespace

    from app.domains.sync.service import input_capacity

    ar2412 = SimpleNamespace(
        attributes={
            "ports": [
                {"direction": "in", "signal": "audio", "connector": "xlr3", "channels": 24},
                {"direction": "in", "signal": "data", "connector": "dsnake", "channels": 1},
            ]
        }
    )
    ab168 = SimpleNamespace(
        attributes={
            "ports": [{"direction": "in", "signal": "audio", "connector": "xlr3", "channels": 16}]
        }
    )
    assert input_capacity(ar2412) == 24
    assert input_capacity(ab168) == 16  # expansion therefore starts at 17


def test_utility_token_helpers_roundtrip() -> None:
    raw = token.generate_utility_token()
    assert token.verify_token_hash(raw, token.hash_for_verification(raw))
    assert not token.verify_token_hash("wrong", token.hash_for_verification(raw))
    assert token.hash_for_lookup(raw) != raw


async def test_register_list_rename_and_revoke(auth_headers: dict) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        created = await c.post(f"{BASE}/sync/utilities", json={"name": "FOH laptop"})
        assert created.status_code == 201
        utility_id = created.json()["id"]
        assert created.json()["token"]
        assert created.json()["connected"] is False

        listed = await c.get(f"{BASE}/sync/utilities")
        assert listed.status_code == 200
        assert [u["name"] for u in listed.json()] == ["FOH laptop"]
        assert "token" not in listed.json()[0]

        patched = await c.patch(
            f"{BASE}/sync/utilities/{utility_id}",
            json={"name": "FOH mac"},
        )
        assert patched.status_code == 200
        assert patched.json()["name"] == "FOH mac"

        revoked = await c.delete(f"{BASE}/sync/utilities/{utility_id}")
        assert revoked.status_code == 204
        assert (await c.get(f"{BASE}/sync/utilities")).json() == []


async def test_regenerate_token_invalidates_the_old_one(auth_headers: dict) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        created = await c.post(f"{BASE}/sync/utilities", json={"name": "Regenerate me"})
        utility_id = created.json()["id"]
        old_raw = created.json()["token"]
        async with db_mod.SessionLocal() as db:
            assert await service.verify_utility_token(db, old_raw) is not None

        new = await c.post(f"{BASE}/sync/utilities/{utility_id}/token")
        assert new.status_code == 200
        assert new.json()["token"] != old_raw
        async with db_mod.SessionLocal() as db:
            assert await service.verify_utility_token(db, old_raw) is None
            assert await service.verify_utility_token(db, new.json()["token"]) is not None


async def _seed_job_list_channel(client: AsyncClient) -> tuple[str, str]:
    job = await client.post(f"{BASE}/jobs", json={"title": "Sync", "venue_name": "V"})
    job_id = job.json()["id"]
    cl = await client.post(
        f"{BASE}/jobs/{job_id}/channel-lists", json={"name": "FOH", "position": 0}
    )
    list_id = cl.json()["id"]
    await client.post(
        f"{BASE}/jobs/{job_id}/channel-lists/{list_id}/channels",
        json={"channel_number": 1, "source_label": "Kick", "color_code": "#ff0000"},
    )
    return job_id, list_id


async def test_push_assignment_builds_snapshot(auth_headers: dict, monkeypatch) -> None:
    published: list[dict] = []

    async def capture(utility_id, message):
        published.append(message)

    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", capture)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        utility = (await c.post(f"{BASE}/sync/utilities", json={"name": "Push target"})).json()
        job_id, list_id = await _seed_job_list_channel(c)

        resp = await c.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility["id"], "job_id": job_id, "list_id": list_id},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["job_id"] == job_id

    assert len(published) == 1
    assert published[0]["type"] == "sync.assignment"
    payload = published[0]["payload"]
    assert payload["job_id"] == job_id
    snapshot = payload["snapshot"]
    assert snapshot["channels"][0]["name"] == "Kick"
    assert snapshot["channels"][0]["color"] == "#ff0000"
    assert snapshot["revision"] > 0

    # Re-pushing the same triple updates the existing row instead of creating a duplicate.
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        again = await c.get(f"{BASE}/sync/assignments")
        assert len(again.json()) == 1


async def test_sending_a_second_list_replaces_the_first_on_that_utility(
    auth_headers: dict, monkeypatch
) -> None:
    """One sound list per Link: the earlier list is unassigned before the new one is sent."""
    published: list[dict] = []

    async def capture(utility_id, message):
        published.append(message)

    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", capture)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        utility = (await c.post(f"{BASE}/sync/utilities", json={"name": "One list"})).json()
        job_id, first_list = await _seed_job_list_channel(c)
        second = (
            await c.post(f"{BASE}/jobs/{job_id}/channel-lists", json={"name": "Second"})
        ).json()["id"]
        await c.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility["id"], "job_id": job_id, "list_id": first_list},
        )
        published.clear()
        await c.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility["id"], "job_id": job_id, "list_id": second},
        )
        remaining = (
            await c.get(f"{BASE}/sync/assignments", params={"utility_id": utility["id"]})
        ).json()

    assert [a["list_id"] for a in remaining] == [second]
    assert [m["type"] for m in published] == ["sync.unassign", "sync.assignment"]
    assert published[1]["payload"]["list_id"] == second


async def test_snapshot_carries_the_stereo_link_with_the_partners_channel_number(
    auth_headers: dict, monkeypatch
) -> None:
    published: list[dict] = []

    async def capture(utility_id, message):
        published.append(message)

    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", capture)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        utility = (await c.post(f"{BASE}/sync/utilities", json={"name": "Stereo"})).json()
        job_id, list_id = await _seed_job_list_channel(c)
        ids = []
        for number, label in ((2, "Keys R"), (3, "Vox")):
            made = await c.post(
                f"{BASE}/jobs/{job_id}/channel-lists/{list_id}/channels",
                json={"channel_number": number, "source_label": label},
            )
            ids.append(made.json()["id"])
        first = (await c.get(f"{BASE}/jobs/{job_id}/channel-lists")).json()[0]["channels"]
        ch1 = next(x for x in first if x["channel_number"] == 1)
        linked = await c.post(
            f"{BASE}/jobs/{job_id}/channel-lists/{list_id}/console/link",
            json={"primary_channel_id": ch1["id"]},
        )
        assert linked.status_code == 200, linked.text
        published.clear()
        await c.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility["id"], "job_id": job_id, "list_id": list_id},
        )

    by_number = {ch["channel_number"]: ch for ch in published[0]["payload"]["snapshot"]["channels"]}
    assert (by_number[1]["stereo_role"], by_number[1]["stereo_partner"]) == ("primary", 2)
    assert (by_number[2]["stereo_role"], by_number[2]["stereo_partner"]) == ("secondary", 1)
    # an unlinked channel carries no stereo information at all
    assert (by_number[3]["stereo_role"], by_number[3]["stereo_partner"]) == ("", 0)


async def test_push_assignment_rejects_unknown_job_and_list(auth_headers: dict) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        utility = (await c.post(f"{BASE}/sync/utilities", json={"name": "Validation"})).json()
        missing_job = uuid.uuid4()
        resp = await c.post(
            f"{BASE}/sync/assignments",
            json={
                "utility_id": utility["id"],
                "job_id": str(missing_job),
                "list_id": str(uuid.uuid4()),
            },
        )
        assert resp.status_code == 404


async def test_unassign_publishes_event(auth_headers: dict, monkeypatch) -> None:
    published: list[dict] = []

    async def capture(utility_id, message):
        published.append(message)

    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", capture)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        utility = (await c.post(f"{BASE}/sync/utilities", json={"name": "Unassign"})).json()
        job_id, list_id = await _seed_job_list_channel(c)
        pushed = await c.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility["id"], "job_id": job_id, "list_id": list_id},
        )
        assignment_id = pushed.json()["id"]
        deleted = await c.delete(f"{BASE}/sync/assignments/{assignment_id}")
        assert deleted.status_code == 204

    assert published[-1]["type"] == "sync.unassign"
    assert published[-1]["payload"]["job_id"] == job_id


async def _seed_token() -> tuple[str, dict]:
    async with db_mod.SessionLocal() as db:
        # The auth_headers fixture deletes users between tests; the socket tests do not use it,
        # so they re-create their own user here.
        await db.execute(delete(User).where(User.email == "sync@test.local"))
        await db.commit()
        user = User(
            email="sync@test.local",
            password_hash=hash_password("syncpass"),
            full_name="Sync User",
            role="manager",
            is_active=True,
            is_admin=False,
            auth_source="local",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        _, raw = await service.create_utility(db, name="Socket laptop", created_by_user_id=user.id)
        headers = {"Authorization": f"Bearer {create_access_token(user.id, user.email, user.role)}"}
        return raw, headers


async def _eventually(condition: Callable[[], bool]) -> None:
    """Wait until a registry change (a socket joining the manager) is visible on this loop."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 10
    while not condition():
        if loop.time() > deadline:
            raise AssertionError("the condition never became true")
        await asyncio.sleep(0.01)


async def test_utility_websocket_accepts_token_and_replies_ready() -> None:
    raw, _ = await _seed_token()
    socket = LiveSocket(token=raw)
    socket.start(sync_utility_ws)
    await socket.send(
        "sync.hello", {"platform": "linux", "version": "0.1.0", "console_model": "GLD"}
    )
    assert (await socket.wait_for("sync.ready"))["type"] == "sync.ready"
    await socket.finish()


async def test_utility_websocket_rejects_bad_token() -> None:
    socket = LiveSocket(token="not-a-token")
    socket.start(sync_utility_ws)
    await socket.connection_refused()
    assert socket.closed_code == 1008
    assert socket.sent == []


async def test_utility_websocket_receives_pushed_assignment() -> None:
    raw, headers = await _seed_token()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as client:
        job_id, list_id = await _seed_job_list_channel(client)
        async with db_mod.SessionLocal() as db:
            utility_id = str(list(await service.list_utilities(db))[0].id)

        socket = LiveSocket(token=raw)
        socket.start(sync_utility_ws)
        await socket.wait_for("sync.settings")
        resp = await client.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility_id, "job_id": job_id, "list_id": list_id},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        message = await socket.wait_for("sync.assignment")
        assert message["payload"]["snapshot"]["channels"][0]["name"] == "Kick"
        # The socket is also in the job room, so job events arrive on it directly.
        assert job_id in job_manager.rooms
        await socket.finish()


async def test_settings_are_stored_and_pushed_to_utility(auth_headers: dict) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Settings"})).json()
        first = await client.patch(
            f"{BASE}/sync/utilities/{utility['id']}/settings",
            json={
                "ms_base_url": "http://127.0.0.1:8080",
                "extra": {"scan_interval": 5},
                "ms_api_user": "admin",
                "ms_api_password": "secret",
            },
        )
        assert first.status_code == 200
        assert first.json()["settings_revision"] == 1
        assert first.json()["settings"]["scan_interval"] == 5
        assert first.json()["has_api_password"] is True
        second = await client.patch(
            f"{BASE}/sync/utilities/{utility['id']}/settings",
            json={"ms_api_user": "operator"},
        )
        assert second.json()["settings_revision"] == 2
        assert second.json()["ms_base_url"] == "http://127.0.0.1:8080"


async def test_settings_keep_the_shure_domain(auth_headers: dict) -> None:
    """The grouped Audio/Video toggles must survive the settings round trip (issue #198).

    The web dialog offers `shure` (Audio); the allowlist used to drop it silently, so the Shure
    plugin never started. Unknown values stay filtered, and `freeshow` is unknown since the bridge
    was removed (#385).
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Domains"})).json()
        res = await client.patch(
            f"{BASE}/sync/utilities/{utility['id']}/settings",
            json={"domains": ["audio", "shure", "video", "freeshow", "bogus"]},
        )
        assert res.status_code == 200
        assert res.json()["settings"]["domains"] == ["audio", "shure", "video"]


async def test_log_level_is_stored_and_pushed_to_link(auth_headers: dict) -> None:
    """The Link log level rides the settings push (protocol 27): stored on the utility."""
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Log level"})).json()
        res = await client.patch(
            f"{BASE}/sync/utilities/{utility['id']}/settings",
            json={"extra": {"log_level": "DEBUG"}},
        )
        assert res.status_code == 200
        assert res.json()["settings"]["log_level"] == "DEBUG"


async def test_two_utilities_can_be_revoked(auth_headers: dict) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        first = await client.post(f"{BASE}/sync/utilities", json={"name": "Revoke one"})
        second = await client.post(f"{BASE}/sync/utilities", json={"name": "Revoke two"})
        assert (
            await client.delete(f"{BASE}/sync/utilities/{first.json()['id']}")
        ).status_code == 204
        assert (
            await client.delete(f"{BASE}/sync/utilities/{second.json()['id']}")
        ).status_code == 204


async def test_clear_stale_endpoint_publishes_event(auth_headers: dict, monkeypatch) -> None:
    published: list[tuple[str, dict]] = []

    async def capture(utility_id, message):
        published.append((str(utility_id), message))

    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", capture)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Clear"})).json()
        response = await client.post(f"{BASE}/sync/utilities/{utility['id']}/clear-stale")
        assert response.status_code == 200
    assert published[0][1]["type"] == "sync.clear_stale"


async def test_utility_receives_settings_and_can_ack() -> None:
    raw, _ = await _seed_token()
    async with db_mod.SessionLocal() as db:
        utility_id = str(list(await service.list_utilities(db))[0].id)
    async with db_mod.SessionLocal() as db:
        found = await service.get_utility(db, UUID(utility_id))
        updated = await service.update_settings(db, found, ms_api_password="secret")
    revision = updated.settings_revision

    socket = LiveSocket(token=raw)
    socket.start(sync_utility_ws)
    message = await socket.wait_for("sync.settings")
    assert message["payload"]["revision"] == revision
    assert "ms_base_url" in message["payload"]["settings"]
    assert message["payload"]["settings"]["ms_api_password"] == "secret"
    assert message["payload"]["settings"]["utility_name"]
    await socket.send("sync.settings.ack", {"revision": revision, "log_level": "DEBUG"})
    assert (await socket.wait_for("sync.settings.status"))["payload"]["revision"] == revision
    await socket.finish()

    # The level the Link runs at is kept in capabilities (protocol 29), so the dialog shows it.
    async with db_mod.SessionLocal() as db:
        found = await service.get_utility(db, UUID(utility_id))
    assert found.settings_acked_revision == revision
    assert found.capabilities["log_level"] == "DEBUG"


async def test_hello_keeps_the_settings_link_reports(auth_headers: dict) -> None:
    """Protocol 30: the saved values the Link reports are kept in capabilities, so the Link dialog
    shows what Link has. Only the reported values are stored; the hello itself is not rewritten."""
    raw, _ = await _seed_token()
    async with db_mod.SessionLocal() as db:
        utility_id = str(list(await service.list_utilities(db))[0].id)
    socket = LiveSocket(token=raw)
    socket.start(sync_utility_ws)
    await socket.send(
        "sync.hello",
        {
            "platform": "python",
            "version": "30",
            "console_model": "GLD",
            "capabilities": {
                "protocol": 30,
                "settings": {"sync_stereo": True, "ms_base_url": "http://127.0.0.1:8080"},
            },
        },
    )
    await socket.wait_for("sync.presence")
    await socket.finish()
    async with db_mod.SessionLocal() as db:
        found = await service.get_utility(db, UUID(utility_id))
    assert found.capabilities["settings"] == {
        "sync_stereo": True,
        "ms_base_url": "http://127.0.0.1:8080",
    }


async def test_assignment_is_replayed_to_a_reconnecting_utility() -> None:
    raw, headers = await _seed_token()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as client:
        job_id, list_id = await _seed_job_list_channel(client)
        await client.post(
            f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/outputs",
            json={"name": "Mix 1", "position": 0},
        )
        async with db_mod.SessionLocal() as db:
            utility_id = str(list(await service.list_utilities(db))[0].id)
        pushed = await client.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility_id, "job_id": job_id, "list_id": list_id},
        )
        assert pushed.status_code == 200

        # A fresh socket connects after the push: the assignment must be replayed.
        socket = LiveSocket(token=raw)
        socket.start(sync_utility_ws)
        await socket.wait_for("sync.settings")
        assignment = await socket.wait_for("sync.assignment")
        assert assignment["payload"]["job_id"] == job_id
        assert assignment["payload"]["list_id"] == list_id
        assert assignment["payload"]["snapshot"]["channels"][0]["name"] == "Kick"
        # a connect replay is marked: the Link adopts it without writing the console (protocol 33)
        assert assignment["payload"]["replay"] is True
        assert "phantom_power" in assignment["payload"]["snapshot"]["channels"][0]
        assert assignment["payload"]["snapshot"]["outputs"][0]["role"] == ""

        # A job edit (list.upsert) makes the utility ask for a fresh snapshot.
        await socket.send("sync.refresh")
        refreshed = await socket.wait_for("sync.assignment")
        assert refreshed["payload"]["snapshot"]["channels"][0]["name"] == "Kick"
        await socket.finish()


async def test_nanosecond_assignment_revision_can_be_acked() -> None:
    raw, headers = await _seed_token()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as client:
        job_id, list_id = await _seed_job_list_channel(client)
        async with db_mod.SessionLocal() as db:
            utility_id = str(list(await service.list_utilities(db))[0].id)
        await client.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility_id, "job_id": job_id, "list_id": list_id},
        )

    revision = time.time_ns()
    socket = LiveSocket(token=raw)
    socket.start(sync_utility_ws)
    await socket.wait_for("sync.settings")
    assignment = await socket.wait_for("sync.assignment")
    await socket.send(
        "sync.status",
        {
            "assignment_id": assignment["payload"]["assignment_id"],
            "applied_revision": revision,
            "last_error": "",
        },
    )
    await socket.wait_for("sync.status")
    await socket.finish()

    async with db_mod.SessionLocal() as db:
        rows = await service.list_assignments(db, utility_id=UUID(utility_id))
    assert rows[0].applied_revision == revision


async def test_observer_sees_presence_and_pushed_assignment() -> None:
    raw, headers = await _seed_token()
    jwt = headers["Authorization"].split(" ", 1)[1]
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as client:
        job_id, list_id = await _seed_job_list_channel(client)
        async with db_mod.SessionLocal() as db:
            utility_id = str(list(await service.list_utilities(db))[0].id)

        # The observer connects first so it sees the utility's presence event.
        observer = LiveSocket(token=jwt)
        observer.start(sync_utility_ws)
        await _eventually(lambda: observer in utility_manager.observers)
        link = LiveSocket(token=raw)
        link.start(sync_utility_ws)

        presence = await observer.wait_for("sync.presence")
        assert presence["payload"]["utility_id"] == utility_id
        assert presence["payload"]["connected"] is True

        resp = await client.post(
            f"{BASE}/sync/assignments",
            json={"utility_id": utility_id, "job_id": job_id, "list_id": list_id},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        pushed = await observer.wait_for("sync.assignment")
        assert pushed["payload"]["snapshot"]["channels"][0]["name"] == "Kick"

        # Console drift report (issue #345): a malformed answer is dropped, a valid one reaches
        # the observer as sync.drift.report tagged with the utility and the request id.
        await link.send("sync.drift.result", {"request_id": "bad", "items": [{"number": 0}]})
        await link.send(
            "sync.drift.result",
            {
                "request_id": "r1",
                "job_id": job_id,
                "list_id": list_id,
                "list_name": "FOH",
                "items": [
                    {"number": 1, "field": "name", "stagewire": "Kick", "console": "Kik"},
                    {"number": 1, "field": "phantom", "stagewire": False, "console": True},
                ],
            },
        )
        drift = await observer.wait_for("sync.drift.report")
        assert drift["payload"]["request_id"] == "r1"
        assert drift["payload"]["utility_id"] == utility_id
        assert [i["field"] for i in drift["payload"]["items"]] == ["name", "phantom"]
        assert not [m for m in observer.sent if m.get("payload", {}).get("request_id") == "bad"]
        # the job's "Ready for show" page keeps a summary of it (#379) ...
        from app.domains.readiness.service import console_check

        kept = await console_check(job_id)
        assert kept is not None and (kept.list_name, kept.differences) == ("FOH", 2)
        # ... but only for a job this Link serves: a report naming another job is not kept
        other = str(uuid.uuid4())
        await link.send("sync.drift.result", {"request_id": "r2", "job_id": other})
        await observer.wait_for("sync.drift.report")
        assert await console_check(other) is None
        # ... and the answer to a one-row write ("use Stagewire") reaches it too
        await link.send(
            "sync.drift.fixed", {"request_id": "f1", "number": 1, "field": "name", "error": ""}
        )
        fixed = await observer.wait_for("sync.drift.fixed")
        assert fixed["payload"]["request_id"] == "f1"
        assert fixed["payload"]["utility_id"] == utility_id
        await link.finish()
        await observer.finish()


async def test_manager_broadcast_subscribes_utility_to_job_room() -> None:
    class FakeSocket:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send_text(self, text: str) -> None:
            self.sent.append(text)

    utility_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    socket = FakeSocket()
    await utility_manager.connect(utility_id, socket)  # type: ignore[arg-type]
    try:
        await utility_manager.broadcast(
            utility_id,
            {"type": "sync.assignment", "payload": {"job_id": job_id}},
        )
        assert json.loads(socket.sent[0])["type"] == "sync.assignment"
        assert socket in job_manager.rooms[job_id]

        await utility_manager.broadcast(
            utility_id, {"type": "sync.unassign", "payload": {"job_id": job_id}}
        )
        assert socket not in job_manager.rooms.get(job_id, set())
    finally:
        utility_manager.disconnect(utility_id, socket)  # type: ignore[arg-type]


async def test_cross_worker_delivery_ignores_own_and_other_scopes() -> None:
    class FakeSocket:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send_text(self, text: str) -> None:
            self.sent.append(text)

    utility_id = str(uuid.uuid4())
    socket = FakeSocket()
    await utility_manager.connect(utility_id, socket)  # type: ignore[arg-type]
    try:
        await deliver_cross_worker(
            {
                "sender_id": SENDER_ID,
                "scope": "sync_utility",
                "scope_id": utility_id,
                "message": {"type": "a"},
            }
        )
        await deliver_cross_worker(
            {"sender_id": "other", "scope": "job", "scope_id": utility_id, "message": {"type": "b"}}
        )
        assert socket.sent == []
        await deliver_cross_worker(
            {
                "sender_id": "other",
                "scope": "sync_utility",
                "scope_id": utility_id,
                "message": {"type": "sync.assignment", "payload": {}},
            }
        )
        assert json.loads(socket.sent[0])["type"] == "sync.assignment"
    finally:
        utility_manager.disconnect(utility_id, socket)  # type: ignore[arg-type]


async def test_restart_endpoint_publishes_event_only_for_a_connected_new_enough_link(
    auth_headers: dict, monkeypatch
) -> None:
    from app.domains.sync import router as sync_router
    from app.domains.sync.schemas import RESTART_MIN_PROTOCOL

    published: list[tuple[str, dict]] = []

    async def capture(utility_id, message):
        published.append((str(utility_id), message))

    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", capture)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=auth_headers
    ) as client:
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Restart"})).json()
        url = f"{BASE}/sync/utilities/{utility['id']}/restart"
        assert (
            await client.post(f"{BASE}/sync/utilities/{uuid.uuid4()}/restart")
        ).status_code == 404
        # offline: nobody would receive it
        assert (await client.post(url)).status_code == 409
        monkeypatch.setitem(utility_manager.connections, utility["id"], object())
        # connected but older than protocol 7 (or silent): it would ignore the message
        for caps in (None, {"protocol": RESTART_MIN_PROTOCOL - 1}):
            monkeypatch.setattr(
                sync_router.service,
                "get_utility",
                _utility_with(caps, utility["id"]),
            )
            assert (await client.post(url)).status_code == 409
        monkeypatch.setattr(
            sync_router.service,
            "get_utility",
            _utility_with({"protocol": RESTART_MIN_PROTOCOL}, utility["id"]),
        )
        assert (await client.post(url)).json() == {"queued": True}
    assert [m["type"] for _, m in published] == ["sync.restart"]


async def test_drift_endpoint_asks_only_a_connected_new_enough_link(
    auth_headers: dict, monkeypatch
) -> None:
    from app.domains.sync import router as sync_router
    from app.domains.sync.schemas import DRIFT_MIN_PROTOCOL

    published: list[tuple[str, dict]] = []

    async def capture(utility_id, message):
        published.append((str(utility_id), message))

    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", capture)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as client:
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Drift"})).json()
        url = f"{BASE}/sync/utilities/{utility['id']}/drift"
        assert (await client.post(f"{BASE}/sync/utilities/{uuid.uuid4()}/drift")).status_code == 404
        assert (await client.post(url)).status_code == 409  # offline
        monkeypatch.setitem(utility_manager.connections, utility["id"], object())
        for caps in (None, {"protocol": DRIFT_MIN_PROTOCOL - 1}):
            monkeypatch.setattr(
                sync_router.service, "get_utility", _utility_with(caps, utility["id"])
            )
            too_old = await client.post(url)
            assert too_old.status_code == 409 and "update" in too_old.json()["detail"]
        monkeypatch.setattr(
            sync_router.service,
            "get_utility",
            _utility_with({"protocol": DRIFT_MIN_PROTOCOL}, utility["id"]),
        )
        first = (await client.post(url)).json()["request_id"]
        second = (await client.post(url)).json()["request_id"]
        # "Use Stagewire" on one row: Link is asked to write that field; bad rows are rejected
        for bad in ({"number": 0, "field": "name"}, {"number": 3, "field": "colour"}):
            assert (await client.post(f"{url}/fix", json=bad)).status_code == 422
        fix = (await client.post(f"{url}/fix", json={"number": 3, "field": "phantom"})).json()
    assert first != second
    assert [m["type"] for _, m in published] == ["sync.drift.request"] * 2 + ["sync.drift.fix"]
    assert published[0][1]["utility_only"] is True
    assert published[0][1]["payload"] == {"request_id": first}
    assert published[2][1]["utility_only"] is True
    assert published[2][1]["payload"] == {
        "request_id": fix["request_id"],
        "number": 3,
        "field": "phantom",
    }


def _utility_with(capabilities, utility_id):
    from types import SimpleNamespace

    async def get_utility(_db, _id):
        return SimpleNamespace(id=utility_id, capabilities=capabilities)

    return get_utility


# --- "needs a new send": per-scope staleness since the last push ------------------------------


async def _ignore_publish(utility_id, message) -> None:
    return None


async def _push(client: AsyncClient, utility_id: str, job_id: str, list_id: str) -> None:
    sent = await client.post(
        f"{BASE}/sync/assignments",
        json={"utility_id": utility_id, "job_id": job_id, "list_id": list_id},
    )
    assert sent.status_code == 200, sent.text


async def _stale(client: AsyncClient, job_id: str) -> list[dict]:
    resp = await client.get(f"{BASE}/sync/assignments/stale", params={"job_id": job_id})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _edit_channel(client: AsyncClient, job_id: str, **fields):
    """PATCH channel 1 with its current revision (channel edits are optimistic-locked)."""
    lists = (await client.get(f"{BASE}/jobs/{job_id}/channel-lists")).json()
    channel = next(x for x in lists[0]["channels"] if x["channel_number"] == 1)
    resp = await client.patch(
        f"{BASE}/jobs/{job_id}/channels/{channel['id']}",
        json={**fields, "expected_revision": channel["revision"]},
    )
    assert resp.status_code == 200, resp.text


async def test_a_rename_after_a_push_is_reported_as_unsent_names_only(
    auth_headers: dict, monkeypatch
) -> None:
    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", _ignore_publish)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        utility = (await c.post(f"{BASE}/sync/utilities", json={"name": "Stale"})).json()
        job_id, list_id = await _seed_job_list_channel(c)
        await _push(c, utility["id"], job_id, list_id)
        assert [row["changed"] for row in await _stale(c, job_id)] == [[]]  # just sent

        await _edit_channel(c, job_id, source_label="Snare")
        rows = await _stale(c, job_id)
        assert [row["changed"] for row in rows] == [["names"]]
        assert rows[0]["utility_id"] == utility["id"] and rows[0]["list_id"] == list_id

        await _push(c, utility["id"], job_id, list_id)  # sending again clears it
        assert [row["changed"] for row in await _stale(c, job_id)] == [[]]


async def test_a_scope_the_utility_does_not_write_is_never_reported(
    auth_headers: dict, monkeypatch
) -> None:
    """Soft patch / 48V are off by default, so changing them is not 'unsent' for that utility."""
    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", _ignore_publish)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        off = (await c.post(f"{BASE}/sync/utilities", json={"name": "Defaults"})).json()
        on = (await c.post(f"{BASE}/sync/utilities", json={"name": "Phantom"})).json()
        await c.patch(
            f"{BASE}/sync/utilities/{on['id']}/settings", json={"extra": {"sync_48v": True}}
        )
        job_id, list_id = await _seed_job_list_channel(c)
        await _push(c, off["id"], job_id, list_id)
        await _push(c, on["id"], job_id, list_id)

        await _edit_channel(c, job_id, phantom_power=True)
        by_utility = {row["utility_id"]: row["changed"] for row in await _stale(c, job_id)}
        assert by_utility == {off["id"]: [], on["id"]: ["phantom"]}


async def test_switching_a_scope_on_after_a_push_needs_a_new_send(
    auth_headers: dict, monkeypatch
) -> None:
    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", _ignore_publish)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        utility = (await c.post(f"{BASE}/sync/utilities", json={"name": "Later"})).json()
        job_id, list_id = await _seed_job_list_channel(c)
        await _push(c, utility["id"], job_id, list_id)
        await c.patch(
            f"{BASE}/sync/utilities/{utility['id']}/settings", json={"extra": {"sync_patch": True}}
        )
        assert [row["changed"] for row in await _stale(c, job_id)] == [["patch"]]


async def test_a_utility_without_the_audio_domain_is_not_reported(
    auth_headers: dict, monkeypatch
) -> None:
    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", _ignore_publish)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        utility = (await c.post(f"{BASE}/sync/utilities", json={"name": "Video only"})).json()
        job_id, list_id = await _seed_job_list_channel(c)
        await _push(c, utility["id"], job_id, list_id)
        await c.patch(
            f"{BASE}/sync/utilities/{utility['id']}/settings", json={"domains": ["video"]}
        )
        assert await _stale(c, job_id) == []


async def test_an_assignment_pushed_before_scopes_were_stored_is_not_nagged(
    auth_headers: dict, monkeypatch
) -> None:
    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", _ignore_publish)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        utility = (await c.post(f"{BASE}/sync/utilities", json={"name": "Legacy"})).json()
        job_id, list_id = await _seed_job_list_channel(c)
        await _push(c, utility["id"], job_id, list_id)
        async with db_mod.SessionLocal() as db:
            row = (await db.execute(select(SyncAssignment))).scalars().one()
            row.pushed_scopes = None  # a row from before the column existed
            await db.commit()
        await _edit_channel(c, job_id, source_label="Changed")
        assert [row["changed"] for row in await _stale(c, job_id)] == [[]]


async def test_link_utility_actions_need_an_editor_but_a_viewer_can_look(auth_headers) -> None:
    """Restart, push, clear stale, settings, tokens, the mixer switch, the per-row console write,
    video pushes and device discovery change what reaches a venue: editor only. Listing and the
    read-only console check stay open to every user (release review 2026-12-16)."""
    from app.domains.auth.security import create_access_token

    async with db_mod.SessionLocal() as db:
        await db.execute(delete(User).where(User.email == "sync-viewer@test.local"))
        viewer = User(
            email="sync-viewer@test.local",
            password_hash=hash_password("viewerpass"),
            full_name="Sync Viewer",
            role="viewer",
            is_active=True,
            is_admin=False,
            auth_source="local",
        )
        db.add(viewer)
        await db.commit()
        await db.refresh(viewer)
    headers = {"Authorization": f"Bearer {create_access_token(viewer.id, viewer.email, 'viewer')}"}
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as editor:
        utility = (await editor.post(f"{BASE}/sync/utilities", json={"name": "Viewer"})).json()
    u = f"{BASE}/sync/utilities/{utility['id']}"
    some = uuid.uuid4()
    refused = [
        ("post", f"{BASE}/sync/utilities", {"name": "x"}),
        ("patch", u, {"name": "y"}),
        ("delete", u, None),
        ("patch", f"{u}/settings", {}),
        ("post", f"{u}/clear-stale", None),
        ("post", f"{u}/restart", None),
        ("post", f"{u}/token", None),
        ("post", f"{u}/drift/fix", {"number": 1, "field": "name"}),
        ("post", f"{BASE}/sync/assignments", {"utility_id": str(some)}),
        ("patch", f"{BASE}/sync/assignments/{some}", {"mixer_without_plan": True}),
        ("delete", f"{BASE}/sync/assignments/{some}", None),
        ("post", f"{BASE}/sync/video/assignments", {}),
        ("delete", f"{BASE}/sync/video/assignments/{some}", None),
        ("post", f"{BASE}/sync/video/proposals/{some}/approve", None),
        ("post", f"{BASE}/sync/video/proposals/{some}/reject", None),
        ("post", f"{BASE}/sync/video/discover", {}),
        ("post", f"{BASE}/sync/shure/discover", {}),
    ]
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as client:
        for method, url, body in refused:
            kwargs = {} if body is None else {"json": body}
            response = await client.request(method.upper(), url, **kwargs)
            assert response.status_code == 403, (method, url, response.status_code)
        assert (await client.get(f"{BASE}/sync/utilities")).status_code == 200
        # the console check only reads: a viewer gets the normal answer (offline here), not 403
        assert (await client.post(f"{u}/drift")).status_code == 409


async def test_a_link_connected_to_another_worker_counts_as_connected(auth_headers, monkeypatch):
    """With several API workers the socket lives on one of them: the others learn it from the
    shared presence key, so restart and the console check do not answer "not connected" and the
    list shows it online (release review 2026-12-16). Closing the socket clears the key."""
    from app.domains.sync import presence
    from app.domains.sync import router as sync_router
    from app.domains.sync.schemas import DRIFT_MIN_PROTOCOL

    async def ignore(utility_id, message):
        return None

    monkeypatch.setattr("app.domains.sync.router.publish_utility_event", ignore)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as client:
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Far"})).json()
        monkeypatch.setattr(
            sync_router.service,
            "get_utility",
            _utility_with({"protocol": DRIFT_MIN_PROTOCOL}, utility["id"]),
        )
        url = f"{BASE}/sync/utilities/{utility['id']}"

        def listed():
            return client.get(f"{BASE}/sync/utilities")

        assert (await client.post(f"{url}/drift")).status_code == 409
        # the socket is on "another worker": only the shared key says so
        await presence.mark(utility["id"])
        assert utility["id"] not in utility_manager.connections
        assert (await client.post(f"{url}/drift")).status_code == 200
        assert (await client.post(f"{url}/restart")).status_code == 200
        rows = (await listed()).json()
        assert next(r for r in rows if r["id"] == utility["id"])["connected"] is True
        # a late close on this worker must not delete the key another worker's socket holds
        from app.domains.audio.ws import realtime_bus

        key = f"stagewire:link:online:{utility['id']}"
        await realtime_bus.cache_set(key, "another-worker", 60)
        await presence.clear(utility["id"])
        assert (await client.post(f"{url}/drift")).status_code == 200
        await realtime_bus.cache_delete(key)
        assert (await client.post(f"{url}/drift")).status_code == 409


async def test_the_presence_key_follows_a_real_socket() -> None:
    from app.domains.sync import presence

    raw, _ = await _seed_token()
    async with db_mod.SessionLocal() as db:
        utility_id = str(list(await service.list_utilities(db))[0].id)
    socket = LiveSocket(token=raw)
    socket.start(sync_utility_ws)
    await socket.send("sync.hello", {"platform": "linux"})
    await socket.wait_for("sync.ready")
    assert await presence.is_connected(utility_id)
    await socket.finish()
    await _eventually(lambda: utility_id not in utility_manager.connections)
    from app.domains.audio.ws import realtime_bus

    assert await realtime_bus.cache_get(f"stagewire:link:online:{utility_id}") is None
