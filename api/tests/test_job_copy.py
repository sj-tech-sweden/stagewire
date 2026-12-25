"""#381: start a new job from an earlier one (``POST /jobs/{id}/copy``).

One seeded job with every domain (sound with a patch, a plot object, lights with the job's
fixture library, video, a power tree, a rigging point, a cable, a mic plan, a display screen,
notes and a cable plan), plus everything that must not travel (bookings, an asset binding, NetBox
ids, a Link binding and write log on the plan, a paired screen, the Stockwire job link).

1. A full copy is the same graph up to ids, and nothing in it (attributes, ports, refs, the mic
   plan, the screen layout, the cable plan) names a row of the source job.
2. Nothing booked or bound is carried over; Stockwire product ids are.
3. Editing or deleting the copy leaves the source as it was.
4. A copy of some parts only, to no venue, still has no reference back, and its gear is off the
   plot when the plot part is left out.
5. Viewers can't copy; every signed-in user's job list hears of the new job.
"""

import json
import re
import uuid

import pytest
from audio_seed import seed_channel, seed_device, seed_list, seed_output, seed_point
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from test_viewer_read_only import _user

from app.core import db as db_mod
from app.domains.audio import router as audio_router
from app.domains.audio import ws as audio_ws
from app.domains.audio.models import ProductionJob
from app.domains.display.models import DisplayScreen
from app.domains.graph.backfill import backfill_job
from app.domains.graph.models import ConnectionEdge, GraphDevice
from app.domains.history.models import HistoryEntry
from app.domains.lighting import service as lighting_service
from app.domains.lighting.models import FixtureMode, FixtureType, LightingLook
from app.domains.micplan.models import MicPlan
from app.main import app

BASE = "/api/v1"
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
DERIVED_EDGE = re.compile(
    r"^(channel_sources|channel_receiver_in|channel_patch_points|output_patch_points|"
    r"channel_list_outputs|stage_plot_elements\.link|device\.power):"
)


@pytest.fixture(autouse=True)
def _no_stockwire(monkeypatch):
    async def none(db):
        return None

    monkeypatch.setattr(audio_router, "stockwire_product_fetcher", none)


@pytest.fixture
def instance_events(monkeypatch):
    sent = []

    async def capture(event_type, payload):
        sent.append((event_type, payload))

    monkeypatch.setattr(audio_ws, "publish_instance_event", capture)
    monkeypatch.setattr(audio_router, "publish_instance_event", capture)
    return sent


