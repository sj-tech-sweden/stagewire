"""Shure wireless integration (issue #198): graph resolver, REST endpoints, name modes,
Link assignment payload and the sync WebSocket dispatch.

Regression guard for the foundation slice: a channel bound to a receiver slot must produce a
real, graph-resolved ConnectionEdge from ``receiver.out{n}`` to the mixer strip, and the
Shure CHAN_NAME policy must be configurable per channel independently of Mixing Station.
"""

import asyncio
import json
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core import db as db_mod
from app.domains.auth.models import User
from app.domains.auth.security import create_access_token, hash_password
from app.domains.shure import service as shure_service
from app.domains.shure.models import ShureReceiverModel, ShureRfBand
from app.domains.sync import service as sync_service
from app.domains.sync.models import SyncAssignment, SyncUtility
from app.domains.sync.schemas import LATEST_LINK_PROTOCOL, link_is_outdated
from app.domains.sync.ws import manager as utility_manager
from app.main import app

BASE = "/api/v1"


@pytest.fixture(autouse=True)
async def _clean_sync_rows():
    async with db_mod.SessionLocal() as db:
        await db.execute(delete(ShureReceiverModel))
        await db.execute(delete(ShureRfBand))
        await db.execute(delete(SyncAssignment))
        await db.execute(delete(SyncUtility))
        await db.commit()
    yield
    utility_manager.connections.clear()
    utility_manager.job_rooms.clear()


async def _client(auth_headers: dict) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    )


