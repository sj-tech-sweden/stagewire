"""Venue-scoped graph sub-route tests.

The venue "Standard Base Rig" editors reuse the job graph routes under the
``/venues/{venue_id}/graph`` prefix. These tests pin down that the venue variants
of the list / video / lighting / power / dmx / validation routes behave like their
job counterparts but are scoped to the venue (no job, no legacy mirror, no publish).
"""

from httpx import ASGITransport, AsyncClient

from app.main import app

BASE = "/api/v1"


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _make_venue(client, headers):
    body = {
        "name": "Subroute Venue",
        "venue_width_cm": 1000,
        "venue_height_cm": 800,
    }
    resp = await client.post(f"{BASE}/venues", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def test_venue_create_fixture(auth_headers):
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)

        # A venue needs its own fixture-type library (no shared built-in types).
        ftype = await client.post(
            f"{BASE}/venues/{venue_id}/fixture-types",
            json={"name": "LED wash", "footprint": 16},
            headers=auth_headers,
        )
        assert ftype.status_code == 201, ftype.text

        fixture = await client.post(
            f"{BASE}/venues/{venue_id}/graph/fixtures",
            json={"device_name": "Wash 1", "fixture_type": "LED wash", "footprint": 16},
            headers=auth_headers,
        )
        assert fixture.status_code == 201, fixture.text
        body = fixture.json()
        assert body["domain"] == "lighting" and body["kind"] == "fixture"
        assert body["attributes"].get("universe") == 1


async def test_venue_create_universe_and_set_source(auth_headers):
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)

        universe = await client.post(
            f"{BASE}/venues/{venue_id}/graph/universes",
            json={"name": "House", "number": 1},
            headers=auth_headers,
        )
        assert universe.status_code == 201, universe.text
        universe_id = universe.json()["id"]
        assert universe.json()["kind"] == "dmx_universe"

        # A source device for the universe: a plain gear node in the venue.
        device = await client.post(
            f"{BASE}/venues/{venue_id}/graph/devices",
            json={
                "domain": "lighting",
                "kind": "other",
                "name": "Console",
                "expected_revision": 1,
            },
            headers=auth_headers,
        )
        assert device.status_code == 201, device.text
        device_id = device.json()["id"]

        source = await client.put(
            f"{BASE}/venues/{venue_id}/graph/universes/{universe_id}/source",
            json={"device_id": device_id, "port": "dmx_out"},
            headers=auth_headers,
        )
        assert source.status_code == 200, source.text
        assert source.json()["attributes"]["source_device_id"] == device_id


async def test_venue_create_video_list_and_rows(auth_headers):
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)

        vlist = await client.post(
            f"{BASE}/venues/{venue_id}/graph/video-lists",
            json={"name": "Camera inputs"},
            headers=auth_headers,
        )
        assert vlist.status_code == 201, vlist.text
        list_id = vlist.json()["id"]
        assert vlist.json()["kind"] == "video_list"

        inputs = await client.post(
            f"{BASE}/venues/{venue_id}/graph/video-lists/{list_id}/inputs/batch",
            json=[
                {"source_label": "Cam 1", "input_number": 1},
                {"source_label": "Cam 2", "input_number": 2},
            ],
            headers=auth_headers,
        )
        assert inputs.status_code == 201, inputs.text
        assert len(inputs.json()) == 2
        assert all(r["kind"] == "video_input" for r in inputs.json())


async def test_venue_create_channel_list_and_channels(auth_headers):
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)

        clist = await client.post(
            f"{BASE}/venues/{venue_id}/graph/lists",
            json={"name": "Input List"},
            headers=auth_headers,
        )
        assert clist.status_code == 201, clist.text
        list_id = clist.json()["id"]
        assert clist.json()["kind"] == "channel_list"

        channels = await client.post(
            f"{BASE}/venues/{venue_id}/graph/lists/{list_id}/channels/batch",
            json=[
                {"source_label": "Vox", "channel_number": 1},
                {"source_label": "Gtr", "channel_number": 2},
            ],
            headers=auth_headers,
        )
        assert channels.status_code == 201, channels.text
        assert len(channels.json()) == 2
        assert all(r["kind"] == "channel" for r in channels.json())


