"""Lighting network check (Link protocol 34): comparison rules, the request, the signed reply.

The rules are tested on ``network.compare`` directly (no Link); one socket test walks the whole
path: editor asks, Link gets ``lighting.scan``, Link answers, the job room gets the report, and a
reply whose context was not signed for that Link is dropped.
"""

import asyncio
import time
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core import db as db_mod
from app.domains.lighting import network
from app.domains.lighting.models import LightingSyncAssignment
from app.domains.sync import service as sync_service
from app.domains.sync.models import SyncAssignment, SyncUtility
from app.domains.sync.schemas import (
    LATEST_LINK_PROTOCOL,
    LIGHTING_IDENTIFY_MIN_PROTOCOL,
    LIGHTING_RDM_MIN_PROTOCOL,
    LIGHTING_RDM_SET_MIN_PROTOCOL,
    LIGHTING_SCAN_MIN_PROTOCOL,
)
from app.domains.sync.ws import manager as utility_manager
from app.domains.sync.ws import sync_utility_ws
from app.main import app
from tests.live_socket import LiveSocket

BASE = "/api/v1"


@pytest.fixture(autouse=True)
async def _clean_sync_rows():
    async with db_mod.SessionLocal() as db:
        await db.execute(delete(SyncAssignment))
        await db.execute(delete(LightingSyncAssignment))
        await db.execute(delete(SyncUtility))
        await db.commit()
    yield
    utility_manager.connections.clear()


def _src(ip: str, priority=None, fps=40.0, name="", preview=False) -> dict:
    return {"ip": ip, "name": name, "priority": priority, "fps": fps, "preview": preview}


def _planned() -> dict:
    universes = {
        n: {"number": n, "name": f"U{n}", "source": "", "source_port": ""} for n in (1, 2, 3, 4, 5)
    }
    fixtures = [
        {"id": "a", "label": "Wash 1", "universe": 1, "address": 1, "footprint": 16},
        {"id": "b", "label": "Wash 2", "universe": 1, "address": 17, "footprint": 16},
        {"id": "c", "label": "Spot", "universe": 2, "address": 500, "footprint": 20},
        {"id": "d", "label": "Bar", "universe": 4, "address": 1, "footprint": 8},
    ]
    return {"universes": universes, "fixtures": fixtures}


