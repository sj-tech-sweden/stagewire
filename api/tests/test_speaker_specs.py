from httpx import ASGITransport, AsyncClient

from app.domains.audio import router as audio_router
from app.domains.audio.speaker_specs import product_speaker_specs
from app.main import app

BASE = "/api/v1"


def test_product_specs_map_known_fields_only():
    assert product_speaker_specs(
        {"specs": {"dispersion_h_deg": 70, "throw_m": 25.5, "power_w": 1200}}
    ) == {"coverage_angle_h": 70.0, "coverage_distance_m": 25.5}
    assert product_speaker_specs({"specs": {"dispersion_h_deg": 60}}) == {"coverage_angle_h": 60.0}
    assert product_speaker_specs({"name": "no specs"}) == {}
    assert product_speaker_specs({"specs": {"throw_m": None}}) == {}


def test_product_specs_carry_the_acoustic_fields():
    # vertical dispersion, sensitivity and rated power feed the level map (audio/acoustics.py)
    got = product_speaker_specs(
        {"specs": {"dispersion_v_deg": "40", "spk_sensitivity_db": 99.5, "spk_power_w": 800}}
    )
    assert got == {"coverage_angle_v": 40.0, "sensitivity_db": 99.5, "rated_power_w": 800.0}
    # mount height and tilt belong to a placement, never to a product
    assert "mount_height_cm" not in product_speaker_specs({"specs": {"mount_height_cm": 300}})


async def _speaker_job(client, headers):
    job_id = (
        await client.post(
            f"{BASE}/jobs",
            json={
                "title": "Spec job",
                "venue_width_cm": 1000,
                "venue_height_cm": 1000,
                "stage_width_cm": 500,
                "stage_height_cm": 400,
            },
            headers=headers,
        )
    ).json()["id"]
    amp = (
        await client.post(
            f"{BASE}/jobs/{job_id}/devices",
            json={"name": "Amp rack", "device_type": "amp", "stockwire_product_id": "4242"},
            headers=headers,
        )
    ).json()
    cl = (
        await client.post(
            f"{BASE}/jobs/{job_id}/channel-lists", json={"name": "Outputs"}, headers=headers
        )
    ).json()
    out = (
        await client.post(
            f"{BASE}/jobs/{job_id}/channel-lists/{cl['id']}/outputs",
            json={"name": "Main L"},
            headers=headers,
        )
    ).json()
    point = (
        await client.post(
            f"{BASE}/jobs/{job_id}/channel-lists/{cl['id']}/outputs/{out['id']}/points",
            json={"position": 0, "device_id": amp["id"]},
            headers=headers,
        )
    ).json()
    speaker = (
        await client.post(
            f"{BASE}/jobs/{job_id}/plot-elements",
            json={
                "element_type": "speaker_main",
                "position_x": 250,
                "position_y": 300,
                "width_cm": 42,
                "height_cm": 72,
                "coverage_angle_h": 90,
                "coverage_distance_m": 30,
                "linked_output_point_id": point["id"],
            },
            headers=headers,
        )
    ).json()
    return job_id, speaker["id"]


async def test_speaker_takes_specs_from_the_amps_stockwire_product(auth_headers, monkeypatch):
    products = {"4242": {"specs": {"dispersion_h_deg": 40, "throw_m": 12}}}

    async def fake_fetcher(db):
        async def fetch(product_id):
            return products.get(str(product_id))

        return fetch

    monkeypatch.setattr(audio_router, "stockwire_product_fetcher", fake_fetcher)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        job_id, speaker_id = await _speaker_job(client, auth_headers)

        specs = (
            await client.get(f"{BASE}/jobs/{job_id}/speaker-specs", headers=auth_headers)
        ).json()
        assert specs[speaker_id] == {
            "source": "stockwire",
            "product_name": None,
            "coverage_angle_h": 40.0,
            "coverage_distance_m": 12.0,
            "coverage_angle_v": 0.0,
            "sensitivity_db": 0.0,
            "rated_power_w": 0.0,
        }
        with_product = (
            await client.get(f"{BASE}/jobs/{job_id}/coverage?cell_cm=50", headers=auth_headers)
        ).json()

        products.clear()
        manual = (
            await client.get(f"{BASE}/jobs/{job_id}/speaker-specs", headers=auth_headers)
        ).json()
        assert manual[speaker_id]["source"] == "manual"
        assert manual[speaker_id]["coverage_angle_h"] == 90.0
        without_product = (
            await client.get(f"{BASE}/jobs/{job_id}/coverage?cell_cm=50", headers=auth_headers)
        ).json()
        assert with_product["covered_pct"] < without_product["covered_pct"]


