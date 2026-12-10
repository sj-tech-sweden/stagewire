"""Acoustics over roofs and floors (issue #269, phase 3): the level map per level with reflections
(``audio/acoustic_field.py``), speakers on their floor, and room modes of a room that is not a box
(``audio/mode_solver.py`` solved in the background through ``audio/mode_cache.py``)."""

import math
import uuid

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient

from app.domains.audio import acoustic_field, acoustics, mode_cache, mode_solver
from app.domains.audio import surfaces as sf
from app.main import app

BASE = "/api/v1"


def rect(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def surface(id_, kind, polygon, heights, material="concrete", **extra):
    if not isinstance(heights, list):
        heights = [heights] * len(polygon)
    return sf.Surface(
        id=id_, kind=kind, polygon=polygon, heights_cm=heights, material=material, **extra
    )


def emitter(**fields):
    base = {
        "element_type": "speaker_main",
        "position_x": 0,
        "position_y": 0,
        "coverage_angle_h": 90,
        "coverage_angle_v": 60,
        "mount_height_cm": 300,
        "tilt_deg": 10,
        "sensitivity_db": 98,
        "rated_power_w": 400,
        "rotation": 135,
    }
    return acoustics.emitter_for({**base, **fields}, 0, 0)


# --- the level map --------------------------------------------------------------------------------


def test_the_grid_formula_is_the_reference_formula():
    """The vectorised level is ``acoustics.level_db`` term for term, which stays the reference."""
    e = emitter()
    rng = np.random.default_rng(1)
    x, y, z = rng.uniform(-500, 2000, 200), rng.uniform(-500, 2000, 200), rng.uniform(0, 600, 200)
    grid = acoustic_field._levels(e, x, y, z)
    reference = [acoustics.level_db(e, *p) for p in zip(x, y, z, strict=True)]
    assert grid == pytest.approx(reference, abs=1e-9)


def test_a_listener_stands_on_the_level_the_map_is_drawn_for():
    ground = surface("ground", "floor", rect(0, 0, 2000, 2000), 0)
    deck = surface("deck", "floor", rect(500, 0, 1000, 500), 100, solid_below=True)
    balcony = surface("balcony", "floor", rect(0, 1500, 2000, 500), 400)
    floors = [ground, deck, balcony]
    x = np.array([1000.0, 1000.0, 1000.0, 2500.0])
    y = np.array([1000.0, 200.0, 1800.0, 1000.0])
    # auto: the lowest floor one can stand on (the deck on stage, the ground under the balcony)
    assert acoustic_field.floor_field(floors, x, y).tolist()[:3] == [0, 100, 0]
    assert math.isnan(acoustic_field.floor_field(floors, x, y)[3])  # off every floor
    # the ground under the deck is shut in; the balcony is only where it is
    on_ground = acoustic_field.floor_field(floors, x, y, "ground")
    assert on_ground[0] == 0 and math.isnan(on_ground[1]) and on_ground[2] == 0
    on_balcony = acoustic_field.floor_field(floors, x, y, "balcony")
    assert math.isnan(on_balcony[0]) and on_balcony[2] == 400


def test_a_reflection_adds_level_by_the_surface_absorption():
    speaker = emitter(position_x=500, position_y=500, rotation=180, tilt_deg=0)
    x, y, z = np.array([500.0]), np.array([1500.0]), np.array([170.0])
    direct = acoustic_field._levels(speaker, x, y, z)[0]
    hard = surface("ground", "floor", rect(0, 0, 2000, 2000), 0, material="concrete")
    soft = surface("ground", "floor", rect(0, 0, 2000, 2000), 0, material="custom", absorption=1)
    bounce = acoustic_field.reflected_levels(speaker, hard, x, y, z)[0]
    # the image is 300 cm under the floor: a longer path, and 2 % lost in the concrete
    assert -12 < bounce - direct < 0
    image = acoustic_field.image_of(speaker, hard)
    assert (image.x, image.y, image.z) == pytest.approx((speaker.x, speaker.y, -300))
    assert image.tilt_rad == pytest.approx(-speaker.tilt_rad)
    assert image.level_1m_db == pytest.approx(speaker.level_1m_db + 10 * math.log10(0.98))
    # an absorption of 1 reflects nothing
    assert acoustic_field.reflected_levels(speaker, soft, x, y, z)[0] == -math.inf
    # a reflection point outside the surface's outline is no reflection
    small = surface("rug", "floor", rect(0, 0, 100, 100), 0)
    assert acoustic_field.reflected_levels(speaker, small, x, y, z)[0] == -math.inf
    # a listener on the other side of the surface hears no reflection off it
    above = surface("roof", "roof", rect(0, 0, 2000, 2000), 400)
    assert acoustic_field.reflected_levels(speaker, above, x, y, np.array([170.0]))[0] > -math.inf
    assert acoustic_field.reflected_levels(speaker, above, x, y, np.array([450.0]))[0] == -math.inf


def test_a_sloped_surface_mirrors_the_aim_too():
    speaker = emitter(position_x=0, position_y=0, rotation=90, tilt_deg=0)  # faces +x
    # a 45 degree plane z = x + 1000 (above the speaker): mirroring a +x aim turns it straight up
    slope = surface("s", "roof", rect(-1000, -1000, 3000, 3000), [0, 3000, 3000, 0])
    image = acoustic_field.image_of(speaker, slope)
    assert image.tilt_rad == pytest.approx(-math.pi / 2, abs=1e-6)


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _speaker(canvas_y_cm=0, **attributes):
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
        "canvas_y_cm": canvas_y_cm,
        "canvas_rotation": 180,
        "ports": [],
    }