def test_compare_statuses_nodes_and_unplanned() -> None:
    """Covers, with Art-Net 0 = Universe 1:
    U1 ok over Art-Net (port-address 0), fed by a node port, levels on the first fixture only;
    U2 short: 510 slots heard but the Spot needs 519;
    U3 conflict: two sACN senders tied at priority 100 (a preview stream does not count);
    U4 conflict: heard on both Art-Net and sACN;
    U5 not heard, with the reason naming what was listened to;
    Art-Net port-address 9 (Universe 10) and sACN 7 are heard but not planned."""
    scan = network.ScanResult.model_validate(
        {
            "nodes": [
                {
                    "ip": "10.0.0.50",
                    "short_name": "Node A",
                    "ports": [
                        {"index": 1, "output": True, "out_address": 0, "transmitting": True},
                        {"index": 2, "output": True, "out_address": 1},
                    ],
                }
            ],
            "artnet": [
                {
                    "port_address": 0,
                    "slots": 512,
                    "active": [[1, 4]],
                    "sources": [_src("10.0.0.9")],
                },
                {"port_address": 1, "slots": 510, "active": [], "sources": [_src("10.0.0.9")]},
                {"port_address": 3, "slots": 512, "active": [], "sources": [_src("10.0.0.9")]},
                {"port_address": 9, "slots": 512, "active": [], "sources": [_src("10.0.0.8")]},
            ],
            "sacn": [
                {
                    "universe": 3,
                    "slots": 512,
                    "sources": [
                        _src("10.0.0.9", 100),
                        _src("10.0.0.7", 100),
                        _src("10.0.0.6", 100, preview=True),
                    ],
                },
                {"universe": 4, "slots": 512, "sources": [_src("10.0.0.7", 100)]},
                {"universe": 7, "slots": 24, "sources": [_src("10.0.0.7", 100)]},
            ],
            "listened": {
                "seconds": 3,
                "artnet": True,
                "sacn": True,
                "sacn_universes": [1, 2, 3, 4, 5],
            },
        }
    )
    report = network.compare(_planned(), scan, artnet_base=1)
    by = {u["number"]: u for u in report["universes"]}
    assert {n: u["status"] for n, u in by.items()} == {
        1: "ok",
        2: "short",
        3: "conflict",
        4: "conflict",
        5: "not_heard",
    }
    assert by[1]["artnet_port_address"] == 0
    assert by[1]["nodes"] == [
        {"ip": "10.0.0.50", "name": "Node A", "port": 1, "transmitting": True}
    ]
    assert [(f["id"], f["levels_seen"], f["beyond_slots"]) for f in by[1]["fixtures"]] == [
        ("a", True, False),
        ("b", False, False),
    ]
    assert by[2]["slots"] == 510 and by[2]["needed_slots"] == 519
    assert by[2]["fixtures"][0]["beyond_slots"] is True
    assert by[4]["protocols"] == ["artnet", "sacn"]
    assert by[5]["reason"] == "no Art-Net broadcast, no sACN"
    assert by[5]["fixtures"] == []
    assert [(u["number"], u["protocol"]) for u in report["unplanned"]] == [
        (7, "sacn"),
        (10, "artnet"),
    ]
    assert report["nodes"][0]["ports"][1]["universe"] == 2

    # The other numbering: Art-Net 1 is Universe 1, so port-address 0 is no planned universe.
    shifted = network.compare(_planned(), scan, artnet_base=0)
    shifted_by = {u["number"]: u for u in shifted["universes"]}
    assert shifted_by[1]["slots"] == 510 and shifted_by[1]["artnet_port_address"] == 1
    assert shifted_by[2]["status"] == "not_heard"
    assert (0, "artnet") in [(u["number"], u["protocol"]) for u in shifted["unplanned"]]


def test_a_single_higher_priority_sacn_sender_is_not_a_conflict() -> None:
    scan = network.ScanResult.model_validate(
        {
            "sacn": [
                {
                    "universe": 1,
                    "slots": 512,
                    "sources": [_src("10.0.0.9", 120), _src("10.0.0.7", 100)],
                }
            ]
        }
    )
    planned = {
        "universes": {1: {"number": 1, "name": "", "source": "", "source_port": ""}},
        "fixtures": [],
    }
    assert network.compare(planned, scan, 1)["universes"][0]["status"] == "ok"


def test_context_is_only_valid_for_the_link_and_request_it_was_signed_for() -> None:
    job_id, utility_id = uuid.uuid4(), uuid.uuid4()
    context = network.sign_context("r1", job_id, utility_id, 1)
    good = network.ScanResult(request_id="r1", context=context)
    assert network.verified_context(good, str(utility_id)) == (job_id, 1)
    assert network.verified_context(good, str(uuid.uuid4())) is None
    assert (
        network.verified_context(
            network.ScanResult(request_id="r2", context=context), str(utility_id)
        )
        is None
    )
    forged = {**context, "job_id": str(uuid.uuid4())}
    assert (
        network.verified_context(
            network.ScanResult(request_id="r1", context=forged), str(utility_id)
        )
        is None
    )
    assert network.verified_context(network.ScanResult(request_id="r1"), str(utility_id)) is None