async def test_venue_validate_returns_issues_for_invalid_edge(auth_headers):
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)

        a = await client.post(
            f"{BASE}/venues/{venue_id}/graph/devices",
            json={"domain": "audio", "kind": "other", "name": "A", "expected_revision": 1},
            headers=auth_headers,
        )
        b = await client.post(
            f"{BASE}/venues/{venue_id}/graph/devices",
            json={"domain": "audio", "kind": "other", "name": "B", "expected_revision": 1},
            headers=auth_headers,
        )
        assert a.status_code == 201 and b.status_code == 201
        a_id, b_id = a.json()["id"], b.json()["id"]

        # An audio edge on ports the devices lack is invalid. The API now refuses to store it even
        # when forced, so write the row straight to the table, as legacy data arrives, and check
        # that validation still reports it.
        from uuid import UUID

        from app.core import db as db_mod
        from app.domains.graph.models import ConnectionEdge

        async with db_mod.SessionLocal() as db:
            db.add(
                ConnectionEdge(
                    venue_id=UUID(venue_id),
                    signal="audio",
                    src_device_id=UUID(a_id),
                    src_port="out",
                    dst_device_id=UUID(b_id),
                    dst_port="in",
                    channels=1,
                )
            )
            await db.commit()

        forced = await client.post(
            f"{BASE}/venues/{venue_id}/graph/edges",
            json={
                "signal": "audio",
                "src_device_id": a_id,
                "src_port": "out",
                "dst_device_id": b_id,
                "dst_port": "in",
            },
            params={"force": "true"},
            headers=auth_headers,
        )
        assert forced.status_code == 422, forced.text

        issues = await client.get(f"{BASE}/venues/{venue_id}/graph/validate", headers=auth_headers)
        assert issues.status_code == 200, issues.text
        codes = {i["code"] for i in issues.json()}
        assert "unknown_port" in codes


async def test_venue_power_load_returns_load(auth_headers):
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)

        node = await client.post(
            f"{BASE}/venues/{venue_id}/graph/power-nodes",
            json={
                "name": "Main",
                "kind": "source",
                "rating_amps": 16,
                "outputs": [{"connector": "schuko", "count": 1, "phase": "L1"}],
            },
            headers=auth_headers,
        )
        assert node.status_code == 201, node.text

        load = await client.get(f"{BASE}/venues/{venue_id}/graph/power-load", headers=auth_headers)
        assert load.status_code == 200, load.text
        body = load.json()
        assert {"L1", "L2", "L3", "limit_w", "imbalance_pct"} <= set(body.keys())
        assert body["L1"] >= 0


async def test_venue_rigging_summary_returns_nodes(auth_headers):
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)

        source = await client.post(
            f"{BASE}/venues/{venue_id}/graph/power-nodes",
            json={
                "name": "Mains",
                "kind": "source",
                "feed_connector": "cee63_3p",
                "rating_amps": 63,
                "outputs": [{"connector": "cee32_3p", "count": 2}],
            },
            headers=auth_headers,
        )
        assert source.status_code == 201, source.text

        node = await client.post(
            f"{BASE}/venues/{venue_id}/graph/power-nodes",
            json={
                "name": "Distro",
                "kind": "distro",
                "parent_id": source.json()["id"],
                "feed_connector": "cee32_3p",
                "outputs": [{"connector": "schuko", "count": 2}],
            },
            headers=auth_headers,
        )
        assert node.status_code == 201, node.text
        node_id = node.json()["id"]

        summary = await client.get(
            f"{BASE}/venues/{venue_id}/graph/rigging/summary", headers=auth_headers
        )
        assert summary.status_code == 200, summary.text
        nodes = summary.json()["nodes"]
        assert any(n["id"] == node_id for n in nodes)


async def test_venue_create_power_node(auth_headers):
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)

        source = await client.post(
            f"{BASE}/venues/{venue_id}/graph/power-nodes",
            json={
                "name": "Mains",
                "kind": "source",
                "feed_connector": "cee63_3p",
                "rating_amps": 63,
                "outputs": [{"connector": "cee32_3p", "count": 2}],
            },
            headers=auth_headers,
        )
        assert source.status_code == 201, source.text

        node = await client.post(
            f"{BASE}/venues/{venue_id}/graph/power-nodes",
            json={
                "name": "FOH",
                "kind": "distro",
                "parent_id": source.json()["id"],
                "feed_connector": "cee32_3p",
                "outputs": [{"connector": "schuko", "count": 3}],
            },
            headers=auth_headers,
        )
        assert node.status_code == 201, node.text
        body = node.json()
        assert "id" in body and "attributes" in body