async def _venue(client, headers, devices=None, **fields):
    venue = await client.post(
        f"{BASE}/venues",
        json={
            "name": "Hall",
            "venue_width_cm": 1000,
            "venue_height_cm": 600,
            "ceiling_height_cm": 500,
            "stage_x_cm": 0,
            "stage_y_cm": 0,
            **fields,
        },
        headers=headers,
    )
    assert venue.status_code == 201, venue.text
    venue_id = venue.json()["id"]
    put = await client.put(
        f"{BASE}/venues/{venue_id}/graph",
        json={"devices": devices if devices is not None else [_speaker()], "edges": []},
        headers=headers,
    )
    assert put.status_code == 200, put.text
    return venue_id


@pytest.mark.asyncio
async def test_the_level_map_is_per_level_and_can_add_reflections(auth_headers):
    h = auth_headers
    async with _client() as client:
        vid = await _venue(
            client,
            h,
            stage_width_cm=1000,
            stage_height_cm=200,
            stage_deck_height_cm=100,
        )
        url = f"{BASE}/venues/{vid}/coverage-level?cell_cm=100"
        auto = (await client.get(url, headers=h)).json()
        assert auto["level"] is None and auto["reflections"] is False
        deck = (await client.get(url + "&level=deck", headers=h)).json()
        # rows 0-1 are the deck; the rest of the venue is not on it
        assert all(v is not None for v in deck["levels"][0])
        assert all(v is None for row in deck["levels"][2:] for v in row)
        ground = (await client.get(url + "&level=ground", headers=h)).json()
        assert all(v is None for v in ground["levels"][0])  # shut in under the deck
        assert all(v is not None for v in ground["levels"][-1])
        bad = await client.get(url + "&level=nope", headers=h)
        assert bad.status_code == 422

        reflected = (await client.get(url + "&reflections=true", headers=h)).json()
        assert reflected["reflections"] is True
        louder = [
            r - a
            for row_r, row_a in zip(reflected["levels"], auto["levels"], strict=True)
            for r, a in zip(row_r, row_a, strict=True)
        ]
        # a floor and a roof can only add to what arrives (whole dB, so some cells round to 0)
        assert min(louder) >= 0 and max(louder) > 0


