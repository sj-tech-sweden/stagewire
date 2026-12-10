"""The planning acoustics: speaker level map and rectangular room modes.

The maths is pinned against textbook values (6 dB per doubling, +3 dB for two equal sources,
f = c/2L for the first axial mode, a corner being an antinode of every mode) so a later tweak of the
model cannot silently change what users are told.

The file is named so it sorts AFTER test_api.py: the endpoint tests create the admin user, and
test_api's first-user setup test needs a database that has none yet.
"""

import math
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.domains.audio import acoustics
from app.domains.audio.acoustics import (
    Emitter,
    emitter_for,
    level_db,
    level_grid,
    mode_pressure_at,
    room_modes,
    sub_coupling,
    sum_levels,
)
from app.main import app

BASE = "/api/v1"


def _speaker(**overrides):
    element = {
        "id": "s1",
        "element_type": "speaker_main",
        "position_x": 0,
        "position_y": 0,
        "width_cm": 0,
        "height_cm": 0,
        "rotation": 0,
        "coverage_angle_h": 90,
        "coverage_angle_v": 60,
        "mount_height_cm": 170,
        "sensitivity_db": 100,
        "rated_power_w": 100,
    }
    element.update(overrides)
    return element


def test_only_speakers_become_emitters():
    assert emitter_for({"element_type": "stage_box"}, 0, 0) is None
    assert emitter_for(_speaker(), 0, 0) is not None


def test_side_fill_and_column_speakers_are_emitters_and_other_gear_is_not():
    # the gear dropdown adds side fills and columns: they count in the level map, and are not subs
    for kind in ("speaker_side", "speaker_column"):
        emitter = emitter_for(_speaker(element_type=kind), 0, 0)
        assert emitter is not None, kind
        assert not emitter.is_sub, kind
    # none of the new mic, stage I/O or rack kinds is mistaken for a speaker
    for kind in ("mic_condenser", "stagebox", "stagebox_digital", "amp_rack", "iem_transmitter"):
        assert emitter_for(_speaker(element_type=kind), 0, 0) is None, kind


def test_every_kind_of_microphone_and_speaker_is_known_to_cable_routing():
    from app.domains.reports.cable_routing import MIC_TYPES, SPEAKER_TYPES

    assert {"mic_condenser", "mic_lavalier", "mic_boundary", "mic_clip"} <= MIC_TYPES
    assert {"speaker_side", "speaker_column"} <= SPEAKER_TYPES


def test_level_at_one_metre_is_sensitivity_plus_power_gain():
    # 100 dB / 1 W / 1 m driven with 100 W: +20 dB. Listener 1 m in front, at the speaker's height.
    e = emitter_for(_speaker(rotation=0), 100, 100)  # faces -y (up)
    assert e.level_1m_db == pytest.approx(120.0)
    assert level_db(e, e.x, e.y - 100, 170) == pytest.approx(120.0)


def test_level_drops_six_db_per_doubling_of_distance():
    e = emitter_for(_speaker(), 100, 1000)
    near = level_db(e, e.x, e.y - 400, 170)
    far = level_db(e, e.x, e.y - 800, 170)
    assert near - far == pytest.approx(6.02, abs=0.01)


def test_off_axis_loss_is_six_db_at_the_rated_half_angle():
    e = emitter_for(_speaker(coverage_angle_h=90), 100, 1000)  # half angle 45 degrees
    on_axis = level_db(e, e.x, e.y - 500, 170)
    # a point 45 degrees to the right at the same distance (500 cm)
    r = 500
    off = level_db(
        e, e.x + r * math.sin(math.radians(45)), e.y - r * math.cos(math.radians(45)), 170
    )
    assert on_axis - off == pytest.approx(6.0, abs=0.05)
    # and far outside the pattern the loss is capped, not unbounded
    behind = level_db(e, e.x, e.y + 500, 170)
    assert on_axis - behind <= acoustics.MAX_ATTENUATION_DB + 1e-6 + 0.0


def test_tilt_aims_the_speaker_down_at_the_audience():
    flat = emitter_for(_speaker(mount_height_cm=400, tilt_deg=0, coverage_angle_v=30), 0, 1000)
    tilted = emitter_for(_speaker(mount_height_cm=400, tilt_deg=25, coverage_angle_v=30), 0, 1000)
    ahead = (flat.x, flat.y - 1000, 170)
    # the listener sits ~13 degrees below the speaker: a downtilt moves that spot onto the axis
    assert level_db(tilted, *ahead) > level_db(flat, *ahead)