async def _seed(client, h) -> dict:
    job = (
        await client.post(
            f"{BASE}/jobs",
            json={"title": "Tour 2026", "notes": "Load in 10:00", "stockwire_job_id": "SW-1"},
            headers=h,
        )
    ).json()
    job_id = uuid.UUID(job["id"])
    g = f"{BASE}/jobs/{job_id}/graph"

    async def post(path, body):
        res = await client.post(f"{g}/{path}", json=body, headers=h)
        assert res.status_code == 201, res.text
        return res.json()

    async with db_mod.SessionLocal() as db:
        box = await seed_device(db, job_id, name="Stagebox", device_type="analog_stagebox")
        await seed_device(db, job_id, name="FOH desk", device_type="mixer")
        await db.commit()
        lst = await seed_list(db, job_id, name="FOH")
        kick = await seed_channel(db, lst, channel_number=1, source_label="Kick")
        await seed_point(db, kick, position=0, device_id=box.id)
        wedge = await seed_output(db, lst, name="Wedge 1")
        await seed_point(db, wedge, position=0, device_id=box.id)
        await db.commit()
    await post(
        "devices",
        {
            "domain": "other",
            "kind": "plot_element",
            "name": "Riser",
            "canvas_x_cm": 100,
            "canvas_y_cm": 50,
        },
    )
    wash = await post(
        "fixtures", {"fixture_type": "LED wash", "channel_mode": "16ch", "purpose": "FOH"}
    )
    # a 3D look with a head aimed at a spot: it names the fixture, so the copy must remap it
    look = await client.put(
        f"{BASE}/jobs/{job_id}/lighting/looks/{uuid.uuid4()}",
        json={
            "name": "Warm",
            "data": {"groups": {"par": {"colour": "#ffaa55"}}, "focus": {wash["id"]: [1, 2, 3]}},
        },
        headers=h,
    )
    assert look.status_code == 200, look.text
    # the wash's type has a GDTF body (3D model), which the copy takes with the type
    async with db_mod.SessionLocal() as db:
        wash_type = await db.scalar(select(FixtureType).where(FixtureType.job_id == job_id))
        await lighting_service.set_model(
            db, wash_type, {"parts": [{"name": "Base", "file": "base"}], "files": {"base": b"glb"}}
        )
        await db.commit()
    vlist = await post("video-lists", {"name": "Cams"})
    await post(f"video-lists/{vlist['id']}/inputs", {"source_label": "Cam 1"})
    mains = await post(
        "power-nodes",
        {
            "name": "Mains",
            "kind": "source",
            "feed_connector": "cee63_3p",
            "rating_amps": 63,
            "outputs": [{"connector": "cee32_3p", "count": 2}],
        },
    )
    await post(
        "power-nodes",
        {
            "name": "Distro",
            "kind": "distro",
            "parent_id": mains["id"],
            "feed_connector": "cee32_3p",
        },
    )
    await post("rigging-points", {"name": "FOH truss", "weight_capacity_kg": 500})

    async with db_mod.SessionLocal() as db:
        box_node = (
            await db.scalars(
                select(GraphDevice).where(
                    GraphDevice.job_id == job_id, GraphDevice.name == "Stagebox"
                )
            )
        ).one()
        desk_node = (
            await db.scalars(
                select(GraphDevice).where(
                    GraphDevice.job_id == job_id, GraphDevice.name == "FOH desk"
                )
            )
        ).one()
        kick_node = (
            await db.scalars(
                select(GraphDevice).where(
                    GraphDevice.job_id == job_id, GraphDevice.kind == "channel"
                )
            )
        ).one()
        list_node = (
            await db.scalars(
                select(GraphDevice).where(
                    GraphDevice.job_id == job_id, GraphDevice.kind == "channel_list"
                )
            )
        ).one()
        # booked, bound and in NetBox: none of it may travel; the product id does
        box_node.stockwire_product_id = "P-16"
        box_node.stockwire_product_name = "Stagebox 16/4"
        box_node.stockwire_booked = True
        box_node.stockwire_request_status = "requested"
        box_node.stockwire_device_id = "ASSET-9"
        box_node.attributes = {
            **(box_node.attributes or {}),
            "stockwire_asset_serial": "SN-123",
            "netbox_device_id": 42,
            "mirror_of": str(desk_node.id),
        }
        # the stagebox travels in a rack case, made after it (so the copy must order them)
        rack = GraphDevice(job_id=job_id, domain="audio", kind="case", name="Rack")
        db.add(rack)
        await db.flush()
        box_node.case_parent_id = rack.id
        # a hand-made cable between two pieces of gear
        db.add(
            ConnectionEdge(
                job_id=job_id,
                signal="data",
                src_device_id=desk_node.id,
                src_port="net",
                dst_device_id=box_node.id,
                dst_port="net",
                cable_label="Cat 1",
                attributes={"via": str(box_node.id)},
            )
        )
        source = await db.get(ProductionJob, job_id)
        source.cable_plan = {"runs": [{"from": str(box_node.id), "to": str(desk_node.id)}]}
        db.add(
            MicPlan(
                job_id=job_id,
                list_id=list_node.id,
                rundown_id="rd-1",
                config={"list": str(list_node.id), "presets": {"enabled": False}},
                snapshot={"songs": [{"id": "s1", "title": "Intro"}]},
                accepted={"s1": {str(kick_node.id): "Anna"}},
                last_write={"at": "2026-12-01", "ok": True},
                live={"event_id": "s1"},
                presets={
                    "baselines": {str(kick_node.id): {"blob": {"eq": 1}}},
                    "pending": {"channel_id": str(kick_node.id)},
                },
            )
        )
        db.add(
            DisplayScreen(
                job_id=job_id,
                name="Monitor world",
                pairing_code=uuid.uuid4().hex[:8],
                device_token_hash=uuid.uuid4().hex * 2,
                custom_layout_json={"widgets": [{"list_id": str(list_node.id)}]},
            )
        )
        await db.commit()
        await backfill_job(db, job_id)
        await db.commit()
    return {"id": job_id, "g": g}