async def test_check_request_and_signed_report_reach_the_job_room(
    auth_headers, monkeypatch
) -> None:
    """Editor asks; 404/409 for an unknown, offline or old Link; the Link gets the job's planned
    universes (universe nodes and fixture universes); its answer becomes a report in the job room;
    a reply with a context signed for another job is dropped. Also the RDM read and one RDM
    address change: the address sent is the fixture's own, a fixture on another universe is
    refused, and a change result whose signed values were altered is dropped."""
    published: list[tuple[str, str, dict]] = []

    async def capture(job_id, kind, payload):
        published.append((str(job_id), kind, payload))

    monkeypatch.setattr("app.domains.sync.ws.publish_job_event", capture)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        job_id = (await api.post(f"{BASE}/jobs", json={"title": "Lights check"})).json()["id"]
        made = await api.post(
            f"{BASE}/jobs/{job_id}/graph/universes", json={"name": "Truss", "number": 2}
        )
        assert made.status_code == 201, made.text
        fixture = await api.post(
            f"{BASE}/jobs/{job_id}/fixtures",
            json={"fixture_type": "LED bar", "universe": 1, "dmx_address": 1, "footprint": 8},
        )
        assert fixture.status_code == 201, fixture.text

        async with db_mod.SessionLocal() as db:
            utility, raw = await sync_service.create_utility(
                db, name="FOH laptop", created_by_user_id=None
            )
            utility_id = str(utility.id)
        url = f"{BASE}/jobs/{job_id}/lighting/network-check"
        assert (await api.post(url, json={"utility_id": str(uuid.uuid4())})).status_code == 404
        unlinked = await api.post(url, json={"utility_id": utility_id})
        assert unlinked.status_code == 409 and "Link this job" in unlinked.json()["detail"]
        linked = await api.post(
            f"{BASE}/lighting/links", json={"utility_id": utility_id, "job_id": job_id}
        )
        assert linked.status_code == 200, linked.text
        assert (await api.post(url, json={"utility_id": utility_id})).status_code == 409  # offline

        link = LiveSocket(token=raw)
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        await link.send(
            "sync.hello", {"capabilities": {"protocol": LIGHTING_SCAN_MIN_PROTOCOL - 1}}
        )
        await link.wait_for("sync.ready")
        too_old = await api.post(url, json={"utility_id": utility_id})
        assert too_old.status_code == 409 and "update" in too_old.json()["detail"]
        # A protocol-34 Link can run the network check but not the RDM read.
        await link.send("sync.hello", {"capabilities": {"protocol": LIGHTING_RDM_MIN_PROTOCOL - 1}})
        await link.wait_for("sync.ready")
        no_rdm = await api.post(
            f"{BASE}/jobs/{job_id}/lighting/rdm-check", json={"utility_id": utility_id}
        )
        assert no_rdm.status_code == 409 and "RDM" in no_rdm.json()["detail"]
        # A protocol-35 Link can read RDM but not change an address.
        await link.send(
            "sync.hello", {"capabilities": {"protocol": LIGHTING_RDM_SET_MIN_PROTOCOL - 1}}
        )
        await link.wait_for("sync.ready")
        no_set = await api.post(
            f"{BASE}/jobs/{job_id}/lighting/rdm-set",
            json={
                "utility_id": utility_id,
                "uid": "4d50:00000009",
                "port_address": 0,
                "fixture_id": fixture.json()["id"],
            },
        )
        assert no_set.status_code == 409 and "address change" in no_set.json()["detail"]

        await link.send("sync.hello", {"capabilities": {"protocol": LATEST_LINK_PROTOCOL}})
        await link.wait_for("sync.ready")
        asked = await api.post(url, json={"utility_id": utility_id, "seconds": 2, "artnet_base": 1})
        assert asked.status_code == 200, asked.text
        scan = (await link.wait_for("lighting.scan"))["payload"]
        assert scan["request_id"] == asked.json()["request_id"]
        assert scan["universes"] == [1, 2] and scan["seconds"] == 2

        answer = {
            "request_id": scan["request_id"],
            "job_id": job_id,
            "context": scan["context"],
            "artnet": [
                {"port_address": 0, "slots": 512, "active": [[1, 8]], "sources": [_src("10.0.0.9")]}
            ],
            "listened": {"seconds": 2, "artnet": True, "sacn": True, "sacn_universes": [1, 2]},
        }
        rdm_url = f"{BASE}/jobs/{job_id}/lighting/rdm-check"
        rdm_asked = await api.post(rdm_url, json={"utility_id": utility_id})
        assert rdm_asked.status_code == 200, rdm_asked.text
        rdm_scan = (await link.wait_for("lighting.rdm"))["payload"]
        assert rdm_scan["port_addresses"] == [0, 1]
        await link.send(
            "lighting.rdm.progress",
            {
                "request_id": rdm_scan["request_id"],
                "context": rdm_scan["context"],
                "read": 1,
                "total": 2,
            },
        )
        await link.send(
            "lighting.rdm.result",
            {
                "request_id": rdm_scan["request_id"],
                "context": rdm_scan["context"],
                "devices": [_dev("u1", 0, 1, 8, model="Bar")],
            },
        )
        # One RDM address change: device u9 on port-address 0 (Universe 1) to the LED bar's address.
        set_url = f"{BASE}/jobs/{job_id}/lighting/rdm-set"
        bar_id = fixture.json()["id"]
        wrong = await api.post(
            set_url,
            json={
                "utility_id": utility_id,
                "uid": "4D50:00000009",
                "port_address": 1,
                "fixture_id": bar_id,
            },
        )
        assert wrong.status_code == 422 and "another universe" in wrong.json()["detail"]
        set_asked = await api.post(
            set_url,
            json={
                "utility_id": utility_id,
                "uid": "4D50:00000009",
                "port_address": 0,
                "fixture_id": bar_id,
            },
        )
        assert set_asked.status_code == 200, set_asked.text
        change = (await link.wait_for("lighting.rdm.set"))["payload"]
        assert (change["uid"], change["port_address"], change["address"]) == ("4d50:00000009", 0, 1)
        reply = {
            "request_id": change["request_id"],
            "context": change["context"],
            "uid": "4d50:00000009",
            "ok": True,
            "previous": 40,
            "address": 1,
            "footprint": 8,
        }
        await link.send(
            "lighting.rdm.set.result",
            {**reply, "context": {**change["context"], "address": 300}},
        )
        await link.send("lighting.rdm.set.result", reply)

        other_job = str(uuid.uuid4())
        forged = {**answer, "context": {**scan["context"], "job_id": other_job}}
        await link.send("lighting.scan.result", forged)
        await link.send("lighting.scan.result", answer)
        for _ in range(500):
            if any(k == "lighting.network.result" for _, k, _ in published):
                break
            await asyncio.sleep(0.01)
        await link.finish()

    assert [(j, k) for j, k, _ in published] == [
        (job_id, "lighting.rdm.progress"),
        (job_id, "lighting.rdm.result"),
        (job_id, "lighting.rdm.set.result"),
        (job_id, "lighting.network.result"),
    ]
    changed = next(p for _, k, p in published if k == "lighting.rdm.set.result")
    assert changed["ok"] and (changed["previous"], changed["read_back"]) == (40, 1)
    assert changed["fixture_id"] == bar_id and changed["label"] == "LED bar"
    report = next(p for _, k, p in published if k == "lighting.network.result")
    progress = next(p for _, k, p in published if k == "lighting.rdm.progress")
    assert (progress["read"], progress["total"]) == (1, 2)
    rdm = next(p for _, k, p in published if k == "lighting.rdm.result")
    assert {u["number"]: u for u in rdm["universes"]}[1]["fixtures"][0]["status"] == "match"
    assert report["utility_name"] == "FOH laptop"
    by = {u["number"]: u for u in report["universes"]}
    assert by[1]["status"] == "ok" and by[1]["fixtures"][0]["levels_seen"] is True
    assert by[2]["name"] == "Truss" and by[2]["status"] == "not_heard"