def test_a_sub_is_omnidirectional_by_default_and_keeps_its_level_off_axis():
    sub = emitter_for({"element_type": "speaker_sub", "position_x": 0, "position_y": 0}, 0, 0)
    # a sub with nothing filled in is not "assumed" for its angle (omni is just what a sub is) ...
    assert sub.half_h_rad == pytest.approx(math.pi) and sub.half_v_rad == pytest.approx(math.pi)
    # ... and the level only follows the distance, in front, behind and above
    ahead = level_db(sub, sub.x, sub.y - 400, 170)
    behind = level_db(sub, sub.x, sub.y + 400, 170)
    assert ahead == pytest.approx(behind)
    # a main is directional: behind it is far quieter
    main = emitter_for(_speaker(), 0, 0)
    assert (
        level_db(main, main.x, main.y - 400, 170) - level_db(main, main.x, main.y + 400, 170) > 20
    )


def test_absurd_or_unreadable_inputs_are_clamped_not_fatal():
    wild = emitter_for(
        _speaker(
            tilt_deg=500,
            sensitivity_db=9999,
            rated_power_w=1e12,
            mount_height_cm=1e9,
            coverage_angle_h=9999,
            coverage_angle_v="wide",
        ),
        0,
        0,
    )
    assert wild.tilt_rad == pytest.approx(math.pi / 2)
    assert wild.level_1m_db <= acoustics.MAX_SENSITIVITY_DB + 10 * math.log10(
        acoustics.MAX_RATED_POWER_W
    )
    assert wild.z == acoustics.MAX_MOUNT_HEIGHT_CM
    assert math.isfinite(level_db(wild, 100, 100, 170))
    nan = emitter_for(_speaker(tilt_deg=float("nan"), sensitivity_db="loud"), 0, 0)
    assert nan.tilt_rad == 0 and nan.assumed  # unreadable sensitivity falls back to the default


def test_level_color_bands_match_the_screen_legend():
    # the PDF paints with this; web/src/utils/acoustics.js levelColor() must give the same colours
    assert acoustics.level_color(None, 95)[3] == 0
    assert acoustics.level_color(80, 95) == (229, 57, 53, 110)  # 12 dB or more short
    assert acoustics.level_color(86, 95) == (251, 140, 0, 105)  # 6 to 12 dB short
    assert acoustics.level_color(92, 95) == (253, 216, 53, 100)  # up to 6 dB short
    assert acoustics.level_color(95, 95) == (124, 179, 66, 100)  # at the target
    assert acoustics.level_color(101, 95) == (46, 125, 50, 110)  # 6 dB or more above


def test_two_equal_sources_add_three_db():
    assert sum_levels([90, 90]) == pytest.approx(93.01, abs=0.01)
    assert sum_levels([]) is None


def test_missing_inputs_use_defaults_and_are_flagged_assumed():
    bare = emitter_for({"element_type": "speaker_main", "position_x": 0, "position_y": 0}, 0, 0)
    assert bare.assumed
    assert bare.level_1m_db == pytest.approx(
        acoustics.DEFAULT_SENSITIVITY_DB + 10 * math.log10(acoustics.DEFAULT_RATED_POWER_W)
    )
    assert bare.z == acoustics.DEFAULT_MOUNT_HEIGHT_CM
    sub = emitter_for({"element_type": "speaker_sub"}, 0, 0)
    assert sub.is_sub and sub.z == acoustics.DEFAULT_SUB_MOUNT_HEIGHT_CM
    # nothing missing -> not assumed (the vertical angle falls back silently)
    assert not emitter_for(_speaker(coverage_angle_v=0), 0, 0).assumed


def test_level_grid_statistics_and_audience_polygon():
    # rotation 180 faces +y, down the venue (rotation 0 faces the back of the stage)
    e = emitter_for(_speaker(position_x=500, position_y=0, rotation=180), 0, 0)
    whole = level_grid(1000, 1000, [e], 100, min_spl_db=110)
    assert whole["cols"] == 10 and whole["rows"] == 10
    assert whole["speaker_count"] == 1 and whole["assumed_count"] == 0
    assert whole["max_db"] >= whole["avg_db"] >= whole["min_db"]
    assert 0 < whole["covered_pct"] < 100
    assert not whole["audience_only"]
    # the loudest cell is in front of the speaker, in the columns either side of its x
    loudest = max(max(v for v in row if v is not None) for row in whole["levels"])
    assert loudest in whole["levels"][0][4:6] + whole["levels"][1][4:6] + whole["levels"][2][4:6]

    # an audience polygon over the far (quiet) half only: lower average, fewer cells reach 100 dB
    far = [[0, 500], [1000, 500], [1000, 1000], [0, 1000]]
    audience = level_grid(1000, 1000, [e], 100, min_spl_db=110, audience_polygon=far)
    assert audience["audience_only"] and audience["avg_db"] < whole["avg_db"]
    assert audience["covered_pct"] < whole["covered_pct"]