@pytest.mark.asyncio
async def test_a_speaker_stands_on_its_floor(auth_headers):
    """``mount_height_cm`` is above the speaker's own floor: on a 1 m deck, a 2 m mount is 3 m up,
    and the level just in front of it at ear height changes accordingly."""
    h = auth_headers
    async with _client() as client:
        flat = await _venue(client, h, devices=[_speaker(canvas_y_cm=80, mount_height_cm=200)])
        decked = await _venue(
            client,
            h,
            devices=[_speaker(canvas_y_cm=80, mount_height_cm=200)],
            stage_width_cm=1000,
            stage_height_cm=100,
            stage_deck_height_cm=100,
        )
        query = "coverage-level?cell_cm=100&level=ground"
        a = (await client.get(f"{BASE}/venues/{flat}/{query}", headers=h)).json()
        b = (await client.get(f"{BASE}/venues/{decked}/{query}", headers=h)).json()
        # one metre down the hall at the speaker's x: lifted 1 m higher, it is further away
        assert b["levels"][1][3] < a["levels"][1][3]


# --- room modes -----------------------------------------------------------------------------------


def test_the_numerical_solve_matches_the_box_formula():
    """The analytic box is the oracle: a coarse solve of a box lands within a few percent."""
    box = [
        surface("g", "floor", rect(0, 0, 600, 400), 0),
        surface("r", "roof", rect(0, 0, 600, 400), 300),
    ]
    room = {**mode_solver.room_input(box), "max_voxels": 4000, "max_modes": 8}
    result = mode_solver.solve(room)
    exact, _ = acoustics.room_modes(600, 400, 300, 200)
    for numeric, analytic in zip(result["hz"][:6], exact[:6], strict=True):
        assert numeric == pytest.approx(analytic["hz"], rel=0.04)
    solved = mode_solver.Solved(mode_solver.pack(result))
    assert solved.hz == pytest.approx(result["hz"])
    # the lowest mode (1, 0, 0) is loud at the end walls and silent halfway down the length
    assert solved.pressure(0, 10, 200, 150) == pytest.approx(1, abs=0.1)
    assert solved.pressure(0, 300, 200, 150) == pytest.approx(0, abs=0.1)
    assert math.isnan(solved.pressure(0, 300, 200, 350))  # above the roof: not air


def test_the_voxel_room_follows_the_roofs_and_floors():
    ground = surface("g", "floor", rect(0, 0, 1000, 800), 0)
    flat = surface("r", "roof", rect(0, 0, 1000, 800), 400)
    deck = surface("d", "floor", rect(0, 0, 1000, 200), 100, solid_below=True)
    balcony = surface("b", "floor", rect(0, 600, 1000, 200), 250)

    def air_m3(surfaces):
        grid = mode_solver.voxel_room(surfaces, 20_000)
        return grid["mask"].sum() * (grid["h"] / 100) ** 3

    plain = air_m3([ground, flat])
    assert plain == pytest.approx(320, rel=0.03)
    # a solid deck takes its volume out, a balcony only its slab
    assert air_m3([ground, flat, deck]) == pytest.approx(300, rel=0.04)
    assert plain - 15 < air_m3([ground, flat, balcony]) < plain
    # no roof: not a closed room
    assert mode_solver.voxel_room([ground]) is None

    # regression: a roof over only half the floor encloses only that half; the open half used to
    # count as air up to the top of the grid
    half = surface("h", "roof", rect(0, 0, 500, 800), 400)
    assert air_m3([ground, half]) == pytest.approx(160, rel=0.04)
    grid = mode_solver.voxel_room([ground, half], 20_000)
    x_of = grid["origin"][0] + (np.nonzero(grid["mask"])[0] + 0.5) * grid["h"]
    assert x_of.max() < 500


@pytest.fixture
def memory_store(monkeypatch):
    """The mode cache in memory, and the solve kept small enough to run in a test."""
    store = mode_cache.MemoryStore()
    monkeypatch.setattr(mode_cache, "store", store)
    monkeypatch.setattr(mode_solver, "MAX_VOXELS", 3000)
    monkeypatch.setattr(mode_solver, "MAX_MODES", 12)
    sent = []

    async def spy(waiter, key):
        sent.append((waiter, key))

    monkeypatch.setattr(mode_cache, "_publish", spy)
    return store, sent


GABLE = [
    {"id": "ground", "kind": "floor", "polygon": rect(0, 0, 1000, 600), "heights_cm": [0] * 4},
    {
        "id": "w",
        "kind": "roof",
        "polygon": rect(0, 0, 500, 600),
        "heights_cm": [400, 600, 600, 400],
        "material": "metal",
    },
    {
        "id": "e",
        "kind": "roof",
        "polygon": rect(500, 0, 500, 600),
        "heights_cm": [600, 400, 400, 600],
        "material": "metal",
    },
]


