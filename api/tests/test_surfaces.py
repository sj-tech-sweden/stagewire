"""Roofs and floors as planar polygon surfaces (issue #269, phase 1): ``audio/surfaces.py`` and
the ``surfaces`` / ``venue_surfaces`` fields on venues and jobs."""

from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.domains.audio import surfaces as sf
from app.main import app

BASE = "/api/v1"


def rect(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def surface(id_, kind, polygon, heights, **extra):
    if not isinstance(heights, list):
        heights = [heights] * len(polygon)
    return sf.Surface(id=id_, kind=kind, polygon=polygon, heights_cm=heights, **extra)


def venue_like(**fields):
    base = {
        "surfaces": [],
        "footprint_shape": "rectangular",
        "footprint_polygon": [],
        "venue_width_cm": 2000,
        "venue_height_cm": 3000,
        "stage_shape": "proscenium",
        "stage_polygon": [],
        "stage_x_cm": 500,
        "stage_y_cm": 100,
        "stage_width_cm": 1000,
        "stage_height_cm": 600,
        "stage_deck_height_cm": 0,
        "ceiling_height_cm": 0,
        "stage_stairs": [],
    }
    return SimpleNamespace(**{**base, **fields})


# --- one surface ----------------------------------------------------------------------------------


def test_a_surface_slopes_but_does_not_twist():
    raked = surface("rake", "floor", rect(0, 0, 1000, 1000), [0, 0, 100, 100], material="carpet")
    assert sf.height_on(raked, 500, 500) == pytest.approx(50)
    assert sf.height_on(raked, 0, 1000) == pytest.approx(100)
    with pytest.raises(ValidationError, match="one plane"):
        surface("twist", "roof", rect(0, 0, 1000, 1000), [500, 500, 600, 500])
    with pytest.raises(ValidationError, match="one height per corner"):
        surface("short", "roof", rect(0, 0, 100, 100), [300, 300, 300])
    with pytest.raises(ValidationError, match="crosses itself"):
        surface("bow", "floor", [[0, 0], [100, 100], [100, 0], [0, 100]], 0)
    with pytest.raises(ValidationError, match="no area"):
        surface("line", "floor", [[0, 0], [50, 0], [100, 0]], 0)


def test_a_material_sets_the_absorption_and_a_different_number_makes_it_custom():
    tiled = surface("a", "floor", rect(0, 0, 100, 100), 0, material="carpet")
    assert (tiled.material, tiled.absorption) == ("carpet", 0.30)
    edited = surface("b", "floor", rect(0, 0, 100, 100), 0, material="carpet", absorption=0.4)
    assert (edited.material, edited.absorption) == ("custom", 0.4)
    with pytest.raises(ValidationError, match="needs an absorption"):
        surface("c", "roof", rect(0, 0, 100, 100), 400)
    with pytest.raises(ValidationError, match="unknown material"):
        surface("d", "roof", rect(0, 0, 100, 100), 400, material="cardboard")


# --- the rules between surfaces -------------------------------------------------------------------


# a floor under everything, for the tests about roofs (a stored list needs one floor)
GROUND = surface("ground", "floor", rect(-1000, -1000, 5000, 5000), 0, material="concrete")


def test_a_stored_list_needs_a_floor():
    """Stored surfaces replace the derived ground, so roofs alone would leave nothing to stand on
    (no levels, a blank level map)."""
    roof = surface("r", "roof", rect(0, 0, 1000, 1000), 600, material="concrete")
    with pytest.raises(ValueError, match="at least one floor"):
        sf.check_surfaces([roof])
    assert sf.check_surfaces([GROUND, roof])


def test_roofs_may_touch_but_not_overlap():
    left = surface("l", "roof", rect(0, 0, 1000, 1000), 600, material="concrete")
    right = surface("r", "roof", rect(1000, 0, 1000, 1000), 800, material="concrete")
    assert sf.check_surfaces([GROUND, left, right])  # a shared edge is not an overlap
    shifted = surface("s", "roof", rect(500, 0, 1000, 1000), 800, material="concrete")
    with pytest.raises(ValueError, match="overlap"):
        sf.check_surfaces([GROUND, left, shifted])
    # identical outlines (no edge crosses another, no corner strictly inside) still overlap
    with pytest.raises(ValueError, match="overlap"):
        sf.check_surfaces([GROUND, left, left.model_copy(update={"id": "twin"})])


def test_a_balcony_or_a_deck_may_sit_over_the_ground_but_floors_may_not_cross():
    ground = surface("ground", "floor", rect(0, 0, 2000, 3000), 0, material="concrete")
    balcony = surface("balcony", "floor", rect(0, 2000, 2000, 1000), 350, material="carpet")
    deck = surface(
        "deck", "floor", rect(500, 100, 1000, 600), 100, material="wood_floor", solid_below=True
    )
    roof = surface("roof", "roof", rect(0, 0, 2000, 3000), 900, material="plasterboard")
    assert sf.check_surfaces([ground, balcony, deck, roof])

    # a raked floor that climbs through the balcony crosses it
    rake = surface("rake", "floor", rect(0, 1500, 2000, 1500), [0, 0, 600, 600], material="carpet")
    with pytest.raises(ValueError, match="without one being above"):
        sf.check_surfaces([balcony, rake])
    # a floor at the roof's height reaches it
    loft = surface("loft", "floor", rect(0, 0, 500, 500), 900, material="concrete")
    with pytest.raises(ValueError, match="reaches the roof"):
        sf.check_surfaces([loft, roof])


def test_ids_are_unique_and_stairs_are_not_stored():
    a = surface("a", "floor", rect(0, 0, 100, 100), 0, material="concrete")
    with pytest.raises(ValueError, match="its own id"):
        sf.check_surfaces([a, a])
    with pytest.raises(ValueError, match="stage stairs"):
        sf.check_surfaces([a.model_copy(update={"id": "stair:1"})])


# --- derived surfaces and the height queries ------------------------------------------------------


def test_a_venue_with_nothing_drawn_reads_as_its_flat_fields():
    stairs = [{"id": "s1", "x": 400, "y": 600, "w": 200, "h": 150, "steps": 3, "dir": "front"}]
    venue = venue_like(ceiling_height_cm=800, stage_deck_height_cm=120, stage_stairs=stairs)
    found = {s.id: s for s in sf.effective_surfaces(sf.venue_source(venue))}
    assert set(found) == {"ground", "deck", "roof", "stair:s1"}
    assert all(s.derived for s in found.values())
    assert found["ground"].polygon == rect(0, 0, 2000, 3000)
    assert found["roof"].heights_cm == [800] * 4
    # the deck covers the stage box, moved into venue cm, and shuts the floor under it
    assert found["deck"].polygon == rect(500, 100, 1000, 600) and found["deck"].solid_below
    # the stair leads from the deck edge (stage y 600 = venue y 700) down to the floor
    stair = found["stair:s1"]
    assert stair.polygon == rect(900, 700, 200, 150)
    assert stair.heights_cm == [120, 120, 0, 0]

    # no ceiling: the roof is unknown, not 0; no deck: no deck and no stairs to climb
    flat = sf.effective_surfaces(sf.venue_source(venue_like(stage_stairs=stairs)))
    assert [s.id for s in flat] == ["ground"]


def test_stored_surfaces_replace_the_derived_ones():
    stored = [surface("hall", "floor", rect(0, 0, 2000, 3000), 0, material="concrete")]
    venue = venue_like(surfaces=stored, ceiling_height_cm=800)
    found = sf.effective_surfaces(sf.venue_source(venue))
    assert [(s.id, s.derived) for s in found] == [("hall", False)]


def test_levels_floor_and_roof_heights():
    ground = surface("ground", "floor", rect(0, 0, 2000, 3000), 0, material="concrete")
    deck = surface(
        "deck", "floor", rect(500, 100, 1000, 600), 100, material="wood_floor", solid_below=True
    )
    balcony = surface("balcony", "floor", rect(0, 2000, 2000, 1000), 350, material="carpet")
    # a gable: two roofs meeting at the ridge (x = 1000) at 1200, eaves at 600
    left = surface("l", "roof", rect(0, 0, 1000, 3000), [600, 1200, 1200, 600], material="metal")
    right = surface(
        "r", "roof", rect(1000, 0, 1000, 3000), [1200, 600, 600, 1200], material="metal"
    )
    all_ = [ground, deck, balcony, left, right]

    # under the deck only the deck can be stood on; under the balcony both levels can
    assert sf.levels_at(all_, 800, 300) == [("deck", 100)]
    assert [lvl for lvl, _ in sf.levels_at(all_, 800, 2500)] == ["ground", "balcony"]
    assert not sf.placeable_at(all_, 800, 300, "ground")
    assert sf.placeable_at(all_, 800, 2500, "ground") and sf.placeable_at(
        all_, 800, 2500, "balcony"
    )
    assert sf.floor_height_at(all_, 800, 300) == pytest.approx(100)
    assert sf.floor_height_at(all_, 800, 2500, "balcony") == pytest.approx(350)
    assert sf.floor_height_at(all_, 800, 1500, "balcony") is None
    assert sf.roof_height_at(all_, 1000, 1500) == pytest.approx(1200)
    assert sf.roof_height_at(all_, 500, 1500) == pytest.approx(900)
    assert sf.roof_height_at([ground], 500, 1500) is None


# --- API ------------------------------------------------------------------------------------------


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


GABLE = [
    {
        "id": "l",
        "kind": "roof",
        "name": "West pitch",
        "polygon": rect(0, 0, 1000, 3000),
        "heights_cm": [600, 1200, 1200, 600],
        "material": "metal",
    },
    {
        "id": "r",
        "kind": "roof",
        "name": "East pitch",
        "polygon": rect(1000, 0, 1000, 3000),
        "heights_cm": [1200, 600, 600, 1200],
        "material": "metal",
    },
    {
        "id": "ground",
        "kind": "floor",
        "polygon": rect(0, 0, 2000, 3000),
        "heights_cm": [0, 0, 0, 0],
        "material": "concrete",
    },
]


@pytest.mark.asyncio
async def test_a_venue_stores_its_surfaces_and_jobs_get_a_copy(auth_headers, monkeypatch):
    h = auth_headers
    sent = []

    async def spy(venue_id, event_type, payload):
        sent.append((event_type, payload))

    monkeypatch.setattr("app.domains.venues.router.publish_venue_event", spy)
    async with _client() as client:
        venue = await client.post(
            f"{BASE}/venues",
            json={
                "name": "Chapel",
                "venue_width_cm": 2000,
                "venue_height_cm": 3000,
                "ceiling_height_cm": 700,
            },
            headers=h,
        )
        assert venue.status_code == 201, venue.text
        body = venue.json()
        # nothing drawn: derived from the flat fields
        assert body["surfaces"] == []
        assert {s["id"]: s["derived"] for s in body["effective_surfaces"]} == {
            "ground": True,
            "roof": True,
        }

        vid = body["id"]
        res = await client.patch(f"{BASE}/venues/{vid}", json={"surfaces": GABLE}, headers=h)
        assert res.status_code == 200, res.text
        stored = res.json()
        assert [s["id"] for s in stored["surfaces"]] == ["l", "r", "ground"]
        assert stored["surfaces"][0]["absorption"] == 0.05  # filled from the material
        assert [s["derived"] for s in stored["effective_surfaces"]] == [False] * 3
        # co-editors follow live: the update event carries the surfaces
        assert sent[-1][0] == "venue.update"
        assert [s.id for s in sent[-1][1].surfaces] == ["l", "r", "ground"]

        # a broken set is refused whole
        bad = [*GABLE, {**GABLE[0], "id": "l2"}]
        res = await client.patch(f"{BASE}/venues/{vid}", json={"surfaces": bad}, headers=h)
        assert res.status_code == 422 and "overlap" in res.text

        # assigning the venue copies them onto the job
        job = (await client.post(f"{BASE}/jobs", json={"title": "Wedding"}, headers=h)).json()
        res = await client.put(f"{BASE}/jobs/{job['id']}/venue", json={"venue_id": vid}, headers=h)
        assert res.status_code == 200, res.text
        assert [s["id"] for s in res.json()["venue_surfaces"]] == ["l", "r", "ground"]
        assert [s["id"] for s in res.json()["effective_surfaces"]] == ["l", "r", "ground"]

        # clearing goes back to derived
        res = await client.patch(f"{BASE}/venues/{vid}", json={"surfaces": None}, headers=h)
        assert res.status_code == 200 and res.json()["surfaces"] == []
        assert {s["id"] for s in res.json()["effective_surfaces"]} == {"ground", "roof"}


@pytest.mark.asyncio
async def test_a_job_edits_its_own_snapshot_under_the_same_rules(auth_headers):
    h = auth_headers
    async with _client() as client:
        job = await client.post(
            f"{BASE}/jobs",
            json={
                "title": "Gig",
                "venue_width_cm": 2000,
                "venue_height_cm": 3000,
                "venue_stage_deck_height_cm": 80,
            },
            headers=h,
        )
        assert job.status_code == 201, job.text
        derived = {s["id"]: s for s in job.json()["effective_surfaces"]}
        assert derived["deck"]["heights_cm"] == [80] * 4 and derived["deck"]["solid_below"]

        jid = job.json()["id"]
        res = await client.patch(f"{BASE}/jobs/{jid}", json={"venue_surfaces": GABLE}, headers=h)
        assert res.status_code == 200, res.text
        assert [s["id"] for s in res.json()["venue_surfaces"]] == ["l", "r", "ground"]
        twisted = [{**GABLE[0], "heights_cm": [600, 1200, 900, 600]}]
        res = await client.patch(f"{BASE}/jobs/{jid}", json={"venue_surfaces": twisted}, headers=h)
        assert res.status_code == 422 and "one plane" in res.text


@pytest.mark.asyncio
async def test_the_material_presets_are_listed(auth_headers):
    async with _client() as client:
        res = await client.get(f"{BASE}/surface-materials", headers=auth_headers)
    assert res.status_code == 200, res.text
    by_key = {m["key"]: m for m in res.json()}
    assert by_key["carpet"] == {"key": "carpet", "absorption": 0.3, "kinds": ["floor"]}
    assert "roof" in by_key["concrete"]["kinds"]


def test_a_non_convex_outline_is_tested_piece_by_piece():
    """An L-shaped roof is clipped as triangles: a square in its notch only touches it, a square
    over one arm overlaps it."""
    ell = surface(
        "ell",
        "roof",
        [[0, 0], [2000, 0], [2000, 1000], [1000, 1000], [1000, 2000], [0, 2000]],
        700,
        material="plaster",
    )
    notch = surface("notch", "roof", rect(1000, 1000, 1000, 1000), 900, material="plaster")
    assert sf.check_surfaces([GROUND, ell, notch])
    arm = surface("arm", "roof", rect(1500, 500, 1000, 1000), 900, material="plaster")
    with pytest.raises(ValueError, match="overlap"):
        sf.check_surfaces([GROUND, ell, arm])
    assert sf.contains(ell.polygon, 500, 1500) and not sf.contains(ell.polygon, 1500, 1500)


@pytest.mark.asyncio
async def test_an_item_keeps_its_level_and_a_job_gets_it_from_the_venue(auth_headers):
    """``canvas_level`` is the floor a plot item stands on: set by PATCH, cleared (auto) with null,
    and copied with the canvas position when the venue's rig is cloned onto a job."""
    h = auth_headers
    async with _client() as client:
        vid = (await client.post(f"{BASE}/venues", json={"name": "Hall"}, headers=h)).json()["id"]
        created = await client.post(
            f"{BASE}/venues/{vid}/graph/devices",
            json={
                "domain": "audio",
                "kind": "speaker",
                "name": "Delay",
                "canvas_x_cm": 100,
                "canvas_y_cm": 2500,
                "expected_revision": 1,
            },
            headers=h,
        )
        assert created.status_code == 201, created.text
        device = created.json()
        assert device["canvas_level"] is None  # auto until set
        url = f"{BASE}/venues/{vid}/graph/devices/{device['id']}"
        res = await client.patch(
            url,
            json={"canvas_level": "balcony", "expected_revision": device["revision"]},
            headers=h,
        )
        assert res.status_code == 200 and res.json()["canvas_level"] == "balcony", res.text

        job = (await client.post(f"{BASE}/jobs", json={"title": "Show"}, headers=h)).json()
        assigned = await client.put(
            f"{BASE}/jobs/{job['id']}/venue", json={"venue_id": vid}, headers=h
        )
        assert assigned.status_code == 200, assigned.text
        graph = (await client.get(f"{BASE}/jobs/{job['id']}/graph", headers=h)).json()
        [cloned] = [d for d in graph["devices"] if d["name"] == "Delay"]
        assert cloned["canvas_level"] == "balcony"

        res = await client.patch(
            url,
            json={"canvas_level": None, "expected_revision": res.json()["revision"]},
            headers=h,
        )
        assert res.status_code == 200 and res.json()["canvas_level"] is None