def test_level_grid_without_speakers_or_venue():
    none = level_grid(500, 500, [], 100)
    assert none["avg_db"] is None and none["covered_pct"] == 0
    assert all(v is None for row in none["levels"] for v in row)
    assert level_grid(0, 0, [], 100)["levels"] == []


def test_room_modes_first_axial_is_half_wavelength():
    # 10 m x 6 m x 3 m: the lowest mode is the length axial, f = c / 2L = 17.15 Hz
    modes, covered = room_modes(1000, 600, 300, max_hz=200)
    assert covered == 200
    first = modes[0]
    assert first["index"] == [1, 0, 0] and first["kind"] == "axial"
    assert first["hz"] == pytest.approx(343 / 20, abs=0.06)  # rounded to 0.1 Hz
    assert [m["hz"] for m in modes] == sorted(m["hz"] for m in modes)
    assert {m["kind"] for m in modes} == {"axial", "tangential", "oblique"}
    # the 2,0,0 axial is exactly twice the 1,0,0
    second_harmonic = next(m for m in modes if m["index"] == [2, 0, 0])
    assert second_harmonic["hz"] == pytest.approx(343 / 10, abs=0.06)
    # a mode with a non-zero index in two directions is tangential, in all three oblique
    assert next(m for m in modes if m["index"] == [1, 1, 0])["kind"] == "tangential"
    assert next(m for m in modes if m["index"] == [1, 1, 1])["kind"] == "oblique"


def test_room_modes_respect_the_limits():
    assert all(m["hz"] <= 80 for m in room_modes(1000, 600, 300, max_hz=80)[0])
    assert room_modes(0, 600, 300)[0] == [] and room_modes(1000, 600, 0)[0] == []


def test_a_huge_room_is_cut_at_a_frequency_that_is_reported_not_silently():
    # 100 x 100 x 30 m would have ~1.7 million modes below 500 Hz. The search stops where the budget
    # is used up and says where, and the list is complete up to that frequency.
    modes, covered = room_modes(10000, 10000, 3000, max_hz=500)
    assert (
        covered < 100 and len(modes) < 1.5 * acoustics.MAX_MODES_COMPUTED
    )  # an estimate, not exact
    assert modes and modes[-1]["hz"] <= covered + 0.05
    # complete below the cut: the first axial of each dimension is there
    firsts = {tuple(m["index"]) for m in modes}
    assert {(1, 0, 0), (0, 1, 0), (0, 0, 1)} <= firsts
    # a normal room is not cut
    assert room_modes(1000, 600, 300, max_hz=300)[1] == 300


def test_mode_count_estimate_matches_the_real_count():
    modes, _ = room_modes(2000, 1200, 600, max_hz=250)
    estimate = acoustics.mode_count_estimate(2000, 1200, 600, 250)
    assert estimate * 0.8 < len(modes) < estimate * 1.5


def test_a_cube_has_coincident_modes_flagged_as_clustered():
    cube, _ = room_modes(500, 500, 500, max_hz=100)
    # 1,0,0 / 0,1,0 / 0,0,1 have the same frequency: they reinforce each other
    lowest = [m for m in cube if m["index"] in ([1, 0, 0], [0, 1, 0], [0, 0, 1])]
    assert len(lowest) == 3 and all(m["clustered"] for m in lowest)


def test_mode_pressure_corner_is_antinode_and_midplane_is_node():
    dims = (1000, 600, 300)
    for index in ([1, 0, 0], [1, 1, 0], [2, 1, 1]):
        assert mode_pressure_at(tuple(index), 0, 0, 0, *dims) == pytest.approx(1.0)
    # the 1,0,0 mode has its nodal plane halfway along the length
    assert mode_pressure_at((1, 0, 0), 500, 123, 77, *dims) == pytest.approx(0, abs=1e-9)