@pytest.mark.asyncio
async def test_a_room_that_is_not_a_box_is_solved_in_the_background(auth_headers, memory_store):
    store, sent = memory_store
    h = auth_headers
    sub = _speaker(element_type="speaker_sub", label="Sub")
    async with _client() as client:
        vid = await _venue(client, h, devices=[sub])
        patched = await client.patch(
            f"{BASE}/venues/{vid}",
            json={"surfaces": [{**s, "material": s.get("material", "concrete")} for s in GABLE]},
            headers=h,
        )
        assert patched.status_code == 200, patched.text
        url = f"{BASE}/venues/{vid}/room-modes"

        first = (await client.get(url, headers=h)).json()
        assert first["status"] == "computing" and first["modes"] == []
        assert first["room"]["solver"] == "numeric"
        pending = await client.get(f"{url}/pressure?mode=n1", headers=h)
        assert pending.status_code == 409
        # a second request while it runs does not start another solve
        assert (await client.get(url, headers=h)).json()["status"] == "computing"
        assert len(mode_cache.running) == 1
        await next(iter(mode_cache.running.values()))
        assert sent and sent[0][0] == f"venue:{vid}"

        ready = (await client.get(url + "?max_hz=300", headers=h)).json()
        assert ready["status"] == "ready"
        modes = ready["modes"]
        assert modes[0]["id"] == "n1" and modes[0]["kind"] is None and modes[0]["index"] is None
        assert [m["hz"] for m in modes] == sorted(m["hz"] for m in modes)
        # 12 modes found, all below 300 Hz: complete only up to the last one
        assert ready["truncated"] and ready["covered_hz"] == modes[-1]["hz"]
        [scored] = ready["subs"]
        assert scored["label"] == "Sub" and 0 <= scored["score"] <= 1

        pressure = (await client.get(f"{url}/pressure?mode=n1&cell_cm=100", headers=h)).json()
        values = [v for row in pressure["pressure"] for v in row if v is not None]
        assert values and max(values) <= 1
        # a box mode is not a mode of this room
        assert (await client.get(f"{url}/pressure?mode=1,0,0", headers=h)).status_code == 422

        # a new material is not a new geometry: the cached modes still apply
        changed = [
            {**s, "material": "wood_panel"}
            if s["kind"] == "roof"
            else {**s, "material": "concrete"}
            for s in GABLE
        ]
        await client.patch(f"{BASE}/venues/{vid}", json={"surfaces": changed}, headers=h)
        assert (await client.get(url, headers=h)).json()["status"] == "ready"


@pytest.mark.asyncio
async def test_a_drawn_box_uses_the_formula_and_no_cache_falls_back_to_one(
    auth_headers, monkeypatch
):
    h = auth_headers
    async with _client() as client:
        vid = await _venue(client, h)
        box = [
            {
                "id": "ground",
                "kind": "floor",
                "polygon": rect(0, 0, 1000, 600),
                "heights_cm": [50] * 4,
                "material": "concrete",
            },
            {
                "id": "roof",
                "kind": "roof",
                "polygon": rect(0, 0, 1000, 600),
                "heights_cm": [450] * 4,
                "material": "plaster",
            },
        ]
        await client.patch(f"{BASE}/venues/{vid}", json={"surfaces": box}, headers=h)
        body = (await client.get(f"{BASE}/venues/{vid}/room-modes", headers=h)).json()
        assert body["room"]["solver"] == "box" and body["room"]["height_cm"] == 400
        assert body["room"]["floor_cm"] == 50 and body["room"]["rectangular"] is True

        # a gable with no cache to run the solve with: the box it always was, marked approximate
        monkeypatch.setattr(mode_cache, "store", None)
        gable = [{**s, "material": s.get("material", "concrete")} for s in GABLE]
        await client.patch(f"{BASE}/venues/{vid}", json={"surfaces": gable}, headers=h)
        body = (await client.get(f"{BASE}/venues/{vid}/room-modes", headers=h)).json()
        assert body["status"] == "ready" and body["room"]["solver"] == "box"
        assert body["room"]["rectangular"] is False and body["modes"]