async def _rows(job_id: uuid.UUID) -> dict:
    async with db_mod.SessionLocal() as db:
        nodes = list(
            (await db.scalars(select(GraphDevice).where(GraphDevice.job_id == job_id))).all()
        )
        edges = list(
            (await db.scalars(select(ConnectionEdge).where(ConnectionEdge.job_id == job_id))).all()
        )
        types = list(
            (await db.scalars(select(FixtureType).where(FixtureType.job_id == job_id))).all()
        )
        modes = (
            list(
                (
                    await db.scalars(
                        select(FixtureMode).where(
                            FixtureMode.fixture_type_id.in_([t.id for t in types])
                        )
                    )
                ).all()
            )
            if types
            else []
        )
        plans = list((await db.scalars(select(MicPlan).where(MicPlan.job_id == job_id))).all())
        screens = list(
            (await db.scalars(select(DisplayScreen).where(DisplayScreen.job_id == job_id))).all()
        )
        looks = list(
            (await db.scalars(select(LightingLook).where(LightingLook.job_id == job_id))).all()
        )
        job = await db.get(ProductionJob, job_id)
        return {
            "looks": looks,
            "job": job,
            "nodes": nodes,
            "edges": edges,
            "types": types,
            "modes": modes,
            "plans": plans,
            "screens": screens,
        }


def _all_ids(rows: dict) -> set[str]:
    ids = {str(rows["job"].id)}
    for key in ("nodes", "edges", "types", "modes", "plans", "screens", "looks"):
        ids |= {str(r.id) for r in rows[key]}
    return ids


def _dump(rows: dict) -> str:
    """Every stored value of a job that can hold an id, as one text."""
    parts = [json.dumps(rows["job"].cable_plan, default=str)]
    for n in rows["nodes"]:
        parts.append(
            json.dumps(
                [n.attributes, n.ports, n.legacy_ref, n.case_parent_id, n.job_id], default=str
            )
        )
    for e in rows["edges"]:
        parts.append(json.dumps([e.attributes, e.src_device_id, e.dst_device_id], default=str))
    for m in rows["modes"]:
        parts.append(str(m.fixture_type_id))
    for p in rows["plans"]:
        parts.append(
            json.dumps([p.list_id, p.config, p.snapshot, p.accepted, p.presets], default=str)
        )
    for s in rows["screens"]:
        parts.append(json.dumps([s.custom_layout_json, s.active_preset_id], default=str))
    for look in rows["looks"]:
        parts.append(json.dumps(look.data, default=str))
    return "\n".join(parts)


def _canonical(rows: dict) -> tuple[list, list]:
    """The job's own (non-derived) graph with every id replaced by its row's label."""
    labels = {str(n.id): f"{n.domain}/{n.kind}/{n.name}" for n in rows["nodes"]}
    labels |= {str(t.id): f"type/{t.name}" for t in rows["types"]}
    labels |= {str(m.id): f"mode/{m.name}" for m in rows["modes"]}
    labels[str(rows["job"].id)] = "job"

    def text(value) -> str:
        return UUID_RE.sub(
            lambda m: labels.get(m.group(0), m.group(0)),
            json.dumps(value, sort_keys=True, default=str),
        )

    skip = ("stockwire_asset_", "netbox_")
    nodes = sorted(
        text(
            [
                n.domain,
                n.kind,
                n.name,
                n.position,
                {k: v for k, v in (n.attributes or {}).items() if not k.startswith(skip)},
                n.ports,
                n.canvas_x_cm,
                n.canvas_y_cm,
                n.stockwire_product_id,
                str(n.case_parent_id),
            ]
        )
        for n in rows["nodes"]
        if n.kind != "wireless_transmitter"
    )
    edges = sorted(
        text(
            [
                e.signal,
                str(e.src_device_id),
                e.src_port,
                str(e.dst_device_id),
                e.dst_port,
                e.cable_label,
                e.attributes,
            ]
        )
        for e in rows["edges"]
        if not DERIVED_EDGE.match(str((e.attributes or {}).get("legacy_ref") or ""))
    )
    return nodes, edges


