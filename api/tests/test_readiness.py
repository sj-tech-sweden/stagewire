"""#379: the "Ready for show" findings.

Walks one job from clean to broken:

1. A correct job (patched channel, empty imported rows, a routed named output, fixtures side by
   side, a rigging point and power tree within their ratings, a booked Stockwire device) has no
   findings at all. False alarms teach crew to ignore the page, so every rule is checked for not
   firing here.
2. One problem per check is added, and exactly those findings appear (domain, severity, target).
3. A warning can be acknowledged (and the mark comes back with the finding), a blocker cannot, a
   key the job does not have is refused, and a viewer can read the page but not acknowledge.
"""

import uuid

import pytest
from audio_seed import seed_channel, seed_device, seed_list, seed_output, seed_point
from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.audio import router as audio_router
from app.domains.graph.backfill import backfill_job
from app.domains.graph.models import ConnectionEdge
from app.main import app

BASE = "/api/v1"


@pytest.fixture(autouse=True)
def _stockwire_on(monkeypatch):
    async def none(db):
        return None

    async def enabled(db):
        return {"enabled": True}

    monkeypatch.setattr(audio_router, "stockwire_product_fetcher", none)
    monkeypatch.setattr("app.domains.stockwire.config.load_integration_config", enabled)


async def _seed_sound(job_id):
    async with db_mod.SessionLocal() as db:
        box = await seed_device(db, job_id, name="Stagebox", device_type="analog_stagebox")
        await db.commit()
        lst = await seed_list(db, job_id, name="FOH")
        kick = await seed_channel(db, lst, channel_number=1, source_label="Kick")
        await seed_point(db, kick, position=0, device_id=box.id)
        # rows a mixer import made and nobody touched: never reported
        await seed_channel(db, lst, channel_number=2, source_label="Ch 2")
        await seed_channel(db, lst, channel_number=3, source_label="")
        # an FX return has no socket to patch
        await seed_channel(db, lst, channel_number=4, source_label="Reverb", input_type="fxReturn")
        await seed_output(db, lst, name="Aux 1")
        wedge = await seed_output(db, lst, name="Wedge 1")
        await seed_point(db, wedge, position=0, device_id=box.id)
        await seed_point(db, wedge, position=1, device_id=box.id)
        await db.commit()
        await backfill_job(db, job_id)
        return lst