async def test_venue_device_and_edge_writes_are_published_to_the_venue_room(
    auth_headers, monkeypatch
):
    """Every device / edge write on a base rig reaches the venue room with the same event types a
    job uses, so a second editor follows live (AGENTS.md section 11) and the page's graph store
    applies them unchanged."""
    seen: list[tuple[str, str, dict]] = []

    async def spy(venue_id, event_type, payload):
        seen.append((str(venue_id), event_type, payload))

    monkeypatch.setattr("app.domains.graph.router.publish_venue_event", spy)
    port = {"id": "p", "direction": "out", "signal": "audio", "connector": "xlr3"}
    port_in = {"id": "p", "direction": "in", "signal": "audio", "connector": "xlr3"}
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)
        g = f"{BASE}/venues/{venue_id}/graph"
        a = (
            await client.post(
                f"{g}/devices",
                json={"domain": "audio", "name": "Mic", "ports": [port]},
                headers=auth_headers,
            )
        ).json()
        batch = await client.post(
            f"{g}/devices/batch",
            json=[{"domain": "audio", "name": "Desk", "ports": [port_in]}],
            headers=auth_headers,
        )
        b = batch.json()[0]
        moved = await client.patch(
            f"{g}/devices/{a['id']}",
            json={"canvas_x_cm": 10, "canvas_y_cm": 20, "expected_revision": a["revision"]},
            headers=auth_headers,
        )
        assert moved.status_code == 200, moved.text
        edge = await client.post(
            f"{g}/edges",
            json={
                "signal": "audio",
                "src_device_id": a["id"],
                "src_port": "p",
                "dst_device_id": b["id"],
                "dst_port": "p",
            },
            headers=auth_headers,
        )
        assert edge.status_code == 201, edge.text
        edge_id = edge.json()["id"]
        gone = await client.delete(
            f"{g}/devices/{a['id']}",
            params={"expected_revision": moved.json()["revision"]},
            headers=auth_headers,
        )
        assert gone.status_code == 204, gone.text

    assert {v for v, _, _ in seen} == {venue_id}
    assert [e for _, e, _ in seen] == [
        "graph.device.upsert",  # create
        "graph.device.upsert",  # batch create
        "graph.device.upsert",  # move
        "graph.edge.upsert",
        "graph.device.delete",
    ]
    assert seen[2][2]["canvas_x_cm"] == 10
    # deleting a device also reports the edges that went with it, so clients drop them too
    assert seen[-1][2] == {"id": a["id"], "edge_ids": [edge_id]}


async def test_venue_channel_delete_unlinks_it_from_plot_items_at_once(auth_headers, monkeypatch):
    """Issue #322: deleting a base rig channel in the graph takes it off the plot item that owned
    it straight away (the other channels stay) and tells the venue room, as on a job."""
    seen: list[tuple[str, dict]] = []

    async def spy(venue_id, event_type, payload):
        seen.append((event_type, payload))

    monkeypatch.setattr("app.domains.graph.router.publish_venue_event", spy)
    async with _client() as client:
        venue_id = await _make_venue(client, auth_headers)
        g = f"{BASE}/venues/{venue_id}/graph"
        list_id = (
            await client.post(f"{g}/lists", json={"name": "Input List"}, headers=auth_headers)
        ).json()["id"]
        kick, snare = (
            await client.post(
                f"{g}/lists/{list_id}/channels/batch",
                json=[
                    {"source_label": "Kick", "channel_number": 1},
                    {"source_label": "Snare", "channel_number": 2},
                ],
                headers=auth_headers,
            )
        ).json()
        kit = await client.post(
            f"{g}/devices",
            json={
                "domain": "audio",
                "kind": "plot_element",
                "name": "Drums",
                "attributes": {
                    "element_type": "drum_kit",
                    "linked_channel_ids": [kick["id"], snare["id"]],
                    "linked_channel_id": kick["id"],
                },
            },
            headers=auth_headers,
        )
        assert kit.status_code == 201, kit.text
        seen.clear()

        gone = await client.delete(
            f"{g}/devices/{kick['id']}",
            params={"expected_revision": kick["revision"]},
            headers=auth_headers,
        )
        assert gone.status_code == 204, gone.text
        devices = (await client.get(g, headers=auth_headers)).json()["devices"]
        element = next(d for d in devices if d["id"] == kit.json()["id"])
        assert element["attributes"]["linked_channel_ids"] == [snare["id"]]
        assert element["attributes"]["linked_channel_id"] == snare["id"]

    assert [e for e, _ in seen] == ["graph.device.delete", "graph.device.upsert"]
    assert seen[1][1]["attributes"]["linked_channel_ids"] == [snare["id"]]
