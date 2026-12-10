"""Every object's place in 3D (issue #269, phase 4e): elevation, vertical size, pitch and roll
columns on graph devices, the speakers' old tilt / mount height moved into them, and the acoustics
turning a speaker's dispersion with its roll."""

import math
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.domains.audio import acoustics
from app.domains.graph import placement
from app.main import app

BASE = "/api/v1"


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _job(client, h):
    res = await client.post(
        f"{BASE}/jobs",
        json={"title": "3D", "venue_width_cm": 1000, "venue_height_cm": 600},
        headers=h,
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


@pytest.mark.asyncio
async def test_placement_columns_round_trip_and_are_copied_from_the_venue(auth_headers):
    h = auth_headers
    async with _client() as client:
        vid = (await client.post(f"{BASE}/venues", json={"name": "Hall"}, headers=h)).json()["id"]
        res = await client.post(
            f"{BASE}/venues/{vid}/graph/devices",
            json={
                "domain": "audio",
                "kind": "speaker",
                "name": "Wedge",
                "canvas_x_cm": 100,
                "canvas_y_cm": 100,
                "canvas_elevation_cm": 0,
                "size_z_cm": 40,
                "canvas_pitch": -35,
                "canvas_roll": 90,
                "expected_revision": 1,
            },
            headers=h,
        )
        assert res.status_code == 201, res.text
        device = res.json()
        assert (device["canvas_elevation_cm"], device["size_z_cm"]) == (0, 40)
        assert (device["canvas_pitch"], device["canvas_roll"]) == (-35, 90)
        bad = await client.patch(
            f"{BASE}/venues/{vid}/graph/devices/{device['id']}",
            json={"canvas_roll": 200, "expected_revision": device["revision"]},
            headers=h,
        )
        assert bad.status_code == 422

        job = (await client.post(f"{BASE}/jobs", json={"title": "Show"}, headers=h)).json()
        await client.put(f"{BASE}/jobs/{job['id']}/venue", json={"venue_id": vid}, headers=h)
        graph = (await client.get(f"{BASE}/jobs/{job['id']}/graph", headers=h)).json()
        [cloned] = [d for d in graph["devices"] if d["name"] == "Wedge"]
        assert (cloned["canvas_pitch"], cloned["canvas_roll"], cloned["size_z_cm"]) == (-35, 90, 40)


@pytest.mark.asyncio
async def test_the_old_tilt_and_mount_height_move_into_the_columns(auth_headers):
    """The plot-element API keeps its shape: tilt_deg is the pitch, mount_height_cm the cabinet's
    centre (bottom + half its height), and both are stored in the columns."""
    h = auth_headers
    async with _client() as client:
        job_id = await _job(client, h)
        element = await client.post(
            f"{BASE}/jobs/{job_id}/plot-elements",
            json={
                "element_type": "speaker_main",
                "position_x": 300,
                "position_y": 0,
                "tilt_deg": 12,
                "mount_height_cm": 330,
            },
            headers=h,
        )
        assert element.status_code == 201, element.text
        assert element.json()["tilt_deg"] == 12 and element.json()["mount_height_cm"] == 330
        node = next(
            d
            for d in (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()["devices"]
            if d["kind"] == "plot_element"
        )
        # a 60 cm cabinet centred at 3.3 m has its bottom at 3.0 m
        assert node["canvas_pitch"] == 12 and node["canvas_elevation_cm"] == 300
        assert "tilt_deg" not in node["attributes"] and "mount_height_cm" not in node["attributes"]

        # an unset mount height (0) stays unset: the acoustic default applies and is flagged
        plain = await client.post(
            f"{BASE}/jobs/{job_id}/plot-elements",
            json={"element_type": "speaker_main", "position_x": 600, "position_y": 0},
            headers=h,
        )
        assert plain.json()["mount_height_cm"] == 0


def test_defaults_and_the_legacy_view():
    class Node:
        kind = "plot_element"
        attributes = {"element_type": "speaker_main"}
        canvas_elevation_cm = None
        size_z_cm = None
        canvas_pitch = 5.0

    node = Node()
    assert placement.size_z_of(node) == 60
    # the old default centre height of a main (2 m) as a bottom
    assert placement.default_elevation(node) == 170
    assert placement.legacy_view(node) == {"tilt_deg": 5.0, "mount_height_cm": 0.0}
    node.canvas_elevation_cm = 0.0
    assert placement.legacy_view(node)["mount_height_cm"] == 30


def test_a_speaker_on_its_side_swaps_its_coverage_angles():
    """A 90 x 40 degree cabinet: upright, a listener 30 degrees off to the side is inside the wide
    horizontal pattern; laid on its side (roll 90), the narrow angle is across, so it is quieter."""
    base = {
        "element_type": "speaker_main",
        "position_x": 0,
        "position_y": 0,
        "width_cm": 0,
        "height_cm": 0,
        "coverage_angle_h": 90,
        "coverage_angle_v": 40,
        "mount_height_cm": 170,
        "sensitivity_db": 98,
        "rated_power_w": 400,
        "rotation": 180,  # faces +y
    }
    upright = acoustics.emitter_for(base, 0, 0)
    side = acoustics.emitter_for({**base, "canvas_roll": 90}, 0, 0)
    x = 1000 * math.tan(math.radians(30))
    assert acoustics.level_db(side, x, 1000, 170) < acoustics.level_db(upright, x, 1000, 170) - 5
    # and straight up the same angle: the other way round
    z = 170 + 1000 * math.tan(math.radians(30))
    assert acoustics.level_db(side, 0, 1000, z) > acoustics.level_db(upright, 0, 1000, z) + 5
    # a full turn is upright again
    flipped = acoustics.emitter_for({**base, "canvas_roll": 180}, 0, 0)
    assert acoustics.level_db(flipped, x, 1000, 170) == pytest.approx(
        acoustics.level_db(upright, x, 1000, 170)
    )


@pytest.mark.asyncio
async def test_a_base_rig_written_with_the_old_attributes_is_lifted_too(auth_headers):
    h = auth_headers
    async with _client() as client:
        vid = (await client.post(f"{BASE}/venues", json={"name": "Old"}, headers=h)).json()["id"]
        put = await client.put(
            f"{BASE}/venues/{vid}/graph",
            json={
                "devices": [
                    {
                        "id": str(uuid.uuid4()),
                        "domain": "other",
                        "kind": "plot_element",
                        "name": "Main",
                        "attributes": {"element_type": "speaker_main", "tilt_deg": 8},
                        "canvas_x_cm": 0,
                        "canvas_y_cm": 0,
                        "ports": [],
                    }
                ],
                "edges": [],
            },
            headers=h,
        )
        assert put.status_code == 200, put.text
        [node] = (await client.get(f"{BASE}/venues/{vid}/graph", headers=h)).json()["devices"]
        assert node["canvas_pitch"] == 8 and "tilt_deg" not in node["attributes"]