@pytest.mark.asyncio
async def test_a_copied_job_is_the_same_job_up_to_ids_with_nothing_booked_or_pointing_back(
    auth_headers, instance_events
):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        seeded = await _seed(client, h)
        source_before = await _rows(seeded["id"])
        # the seed has every domain, so a domain the copy drops shows up below
        assert {n.domain for n in source_before["nodes"]} == {
            "audio",
            "lighting",
            "video",
            "power",
            "rigging",
            "other",
        }
        canonical_before = _canonical(source_before)

        res = await client.post(
            f"{BASE}/jobs/{seeded['id']}/copy",
            json={"title": "Tour 2027", "start_date": "2027-03-01"},
            headers=h,
        )
        assert res.status_code == 201, res.text
        copy = res.json()
        assert copy["title"] == "Tour 2027"
        assert copy["start_date"] == "2027-03-01"
        assert copy["notes"] == "Load in 10:00"
        assert copy["stockwire_job_id"] is None
        # a new job: the job lists add it (an edit would be job.upsert, which only updates a row)
        assert any(t == "job.create" and p["id"] == copy["id"] for t, p in instance_events)

        new = await _rows(uuid.UUID(copy["id"]))
        # 1. the same graph up to ids, the same library, plan and screen
        assert _canonical(new) == canonical_before
        assert [t.name for t in new["types"]] == [t.name for t in source_before["types"]]
        assert len(new["modes"]) == len(source_before["modes"])
        assert len(new["plans"]) == 1 and len(new["screens"]) == 1
        # the 3D look came along, its aimed head now the copy's own fixture
        wash = next(n for n in new["nodes"] if n.domain == "lighting" and n.kind == "fixture")
        assert [lk.name for lk in new["looks"]] == ["Warm"]
        assert new["looks"][0].data["focus"] == {str(wash.id): [1.0, 2.0, 3.0]}
        async with db_mod.SessionLocal() as db:
            body = await lighting_service.get_model(db, new["types"][0])
        assert new["types"][0].has_model and body["parts"] == [{"name": "Base", "file": "base"}]
        # ...and nothing in it names a row of the source job
        dump = _dump(new)
        for source_id in _all_ids(source_before):
            assert source_id not in dump, f"the copy points back at {source_id}"

        # 2. nothing booked or bound; product ids stay
        box = next(n for n in new["nodes"] if n.name == "Stagebox")
        assert box.stockwire_product_id == "P-16"
        assert box.stockwire_product_name == "Stagebox 16/4"
        assert (box.stockwire_booked, box.stockwire_request_status, box.stockwire_device_id) == (
            None,
            None,
            None,
        )
        assert not any(k.startswith(("stockwire_asset_", "netbox_")) for k in box.attributes)
        plan = new["plans"][0]
        assert (plan.utility_id, plan.rundown_id, plan.last_write, plan.live) == (
            None,
            "",
            None,
            None,
        )
        assert set(plan.presets) == {"baselines"}
        kick = next(n for n in new["nodes"] if n.kind == "channel")
        assert list(plan.presets["baselines"]) == [str(kick.id)]
        screen = new["screens"][0]
        assert (screen.pairing_code, screen.device_token_hash) == (None, None)

        # 3. editing and then deleting the copy leaves the source as it was
        riser = next(n for n in new["nodes"] if n.name == "Riser")
        res = await client.patch(
            f"{BASE}/jobs/{copy['id']}/graph/devices/{riser.id}",
            json={"name": "Big riser", "canvas_x_cm": 300, "expected_revision": riser.revision},
            headers=h,
        )
        assert res.status_code == 200, res.text
        assert (await client.delete(f"{BASE}/jobs/{copy['id']}", headers=h)).status_code == 204
        assert any(t == "job.delete" and p["id"] == copy["id"] for t, p in instance_events)
        after = await _rows(seeded["id"])
        assert _canonical(after) == canonical_before
        assert after["job"].stockwire_job_id == "SW-1"