def test_sub_in_a_corner_excites_more_modes_than_one_on_a_node():
    dims = (1000, 600, 300)
    modes, _ = room_modes(*dims, max_hz=120)
    corner = emitter_for(_speaker(element_type="speaker_sub", position_x=0, position_y=0), 0, 0)
    corner = Emitter(**{**corner.__dict__, "x": 0.0, "y": 0.0, "z": 0.0})
    centre = Emitter(**{**corner.__dict__, "x": 500.0, "y": 300.0, "z": 150.0})
    in_corner = sub_coupling(corner, modes, *dims)
    in_centre = sub_coupling(centre, modes, *dims)
    assert in_corner["score"] == pytest.approx(1.0) and in_corner["weak"] == []
    assert in_centre["score"] < in_corner["score"] and in_centre["weak"]


async def _job(client, headers, **fields):
    body = {
        "title": "Acoustics",
        "venue_width_cm": 1000,
        "venue_height_cm": 600,
        "stage_width_cm": 600,
        "stage_height_cm": 300,
        **fields,
    }
    res = await client.post(f"{BASE}/jobs", json=body, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def test_coverage_level_endpoint_maps_placed_speakers(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _job(client, auth_headers)
        url = f"{BASE}/jobs/{job_id}/coverage-level?cell_cm=100"
        empty = (await client.get(url, headers=auth_headers)).json()
        assert empty["speaker_count"] == 0 and empty["avg_db"] is None

        speaker = await client.post(
            f"{BASE}/jobs/{job_id}/plot-elements",
            json={
                "element_type": "speaker_main",
                "position_x": 300,
                "position_y": 0,
                "rotation": 180,  # faces down the venue
                "coverage_angle_h": 90,
                "coverage_angle_v": 50,
                "mount_height_cm": 250,
                "tilt_deg": 10,
                "sensitivity_db": 98,
                "rated_power_w": 400,
            },
            headers=auth_headers,
        )
        assert speaker.status_code == 201, speaker.text
        # the new fields round-trip on the element
        assert speaker.json()["mount_height_cm"] == 250 and speaker.json()["tilt_deg"] == 10

        body = (await client.get(url, headers=auth_headers)).json()
        assert body["speaker_count"] == 1 and body["assumed_count"] == 0
        assert body["cols"] == 10 and body["rows"] == 6
        assert body["max_db"] > body["min_db"] and 0 < body["covered_pct"] <= 100

        # a higher target SPL covers less
        harder = (await client.get(url + "&min_spl_db=130", headers=auth_headers)).json()
        assert harder["covered_pct"] < body["covered_pct"]

        assert (
            await client.get(
                f"{BASE}/jobs/00000000-0000-0000-0000-000000000000/coverage-level",
                headers=auth_headers,
            )
        ).status_code == 404


async def test_a_stray_attribute_value_does_not_break_the_plot_or_the_level_map(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _job(client, auth_headers)
        element = await client.post(
            f"{BASE}/jobs/{job_id}/plot-elements",
            json={"element_type": "speaker_main", "position_x": 300, "position_y": 0},
            headers=auth_headers,
        )
        assert element.status_code == 201, element.text
        # the write API refuses an out-of-range value ...
        too_steep = await client.patch(
            f"{BASE}/jobs/{job_id}/plot-elements/{element.json()['id']}",
            json={"tilt_deg": 120},
            headers=auth_headers,
        )
        assert too_steep.status_code == 422
        # ... but the inspector writes graph attributes directly, so one can still get in
        graph = f"{BASE}/jobs/{job_id}/graph"
        node = next(
            d
            for d in (await client.get(graph, headers=auth_headers)).json()["devices"]
            if d["kind"] == "plot_element"
        )
        patched = await client.patch(
            f"{graph}/devices/{node['id']}",
            json={
                "attributes": {"tilt_deg": 120, "sensitivity_db": 500, "mount_height_cm": -50},
                "expected_revision": node["revision"],
            },
            headers=auth_headers,
        )
        assert patched.status_code == 200, patched.text
        # reading the plot and computing the level map must still work
        listed = await client.get(f"{BASE}/jobs/{job_id}/plot-elements", headers=auth_headers)
        # the tilt moves into the pitch column on write (graph/placement.py), clamped on the way
        assert listed.status_code == 200 and listed.json()[0]["tilt_deg"] == 90
        level = await client.get(f"{BASE}/jobs/{job_id}/coverage-level", headers=auth_headers)
        assert level.status_code == 200 and level.json()["speaker_count"] == 1


async def test_a_huge_room_reports_where_the_mode_list_stops(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _job(
            client,
            auth_headers,
            venue_width_cm=10000,
            venue_height_cm=10000,
            venue_ceiling_height_cm=3000,
        )
        body = (
            await client.get(f"{BASE}/jobs/{job_id}/room-modes?max_hz=300", headers=auth_headers)
        ).json()
        assert body["truncated"] is True and 0 < body["covered_hz"] < 300
        assert len(body["modes"]) <= 400 and body["modes"][-1]["hz"] <= body["covered_hz"] + 0.05
        small = await _job(client, auth_headers, venue_ceiling_height_cm=300)
        ok = (
            await client.get(f"{BASE}/jobs/{small}/room-modes?max_hz=100", headers=auth_headers)
        ).json()
        assert ok["truncated"] is False and ok["covered_hz"] == 100


async def test_room_modes_need_a_ceiling_then_list_modes_and_sub_coupling(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job_id = await _job(client, auth_headers)
        url = f"{BASE}/jobs/{job_id}/room-modes"

        missing = (await client.get(url, headers=auth_headers)).json()
        assert missing["modes"] == [] and missing["room"]["missing"] == ["ceiling_height"]
        assert (
            await client.get(f"{url}/pressure?mode=1,0,0", headers=auth_headers)
        ).status_code == 422

        patched = await client.patch(
            f"{BASE}/jobs/{job_id}", json={"venue_ceiling_height_cm": 300}, headers=auth_headers
        )
        assert patched.status_code == 200 and patched.json()["venue_ceiling_height_cm"] == 300
        await client.post(
            f"{BASE}/jobs/{job_id}/plot-elements",
            json={"element_type": "speaker_sub", "position_x": 0, "position_y": 0},
            headers=auth_headers,
        )

        body = (await client.get(url + "?max_hz=100", headers=auth_headers)).json()
        assert body["room"] == {
            "length_cm": 1000,
            "width_cm": 600,
            "height_cm": 300,
            "floor_cm": 0.0,
            # nothing drawn and a rectangular footprint: still the exact box formula
            "solver": "box",
            "rectangular": True,
            "missing": [],
        }
        assert body["status"] == "ready"
        assert body["modes"][0]["id"] == ",".join(str(n) for n in body["modes"][0]["index"])
        assert body["modes"][0]["index"] == [1, 0, 0]
        assert all(m["hz"] <= 100 for m in body["modes"])
        assert len(body["subs"]) == 1 and body["subs"][0]["score"] is not None

        pressure = (
            await client.get(f"{url}/pressure?mode=1,0,0&cell_cm=100", headers=auth_headers)
        ).json()
        assert pressure["cols"] == 10 and pressure["rows"] == 6
        # x = 50 cm is next to the antinode wall, x = 450 / 550 straddles the nodal plane
        assert pressure["pressure"][0][0] > 0.9 and pressure["pressure"][0][4] < 0.2

        assert (
            await client.get(f"{url}/pressure?mode=0,0,0", headers=auth_headers)
        ).status_code == 422
        assert (await client.get(f"{url}/pressure?mode=x", headers=auth_headers)).status_code == 422


async def test_ceiling_height_follows_the_venue_onto_the_job(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        venue = await client.post(
            f"{BASE}/venues",
            json={
                "name": "Hall",
                "venue_width_cm": 1500,
                "venue_height_cm": 900,
                "ceiling_height_cm": 650,
            },
            headers=auth_headers,
        )
        assert venue.status_code == 201, venue.text
        assert venue.json()["ceiling_height_cm"] == 650
        job_id = await _job(client, auth_headers, venue_width_cm=0, venue_height_cm=0)
        assigned = await client.put(
            f"{BASE}/jobs/{job_id}/venue",
            json={"venue_id": venue.json()["id"]},
            headers=auth_headers,
        )
        assert assigned.status_code == 200, assigned.text
        assert assigned.json()["venue_ceiling_height_cm"] == 650
        modes = (await client.get(f"{BASE}/jobs/{job_id}/room-modes", headers=auth_headers)).json()
        assert modes["room"]["height_cm"] == 650 and modes["modes"]
        # a negative height is refused
        bad = await client.patch(
            f"{BASE}/venues/{venue.json()['id']}",
            json={"ceiling_height_cm": -1},
            headers=auth_headers,
        )
        assert bad.status_code == 422


# ---- venue base rig and the stored target level -------------------------------------------------


def _rig_speaker(**attributes):
    """A base-rig plot element as the graph PUT takes it (same node shape the job plot uses)."""
    return {
        "id": str(uuid.uuid4()),
        "domain": "other",
        "kind": "plot_element",
        "name": "Main",
        "attributes": {
            "element_type": "speaker_main",
            "label": "Main",
            "coverage_angle_h": 90,
            "sensitivity_db": 98,
            "rated_power_w": 400,
            **attributes,
        },
        "canvas_x_cm": 300,
        "canvas_y_cm": 0,
        "canvas_rotation": 180,  # faces down the venue
        "ports": [],
    }


async def _venue_with_speaker(client, headers, **fields):
    venue = await client.post(
        f"{BASE}/venues",
        json={
            "name": "Hall",
            "venue_width_cm": 1000,
            "venue_height_cm": 600,
            "ceiling_height_cm": 500,
            **fields,
        },
        headers=headers,
    )
    assert venue.status_code == 201, venue.text
    venue_id = venue.json()["id"]
    put = await client.put(
        f"{BASE}/venues/{venue_id}/graph",
        json={"devices": [_rig_speaker()], "edges": []},
        headers=headers,
    )
    assert put.status_code == 200, put.text
    return venue_id


async def test_venue_endpoints_use_the_base_rig_speakers_and_the_stored_target(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        venue_id = await _venue_with_speaker(client, auth_headers)
        url = f"{BASE}/venues/{venue_id}/coverage-level?cell_cm=100"
        body = (await client.get(url, headers=auth_headers)).json()
        assert body["speaker_count"] == 1 and body["max_db"] > body["min_db"]
        # no query values: the venue's stored defaults (1.7 m, 95 dB) are what is used
        assert body["ear_cm"] == 170 and body["min_spl_db"] == 95

        # the target level and listening height are venue settings, used without being passed
        patched = await client.patch(
            f"{BASE}/venues/{venue_id}",
            json={"target_spl_db": 120, "listening_height_cm": 110},
            headers=auth_headers,
        )
        assert patched.status_code == 200, patched.text
        stored = (await client.get(url, headers=auth_headers)).json()
        assert stored["min_spl_db"] == 120 and stored["ear_cm"] == 110
        assert stored["covered_pct"] < body["covered_pct"]
        # a query value still overrides it for a one-off
        override = (await client.get(url + "&min_spl_db=60", headers=auth_headers)).json()
        assert override["min_spl_db"] == 60 and override["covered_pct"] >= body["covered_pct"]

        modes = await client.get(f"{BASE}/venues/{venue_id}/room-modes", headers=auth_headers)
        assert modes.json()["room"]["height_cm"] == 500 and modes.json()["modes"]
        pressure = await client.get(
            f"{BASE}/venues/{venue_id}/room-modes/pressure?mode=1,0,0&cell_cm=100",
            headers=auth_headers,
        )
        assert pressure.status_code == 200 and pressure.json()["pressure"]

        missing = "00000000-0000-0000-0000-000000000000"
        for path in ("coverage-level", "room-modes", "room-modes/pressure?mode=1,0,0"):
            res = await client.get(f"{BASE}/venues/{missing}/{path}", headers=auth_headers)
            assert res.status_code == 404, path

        for bad in ({"target_spl_db": 200}, {"listening_height_cm": -5}):
            res = await client.patch(f"{BASE}/venues/{venue_id}", json=bad, headers=auth_headers)
            assert res.status_code == 422


async def test_target_level_and_listening_height_follow_the_venue_onto_the_job(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        venue_id = await _venue_with_speaker(
            client, auth_headers, target_spl_db=102, listening_height_cm=120
        )
        job_id = await _job(client, auth_headers)
        default = (await client.get(f"{BASE}/jobs/{job_id}", headers=auth_headers)).json()
        assert default["target_spl_db"] == 95 and default["listening_height_cm"] == 170
        assigned = await client.put(
            f"{BASE}/jobs/{job_id}/venue", json={"venue_id": venue_id}, headers=auth_headers
        )
        assert assigned.status_code == 200, assigned.text
        assert assigned.json()["target_spl_db"] == 102
        assert assigned.json()["listening_height_cm"] == 120
        # and the job's own setting is what its level map uses, until the request overrides it
        patched = await client.patch(
            f"{BASE}/jobs/{job_id}", json={"target_spl_db": 88}, headers=auth_headers
        )
        assert patched.status_code == 200 and patched.json()["target_spl_db"] == 88
        level = await client.get(f"{BASE}/jobs/{job_id}/coverage-level", headers=auth_headers)
        assert level.json()["min_spl_db"] == 88 and level.json()["ear_cm"] == 120
