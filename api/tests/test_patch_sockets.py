"""Exact sockets on chain steps (issue #263, section 1).

A chain step may name the exact port and socket the signal enters (``in_port``/``in_socket``) and
leaves (``out_port``/``out_socket``) its device. The graph sync must draw the hop edges on those
sockets, so every edge-based view (signal flow, patch drawer, PDF patch sheet, cable list) shows
"AR2412 · In 3" instead of a port guessed from the connector. Steps without them keep the guess.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

BASE = "/api/v1"


async def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _post(client, headers, path, body):
    res = await client.post(f"{BASE}{path}", headers=headers, json=body)
    assert res.status_code < 300, res.text
    return res.json()


async def _put(client, headers, path, body):
    res = await client.put(f"{BASE}{path}", headers=headers, json=body)
    assert res.status_code < 300, res.text
    return res.json()


async def _rig(client, headers):
    """A job with a mic, a 24-in / 8-out stagebox and a console, and one channel."""
    job = (await _post(client, headers, "/jobs", {"title": "Sockets"}))["id"]
    g = f"/jobs/{job}/graph"
    mic = await _post(
        client,
        headers,
        f"{g}/devices",
        {
            "domain": "audio",
            "kind": "microphone",
            "name": "SM58",
            "ports": [
                {"id": "out-xlr3", "direction": "out", "signal": "audio", "connector": "xlr3"}
            ],
        },
    )
    box = await _post(
        client,
        headers,
        f"{g}/devices",
        {
            "domain": "audio",
            "kind": "analog_stagebox",
            "name": "AR2412",
            "attributes": {"device_type": "analog_stagebox"},
            "ports": [
                {
                    "id": "in-xlr3",
                    "direction": "in",
                    "signal": "audio",
                    "connector": "xlr3",
                    "channels": 24,
                },
                {
                    "id": "out-xlr3",
                    "direction": "out",
                    "signal": "audio",
                    "connector": "xlr3",
                    "channels": 8,
                },
            ],
        },
    )
    desk = await _post(
        client,
        headers,
        f"{g}/devices",
        {
            "domain": "audio",
            "kind": "mixer",
            "name": "GLD-80",
            "attributes": {"device_type": "mixer"},
            "ports": [
                {
                    "id": "in-xlr3",
                    "direction": "in",
                    "signal": "audio",
                    "connector": "xlr3",
                    "channels": 48,
                },
            ],
        },
    )
    lst = await _post(client, headers, f"{g}/lists", {"name": "FOH"})
    ch = await _post(
        client,
        headers,
        f"{g}/lists/{lst['id']}/channels",
        {"channel_number": 1, "source_label": "Vox"},
    )
    res = await client.patch(
        f"{BASE}{g}/devices/{ch['id']}",
        headers=headers,
        json={"attributes": {"source_device_id": mic["id"]}, "expected_revision": ch["revision"]},
    )
    assert res.status_code < 300, res.text
    return job, g, mic, box, desk, lst, ch


async def _edges(client, headers, job):
    graph = (await client.get(f"{BASE}/jobs/{job}/graph", headers=headers)).json()
    return graph["edges"]


def _edge(edges, src, dst):
    found = [
        e
        for e in edges
        if e["signal"] == "audio" and e["src_device_id"] == src and e["dst_device_id"] == dst
    ]
    assert len(found) == 1, found
    return found[0]


@pytest.mark.asyncio
async def test_channel_chain_steps_put_the_hop_edges_on_the_chosen_sockets(auth_headers):
    async with await _client() as client:
        job, g, mic, box, desk, _, ch = await _rig(client, auth_headers)
        await _put(
            client,
            auth_headers,
            f"{g}/channels/{ch['id']}/chain",
            {
                "steps": [
                    # in on the stagebox's 3rd XLR input, out on its 7th XLR return
                    {
                        "device_id": box["id"],
                        "connector": "xlr3",
                        "in_port": "in-xlr3",
                        "in_socket": 3,
                        "out_port": "out-xlr3",
                        "out_socket": 7,
                    },
                    {
                        "device_id": desk["id"],
                        "connector": "xlr3",
                        "in_port": "in-xlr3",
                        "in_socket": 12,
                    },
                ]
            },
        )
        edges = await _edges(client, auth_headers, job)
        # the mic lands on the socket the first step says it enters on
        source = _edge(edges, mic["id"], box["id"])
        assert source["dst_port"] == "in-xlr3"
        assert source["attributes"]["dst_socket"] == 3
        # the stagebox-to-console hop leaves on out 7 and enters the console on in 12
        hop = _edge(edges, box["id"], desk["id"])
        assert hop["src_port"] == "out-xlr3"
        assert hop["attributes"]["src_socket"] == 7
        assert hop["dst_port"] == "in-xlr3"
        assert hop["attributes"]["dst_socket"] == 12

        # the sockets are stored on the channel's points (the source of truth)
        graph = (await client.get(f"{BASE}/jobs/{job}/graph", headers=auth_headers)).json()
        node = next(d for d in graph["devices"] if d["id"] == ch["id"])
        points = sorted(node["attributes"]["points"], key=lambda p: p["position"])
        assert [p.get("in_socket") for p in points] == [3, 12]
        assert (points[0]["out_port"], points[0]["out_socket"]) == ("out-xlr3", 7)
        assert "out_port" not in points[1]

        # replacing the chain without sockets falls back to the connector guess, with no socket
        await _put(
            client,
            auth_headers,
            f"{g}/channels/{ch['id']}/chain",
            {
                "steps": [
                    {"device_id": box["id"], "connector": "xlr3"},
                    {"device_id": desk["id"], "connector": "xlr3"},
                ]
            },
        )
        edges = await _edges(client, auth_headers, job)
        assert "dst_socket" not in _edge(edges, mic["id"], box["id"])["attributes"]
        hop = _edge(edges, box["id"], desk["id"])
        assert "src_socket" not in hop["attributes"]
        # ... except on the strip-side hop: the first save soft patched the strip to console in 12
        # (derived from the hop's socket), and a chain save that keeps the console but sends no
        # socket keeps that soft patch, so the sync stamps it back onto the hop
        assert hop["attributes"]["dst_socket"] == 12


@pytest.mark.asyncio
async def test_a_chosen_port_the_device_does_not_have_is_ignored(auth_headers):
    async with await _client() as client:
        job, g, mic, box, _, _, ch = await _rig(client, auth_headers)
        await _put(
            client,
            auth_headers,
            f"{g}/channels/{ch['id']}/chain",
            {
                "steps": [
                    {
                        "device_id": box["id"],
                        "connector": "xlr3",
                        "in_port": "in-gone",
                        "in_socket": 3,
                    }
                ]
            },
        )
        source = _edge(await _edges(client, auth_headers, job), mic["id"], box["id"])
        # drawn on the port the sync guesses, not on a port the stagebox does not have
        assert source["dst_port"] == "in-xlr3"
        assert "dst_socket" not in source["attributes"]


@pytest.mark.asyncio
async def test_patch_point_create_update_and_clear_sockets(auth_headers):
    """The legacy patch-point endpoints (they take a legacy device id) carry the sockets too."""
    async with await _client() as client:
        job, g, mic, _, _, _, ch = await _rig(client, auth_headers)
        legacy = await _post(
            client,
            auth_headers,
            f"/jobs/{job}/devices",
            {"name": "SB 32", "device_type": "analog_stagebox"},
        )
        graph = (await client.get(f"{BASE}/jobs/{job}/graph", headers=auth_headers)).json()
        node = next(
            d for d in graph["devices"] if (d.get("legacy_ref") or "").endswith(legacy["id"])
        )
        res = await client.patch(
            f"{BASE}{g}/devices/{node['id']}",
            headers=auth_headers,
            json={
                "ports": [
                    {
                        "id": "in-xlr3",
                        "direction": "in",
                        "signal": "audio",
                        "connector": "xlr3",
                        "channels": 32,
                    }
                ],
                "expected_revision": node["revision"],
            },
        )
        assert res.status_code < 300, res.text

        path = f"{BASE}/jobs/{job}/channels/{ch['id']}/patch-points"
        # a console after the stagebox: the stagebox hop is then not the strip end, so its socket
        # is the user's to set and clear (the strip-side hop's socket belongs to the soft patch)
        desk = await _post(
            client, auth_headers, f"/jobs/{job}/devices", {"name": "Desk", "device_type": "mixer"}
        )
        res = await client.post(
            path,
            headers=auth_headers,
            json={"device_id": desk["id"], "connector": "xlr3", "position": 1},
        )
        assert res.status_code < 300, res.text
        res = await client.post(
            path,
            headers=auth_headers,
            json={
                "device_id": legacy["id"],
                "connector": "xlr3",
                "in_port": "in-xlr3",
                "in_socket": 5,
            },
        )
        assert res.status_code < 300, res.text
        point = res.json()
        assert (point["in_port"], point["in_socket"]) == ("in-xlr3", 5)
        edge = _edge(await _edges(client, auth_headers, job), mic["id"], node["id"])
        assert edge["attributes"]["dst_socket"] == 5

        # an edit that does not mention the socket keeps it
        res = await client.patch(
            f"{path}/{point['id']}",
            headers=auth_headers,
            json={"notes": "gaffer the cable", "expected_revision": point["revision"]},
        )
        assert res.status_code < 300, res.text
        point = res.json()
        assert point["in_socket"] == 5

        # moving the socket moves the edge
        res = await client.patch(
            f"{path}/{point['id']}",
            headers=auth_headers,
            json={"in_socket": 9, "expected_revision": point["revision"]},
        )
        assert res.status_code < 300, res.text
        point = res.json()
        edge = _edge(await _edges(client, auth_headers, job), mic["id"], node["id"])
        assert edge["attributes"]["dst_socket"] == 9

        # an explicit null clears it
        res = await client.patch(
            f"{path}/{point['id']}",
            headers=auth_headers,
            json={"in_port": None, "in_socket": None, "expected_revision": point["revision"]},
        )
        assert res.status_code < 300, res.text
        assert res.json()["in_socket"] is None
        edge = _edge(await _edges(client, auth_headers, job), mic["id"], node["id"])
        assert "dst_socket" not in edge["attributes"]


@pytest.mark.asyncio
async def test_socket_out_of_range_values_are_rejected(auth_headers):
    async with await _client() as client:
        _, g, _, box, _, _, ch = await _rig(client, auth_headers)
        res = await client.put(
            f"{BASE}{g}/channels/{ch['id']}/chain",
            headers=auth_headers,
            json={"steps": [{"device_id": box["id"], "in_port": "in-xlr3", "in_socket": 0}]},
        )
        assert res.status_code == 422


@pytest.mark.asyncio
async def test_bus_chain_steps_put_the_hop_edges_on_the_chosen_sockets(auth_headers):
    async with await _client() as client:
        job, g, _, box, desk, lst, _ = await _rig(client, auth_headers)
        amp = await _post(
            client,
            auth_headers,
            f"{g}/devices",
            {
                "domain": "audio",
                "kind": "amp",
                "name": "Amp",
                "ports": [
                    {
                        "id": "in-xlr3",
                        "direction": "in",
                        "signal": "audio",
                        "connector": "xlr3",
                        "channels": 4,
                    }
                ],
            },
        )
        bus = await _post(client, auth_headers, f"{g}/lists/{lst['id']}/outputs", {"name": "Mon 1"})
        await _put(
            client,
            auth_headers,
            f"{g}/outputs/{bus['id']}/chain",
            {
                "steps": [
                    {"device_id": desk["id"], "connector": "xlr3"},
                    # the bus leaves the console and goes back out on the stagebox's return 2 ...
                    {
                        "device_id": box["id"],
                        "connector": "xlr3",
                        "out_port": "out-xlr3",
                        "out_socket": 2,
                    },
                    # ... into the amp's 3rd input
                    {
                        "device_id": amp["id"],
                        "connector": "xlr3",
                        "in_port": "in-xlr3",
                        "in_socket": 3,
                    },
                ]
            },
        )
        hop = _edge(await _edges(client, auth_headers, job), box["id"], amp["id"])
        assert hop["src_port"] == "out-xlr3"
        assert hop["attributes"]["src_socket"] == 2
        assert hop["dst_port"] == "in-xlr3"
        assert hop["attributes"]["dst_socket"] == 3


@pytest.mark.asyncio
async def test_video_chain_steps_carry_their_sockets_onto_the_edges(auth_headers):
    async with await _client() as client:
        job = (await _post(client, auth_headers, "/jobs", {"title": "Video sockets"}))["id"]
        g = f"/jobs/{job}/graph"
        router = await _post(
            client,
            auth_headers,
            f"{g}/devices",
            {
                "domain": "video",
                "kind": "router",
                "name": "Router",
                "ports": [
                    {
                        "id": "sdi-in",
                        "direction": "in",
                        "signal": "video",
                        "connector": "bnc",
                        "channels": 16,
                    },
                    {
                        "id": "sdi-out",
                        "direction": "out",
                        "signal": "video",
                        "connector": "bnc",
                        "channels": 16,
                    },
                ],
            },
        )
        screen = await _post(
            client,
            auth_headers,
            f"{g}/devices",
            {
                "domain": "video",
                "kind": "display",
                "name": "Screen",
                "ports": [
                    {"id": "sdi-in", "direction": "in", "signal": "video", "connector": "bnc"}
                ],
            },
        )
        vlist = await _post(client, auth_headers, f"{g}/video-lists", {"name": "Video"})
        out = await _post(
            client,
            auth_headers,
            f"{g}/video-lists/{vlist['id']}/outputs",
            {"destination_label": "Screen"},
        )
        await _put(
            client,
            auth_headers,
            f"{g}/video-outputs/{out['id']}/chain",
            {
                "steps": [
                    {"device_id": router["id"], "connector": "bnc"},
                    {
                        "device_id": screen["id"],
                        "connector": "bnc",
                        "source_port": "sdi-out",
                        "source_socket": 5,
                        "input_port": "sdi-in",
                        "parent_index": 0,
                    },
                ]
            },
        )
        graph = (await client.get(f"{BASE}/jobs/{job}/graph", headers=auth_headers)).json()
        hop = next(
            e
            for e in graph["edges"]
            if e["signal"] == "video"
            and e["src_device_id"] == router["id"]
            and e["dst_device_id"] == screen["id"]
        )
        assert hop["src_port"] == "sdi-out"
        assert hop["attributes"]["src_socket"] == 5
        assert "dst_socket" not in hop["attributes"]
