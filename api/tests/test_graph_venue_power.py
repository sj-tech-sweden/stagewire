import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

BASE = "/api/v1"


async def _venue_job(client, h):
    venue = (await client.post(f"{BASE}/venues", json={"name": "Hall"}, headers=h)).json()
    job_id = (await client.post(f"{BASE}/jobs", json={"title": "Venue power"}, headers=h)).json()[
        "id"
    ]
    res = await client.put(f"{BASE}/jobs/{job_id}/venue", json={"venue_id": venue["id"]}, headers=h)
    assert res.status_code in (200, 201), res.text
    return venue["id"], job_id


@pytest.mark.asyncio
async def test_a_power_group_becomes_one_source_with_an_output_per_outlet(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        venue_id, job_id = await _venue_job(client, h)
        g = f"{BASE}/jobs/{job_id}/graph"
        group = (
            await client.post(
                f"{BASE}/venues/{venue_id}/power-groups",
                json={"name": "Stage left", "rating_amps": 16, "phases": 1},
                headers=h,
            )
        ).json()
        outlets = []
        for n in range(3):
            res = await client.post(
                f"{BASE}/venues/{venue_id}/power-outlets",
                json={"name": f"SL {n + 1}", "connector": "schuko", "group_id": group["id"]},
                headers=h,
            )
            assert res.status_code == 201, res.text
            outlets.append(res.json())
        single = (
            await client.post(
                f"{BASE}/venues/{venue_id}/power-outlets",
                json={"name": "Wall", "connector": "cee16", "rating_amps": 16},
                headers=h,
            )
        ).json()

        first = await client.post(f"{g}/venue-power/outlets/{outlets[0]['id']}/source", headers=h)
        assert first.status_code == 200, first.text
        node = first.json()["node"]
        assert node["kind"] == "source" and node["name"] == "Stage left"
        assert first.json()["connector"] == "schuko"
        # the second outlet of the group is served by the same source
        second = await client.post(f"{g}/venue-power/outlets/{outlets[1]['id']}/source", headers=h)
        assert second.json()["node"]["id"] == node["id"]
        nodes = (await client.get(f"{BASE}/jobs/{job_id}/power-nodes", headers=h)).json()
        source = next(n for n in nodes if n["name"] == "Stage left")
        assert source["rating_amps"] == 16
        assert source["outputs"] == [{"connector": "schuko", "count": 3, "phase": "L1"}]

        # an outlet added to the group later is picked up the next time the group is used
        extra = (
            await client.post(
                f"{BASE}/venues/{venue_id}/power-outlets",
                json={"name": "SL 4", "connector": "schuko", "group_id": group["id"]},
                headers=h,
            )
        ).json()
        await client.post(f"{g}/venue-power/outlets/{extra['id']}/source", headers=h)
        nodes = (await client.get(f"{BASE}/jobs/{job_id}/power-nodes", headers=h)).json()
        assert next(n for n in nodes if n["name"] == "Stage left")["outputs"][0]["count"] == 4

        # a device is plugged into the group: it counts on the group's source
        gear = (
            await client.post(
                f"{g}/audio-devices",
                json={"name": "Amp", "device_type": "other", "power_watts": 600},
                headers=h,
            )
        ).json()
        res = await client.put(
            f"{g}/loads/{gear['id']}",
            json={"power_node_id": node["id"], "power_connector": "schuko"},
            headers=h,
        )
        assert res.status_code == 200, res.text

        # an outlet without a group gets a source of its own
        alone = await client.post(f"{g}/venue-power/outlets/{single['id']}/source", headers=h)
        assert alone.status_code == 200, alone.text
        assert alone.json()["node"]["name"] == "Wall" and alone.json()["connector"] == "cee16"


@pytest.mark.asyncio
async def test_power_groups_are_validated(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        venue_id, job_id = await _venue_job(client, h)
        g = f"{BASE}/jobs/{job_id}/graph"
        unrated = (
            await client.post(
                f"{BASE}/venues/{venue_id}/power-groups", json={"name": "No rating"}, headers=h
            )
        ).json()
        outlet = (
            await client.post(
                f"{BASE}/venues/{venue_id}/power-outlets",
                json={"name": "X", "connector": "schuko", "group_id": unrated["id"]},
                headers=h,
            )
        ).json()
        res = await client.post(f"{g}/venue-power/outlets/{outlet['id']}/source", headers=h)
        assert res.status_code == 422 and "rating" in res.text

        elsewhere = (await client.post(f"{BASE}/venues", json={"name": "Other"}, headers=h)).json()
        foreign = await client.post(
            f"{BASE}/venues/{elsewhere['id']}/power-outlets",
            json={"name": "F", "connector": "schuko", "group_id": unrated["id"]},
            headers=h,
        )
        assert foreign.status_code == 422
        stranger = (
            await client.post(
                f"{BASE}/venues/{elsewhere['id']}/power-outlets",
                json={"name": "F", "connector": "schuko"},
                headers=h,
            )
        ).json()
        res = await client.post(f"{g}/venue-power/outlets/{stranger['id']}/source", headers=h)
        assert res.status_code == 404
        blank = await client.post(
            f"{BASE}/venues/{venue_id}/power-outlets", json={"name": "Bare"}, headers=h
        )
        assert blank.status_code == 422
        gone = await client.delete(
            f"{BASE}/venues/{venue_id}/power-groups/{unrated['id']}", headers=h
        )
        assert gone.status_code == 204
        outlets = (await client.get(f"{BASE}/venues/{venue_id}/power-outlets", headers=h)).json()
        assert outlets[0]["group_id"] is None


@pytest.mark.asyncio
async def test_a_one_phase_group_carries_its_whole_load_on_one_phase_and_gear_can_hang(
    auth_headers,
):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        venue_id, job_id = await _venue_job(client, h)
        g = f"{BASE}/jobs/{job_id}/graph"
        group = (
            await client.post(
                f"{BASE}/venues/{venue_id}/power-groups",
                json={"name": "Wall", "rating_amps": 10, "phases": 1},
                headers=h,
            )
        ).json()
        outlet = (
            await client.post(
                f"{BASE}/venues/{venue_id}/power-outlets",
                json={"name": "W1", "connector": "schuko", "group_id": group["id"]},
                headers=h,
            )
        ).json()
        await client.post(
            f"{BASE}/venues/{venue_id}/power-outlets",
            json={"name": "W2", "connector": "schuko", "group_id": group["id"]},
            headers=h,
        )
        source = (
            await client.post(f"{g}/venue-power/outlets/{outlet['id']}/source", headers=h)
        ).json()
        point = (
            await client.post(f"{g}/rigging-points", json={"name": "Truss A"}, headers=h)
        ).json()
        for name, watts in (("Projector", 100), ("LED wall", 3500)):
            gear = (
                await client.post(
                    f"{g}/audio-devices",
                    json={
                        "name": name,
                        "device_type": "other",
                        "power_watts": watts,
                        "weight_kg": 40,
                    },
                    headers=h,
                )
            ).json()
            res = await client.put(
                f"{g}/loads/{gear['id']}",
                json={
                    "power_node_id": source["node"]["id"],
                    "power_connector": "schuko",
                    "rigging_point_id": point["id"],
                },
                headers=h,
            )
            assert res.status_code == 200, res.text
            assert res.json()["attributes"]["rigging_point_id"] == point["id"]
        summary = (await client.get(f"{g}/rigging/summary", headers=h)).json()
        node = next(n for n in summary["nodes"] if n["name"] == "Wall")
        # 3600 W on one phase of a 10 A group is 15.7 A: over its rating, not a third of it
        assert node["amps"]["L1"] == 15.65 and node["amps"]["L2"] == 0
        assert node["status"] == "over" and node["percent"] > 150
        assert next(p for p in summary["points"] if p["name"] == "Truss A")["load_kg"] == 80
        assert {row["rigging_status"] for row in summary["loads"]} == {"ok"}

        load = (await client.get(f"{g}/power-load", headers=h)).json()
        assert load["L1"] == 3600 and load["L2"] == 0 and load["L3"] == 0
        # all of it on one phase is reported as an imbalance: time to look for another phase
        assert load["imbalance_pct"] == 100.0
        # the gear on the overloaded group is over too, not "ok"
        assert {row["power_status"] for row in summary["loads"]} == {"over"}


@pytest.mark.asyncio
async def test_power_groups_form_a_nested_tree_with_an_incoming_supply(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        venue_id, _ = await _venue_job(client, h)
        gp = f"{BASE}/venues/{venue_id}/power-groups"

        incoming = (
            await client.post(
                gp,
                json={"name": "Incoming 50A", "rating_amps": 50, "kind": "incoming"},
                headers=h,
            )
        ).json()
        panel_a = (
            await client.post(
                gp,
                json={
                    "name": "Panel A",
                    "rating_amps": 32,
                    "kind": "panel",
                    "parent_id": incoming["id"],
                },
                headers=h,
            )
        ).json()
        panel_b = (
            await client.post(
                gp,
                json={
                    "name": "Panel B",
                    "rating_amps": 32,
                    "kind": "panel",
                    "parent_id": panel_a["id"],
                },
                headers=h,
            )
        ).json()

        # the hierarchy is persisted as given
        groups = (await client.get(gp, headers=h)).json()
        by_id = {g["id"]: g for g in groups}
        assert by_id[incoming["id"]]["is_incoming"] is True
        assert by_id[panel_a["id"]]["parent_id"] == incoming["id"]
        assert by_id[panel_b["id"]]["parent_id"] == panel_a["id"]

        # a group cannot be nested under one of its own descendants (would loop the load sum)
        bad = await client.patch(
            f"{gp}/{incoming['id']}", json={"parent_id": panel_b["id"]}, headers=h
        )
        assert bad.status_code == 422 and "descendant" in bad.text
        # and not under itself
        self_parent = await client.patch(
            f"{gp}/{panel_a['id']}", json={"parent_id": panel_a["id"]}, headers=h
        )
        assert self_parent.status_code == 422

        # deleting a parent detaches its children instead of removing them
        gone = await client.delete(f"{gp}/{panel_a['id']}", headers=h)
        assert gone.status_code == 204
        groups = (await client.get(gp, headers=h)).json()
        remaining = {g["id"]: g for g in groups}
        assert panel_b["id"] in remaining
        assert remaining[panel_b["id"]]["parent_id"] is None


@pytest.mark.asyncio
async def test_outlet_and_power_group_changes_are_published_to_the_venue_and_its_jobs(
    auth_headers, monkeypatch
):
    """Placing, moving and removing an outlet, and making, renaming and deleting a power group,
    reach the base-rig editor (venue room) and every job workspace in the venue (job rooms), so a
    second client follows live (AGENTS.md section 11). Deleting a group also sends what it touched:
    the outlet it fed (now without a group) and the board under it (now top-level)."""
    seen: list[tuple[str, str, str, dict]] = []

    def _plain(payload):
        return payload.model_dump(mode="json") if hasattr(payload, "model_dump") else payload

    async def venue_spy(venue_id, event_type, payload):
        seen.append(("venue", str(venue_id), event_type, _plain(payload)))

    async def job_spy(job_id, event_type, payload):
        seen.append(("job", str(job_id), event_type, _plain(payload)))

    monkeypatch.setattr("app.domains.venues.router.publish_venue_event", venue_spy)
    monkeypatch.setattr("app.domains.venues.router.publish_job_event", job_spy)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        venue_id, job_id = await _venue_job(client, h)
        url = f"{BASE}/venues/{venue_id}/power-outlets"
        created = await client.post(url, json={"name": "SL 1", "connector": "schuko"}, headers=h)
        outlet = created.json()
        moved = await client.patch(
            f"{url}/{outlet['id']}", json={"x_cm": 120, "y_cm": -40}, headers=h
        )
        assert moved.status_code == 200, moved.text
        assert (await client.delete(f"{url}/{outlet['id']}", headers=h)).status_code == 204
        outlet_events = list(seen)

        groups = f"{BASE}/venues/{venue_id}/power-groups"
        board = (await client.post(groups, json={"name": "DB1", "kind": "panel"}, headers=h)).json()
        circuit = (
            await client.post(
                groups, json={"name": "C1", "kind": "group", "parent_id": board["id"]}, headers=h
            )
        ).json()
        sub = (
            await client.post(
                groups, json={"name": "Sub", "kind": "panel", "parent_id": board["id"]}, headers=h
            )
        ).json()
        fed = (
            await client.post(
                url,
                json={"name": "SR 1", "connector": "schuko", "group_id": circuit["id"]},
                headers=h,
            )
        ).json()
        renamed = await client.patch(f"{groups}/{board['id']}", json={"name": "DB-A"}, headers=h)
        assert renamed.status_code == 200, renamed.text
        # deleting the circuit detaches the outlet; deleting the board detaches the sub-board
        assert (await client.delete(f"{groups}/{circuit['id']}", headers=h)).status_code == 204
        assert (await client.delete(f"{groups}/{board['id']}", headers=h)).status_code == 204
        group_events = seen[len(outlet_events) :]

    for scope in ("venue", "job"):
        mine = [(e, p) for s, _, e, p in group_events if s == scope]
        upserts = [p for e, p in mine if e == "power_group.upsert"]
        assert [p["name"] for p in upserts] == ["DB1", "C1", "Sub", "DB-A", "Sub"]
        assert upserts[-1]["id"] == sub["id"] and upserts[-1]["parent_id"] is None
        detached = [p for e, p in mine if e == "outlet.upsert" and p["id"] == fed["id"]]
        assert detached[-1]["group_id"] is None
        assert [p for e, p in mine if e == "power_group.delete"] == [
            {"id": circuit["id"]},
            {"id": board["id"]},
        ]

    seen = outlet_events
    for scope in ("venue", "job"):
        events = [e for s, _, e, _ in seen if s == scope and e.startswith("outlet.")]
        assert events == ["outlet.upsert", "outlet.upsert", "outlet.delete"]
    assert {rid for scope, rid, e, _ in seen if scope == "job" and e.startswith("outlet.")} == {
        job_id
    }
    move = next(p for _, _, e, p in seen if e == "outlet.upsert" and p["x_cm"] == 120)
    assert move["y_cm"] == -40 and move["id"] == outlet["id"]
    assert next(p for _, _, e, p in seen if e == "outlet.delete") == {"id": outlet["id"]}