async def test_linked_device_resolves_a_catalog_speakers_product(auth_headers, monkeypatch):
    """A speaker converted from a Stockwire "Speakers" device has no output point to follow.

    The device is made by the graph batch endpoint (no ``device:`` legacy ref), so it used to be
    missing from the device/product map entirely. Its linked-device id must now supply the specs.
    """
    products = {
        "9001": {
            "name": "DXS15",
            "specs": {
                "dispersion_h_deg": 360,
                "spk_sensitivity_db": 98,
                "spk_power_w": 950,
            },
        }
    }

    async def fake_fetcher(db):
        async def fetch(product_id):
            return products.get(str(product_id))

        return fetch

    monkeypatch.setattr(audio_router, "stockwire_product_fetcher", fake_fetcher)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id = (
            await client.post(
                f"{BASE}/jobs",
                json={"title": "Convert", "venue_width_cm": 1000, "venue_height_cm": 1000},
                headers=h,
            )
        ).json()["id"]
        device = (
            await client.post(
                f"{BASE}/jobs/{job_id}/graph/devices/batch",
                json=[
                    {
                        "domain": "audio",
                        "kind": "Speakers",
                        "name": "DXS15",
                        "ports": [],
                        "stockwire_product_id": "9001",
                    }
                ],
                headers=h,
            )
        ).json()[0]
        assert device["legacy_ref"] is None  # the precondition: a catalog import has no legacy ref
        speaker = (
            await client.post(
                f"{BASE}/jobs/{job_id}/plot-elements",
                json={
                    "element_type": "speaker_sub",
                    "position_x": 250,
                    "position_y": 300,
                    "linked_device_id": device["id"],
                },
                headers=h,
            )
        ).json()
        specs = (await client.get(f"{BASE}/jobs/{job_id}/speaker-specs", headers=h)).json()
        assert specs[speaker["id"]]["source"] == "stockwire"
        assert specs[speaker["id"]]["product_name"] == "DXS15"
        assert specs[speaker["id"]]["coverage_angle_h"] == 360.0
        assert specs[speaker["id"]]["sensitivity_db"] == 98.0
        assert specs[speaker["id"]]["rated_power_w"] == 950.0


async def test_output_point_is_preferred_over_linked_device():
    """When both links exist the output point names the amp actually driving the cabinet."""

    async def fetch(product_id):
        angle = 70 if product_id == "amp" else 10
        return {"name": f"p{product_id}", "specs": {"dispersion_h_deg": angle}}

    elements = [
        {
            "id": "el",
            "element_type": "speaker_main",
            "linked_output_point_id": "pt",
            "linked_device_id": "cabinet",
            "coverage_angle_h": 99,
            "coverage_distance_m": 0,
            "coverage_angle_v": 0,
            "sensitivity_db": 0,
            "rated_power_w": 0,
        }
    ]
    from app.domains.audio.speaker_specs import resolve_speaker_specs

    got = await resolve_speaker_specs(
        elements, {"pt": "amp"}, {"amp": "amp", "cabinet": "cabinet"}, fetch
    )
    assert got["el"]["source"] == "stockwire"
    assert got["el"]["coverage_angle_h"] == 70.0


async def test_speaker_uses_manual_values_when_stockwire_is_not_configured(
    auth_headers, monkeypatch
):
    async def no_integration(db):
        return None

    monkeypatch.setattr(audio_router, "stockwire_product_fetcher", no_integration)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        job_id, speaker_id = await _speaker_job(client, auth_headers)
        specs = (
            await client.get(f"{BASE}/jobs/{job_id}/speaker-specs", headers=auth_headers)
        ).json()
        assert specs[speaker_id]["source"] == "manual"
        assert specs[speaker_id]["coverage_distance_m"] == 30.0


async def test_graph_device_id_also_resolves_the_linked_product():
    """A link edge alone (no link attribute) still names the device by its graph node id."""
    from app.domains.audio.speaker_specs import resolve_speaker_specs

    async def fetch(product_id):
        return {"name": "DXS15", "specs": {"dispersion_h_deg": 90}}

    elements = [
        {
            "id": "el",
            "element_type": "speaker_main",
            "graph_device_id": "node-1",
            "coverage_angle_h": 0,
            "coverage_distance_m": 0,
            "coverage_angle_v": 0,
            "sensitivity_db": 0,
            "rated_power_w": 0,
        }
    ]
    got = await resolve_speaker_specs(elements, {}, {"node-1": "9001"}, fetch)
    assert got["el"]["source"] == "stockwire"
    assert got["el"]["coverage_angle_h"] == 90.0