# --- rigging and the roof -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_point_trimmed_above_the_roof_over_its_load_is_warned_about(auth_headers):
    h = auth_headers
    async with _client() as client:
        vid = await _venue(client, h, devices=[])
        g = f"{BASE}/venues/{vid}/graph"
        point = (
            await client.post(
                f"{g}/rigging-points", json={"name": "FOH truss", "trim_height_cm": 600}, headers=h
            )
        ).json()
        summary = (await client.get(f"{g}/rigging/summary", headers=h)).json()
        # nothing hangs on it yet: no spot to check the roof at
        assert summary["warnings"] == []

        hung = _speaker(rigging_point_id=point["id"])
        del hung["id"], hung["ports"]
        added = await client.post(f"{g}/devices", json={**hung, "expected_revision": 1}, headers=h)
        assert added.status_code == 201, added.text
        summary = (await client.get(f"{g}/rigging/summary", headers=h)).json()
        [warning] = summary["warnings"]
        assert "FOH truss" in warning and "6.00 m" in warning and "5.00 m" in warning
        [row] = [p for p in summary["points"] if p["name"] == "FOH truss"]
        assert row["headroom_cm"] == 500

        # trimmed under the roof: fine
        await client.patch(
            f"{g}/devices/{point['id']}",
            json={"attributes": {"trim_height_cm": 450}, "expected_revision": point["revision"]},
            headers=h,
        )
        summary = (await client.get(f"{g}/rigging/summary", headers=h)).json()
        assert summary["warnings"] == []


class _Unreachable:
    """A configured Valkey that does not answer."""

    async def get(self, key):
        raise ConnectionError("no valkey")


@pytest.mark.asyncio
async def test_an_unreachable_cache_falls_back_to_the_box(auth_headers, monkeypatch):
    monkeypatch.setattr(mode_cache, "store", _Unreachable())
    h = auth_headers
    async with _client() as client:
        vid = await _venue(client, h)
        gable = [{**s, "material": s.get("material", "concrete")} for s in GABLE]
        await client.patch(f"{BASE}/venues/{vid}", json={"surfaces": gable}, headers=h)
        res = await client.get(f"{BASE}/venues/{vid}/room-modes", headers=h)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["room"]["solver"] == "box" and body["room"]["rectangular"] is False
        first = body["modes"][0]["id"]
        pressure = await client.get(
            f"{BASE}/venues/{vid}/room-modes/pressure?mode={first}", headers=h
        )
        assert pressure.status_code == 200, pressure.text


@pytest.mark.asyncio
async def test_a_queued_solve_keeps_its_lock_and_waiters_alive(memory_store, monkeypatch):
    """Regression: a solve waiting behind another on the per-worker semaphore could outlive its
    lock and waiters (15 min), losing its acoustics.ready and letting the room be queued twice.
    While queued and while solving, both are refreshed."""
    import asyncio

    store, sent = memory_store
    monkeypatch.setattr(mode_cache, "LOCK_REFRESH_S", 0.01)
    gate = asyncio.Event()

    async def slow_solver(room):
        await gate.wait()
        return b"result"

    monkeypatch.setattr(mode_cache, "run_solver", slow_solver)
    room_a, room_b = {"surfaces": [1]}, {"surfaces": [2]}
    assert (await mode_cache.lookup(room_a, "job:a"))[0] == "computing"
    assert (await mode_cache.lookup(room_b, "job:b"))[0] == "computing"
    key_b = mode_cache.key_of(room_b)
    await asyncio.sleep(0.05)  # B is still queued behind A
    assert f"{key_b}:lock" in store.touched and f"{key_b}:waiters" in store.touched
    gate.set()
    await asyncio.gather(*mode_cache.running.values())
    assert sorted(w for w, _ in sent) == ["job:a", "job:b"]
    # done: the lock is gone and nothing refreshes it any more
    assert f"{key_b}:lock" not in store.values
    touched = len(store.touched)
    await asyncio.sleep(0.05)
    assert len(store.touched) == touched


# --- walls (the outline's sides reflect too) ------------------------------------------------------


