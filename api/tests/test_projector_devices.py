from httpx import ASGITransport, AsyncClient

from app.main import app

BASE = "/api/v1"


async def test_a_projector_keeps_its_throw_ratio_range_and_can_clear_it(auth_headers):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        job_id = (
            await client.post(f"{BASE}/jobs", json={"title": "Projectors"}, headers=auth_headers)
        ).json()["id"]
        projector = (
            await client.post(
                f"{BASE}/jobs/{job_id}/devices",
                json={
                    "name": "Proj 1",
                    "device_type": "projector",
                    "throw_ratio_min": 1.2,
                    "throw_ratio_max": 2.4,
                    "image_aspect_ratio": 1.6,
                },
                headers=auth_headers,
            )
        ).json()
        assert (projector["throw_ratio_min"], projector["throw_ratio_max"]) == (1.2, 2.4)
        assert projector["image_aspect_ratio"] == 1.6

        updated = await client.patch(
            f"{BASE}/jobs/{job_id}/devices/{projector['id']}",
            json={"throw_ratio_min": None, "throw_ratio_max": None},
            headers=auth_headers,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["throw_ratio_min"] is None
        assert updated.json()["throw_ratio_max"] is None

        bad = await client.patch(
            f"{BASE}/jobs/{job_id}/devices/{projector['id']}",
            json={"throw_ratio_min": 0},
            headers=auth_headers,
        )
        assert bad.status_code == 422


async def test_a_projector_keeps_its_lens_shift_and_keystone_ranges(auth_headers):
    """What the lens can do is stored on the device (the 3D view checks a throw against it); the
    graph node carries the same values as attributes, and they can be cleared."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        job_id = (
            await client.post(f"{BASE}/jobs", json={"title": "Shift"}, headers=auth_headers)
        ).json()["id"]
        ranges = {
            "lens_shift_v_max_pct": 60,
            "lens_shift_h_max_pct": 25,
            "keystone_v_max_deg": 30,
            "keystone_h_max_deg": 0,
        }
        projector = (
            await client.post(
                f"{BASE}/jobs/{job_id}/devices",
                json={"name": "Proj", "device_type": "projector", "throw_ratio_min": 1.4, **ranges},
                headers=auth_headers,
            )
        ).json()
        assert {k: projector[k] for k in ranges} == ranges
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=auth_headers)).json()
        node = next(d for d in graph["devices"] if d["name"] == "Proj")
        assert {k: node["attributes"][k] for k in ranges} == ranges

        cleared = await client.patch(
            f"{BASE}/jobs/{job_id}/devices/{projector['id']}",
            json={"lens_shift_v_max_pct": None},
            headers=auth_headers,
        )
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["lens_shift_v_max_pct"] is None
        assert cleared.json()["lens_shift_h_max_pct"] == 25

        for bad in ({"keystone_v_max_deg": 90}, {"lens_shift_h_max_pct": -1}):
            res = await client.patch(
                f"{BASE}/jobs/{job_id}/devices/{projector['id']}", json=bad, headers=auth_headers
            )
            assert res.status_code == 422, bad