@pytest.mark.asyncio
async def test_a_copy_of_some_parts_to_no_venue_cuts_what_was_left_out(
    auth_headers, instance_events
):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        seeded = await _seed(client, h)
        # the source stands in a venue's room: "no venue" must not keep that room
        async with db_mod.SessionLocal() as db:
            row = await db.get(ProductionJob, seeded["id"])
            row.venue_name, row.venue_width_cm = "Arena X", 4321.0
            row.venue_stage_polygon = [[0, 0], [100, 0], [100, 100]]
            await db.commit()
        source = await _rows(seeded["id"])
        res = await client.post(
            f"{BASE}/jobs/{seeded['id']}/copy",
            json={"title": "Sound only", "parts": ["sound", "micplan"], "keep_venue": False},
            headers=h,
        )
        assert res.status_code == 201, res.text
        new = await _rows(uuid.UUID(res.json()["id"]))
        assert {n.domain for n in new["nodes"]} == {"audio"}
        assert new["types"] == [] and new["screens"] == []
        assert len(new["plans"]) == 1
        assert res.json()["notes"] == ""
        assert (res.json()["venue_id"], res.json()["venue_name"]) == (None, "")
        assert new["job"].venue_width_cm == 0.0 and new["job"].venue_stage_polygon == []
        # the plot was left out: the gear is off it
        assert all(n.canvas_x_cm is None and n.canvas_y_cm is None for n in new["nodes"])
        dump = _dump(new)
        for source_id in _all_ids(source):
            assert source_id not in dump, f"the copy points back at {source_id}"
        # the lists read back fine
        lists = (
            await client.get(f"{BASE}/jobs/{res.json()['id']}/channel-lists", headers=h)
        ).json()
        assert [c["source_label"] for c in lists[0]["channels"]] == ["Kick"]


@pytest.mark.asyncio
async def test_a_copy_to_another_venue_takes_that_venue(auth_headers, instance_events):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        seeded = await _seed(client, h)
        source = await _rows(seeded["id"])
        venue = (
            await client.post(
                f"{BASE}/venues", json={"name": "Club B", "stage_width_cm": 800}, headers=h
            )
        ).json()
        res = await client.post(
            f"{BASE}/jobs/{seeded['id']}/copy",
            json={"title": "At Club B", "keep_venue": False, "venue_id": venue["id"]},
            headers=h,
        )
        assert res.status_code == 201, res.text
        assert (res.json()["venue_id"], res.json()["venue_name"]) == (venue["id"], "Club B")
        new = await _rows(uuid.UUID(res.json()["id"]))
        assert _canonical(new)[0] == _canonical(source)[0]
        dump = _dump(new)
        for source_id in _all_ids(source):
            assert source_id not in dump