def _source(**fields):
    base = {
        "stored": [],
        "footprint_shape": "rectangular",
        "footprint_polygon": [],
        "venue_width_cm": 2000.0,
        "venue_height_cm": 1000.0,
        "stage_shape": "proscenium",
        "stage_polygon": [],
        "stage_x_cm": 0.0,
        "stage_y_cm": 0.0,
        "stage_width_cm": 0.0,
        "stage_height_cm": 0.0,
        "deck_height_cm": 0.0,
        "ceiling_height_cm": 500.0,
        "stairs": [],
    }
    return sf.Source(**{**base, **fields})


def test_the_walls_stand_on_the_outline_and_face_into_the_room():
    walls = sf.effective_walls(
        _source(wall_sides=[{"material": "curtain"}, {}, {"material": "custom", "absorption": 0.4}])
    )
    assert [(w.index, w.material, w.absorption) for w in walls] == [
        (0, "curtain", 0.5),
        (1, "plaster", 0.05),  # an empty entry: the default
        (2, "custom", 0.4),
        (3, "plaster", 0.05),  # no entry at all: the default
    ]
    # the back wall (y = 0) faces down the plan, the right wall (x = 2000) faces left
    assert (walls[0].nx, walls[0].ny) == pytest.approx((0, 1))
    assert (walls[1].nx, walls[1].ny) == pytest.approx((-1, 0))
    # the inside is the inside whichever way round a drawn outline runs
    clockwise = [[0, 0], [0, 1000], [2000, 1000], [2000, 0]]
    drawn = sf.effective_walls(
        _source(footprint_shape="custom_polygon", footprint_polygon=clockwise)
    )
    for w in drawn:
        mx, my = (w.x1 + w.x2) / 2 + w.nx * 10, (w.y1 + w.y2) / 2 + w.ny * 10
        assert 0 < mx < 2000 and 0 < my < 1000
    # an open-air site has none
    assert sf.effective_walls(_source(has_walls=False)) == []
    # a side's material follows the surface rule: a preset fills the number, a different number
    # makes it custom, an unknown material or a custom one with no number is refused
    assert sf.WallSide(material="brick").absorption == 0.03
    assert sf.WallSide(material="brick", absorption=0.2).material == "custom"
    for bad in ({"material": "cheese"}, {"material": "custom"}):
        with pytest.raises(ValueError):
            sf.WallSide(**bad)


def _wall(absorption=0.05, **edge):
    # the left wall of a 2000 x 1000 room, edge (0, 1000) -> (0, 0), facing +x
    base = {"index": 3, "x1": 0.0, "y1": 1000.0, "x2": 0.0, "y2": 0.0, "nx": 1.0, "ny": 0.0}
    return sf.Wall(**{**base, **edge}, material="custom", absorption=absorption)


def test_a_wall_mirrors_the_speaker_and_counts_only_where_it_is():
    speaker = emitter(position_x=300, position_y=500, rotation=270, tilt_deg=0, mount_height_cm=200)
    room = [
        surface("ground", "floor", rect(0, 0, 2000, 1000), 0),
        surface("roof", "roof", rect(0, 0, 2000, 1000), 500),
    ]
    image = acoustic_field.wall_image(speaker, _wall())
    # 300 cm in front of the wall: the image is 300 cm behind it, same height, facing back in
    assert (image.x, image.y, image.z) == pytest.approx((-300, speaker.y, speaker.z))
    assert (image.front_x, image.front_y) == pytest.approx((-speaker.front_x, speaker.front_y))
    assert image.level_1m_db == pytest.approx(speaker.level_1m_db + 10 * math.log10(0.95))
    x, y, z = np.array([600.0]), np.array([500.0]), np.array([170.0])
    bounce = acoustic_field.wall_reflected_levels(speaker, _wall(), room, x, y, z)[0]
    direct = acoustic_field._levels(speaker, x, y, z)[0]
    # aimed at the wall, the listener behind the speaker hears the reflection (its image faces
    # them) far louder than the direct sound off the back of the cabinet
    assert bounce > direct + 20
    # absorption 1 reflects nothing; neither does a wall the speaker is outside of
    assert acoustic_field.wall_reflected_levels(speaker, _wall(1), room, x, y, z)[0] == -math.inf
    outside = emitter(position_x=-100, position_y=500, rotation=90, tilt_deg=0)
    assert acoustic_field.wall_image(outside, _wall()) is None
    # the reflection point must be on the edge: a 1 m wall far up the side reflects nothing here
    short = _wall(y1=100.0, y2=0.0)
    assert acoustic_field.wall_reflected_levels(speaker, short, room, x, y, z)[0] == -math.inf