async def test_a_link_serves_one_jobs_lighting_at_a_time(auth_headers, monkeypatch) -> None:
    """Like one sound list per Link: linking a second job moves the Link (the first job's room is
    told), linking the same job again is a no-op, and unlinking tells the job room."""
    events: list[tuple[str, str, dict]] = []

    async def capture(job_id, kind, payload):
        events.append((str(job_id), kind, payload))

    monkeypatch.setattr("app.domains.lighting.network_router.publish_job_event", capture)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        first = (await api.post(f"{BASE}/jobs", json={"title": "Gig A"})).json()["id"]
        second = (await api.post(f"{BASE}/jobs", json={"title": "Gig B"})).json()["id"]
        utility = (await api.post(f"{BASE}/sync/utilities", json={"name": "Light Link"})).json()
        links = f"{BASE}/lighting/links"
        a = (await api.post(links, json={"utility_id": utility["id"], "job_id": first})).json()
        again = (await api.post(links, json={"utility_id": utility["id"], "job_id": first})).json()
        assert again["id"] == a["id"]
        b = (await api.post(links, json={"utility_id": utility["id"], "job_id": second})).json()
        assert (await api.get(links, params={"job_id": first})).json() == []
        assert [r["id"] for r in (await api.get(links, params={"job_id": second})).json()] == [
            b["id"]
        ]
        bad = await api.post(links, json={"utility_id": str(uuid.uuid4()), "job_id": first})
        assert bad.status_code == 404
        assert (await api.delete(f"{links}/{b['id']}")).status_code == 204
        assert (await api.get(links, params={"utility_id": utility["id"]})).json() == []
    assert [(j, k) for j, k, _ in events] == [
        (first, "lighting.link.upsert"),
        (first, "lighting.link.delete"),
        (second, "lighting.link.upsert"),
        (second, "lighting.link.delete"),
    ]