async def _findings(client, h, job_id):
    res = await client.get(f"{BASE}/jobs/{job_id}/readiness", headers=h)
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.asyncio
async def test_a_clean_job_has_no_findings_and_each_problem_shows_once(auth_headers):
    h = auth_headers
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = (await client.post(f"{BASE}/jobs", json={"title": "Show"}, headers=h)).json()["id"]
        g = f"{BASE}/jobs/{job_id}/graph"

        async def post(path, body):
            res = await client.post(f"{g}/{path}", json=body, headers=h)
            assert res.status_code == 201, res.text
            return res.json()

        async def load(node_id, body):
            res = await client.put(f"{g}/loads/{node_id}", json=body, headers=h)
            assert res.status_code == 200, res.text

        async def device(body, booked):
            """A device made the way the Devices tab makes it; returns its graph node."""
            res = await client.post(f"{BASE}/jobs/{job_id}/devices", json=body, headers=h)
            assert res.status_code == 201, res.text
            graph = (await client.get(g, headers=h)).json()
            node = next(d for d in graph["devices"] if d["name"] == body["name"])
            # what Stockwire's job sync reports (the Devices tab cannot set it)
            res = await client.patch(
                f"{g}/devices/{node['id']}",
                json={"stockwire_booked": booked, "expected_revision": node["revision"]},
                headers=h,
            )
            assert res.status_code == 200, res.text
            return res.json()

        lst = await _seed_sound(uuid.UUID(job_id))
        source = await post(
            "power-nodes",
            {
                "name": "Mains",
                "kind": "source",
                "feed_connector": "cee63_3p",
                "rating_amps": 63,
                "outputs": [{"connector": "cee32_3p", "count": 2}],
            },
        )
        distro = await post(
            "power-nodes",
            {
                "name": "Stage distro",
                "kind": "distro",
                "parent_id": source["id"],
                "feed_connector": "cee32_3p",
                "rating_amps": 32,
                "outputs": [{"connector": "schuko", "count": 6}],
            },
        )
        point = await post("rigging-points", {"name": "FOH truss", "weight_capacity_kg": 500})
        wash = await post(
            "fixtures", {"purpose": "Wash", "footprint": 8, "universe": 1, "dmx_address": 1}
        )
        await post("fixtures", {"purpose": "Spot", "footprint": 8, "universe": 1, "dmx_address": 9})
        await load(wash["id"], {"rigging_point_id": point["id"]})
        amp = await device(
            {
                "name": "Amp rack",
                "device_type": "amp",
                "power_watts": 1000,
                "weight_kg": 40,
                "stockwire_product_id": "p-amp",
            },
            booked=True,
        )
        await load(amp["id"], {"power_node_id": distro["id"], "power_connector": "schuko"})

        clean = await _findings(client, h, job_id)
        assert clean["findings"] == [], clean["findings"]
        assert "channel_patch" in clean["checks"] and "dmx" in clean["checks"]

        # --- one problem per check -------------------------------------------------------------
        async with db_mod.SessionLocal() as db:
            vox = await seed_channel(db, lst, channel_number=5, source_label="Lead vox")
            await seed_output(db, lst, name="Drum fill")
            await db.commit()
            await backfill_job(db, uuid.UUID(job_id))
            # a cable onto a port the device does not have (data from an older client)
            db.add(
                ConnectionEdge(
                    job_id=uuid.UUID(job_id),
                    src_device_id=uuid.UUID(amp["id"]),
                    src_port="nope",
                    dst_device_id=uuid.UUID(amp["id"]),
                    dst_port="nope",
                    signal="audio",
                )
            )
            await db.commit()
        await post(
            "fixtures", {"purpose": "Clash", "footprint": 8, "universe": 1, "dmx_address": 5}
        )
        await post(
            "fixtures", {"purpose": "Late", "footprint": 8, "universe": 2, "dmx_address": 510}
        )
        heavy = await device(
            {
                "name": "Sub",
                "device_type": "speaker",
                "weight_kg": 900,
                "stockwire_product_id": "p-sub",
            },
            booked=False,
        )
        await load(heavy["id"], {"rigging_point_id": point["id"]})
        heater = await device(
            {"name": "Heater", "device_type": "other", "power_watts": 25000}, booked=None
        )
        await load(heater["id"], {"power_node_id": distro["id"], "power_connector": "schuko"})

        broken = (await _findings(client, h, job_id))["findings"]
        got = sorted((f["code"], f["severity"], f["domain"]) for f in broken)
        assert got == sorted(
            [
                ("connection", "blocker", "sound"),
                ("connection", "blocker", "sound"),
                ("dmx_overlap", "blocker", "lights"),
                ("dmx_overlap", "blocker", "lights"),
                ("dmx_overlap", "blocker", "lights"),
                ("dmx_overflow", "blocker", "lights"),
                ("point_over", "blocker", "rigging"),
                ("node_over", "blocker", "power"),
                ("not_booked", "warning", "bookings"),
                ("channel_unpatched", "warning", "sound"),
                ("output_no_destination", "warning", "sound"),
            ]
        ), got
        # blockers come first
        assert [f["severity"] for f in broken] == sorted(
            (f["severity"] for f in broken), key=lambda s: s != "blocker"
        )
        unpatched = next(f for f in broken if f["code"] == "channel_unpatched")
        assert unpatched["target"] == {"mode": "lists", "id": str(vox.id)}
        assert unpatched["params"]["name"] == "Lead vox"
        over = next(f for f in broken if f["code"] == "point_over")
        assert over["target"] == {"mode": "power", "id": point["id"]}

        # --- acknowledging -------------------------------------------------------------------
        acks = f"{BASE}/jobs/{job_id}/readiness/acks"
        res = await client.post(acks, json={"key": unpatched["key"]}, headers=h)
        assert res.status_code == 200, res.text
        marked = next(f for f in res.json()["findings"] if f["key"] == unpatched["key"])
        assert marked["ack"]["acknowledged_by"]
        # an acknowledged warning sorts after the open ones
        assert res.json()["findings"][-1]["key"] == unpatched["key"]
        res = await client.post(acks, json={"key": over["key"]}, headers=h)
        assert res.status_code == 409
        res = await client.post(acks, json={"key": "channel_unpatched:nothing"}, headers=h)
        assert res.status_code == 404
        res = await client.delete(acks, params={"key": unpatched["key"]}, headers=h)
        assert res.status_code == 200
        assert (
            next(f for f in res.json()["findings"] if f["key"] == unpatched["key"])["ack"] is None
        )