def test_a_wall_is_as_tall_as_the_roof_over_it():
    # speaker and listener both 400 cm up, so the reflection point is 400 cm up the wall
    speaker = emitter(position_x=300, position_y=500, rotation=270, tilt_deg=0, mount_height_cm=400)
    x, y, z = np.array([600.0]), np.array([500.0]), np.array([400.0])
    ground = surface("ground", "floor", rect(0, 0, 2000, 1000), 0)

    def bounce(roof):
        return acoustic_field.wall_reflected_levels(speaker, _wall(), [ground, roof], x, y, z)[0]

    assert bounce(surface("roof", "roof", rect(0, 0, 2000, 1000), 500)) > -math.inf
    assert bounce(surface("roof", "roof", rect(0, 0, 2000, 1000), 300)) == -math.inf
    # a sloped roof, 300 at the back (y = 0) rising to 600 at the front: over the reflection point
    # (y = 500) the wall is 450 tall, so 400 up reflects; a roof only rising to 380 there does not
    pitched = surface("roof", "roof", rect(0, 0, 2000, 1000), [300, 300, 600, 600])
    assert bounce(pitched) > -math.inf
    low = surface("roof", "roof", rect(0, 0, 2000, 1000), [300, 300, 380, 380])
    assert bounce(low) == -math.inf
    # with no roof drawn at all a wall is WALL_FALLBACK_CM tall (300): 400 up is above it
    alone = acoustic_field.wall_reflected_levels(speaker, _wall(), [ground], x, y, z)[0]
    assert alone == -math.inf


@pytest.mark.asyncio
async def test_walls_add_to_the_level_map_unless_the_venue_is_open_air(auth_headers):
    h = auth_headers
    async with _client() as client:
        vid = await _venue(client, h, wall_sides=[{"material": "concrete"}])
        url = f"{BASE}/venues/{vid}/coverage-level?cell_cm=100&reflections=true"
        walled = (await client.get(url, headers=h)).json()
        assert walled["walls"] == 4
        venue = (await client.get(f"{BASE}/venues/{vid}", headers=h)).json()
        assert venue["has_walls"] is True
        assert venue["wall_sides"] == [{"material": "concrete", "absorption": 0.02}]

        res = await client.patch(f"{BASE}/venues/{vid}", json={"has_walls": False}, headers=h)
        assert res.status_code == 200, res.text
        open_air = (await client.get(url, headers=h)).json()
        assert open_air["walls"] == 0
        louder = [
            w - o
            for row_w, row_o in zip(walled["levels"], open_air["levels"], strict=True)
            for w, o in zip(row_w, row_o, strict=True)
        ]
        # walls only add (whole dB, so some cells round to 0)
        assert min(louder) >= 0 and max(louder) > 0
        # without reflections the walls do nothing
        plain = (await client.get(url.replace("true", "false"), headers=h)).json()
        assert plain["walls"] == 0

        bad = await client.patch(
            f"{BASE}/venues/{vid}", json={"wall_sides": [{"material": "custom"}]}, headers=h
        )
        assert bad.status_code == 422

        # a job assigned to the venue takes a snapshot, as it does of the surfaces
        job = (await client.post(f"{BASE}/jobs", json={"title": "Walls"}, headers=h)).json()
        assigned = await client.put(
            f"{BASE}/jobs/{job['id']}/venue", json={"venue_id": vid}, headers=h
        )
        assert assigned.status_code == 200, assigned.text
        snap = (await client.get(f"{BASE}/jobs/{job['id']}", headers=h)).json()
        assert snap["venue_has_walls"] is False
        assert snap["venue_wall_sides"] == [{"material": "concrete", "absorption": 0.02}]