def _dev(uid, port, address, footprint, **extra) -> dict:
    return {
        "uid": uid,
        "node_ip": "10.0.0.50",
        "port_address": port,
        "address": address,
        "footprint": footprint,
        **extra,
    }


def test_rdm_compare_ties_devices_to_fixtures_only_by_exact_address() -> None:
    """Covers (Art-Net 0 = U1): Wash 1 matches; Wash 2 has a device at its address in another
    footprint; the Spot has no RDM device at 2/500 while a device sits at 2/480 (unpatched, and it
    runs into the Spot, but is never guessed to be it); two devices share 4/1 (duplicate); a device
    that did not answer is listed as unread; U3 has no fixtures and no devices."""
    rdm = network.RdmResult.model_validate(
        {
            "devices": [
                _dev("a", 0, 1, 16, model="Aura"),
                _dev("b", 0, 17, 14, personality_name="Basic"),
                _dev("c", 1, 480, 24),
                _dev("d", 3, 1, 8),
                _dev("e", 3, 1, 8),
                _dev("f", 3, None, None, error="no answer"),
            ],
            "ports": [{"node_ip": "10.0.0.50", "port_address": 0, "devices": 2}],
        }
    )
    report = network.compare_rdm(_planned(), rdm, artnet_base=1)
    by = {u["number"]: u for u in report["universes"]}
    assert [(f["id"], f["status"]) for f in by[1]["fixtures"]] == [
        ("a", "match"),
        ("b", "footprint"),
    ]
    assert by[1]["fixtures"][0]["device"]["model"] == "Aura"
    assert by[1]["ports"][0]["devices"] == 2
    assert [(f["id"], f["status"]) for f in by[2]["fixtures"]] == [("c", "missing")]
    [stray] = by[2]["devices"]
    assert stray["status"] == "unpatched" and stray["overlaps"] == ["Spot"]
    assert [(f["id"], f["status"]) for f in by[4]["fixtures"]] == [("d", "duplicate")]
    assert sorted(d["status"] for d in by[4]["devices"]) == ["duplicate", "duplicate", "unread"]
    assert by[3]["fixtures"] == [] and by[3]["devices"] == []
    assert network.planned_port_addresses(_planned(), 1) == [0, 1, 2, 3, 4]