@pytest.mark.asyncio
async def test_the_job_a_stockwire_deeplink_made_is_filled_once_from_an_earlier_job(
    auth_headers, instance_events
):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        seeded = await _seed(client, h)
        source = await _rows(seeded["id"])
        # what the deeplink makes: a job linked to the rental job, nobody has touched it
        async with db_mod.SessionLocal() as db:
            target = ProductionJob(title="Rental 77", stockwire_job_id="SW-77", notes="")
            db.add(target)
            await db.flush()
            # its venue's base rig: the sound part is replaced by the source's, the lights stay
            db.add(GraphDevice(job_id=target.id, domain="audio", kind="device", name="House desk"))
            db.add(
                GraphDevice(job_id=target.id, domain="lighting", kind="fixture", name="House wash")
            )
            # the job page's Stockwire refresh on open is history too, but nobody's work
            db.add(HistoryEntry(scope_kind="job", scope_id=target.id, seq=1, label="Refresh job"))
            await db.commit()
            target_id = target.id
        res = await client.get(f"{BASE}/jobs/{target_id}/fillable", headers=h)
        assert res.json() == {"fillable": True}
        res = await client.get(f"{BASE}/jobs/{seeded['id']}/fillable", headers=h)
        assert res.json() == {"fillable": False}  # not linked to Stockwire
        res = await client.post(
            f"{BASE}/jobs/{seeded['id']}/copy",
            json={"into_job_id": str(target_id), "parts": ["sound", "plot", "notes"]},
            headers=h,
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert (body["id"], body["title"], body["stockwire_job_id"]) == (
            str(target_id),
            "Rental 77",
            "SW-77",
        )
        assert body["notes"] == "Load in 10:00"
        new = await _rows(target_id)
        assert {n.domain for n in new["nodes"]} == {"audio", "other", "lighting"}
        names = {n.name for n in new["nodes"]}
        assert "House wash" in names and "House desk" not in names and "Stagebox" in names
        assert any(t == "job.upsert" and p["id"] == str(target_id) for t, p in instance_events)
        dump = _dump(new)
        for source_id in _all_ids(source):
            assert source_id not in dump
        # filled (and so changed): a second fill is refused rather than replacing the work
        res = await client.get(f"{BASE}/jobs/{target_id}/fillable", headers=h)
        assert res.json() == {"fillable": False}
        res = await client.post(
            f"{BASE}/jobs/{seeded['id']}/copy", json={"into_job_id": str(target_id)}, headers=h
        )
        assert res.status_code == 409
        # a new job needs a title; the job itself is no target
        res = await client.post(f"{BASE}/jobs/{seeded['id']}/copy", json={}, headers=h)
        assert res.status_code == 422
        res = await client.post(
            f"{BASE}/jobs/{seeded['id']}/copy", json={"into_job_id": str(seeded["id"])}, headers=h
        )
        assert res.status_code == 404


@pytest.mark.asyncio
async def test_copying_is_refused_for_viewers_and_unknown_jobs_or_venues(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id = (await client.post(f"{BASE}/jobs", json={"title": "Src"}, headers=h)).json()["id"]
        viewer = await _user("copy-viewer@test.local", "viewer")
        res = await client.post(f"{BASE}/jobs/{job_id}/copy", json={"title": "X"}, headers=viewer)
        assert res.status_code == 403
        res = await client.post(f"{BASE}/jobs/{uuid.uuid4()}/copy", json={"title": "X"}, headers=h)
        assert res.status_code == 404
        res = await client.post(
            f"{BASE}/jobs/{job_id}/copy",
            json={"title": "X", "keep_venue": False, "venue_id": str(uuid.uuid4())},
            headers=h,
        )
        assert res.status_code == 404
        res = await client.post(
            f"{BASE}/jobs/{job_id}/copy", json={"title": "X", "parts": ["nope"]}, headers=h
        )
        assert res.status_code == 422


@pytest.mark.asyncio
async def test_a_failed_copy_to_another_venue_leaves_no_job_behind(
    auth_headers, instance_events, monkeypatch
):
    """Linking the other venue commits the new job with its base rig before the copied rows go in;
    a failure after that must still leave nothing (job_copy.copy_job)."""
    from app.domains.audio import job_copy

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        seeded = await _seed(client, h)
        venue = (await client.post(f"{BASE}/venues", json={"name": "Club C"}, headers=h)).json()

        def broken(*_args, **_kwargs):
            raise RuntimeError("copy failed half way")

        monkeypatch.setattr(job_copy, "_clean_attributes", broken)
        with pytest.raises(RuntimeError):
            await client.post(
                f"{BASE}/jobs/{seeded['id']}/copy",
                json={"title": "Half made", "keep_venue": False, "venue_id": venue["id"]},
                headers=h,
            )
        async with db_mod.SessionLocal() as db:
            left = await db.scalar(
                select(ProductionJob.id).where(ProductionJob.title == "Half made")
            )
        assert left is None
        assert not any(p.get("title") == "Half made" for _, p in instance_events)