@pytest.mark.asyncio
async def test_a_viewer_reads_the_page_but_cannot_acknowledge(auth_headers):
    from test_viewer_read_only import _user

    viewer_headers = await _user("readiness-viewer@test.local", "viewer")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = (
            await client.post(f"{BASE}/jobs", json={"title": "View"}, headers=auth_headers)
        ).json()["id"]
        res = await client.get(f"{BASE}/jobs/{job_id}/readiness", headers=viewer_headers)
        assert res.status_code == 200, res.text
        res = await client.post(
            f"{BASE}/jobs/{job_id}/readiness/acks", json={"key": "x"}, headers=viewer_headers
        )
        assert res.status_code == 403


@pytest.mark.asyncio
async def test_the_last_console_check_is_kept_for_the_job(auth_headers):
    """A console check Link reports (``sync.drift.result``) shows on the page as a summary."""
    from app.domains.readiness.service import store_console_check
    from app.domains.sync.schemas import DriftResult

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = (
            await client.post(f"{BASE}/jobs", json={"title": "Desk"}, headers=auth_headers)
        ).json()["id"]
        assert (await _findings(client, auth_headers, job_id))["console_check"] is None
        await store_console_check(
            "u-1",
            DriftResult(
                request_id="r",
                job_id=job_id,
                list_name="FOH",
                channels=16,
                items=[{"number": 3, "field": "name", "stagewire": "Snare", "console": "Ch 3"}],
                unchecked=[{"number": 4, "field": "phantom"}],
            ),
        )
        check = (await _findings(client, auth_headers, job_id))["console_check"]
        assert (
            check["list_name"],
            check["channels"],
            check["differences"],
            check["unchecked"],
        ) == (
            "FOH",
            16,
            1,
            1,
        )
        # a report without a job (an older Link) is not kept anywhere
        await store_console_check("u-1", DriftResult(request_id="r2"))


def test_a_hand_made_cable_patches_a_channel_but_a_derived_edge_does_not():
    """Review of #379: a mic wired straight into a channel in the patch drawer is a patch."""
    from types import SimpleNamespace

    from app.domains.readiness.service import _sound_findings

    def node(name, **attrs):
        return SimpleNamespace(
            id=uuid.uuid4(),
            kind="channel",
            name=name,
            legacy_ref=None,
            stockwire_product_id=None,
            attributes={"source_label": name, "channel_number": 1, **attrs},
        )

    cabled, derived = node("Kick"), node("Snare")

    def edge(dst, **attrs):
        return SimpleNamespace(src_device_id=uuid.uuid4(), dst_device_id=dst.id, signal="audio",
                               attributes=attrs)  # fmt: skip

    found = _sound_findings([cabled, derived], [edge(cabled), edge(derived, chain="c1")])
    assert [f.params["name"] for f in found] == ["Snare"]


def test_roof_warnings_name_their_point_by_id():
    from app.domains.rigging.headroom import trimmed_into_roof, warnings_for

    points = [
        {"id": "a", "name": "", "trim_height_cm": 900},
        {"id": "b", "name": "", "trim_height_cm": 900},
        {"id": "c", "name": "Truss", "trim_height_cm": 300},
    ]
    limits = {"a": 800.0, "b": 700.0, "c": 800.0}
    assert [p["id"] for p in trimmed_into_roof(points, limits)] == ["a", "b"]
    assert warnings_for(points, limits)[0].startswith("Rigging point: trimmed at 9.00 m")