async def test_graph_convert_flow_keeps_the_link_and_resolves_specs(auth_headers, monkeypatch):
    """The real UI path: a graph plot_element linked through PUT /graph/plot-elements/{id}/links.

    The legacy POST /plot-elements route bypasses _owned_by_job, node_of and sync_links, so this
    pins the path the converter actually uses and the backfill that runs after it.
    """
    products = {"9001": {"name": "DXS15", "specs": {"dispersion_h_deg": 360}}}

    async def fake_fetcher(db):
        async def fetch(product_id):
            return products.get(str(product_id))

        return fetch

    monkeypatch.setattr(audio_router, "stockwire_product_fetcher", fake_fetcher)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id = (
            await client.post(
                f"{BASE}/jobs",
                json={"title": "Convert flow", "venue_width_cm": 1000, "venue_height_cm": 1000},
                headers=h,
            )
        ).json()["id"]
        device = (
            await client.post(
                f"{BASE}/jobs/{job_id}/graph/devices/batch",
                json=[
                    {
                        "domain": "audio",
                        "kind": "Speakers",
                        "name": "DXS15",
                        "stockwire_product_id": "9001",
                    }
                ],
                headers=h,
            )
        ).json()[0]
        element = (
            await client.post(
                f"{BASE}/jobs/{job_id}/graph/devices",
                json={
                    "domain": "other",
                    "kind": "plot_element",
                    "name": "DXS15",
                    "attributes": {"label": "DXS15", "element_type": "speaker_sub"},
                },
                headers=h,
            )
        ).json()
        linked = await client.put(
            f"{BASE}/jobs/{job_id}/graph/plot-elements/{element['id']}/links",
            json={"linked_device_id": device["id"]},
            headers=h,
        )
        assert linked.status_code == 200, linked.text
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()
        edges = [
            e
            for e in graph["edges"]
            if e["signal"] == "link" and e["attributes"].get("role") == "device"
        ]
        assert [e["dst_device_id"] for e in edges] == [device["id"]]
        specs = (await client.get(f"{BASE}/jobs/{job_id}/speaker-specs", headers=h)).json()
        assert specs[element["id"]]["source"] == "stockwire"
        assert specs[element["id"]]["coverage_angle_h"] == 360.0


async def test_legacy_device_routes_still_reject_non_gear_graph_nodes(auth_headers):
    """node_of's graph-node-id fallback must not expose channels, power nodes or plot elements."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id = (await client.post(f"{BASE}/jobs", json={"title": "Guards"}, headers=h)).json()[
            "id"
        ]
        element = (
            await client.post(
                f"{BASE}/jobs/{job_id}/plot-elements",
                json={"element_type": "performer"},
                headers=h,
            )
        ).json()
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()
        node = next(
            d for d in graph["devices"] if d["kind"] == "plot_element" and d["name"] == "performer"
        )
        assert element["id"] == str(node["id"])
        patched = await client.patch(
            f"{BASE}/jobs/{job_id}/devices/{node['id']}", json={"name": "oops"}, headers=h
        )
        assert patched.status_code == 404
        deleted = await client.delete(f"{BASE}/jobs/{job_id}/devices/{node['id']}", headers=h)
        assert deleted.status_code == 404


async def test_a_plot_element_cannot_link_to_a_power_node(auth_headers):
    """Standalone power nodes are not gear: the link guard and sync_links must both reject them."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id = (await client.post(f"{BASE}/jobs", json={"title": "Power"}, headers=h)).json()[
            "id"
        ]
        power = (
            await client.post(
                f"{BASE}/jobs/{job_id}/graph/devices/batch",
                json=[{"domain": "power", "kind": "source", "name": "Distro"}],
                headers=h,
            )
        ).json()[0]
        element = (
            await client.post(
                f"{BASE}/jobs/{job_id}/graph/devices",
                json={"domain": "other", "kind": "plot_element", "name": "Stage"},
                headers=h,
            )
        ).json()
        linked = await client.put(
            f"{BASE}/jobs/{job_id}/graph/plot-elements/{element['id']}/links",
            json={"linked_device_id": power["id"]},
            headers=h,
        )
        assert linked.status_code == 422