async def _seed(client: AsyncClient, *, wireless: int = 2) -> tuple[str, str, list[dict]]:
    job_id = (await client.post(f"{BASE}/jobs", json={"title": "Shure"})).json()["id"]
    list_id = (await client.post(f"{BASE}/jobs/{job_id}/graph/lists", json={"name": "FOH"})).json()[
        "id"
    ]
    body = [
        {
            "channel_number": i + 1,
            "source_label": f"Vox {i + 1}",
            "input_type": "wireless",
        }
        for i in range(wireless)
    ]
    channels = (
        await client.post(f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/channels/batch", json=body)
    ).json()
    return job_id, list_id, channels


async def _add_receiver(client: AsyncClient, job_id: str, list_id: str, **over) -> dict:
    payload = {
        "name": "ULX-D Rack",
        "model": "ULXD4Q",
        "ip": "192.168.1.50",
        "rf_band": "G50",
        "channel_count": 2,
        "dante": True,
    }
    payload.update(over)
    res = await client.post(
        f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/receivers", json=payload
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_protocol_bump_and_outdated_logic_for_a_shure_capable_link() -> None:
    # A Link that gained Shure support reported a bumped protocol; an older one is outdated,
    # a Link that never said hello is "unknown" (not outdated). The paired constants are kept
    # in step by test_link_protocol.py (which resolves its path at import time, skipif-guarded) —
    # deliberately NOT re-read here, so a worktree's editable install cannot make this flaky.
    assert LATEST_LINK_PROTOCOL >= 13
    assert link_is_outdated({"shure": True, "protocol": LATEST_LINK_PROTOCOL - 1}) is True
    assert link_is_outdated({"shure": True, "protocol": LATEST_LINK_PROTOCOL}) is False
    assert link_is_outdated(None) is False


@pytest.mark.asyncio
async def test_receiver_creation_and_empty_routing(auth_headers: dict) -> None:
    async with await _client(auth_headers) as client:
        job_id, list_id, channels = await _seed(client)
        empty = (
            await client.get(f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure-routing")
        ).json()
        assert empty["receivers"] == []
        # Wireless channels are listed but unresolved and default to "disabled" (no ShowLink).
        assert len(empty["channels"]) == 2
        assert all(c["name_mode"] == "disabled" for c in empty["channels"])
        assert all(not c["resolved"] for c in empty["channels"])

        receiver = await _add_receiver(client, job_id, list_id)
        assert receiver["kind"] == "wireless_receiver"
        assert [p["id"] for p in receiver["ports"]] == ["out1", "out2"]
        assert receiver["attributes"]["shure"]["ip"] == "192.168.1.50"
        assert receiver["attributes"]["shure"]["channel_count"] == 2
        assert len(channels) == 2


@pytest.mark.asyncio
async def test_connect_derives_a_graph_resolved_edge(auth_headers: dict) -> None:
    async with await _client(auth_headers) as client:
        job_id, list_id, channels = await _seed(client)
        receiver = await _add_receiver(client, job_id, list_id)

        res = await client.post(
            f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/connect",
            json={
                "channel_id": channels[0]["id"],
                "receiver_id": receiver["id"],
                "receiver_channel": 1,
                "name_mode": "static_patch",
                "static_label": "HH 1",
            },
        )
        assert res.status_code == 200, res.text
        routing = res.json()
        linked = next(c for c in routing["channels"] if c["channel_id"] == channels[0]["id"])
        assert linked["receiver_id"] == receiver["id"]
        assert linked["receiver_channel"] == 1
        assert linked["name_mode"] == "static_patch"
        assert linked["static_label"] == "HH 1"
        assert linked["mixer_strip"] == 0  # channel_number 1 -> Mixing Station ch.0
        assert linked["resolved"] is True
        assert linked["path_edge_ids"], "the receiver output edge must be graph-resolved"

        # The derived edge really starts at receiver.out1 and is tagged for this channel.
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph")).json()
        source_edges = [
            e
            for e in graph["edges"]
            if e["src_device_id"] == receiver["id"] and e["src_port"] == "out1"
        ]
        assert source_edges, "sync_edges must derive receiver.out1 -> channel"
        assert source_edges[0]["attributes"]["channel_receiver"] is True
        assert source_edges[0]["attributes"]["receiver_channel"] == 1

        # The second wireless channel stays independent and unresolved.
        other = next(c for c in routing["channels"] if c["channel_id"] == channels[1]["id"])
        assert other["name_mode"] == "disabled" and not other["resolved"]


@pytest.mark.asyncio
async def test_list_default_name_mode_is_inherited_and_can_be_overridden(
    auth_headers: dict,
) -> None:
    """A sound list sets one default CHAN_NAME mode; individual channels can override it."""
    async with await _client(auth_headers) as client:
        job_id, list_id, channels = await _seed(client)
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph")).json()
        list_node = next(d for d in graph["devices"] if d["id"] == list_id)
        res = await client.patch(
            f"{BASE}/jobs/{job_id}/graph/devices/{list_id}",
            json={
                "attributes": {"shure_default_name_mode": "static_patch"},
                "expected_revision": list_node["revision"],
            },
        )
        assert res.status_code == 200, res.text

        routing = (
            await client.get(f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure-routing")
        ).json()
        assert len(routing["channels"]) == 2
        assert all(
            c["name_mode"] == "static_patch" and c["name_mode_inherited"] is True
            for c in routing["channels"]
        )

        # One channel opts out; the other keeps inheriting the list default.
        override = await client.patch(
            f"{BASE}/jobs/{job_id}/graph/channels/{channels[0]['id']}/shure-name",
            json={"name_mode": "dynamic_performer"},
        )
        assert override.status_code == 200, override.text
        routing = (
            await client.get(f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure-routing")
        ).json()
        by_id = {c["channel_id"]: c for c in routing["channels"]}
        assert by_id[channels[0]["id"]]["name_mode"] == "dynamic_performer"
        assert by_id[channels[0]["id"]]["name_mode_inherited"] is False
        assert by_id[channels[1]["id"]]["name_mode"] == "static_patch"
        assert by_id[channels[1]["id"]]["name_mode_inherited"] is True

        # Changing the list default moves only the inheriting channel.
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph")).json()
        list_node = next(d for d in graph["devices"] if d["id"] == list_id)
        await client.patch(
            f"{BASE}/jobs/{job_id}/graph/devices/{list_id}",
            json={
                "attributes": {"shure_default_name_mode": "disabled"},
                "expected_revision": list_node["revision"],
            },
        )
        routing = (
            await client.get(f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure-routing")
        ).json()
        by_id = {c["channel_id"]: c for c in routing["channels"]}
        assert by_id[channels[0]["id"]]["name_mode"] == "dynamic_performer"
        assert by_id[channels[1]["id"]]["name_mode"] == "disabled"


@pytest.mark.asyncio
async def test_routing_reports_job_wide_receiver_slot_occupancy(auth_headers: dict) -> None:
    """The slot picker needs to see every channel bound to a receiver in the job, not just
    the ones in the list it is currently reading (issue #198, phase 7)."""
    async with await _client(auth_headers) as client:
        job_id, list_id, channels = await _seed(client)
        receiver = await _add_receiver(client, job_id, list_id)
        await client.post(
            f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/connect",
            json={
                "channel_id": channels[0]["id"],
                "receiver_id": receiver["id"],
                "receiver_channel": 1,
                "static_label": "HH 1",
            },
        )
        routing = (
            await client.get(f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure-routing")
        ).json()
        slots = [s for s in routing["receiver_slots"] if s["receiver_id"] == receiver["id"]]
        assert len(slots) == 1
        assert slots[0]["channel"] == 1
        assert slots[0]["channel_id"] == channels[0]["id"]
        assert slots[0]["static_label"] == "HH 1"


@pytest.mark.asyncio
async def test_connect_inserts_the_receiver_between_the_transmitter_and_the_wired_flow(
    auth_headers: dict,
) -> None:
    """The RF hop is a REAL derived audio edge, so the receiver is a node in the flow
    (issue #198, phase 5) -- not just the head of the wired chain."""
    async with await _client(auth_headers) as client:
        job_id, list_id, channels = await _seed(client)
        receiver = await _add_receiver(client, job_id, list_id)
        res = await client.post(
            f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/connect",
            json={
                "channel_id": channels[0]["id"],
                "receiver_id": receiver["id"],
                "receiver_channel": 1,
            },
        )
        assert res.status_code == 200, res.text

        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph")).json()
        rf_edges = [e for e in graph["edges"] if (e["attributes"] or {}).get("wireless_tx") is True]
        assert len(rf_edges) == 1
        rf = rf_edges[0]
        assert rf["signal"] == "audio"
        assert rf["dst_device_id"] == receiver["id"]
        assert rf["dst_port"] == "rf1"
        assert rf["attributes"]["channel_id"] == channels[0]["id"]
        tx = next(d for d in graph["devices"] if d["id"] == rf["src_device_id"])
        assert tx["kind"] == "wireless_transmitter"
        assert tx["attributes"]["channel_id"] == channels[0]["id"]
        # named_port() created the RF input, otherwise /validate reports a HARD unknown_port.
        rx = next(d for d in graph["devices"] if d["id"] == receiver["id"])
        assert any(p["id"] == "rf1" and p["direction"] == "in" for p in rx["ports"])
        issues = (await client.get(f"{BASE}/jobs/{job_id}/graph/validate")).json()
        assert not any(i["code"] == "unknown_port" for i in issues)

        # Unbinding prunes both the derived edge and the auto-created transmitter node.
        await client.post(
            f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/connect",
            json={"channel_id": channels[0]["id"], "receiver_id": "", "receiver_channel": 0},
        )
        graph2 = (await client.get(f"{BASE}/jobs/{job_id}/graph")).json()
        assert not any((e["attributes"] or {}).get("wireless_tx") for e in graph2["edges"])
        assert not any(d["kind"] == "wireless_transmitter" for d in graph2["devices"])


@pytest.mark.asyncio
async def test_name_modes_are_independent_per_channel(auth_headers: dict) -> None:
    async with await _client(auth_headers) as client:
        job_id, list_id, channels = await _seed(client)
        # Channel 1 -> dynamic performer, channel 2 -> disabled. No Mixing Station toggle is
        # touched: the Shure policy is a separate per-channel attribute (acceptance criterion).
        for ch, mode, label in (
            (channels[0], "dynamic_performer", ""),
            (channels[1], "disabled", ""),
        ):
            res = await client.patch(
                f"{BASE}/jobs/{job_id}/graph/channels/{ch['id']}/shure-name",
                json={"name_mode": mode, "static_label": label},
            )
            assert res.status_code == 200, res.text
            assert res.json()["attributes"]["shure_name_mode"] == mode

        routing = (
            await client.get(f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure-routing")
        ).json()
        by_id = {c["channel_id"]: c for c in routing["channels"]}
        assert by_id[channels[0]["id"]]["name_mode"] == "dynamic_performer"
        assert by_id[channels[1]["id"]]["name_mode"] == "disabled"


@pytest.mark.asyncio
async def test_connect_validation_and_disconnect(auth_headers: dict) -> None:
    async with await _client(auth_headers) as client:
        job_id, list_id, channels = await _seed(client)
        receiver = await _add_receiver(client, job_id, list_id, channel_count=2)
        url = f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/connect"

        bad_slot = await client.post(
            url,
            json={
                "channel_id": channels[0]["id"],
                "receiver_id": receiver["id"],
                "receiver_channel": 3,
            },
        )
        assert bad_slot.status_code == 422
        bad_receiver = await client.post(
            url,
            json={
                "channel_id": channels[0]["id"],
                "receiver_id": "00000000-0000-0000-0000-000000000000",
                "receiver_channel": 1,
            },
        )
        assert bad_receiver.status_code == 404

        ok = await client.post(
            url,
            json={
                "channel_id": channels[0]["id"],
                "receiver_id": receiver["id"],
                "receiver_channel": 2,
                "name_mode": "dynamic_performer",
            },
        )
        assert ok.status_code == 200, ok.text
        # Disconnect clears the binding but keeps the operator's chosen name policy.
        gone = await client.post(
            url, json={"channel_id": channels[0]["id"], "receiver_id": "", "receiver_channel": 0}
        )
        assert gone.status_code == 200, gone.text
        cleared = next(c for c in gone.json()["channels"] if c["channel_id"] == channels[0]["id"])
        assert cleared["receiver_id"] == "" and cleared["receiver_channel"] == 0
        assert cleared["name_mode"] == "dynamic_performer"
        assert not cleared["resolved"]


@pytest.mark.asyncio
async def test_build_assignment_carries_only_linked_channels(auth_headers: dict) -> None:
    async with await _client(auth_headers) as client:
        job_id, list_id, channels = await _seed(client)
        receiver = await _add_receiver(client, job_id, list_id)
        await client.post(
            f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/connect",
            json={
                "channel_id": channels[0]["id"],
                "receiver_id": receiver["id"],
                "receiver_channel": 1,
                "name_mode": "static_patch",
                "static_label": "HH 1",
            },
        )
        async with db_mod.SessionLocal() as db:
            payload = await shure_service.build_assignment(db, uuid.UUID(job_id))
        assert payload is not None
        assert payload["job_id"] == job_id
        assert len(payload["receivers"]) == 1
        assert payload["receivers"][0]["model"] == "ULXD4Q"
        assert len(payload["channels"]) == 1  # only the linked channel
        channel = payload["channels"][0]
        assert channel["name_mode"] == "static_patch"
        assert channel["static_label"] == "HH 1"
        assert channel["mixer_strip"] == 0
        assert channel["path_edge_ids"]
        assert isinstance(payload["live_names"], bool)  # informational, never gates Shure naming
        # A job with no linked receivers produces no assignment at all.
        job2, _, _ = await _seed(client)
        async with db_mod.SessionLocal() as db:
            assert await shure_service.build_assignment(db, uuid.UUID(job2)) is None


@pytest.mark.asyncio
async def test_discover_request_is_scoped_to_a_validated_utility(
    auth_headers: dict, monkeypatch
) -> None:
    # Discovery must address ONE DB-validated utility (cross-worker via publish_utility_event),
    # not the in-process socket registry, and must not accept an unknown / absent id.
    async with await _client(auth_headers) as client:
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Scan laptop"})).json()

    pushed: list[tuple] = []

    async def capture_publish(utility_id, message):
        pushed.append((str(utility_id), message))

    monkeypatch.setattr("app.domains.sync.ws.publish_utility_event", capture_publish)

    async with await _client(auth_headers) as client:
        ok = await client.post(f"{BASE}/sync/shure/discover", json={"utility_id": utility["id"]})
        assert ok.status_code == 200, ok.text
        assert ok.json()["utility_id"] == utility["id"]
        assert ok.json()["kind"] == "shure"

        bad = await client.post(
            f"{BASE}/sync/shure/discover",
            json={"utility_id": "00000000-0000-0000-0000-000000000000"},
        )
        assert bad.status_code == 404
        assert (await client.post(f"{BASE}/sync/shure/discover", json={})).status_code == 422

    assert len(pushed) == 1
    assert pushed[0][0] == utility["id"]
    assert pushed[0][1]["type"] == "shure.discover"
    assert pushed[0][1]["utility_only"] is True
    assert pushed[0][1]["payload"]["kind"] == "shure"


@pytest.mark.asyncio
async def test_generic_channel_patch_republishes_shure_assignment(
    auth_headers: dict, monkeypatch
) -> None:
    # A generic /graph/devices PATCH can carry Shure keys too. It must re-push
    # shure.assignment (AGENTS.md section 11), otherwise a Link keeps the old name mode.
    pushed: list[dict] = []

    async def capture_publish(utility_id, message):
        pushed.append(message)

    monkeypatch.setattr("app.domains.sync.ws.publish_utility_event", capture_publish)

    async with await _client(auth_headers) as client:
        job_id, list_id, channels = await _seed(client)
        receiver = await _add_receiver(client, job_id, list_id)
        await client.post(
            f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/connect",
            json={
                "channel_id": channels[0]["id"],
                "receiver_id": receiver["id"],
                "receiver_channel": 1,
                "name_mode": "static_patch",
                "static_label": "HH 1",
            },
        )
        utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Laptop"})).json()
        assert (
            await client.post(
                f"{BASE}/sync/assignments",
                json={
                    "utility_id": utility["id"],
                    "job_id": job_id,
                    "list_id": list_id,
                },
            )
        ).status_code == 200
        pushed.clear()  # ignore the assignment push itself

        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph")).json()
        channel = next(d for d in graph["devices"] if d["id"] == channels[0]["id"])
        res = await client.patch(
            f"{BASE}/jobs/{job_id}/graph/devices/{channels[0]['id']}",
            json={
                "attributes": {"shure_name_mode": "dynamic_performer"},
                "expected_revision": channel["revision"],
            },
        )
        assert res.status_code == 200, res.text

    assert any(m["type"] == "shure.assignment" for m in pushed)
    assignment = next(m for m in pushed if m["type"] == "shure.assignment")
    assert assignment["payload"]["channels"][0]["name_mode"] == "dynamic_performer"


# --- sync WebSocket -----------------------------------------------------------------------


def _seed_utility() -> tuple[str, dict]:
    async def seed() -> tuple[str, dict]:
        async with db_mod.SessionLocal() as db:
            await db.execute(delete(User).where(User.email == "shure@test.local"))
            await db.commit()
            user = User(
                email="shure@test.local",
                password_hash=hash_password("shurepass"),
                full_name="Shure User",
                role="manager",
                is_active=True,
                is_admin=False,
                auth_source="local",
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)
            _, raw = await sync_service.create_utility(
                db, name="FOH laptop", created_by_user_id=user.id
            )
            headers = {
                "Authorization": ("Bearer " + create_access_token(user.id, user.email, user.role))
            }
            return raw, headers

    return asyncio.run(seed())


def _receive_until(ws, event_type: str) -> dict:
    for _ in range(20):
        message = ws.receive_json()
        if message.get("type") == event_type:
            return message
    raise AssertionError(f"never received {event_type}")


def test_greeting_replays_shure_assignment_and_status_dispatches(monkeypatch) -> None:
    from starlette.testclient import TestClient

    raw, headers = _seed_utility()

    async def seed_job() -> str:
        async with await _client(headers) as client:
            job_id, list_id, channels = await _seed(client)
            receiver = await _add_receiver(client, job_id, list_id)
            await client.post(
                f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/connect",
                json={
                    "channel_id": channels[0]["id"],
                    "receiver_id": receiver["id"],
                    "receiver_channel": 1,
                    "name_mode": "static_patch",
                    "static_label": "HH 1",
                },
            )
            utility = (await client.get(f"{BASE}/sync/utilities")).json()[0]
            res = await client.post(
                f"{BASE}/sync/assignments",
                json={
                    "utility_id": utility["id"],
                    "job_id": job_id,
                    "list_id": list_id,
                },
            )
            assert res.status_code == 200, res.text
            return job_id

    job_id = asyncio.run(seed_job())

    job_events: list[tuple] = []

    async def capture_job(job, event_type, payload):
        job_events.append((str(job), event_type, payload))

    monkeypatch.setattr("app.domains.sync.ws.publish_job_event", capture_job)

    with TestClient(app) as client:
        with client.websocket_connect(f"{BASE}/ws/sync-utilities?token={raw}") as ws:
            # Greeting replay: the (re)connecting Link re-learns its planned receivers.
            assignment = _receive_until(ws, "shure.assignment")
            assert assignment["utility_only"] is True
            assert assignment["payload"]["job_id"] == job_id
            assert len(assignment["payload"]["channels"]) == 1

            # sync.hello replays the very same assignment on this socket (no polling).
            ws.send_text(json.dumps({"type": "sync.hello", "payload": {"platform": "linux"}}))
            replay = _receive_until(ws, "shure.assignment")
            assert replay["payload"]["job_id"] == job_id
            assert replay["payload"]["channels"][0]["name_mode"] == "static_patch"

            # A lightweight status report fans out to the job room (no dashboard, no DB write)
            # and a compact health copy reaches the utility socket/observers. receive_json blocks
            # until the event arrives, so there is no timing race to sleep around.
            ws.send_text(
                json.dumps(
                    {
                        "type": "shure.status",
                        "payload": {
                            "job_id": job_id,
                            "receivers": [
                                {
                                    "device_id": "dev",
                                    "ip": "192.168.1.50",
                                    "reachable": True,
                                    "model": "ULXD4Q",
                                    "channels": [],
                                }
                            ],
                        },
                    }
                )
            )
            health = _receive_until(ws, "shure.status")
            assert health["payload"]["receiver_count"] == 1
            assert health["payload"]["reachable"] is True

            # Discovery results are dispatched as their own utility-socket event.
            ws.send_text(
                json.dumps(
                    {
                        "type": "shure.discover.result",
                        "payload": {
                            "request_id": "r1",
                            "kind": "shure",
                            "devices": [
                                {
                                    "identifier": "192.168.1.50",
                                    "ip": "192.168.1.50",
                                    "model": "ULXD4Q",
                                }
                            ],
                        },
                    }
                )
            )
            discovery = _receive_until(ws, "shure.discovery.result")
            assert discovery["payload"]["request_id"] == "r1"
            assert discovery["payload"]["devices"][0]["model"] == "ULXD4Q"

    # The full (transient) report, not the compact health copy, is what reaches the job room.
    assert any(evt == "shure.status" for _, evt, _ in job_events)
    status_payloads = [p for _, evt, p in job_events if evt == "shure.status"]
    assert status_payloads and status_payloads[0]["receivers"][0]["reachable"] is True


# --- Two independent receiver preset catalogs + Stockwire provenance -----------------------


async def test_receiver_models_and_rf_bands_are_separate_idempotent_catalogs(
    auth_headers: dict,
) -> None:
    """Models and bands are picked separately; each catalog is global and idempotent."""
    async with await _client(auth_headers) as client:
        assert (await client.get(f"{BASE}/shure/receiver-models")).json() == []
        assert (await client.get(f"{BASE}/shure/rf-bands")).json() == []

        model = await client.post(
            f"{BASE}/shure/receiver-models",
            json={"model": "SLXD4Q+", "channel_count": 4, "dante": True, "encryption": False},
        )
        assert model.status_code == 201
        m = model.json()
        assert m["model"] == "SLXD4Q+" and m["channel_count"] == 4 and m["dante"] is True
        assert m["id"]

        band = await client.post(f"{BASE}/shure/rf-bands", json={"code": "G57"})
        assert band.status_code == 201
        b = band.json()
        assert b["code"] == "G57" and b["id"]

        # Idempotent on the name / code (case-insensitive).
        again_m = await client.post(
            f"{BASE}/shure/receiver-models", json={"model": "slxd4q+", "channel_count": 2}
        )
        assert again_m.json()["id"] == m["id"]
        again_b = await client.post(f"{BASE}/shure/rf-bands", json={"code": "g57"})
        assert again_b.json()["id"] == b["id"]

        assert [r["id"] for r in (await client.get(f"{BASE}/shure/receiver-models")).json()] == [
            m["id"]
        ]
        assert [r["id"] for r in (await client.get(f"{BASE}/shure/rf-bands")).json()] == [b["id"]]

        assert (await client.delete(f"{BASE}/shure/receiver-models/{m['id']}")).status_code == 204
        assert (await client.get(f"{BASE}/shure/receiver-models")).json() == []
        assert (await client.delete(f"{BASE}/shure/rf-bands/{b['id']}")).status_code == 204
        assert (await client.get(f"{BASE}/shure/rf-bands")).json() == []
        assert (
            await client.delete(f"{BASE}/shure/receiver-models/{uuid.uuid4()}")
        ).status_code == 404


async def test_preset_create_publishes_a_job_room_event(auth_headers: dict, monkeypatch) -> None:
    """A co-editor in the same job sees the new preset without a manual refresh (§11)."""
    captured: list[tuple[str, str, dict]] = []

    async def capture(job_id, event_type, payload):
        captured.append((str(job_id), event_type, payload))

    monkeypatch.setattr("app.domains.shure.router.publish_job_event", capture)
    async with await _client(auth_headers) as client:
        job_id = (await client.post(f"{BASE}/jobs", json={"title": "Presets"})).json()["id"]
        res = await client.post(
            f"{BASE}/shure/receiver-models",
            params={"job_id": job_id},
            json={"model": "RX-1", "channel_count": 2},
        )
        assert res.status_code == 201
    assert len(captured) == 1
    assert captured[0][0] == job_id
    assert captured[0][1] == "shure.preset.upsert"
    assert captured[0][2]["kind"] == "model"
    assert captured[0][2]["model"] == "RX-1"


async def test_receiver_create_stores_stockwire_provenance(auth_headers: dict) -> None:
    """A receiver added from Stockwire keeps the product id/name on the graph device."""
    async with await _client(auth_headers) as client:
        job_id, list_id, _ = await _seed(client)
        res = await client.post(
            f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/receivers",
            json={
                "name": "Vox rack",
                "model": "ULXD4Q",
                "rf_band": "G50",
                "channel_count": 4,
                "stockwire_product_id": "4711",
                "stockwire_product_name": "Shure ULXD4Q G50 rack",
            },
        )
        assert res.status_code == 201
        attrs = res.json()["attributes"]
        assert attrs["stockwire_product_id"] == "4711"
        assert attrs["stockwire_product_name"] == "Shure ULXD4Q G50 rack"

        routing = (
            await client.get(f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure-routing")
        ).json()
        assert routing["receivers"][0]["stockwire_product_id"] == "4711"
        assert routing["receivers"][0]["stockwire_product_name"] == "Shure ULXD4Q G50 rack"


async def test_save_shure_observed_snapshot(auth_headers: dict, monkeypatch) -> None:
    """A saved Link reading lands in attributes.shure.observed without clobbering the config."""
    captured: list[tuple[str, str, dict]] = []

    async def capture(job_id, event_type, payload):
        captured.append((str(job_id), event_type, payload))

    monkeypatch.setattr("app.domains.shure.router.publish_job_event", capture)
    async with await _client(auth_headers) as client:
        job_id, list_id, _ = await _seed(client)
        created = await client.post(
            f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure/receivers",
            json={"name": "Rack A", "model": "ULXD4Q", "rf_band": "G50"},
        )
        device_id = created.json()["id"]
        res = await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices/{device_id}/shure-observed",
            json={
                "device_id": device_id,
                "ip": "192.168.1.50",
                "reachable": True,
                "model": "ULXD4Q",
                "rf_band": "G50",
                "firmware": "1.2.3",
                # The web app splits Link's combined GROUP_CHAN before sending.
                "channels": [
                    {
                        "channel": 1,
                        "frequency_mhz": 614.125,
                        "group_channel": "G:12",
                        "group": "G",
                        "channel_number": "12",
                        "audio_lvl": 42,
                        "rf_lvl": 90,
                        "chan_name": "VOX 1",
                        "encryption": False,
                        "dante": True,
                    }
                ],
            },
        )
        assert res.status_code == 200
        shure = res.json()["attributes"]["shure"]
        assert shure["model"] == "ULXD4Q"  # shallow PATCH would have clobbered this
        observed = shure["observed"]
        assert observed["reachable"] is True
        assert observed["firmware"] == "1.2.3"
        assert observed["channels"][0]["group"] == "G"
        assert observed["channels"][0]["channel_number"] == "12"
        assert observed["observed_at"]

        routing = (
            await client.get(f"{BASE}/jobs/{job_id}/graph/lists/{list_id}/shure-routing")
        ).json()
        assert routing["receivers"][0]["observed"]["firmware"] == "1.2.3"

        # A mutation must publish a realtime event (§11).
        assert captured[-1][1] == "graph.device.upsert"
        assert captured[-1][2]["attributes"]["shure"]["observed"]["firmware"] == "1.2.3"

        # A non-receiver device is rejected rather than silently annotated.
        other = (
            await client.post(
                f"{BASE}/jobs/{job_id}/graph/devices/batch",
                json=[{"domain": "audio", "kind": "mixer", "name": "Console"}],
            )
        ).json()[0]
        bad = await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices/{other['id']}/shure-observed",
            json={"reachable": True},
        )
        assert bad.status_code == 404
