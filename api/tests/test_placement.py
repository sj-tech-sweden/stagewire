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
    # a performer is a person's height (the 3D view draws them as one), on the floor
    performer = Node()
    performer.attributes = {"element_type": "performer"}
    assert placement.size_z_of(performer) == 175
    assert placement.default_elevation(performer) == 0
    # so is a choir, drawn as rows of singers
    performer.attributes = {"element_type": "choir"}
    assert placement.size_z_of(performer) == 175
    # an item the 3D view has a model for is as high as the real thing, and the rest 50 cm
    performer.attributes = {"element_type": "grand_piano"}
    assert placement.size_z_of(performer) == 102
    performer.attributes = {"element_type": "custom"}
    assert placement.size_z_of(performer) == 50
    # the old default centre height of a main (2 m) as a bottom
    assert placement.default_elevation(node) == 170
    assert placement.legacy_view(node) == {
        "tilt_deg": 5.0,
        "mount_height_cm": 0.0,
        "height_cm": placement.DEFAULT_DEPTH_CM,
    }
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


@pytest.mark.asyncio
async def test_a_null_pitch_or_roll_is_refused_not_a_server_error(auth_headers):
    h = auth_headers
    async with _client() as client:
        job_id = await _job(client, h)
        res = await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices",
            json={"domain": "audio", "kind": "speaker", "name": "S", "canvas_x_cm": 0},
            headers=h,
        )
        assert res.status_code == 201, res.text
        device = res.json()
        for key in ("canvas_pitch", "canvas_roll"):
            bad = await client.patch(
                f"{BASE}/jobs/{job_id}/graph/devices/{device['id']}",
                json={key: None, "expected_revision": device["revision"]},
                headers=h,
            )
            assert bad.status_code == 422, bad.text
        # the nullable ones still go back to the type's default on null
        ok = await client.patch(
            f"{BASE}/jobs/{job_id}/graph/devices/{device['id']}",
            json={"canvas_elevation_cm": None, "expected_revision": device["revision"]},
            headers=h,
        )
        assert ok.status_code == 200, ok.text


def test_default_heights_match_the_acoustics():
    """An unset elevation must put a speaker where the level map computes it from."""

    class Node:
        canvas_elevation_cm = None
        size_z_cm = None

        def __init__(self, element_type):
            self.kind = "plot_element"
            self.attributes = {"element_type": element_type}

    assert placement.LEGACY_MOUNT_DEFAULT_CM == acoustics.DEFAULT_MOUNT_HEIGHT_CM
    assert placement.LEGACY_SUB_MOUNT_DEFAULT_CM == acoustics.DEFAULT_SUB_MOUNT_HEIGHT_CM
    for element_type, centre in (("speaker_main", 200), ("speaker_sub", 40)):
        node = Node(element_type)
        assert placement.default_elevation(node) + placement.size_z_of(node) / 2 == centre


def test_the_migration_converts_with_the_same_sizes():
    """The migration keeps a frozen copy of the size table; it must match the one it was written
    against, or a monitor's mount height would migrate with the fallback size."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[1] / "migrations/versions/zz_p1l2a3c4e5d6_placement_3d.py"
    spec = importlib.util.spec_from_file_location("placement_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # every size it converts with is the current one (later types, like screens, came after it)
    assert all(placement.DEFAULT_SIZE_Z_CM[k] == v for k, v in module.SIZE_Z.items())
    speakers_then = {*placement.SPEAKER_TYPES, "speaker_sub", "monitor", "riser", "person"}
    assert speakers_then <= set(module.SIZE_Z)
    assert module.FALLBACK == placement.FALLBACK_SIZE_Z_CM


@pytest.mark.asyncio
async def test_the_footprint_height_is_stored_as_depth_and_a_screens_as_its_picture(auth_headers):
    """``height_cm`` was the plan footprint's front-to-back size; it is ``depth_cm`` now, still
    accepted and reported under the old name. A projection screen's ``height_cm`` was its picture
    height (the plan draws it as a thin strip), so that becomes its own vertical size."""
    h = auth_headers
    async with _client() as client:
        job_id = await _job(client, h)
        url = f"{BASE}/jobs/{job_id}/plot-elements"
        old = await client.post(
            url, json={"element_type": "riser", "width_cm": 200, "height_cm": 100}, headers=h
        )
        assert old.status_code == 201, old.text
        assert old.json()["depth_cm"] == 100 and old.json()["height_cm"] == 100
        # both names: the new one is meant
        both = await client.post(
            url, json={"element_type": "riser", "depth_cm": 80, "height_cm": 999}, headers=h
        )
        assert both.json()["depth_cm"] == 80
        screen = await client.post(
            url,
            json={"element_type": "screen", "width_cm": 300, "depth_cm": 20, "height_cm": 169},
            headers=h,
        )
        assert screen.status_code == 201, screen.text
        # depth_cm sent too, so height_cm was dropped as the old name of it ...
        assert screen.json()["depth_cm"] == 20
        legacy_screen = await client.post(
            url, json={"element_type": "screen", "width_cm": 300, "height_cm": 169}, headers=h
        )
        # ... but alone, a screen's height_cm is its picture height
        body = legacy_screen.json()
        assert body["size_z_cm"] == 169 and body["height_cm"] == 169
        assert body["depth_cm"] == placement.DEFAULT_DEPTH_CM

        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()
        for node in graph["devices"]:
            assert "height_cm" not in node["attributes"]
        riser = next(d for d in graph["devices"] if d["attributes"].get("depth_cm") == 100)
        # an older client writing the graph attribute directly is moved as well
        patched = await client.patch(
            f"{BASE}/jobs/{job_id}/graph/devices/{riser['id']}",
            json={"attributes": {"height_cm": 120}, "expected_revision": riser["revision"]},
            headers=h,
        )
        assert patched.json()["attributes"]["depth_cm"] == 120
        assert "height_cm" not in patched.json()["attributes"]


def test_the_depth_migration_moves_the_old_height():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[1] / "migrations/versions/zz_d1e2p3t4h5c6_footprint_depth.py"
    spec = importlib.util.spec_from_file_location("depth_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module._is_screen("plot_element", {"element_type": "screen"})
    # video gear of kind screen is a plain box, not a projection screen element
    assert not module._is_screen("screen", {})