async def test_identify_flashes_the_modes_channels_and_reports_status(
    auth_headers, monkeypatch
) -> None:
    """Covers identify (protocol 37): the mode's identify channels are set (one past the footprint
    is refused), a fixture whose mode has none is refused, Link gets the fixture's universe,
    address, Art-Net port-address and levels; its signed status is cached for GET and reaches the
    job room; a forged status is dropped; stop sends a stop and the inactive status clears it; a
    protocol-36 Link is refused."""
    published: list[tuple[str, str, dict]] = []

    async def capture(job_id, kind, payload):
        published.append((str(job_id), kind, payload))

    async def capture_frame(job_id, payload):
        # live DMX goes to the job's DMX room (dmx_room), not the whole job room
        published.append((str(job_id), "lighting.monitor.frame", payload))

    monkeypatch.setattr("app.domains.sync.ws.publish_job_event", capture)
    monkeypatch.setattr("app.domains.audio.ws.publish_monitor_frame", capture_frame)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as api:
        job_id = (await api.post(f"{BASE}/jobs", json={"title": "Identify"})).json()["id"]
        ftype = (
            await api.post(
                f"{BASE}/jobs/{job_id}/fixture-types", json={"name": "Wash", "manufacturer": "X"}
            )
        ).json()
        mode = (
            await api.post(
                f"{BASE}/jobs/{job_id}/fixture-types/{ftype['id']}/modes",
                json={"name": "16ch", "footprint": 16},
            )
        ).json()
        assert mode["identify_channels"] == []
        mode_url = f"{BASE}/jobs/{job_id}/fixture-types/{ftype['id']}/modes/{mode['id']}"
        fixture = (
            await api.post(
                f"{BASE}/jobs/{job_id}/fixtures",
                json={
                    "universe": 2,
                    "dmx_address": 101,
                    "fixture_type_id": ftype["id"],
                    "fixture_mode_id": mode["id"],
                    "location": "Truss 1",
                },
            )
        ).json()

        async with db_mod.SessionLocal() as db:
            utility, raw = await sync_service.create_utility(
                db, name="Light laptop", created_by_user_id=None
            )
            utility_id = str(utility.id)
        await api.post(f"{BASE}/lighting/links", json={"utility_id": utility_id, "job_id": job_id})
        link = LiveSocket(token=raw)
        link.start(sync_utility_ws)
        await link.wait_for("sync.settings")
        await link.send(
            "sync.hello", {"capabilities": {"protocol": LIGHTING_IDENTIFY_MIN_PROTOCOL - 1}}
        )
        await link.wait_for("sync.ready")
        url = f"{BASE}/jobs/{job_id}/lighting/identify"
        body = {"utility_id": utility_id, "fixture_id": fixture["id"], "minutes": 5}
        old = await api.post(url, json=body)
        assert old.status_code == 409 and "identify" in old.json()["detail"]
        await link.send("sync.hello", {"capabilities": {"protocol": LATEST_LINK_PROTOCOL}})
        await link.wait_for("sync.ready")

        unset = await api.post(url, json=body)
        assert unset.status_code == 422 and "identify channel" in unset.json()["detail"]
        past = await api.patch(mode_url, json={"identify_channels": [{"offset": 17}]})
        assert past.status_code == 422
        saved = await api.patch(mode_url, json={"identify_channels": [{"offset": 1, "value": 255}]})
        assert saved.json()["identify_channels"] == [{"offset": 1, "value": 255}]

        started = await api.post(url, json=body)
        assert started.status_code == 200, started.text
        ask = (await link.wait_for("lighting.identify"))["payload"]
        assert ask["action"] == "start" and ask["minutes"] == 5
        assert (ask["universe"], ask["address"], ask["artnet_port_address"]) == (2, 101, 1)
        assert ask["levels"] == [{"offset": 1, "value": 255}]
        status = {
            "request_id": ask["request_id"],
            "context": ask["context"],
            "active": True,
            "universe": 2,
            "address": 101,
            "until": time.time() + 300,
            "mirrored": "artnet",
        }
        await link.send(
            "lighting.identify.status", {**status, "context": {**ask["context"], "label": "x"}}
        )
        await link.send("lighting.identify.status", status)
        for _ in range(300):
            if published:
                break
            await asyncio.sleep(0.01)
        state = (await api.get(url)).json()
        assert state["active"] and state["label"] == "Wash Truss 1"
        assert state["mirrored"] == "artnet" and state["utility_name"] == "Light laptop"

        stopped = await api.post(f"{url}/stop", json={"utility_id": utility_id})
        assert stopped.status_code == 200
        stop = (await link.wait_for("lighting.identify"))["payload"]
        assert stop["action"] == "stop"
        await link.send(
            "lighting.identify.status",
            {"request_id": ask["request_id"], "context": ask["context"], "active": False},
        )
        for _ in range(300):
            if len(published) == 2:
                break
            await asyncio.sleep(0.01)
        assert (await api.get(url)).json() == {"active": False}

        # Live DMX monitor (protocol 39): Link is asked to watch the universe with its Art-Net
        # port-address; only a frame signed for this job and Link reaches the job room.
        mon_url = f"{BASE}/jobs/{job_id}/lighting/monitor"
        too_many = await api.post(
            mon_url, json={"utility_id": utility_id, "universes": list(range(1, 18))}
        )
        assert too_many.status_code == 422
        # A Link before protocol 40 keeps only 4 universes: more is refused, not dropped silently.
        await link.send("sync.hello", {"capabilities": {"protocol": 39}})
        await link.wait_for("sync.ready")
        old_wide = await api.post(
            mon_url, json={"utility_id": utility_id, "universes": [1, 2, 3, 4, 5]}
        )
        assert old_wide.status_code == 409 and "16" in old_wide.json()["detail"]
        await link.send("sync.hello", {"capabilities": {"protocol": LATEST_LINK_PROTOCOL}})
        await link.wait_for("sync.ready")
        watched = await api.post(mon_url, json={"utility_id": utility_id, "universes": [2]})
        assert watched.status_code == 200, watched.text
        watch = (await link.wait_for("lighting.monitor"))["payload"]
        assert watch["action"] == "watch" and watch["seconds"] == 30
        assert "rate" not in watch  # Link keeps its own 10 a second unless asked
        # protocol 41: the 3D view asks for the updates a second its device can draw (up to 30)
        assert (
            await api.post(mon_url, json={"utility_id": utility_id, "universes": [2], "rate": 31})
        ).status_code == 422
        smooth = await api.post(
            mon_url, json={"utility_id": utility_id, "universes": [2], "rate": 30}
        )
        assert smooth.status_code == 200, smooth.text
        assert (await link.wait_for("lighting.monitor"))["payload"]["rate"] == 30
        assert watch["universes"] == [{"universe": 2, "artnet_port_address": 1}]
        frame = {"universe": 2, "sources": [{"kind": "sacn", "ip": "10.0.0.5", "priority": 100}]}
        forged = {**frame, "context": {**watch["context"], "job_id": str(uuid.uuid4())}}
        await link.send("lighting.monitor.frame", {**forged, "levels": [9] * 512})
        await link.send(
            "lighting.monitor.frame", {**frame, "context": watch["context"], "changes": [[1, 255]]}
        )
        for _ in range(300):
            if len(published) == 3:
                break
            await asyncio.sleep(0.01)
        stop_mon = await api.post(f"{mon_url}/stop", json={"utility_id": utility_id})
        assert stop_mon.status_code == 200
        assert (await link.wait_for("lighting.monitor"))["payload"]["action"] == "stop"

        # Two open views watch U3: a stop from one leaves U3 to the other, and only the last
        # view's stop reaches Link (Link keeps one timer per universe, not per view).
        for watcher, universes in (("table", [3, 4]), ("3d", [3])):
            body = {"utility_id": utility_id, "universes": universes, "watcher": watcher}
            assert (await api.post(mon_url, json=body)).status_code == 200
            assert (await link.wait_for("lighting.monitor"))["payload"]["action"] == "watch"
        first = await api.post(
            f"{mon_url}/stop",
            json={"utility_id": utility_id, "universes": [3, 4], "watcher": "table"},
        )
        assert first.json()["universes"] == [4]
        assert (await link.wait_for("lighting.monitor"))["payload"]["universes"] == [
            {"universe": 4}
        ]
        last = await api.post(f"{mon_url}/stop", json={"utility_id": utility_id, "watcher": "3d"})
        assert last.json()["universes"] == [3]
        assert (await link.wait_for("lighting.monitor"))["payload"]["universes"] == [
            {"universe": 3}
        ]
        await link.finish()

    assert [k for _, k, _ in published] == ["lighting.identify.status"] * 2 + [
        "lighting.monitor.frame"
    ]
    assert published[0][2]["active"] and not published[1][2]["active"]
    assert published[2][0] == job_id and published[2][2]["changes"] == [[1, 255]]
    assert "context" not in published[2][2] and "levels" not in published[2][2]
