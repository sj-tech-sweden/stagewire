"""The soft patch is a projection of the chain's exact socket (issue #263, section 2).

The soft patch (``dsp_source``) and the patch chain used to agree only through the free-text
``patch_label`` ("In 5") and a sync-time override of the edge port. Now the strip-side hop of the
chain carries the exact ``in_port``/``in_socket``: the soft patch writes it, ``dsp_source`` is
derived from it, and the hop edge is drawn on it, so the soft patch grid, the chain and every
edge-based view show the same socket.
"""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.graph.models import GraphDevice
from app.main import app

BASE = "/api/v1"
PORTS = [
    {"id": "in-xlr3", "direction": "in", "connector": "xlr3", "count": 24},
    {"id": "out-xlr3", "direction": "out", "connector": "xlr3", "count": 24},
]


async def _setup(client, h):
    """A job with two connected stageboxes, a mic, and a channel fed by the mic."""
    job_id = (await client.post(f"{BASE}/jobs", json={"title": "Projection"}, headers=h)).json()[
        "id"
    ]
    api = f"{BASE}/jobs/{job_id}"

    async def post(path, body):
        res = await client.post(f"{api}/{path}", json=body, headers=h)
        assert res.status_code < 300, res.text
        return res.json()

    lst = await post("channel-lists", {"name": "FOH"})
    ch = await post(
        f"channel-lists/{lst['id']}/channels", {"channel_number": 1, "source_label": "Vox"}
    )
    box = await post(
        "devices", {"name": "AR2412", "device_type": "analog_stagebox", "ports": PORTS}
    )
    box2 = await post(
        "devices", {"name": "AB168", "device_type": "analog_stagebox", "ports": PORTS}
    )
    mic = await post(
        "devices",
        {
            "name": "SM58",
            "device_type": "mic",
            "ports": [{"id": "out-xlr3", "direction": "out", "connector": "xlr3", "count": 1}],
        },
    )
    # a stagebox is a soft-patch target only once it is wired into the rig
    await post(
        "graph/edges",
        {
            "signal": "audio",
            "src_device_id": box["id"],
            "src_port": "out-xlr3",
            "dst_device_id": box2["id"],
            "dst_port": "in-xlr3",
        },
    )
    node = await _node(client, h, api, ch["id"])
    res = await client.patch(
        f"{api}/graph/devices/{ch['id']}",
        json={"attributes": {"source_device_id": mic["id"]}, "expected_revision": node["revision"]},
        headers=h,
    )
    assert res.status_code < 300, res.text
    return api, lst, ch, box, box2, mic


async def _node(client, h, api, node_id):
    graph = (await client.get(f"{api}/graph", headers=h)).json()
    return next(d for d in graph["devices"] if d["id"] == node_id)


async def _state(client, h, api, ch_id, mic_id):
    """The channel's points and dsp_source, and the mic's edge (its port and socket)."""
    graph = (await client.get(f"{api}/graph", headers=h)).json()
    node = next(d for d in graph["devices"] if d["id"] == ch_id)
    source = next(
        (
            e
            for e in graph["edges"]
            if e["src_device_id"] == mic_id and (e["attributes"] or {}).get("channel_source")
        ),
        None,
    )
    points = sorted(node["attributes"].get("points") or [], key=lambda p: p["position"])
    return points, node["attributes"].get("dsp_source"), source


async def _soft(client, h, api, ch_id, ref):
    res = await client.put(f"{api}/channels/{ch_id}/soft-patch", json=ref, headers=h)
    assert res.status_code == 200, res.text


@pytest.mark.asyncio
async def test_the_soft_patch_writes_the_exact_socket_onto_its_hop_and_edge(auth_headers):
    h = auth_headers
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        api, _, ch, box, box2, mic = await _setup(client, h)

        await _soft(
            client, h, api, ch["id"], {"device_id": box["id"], "port_id": "in-xlr3", "socket": 5}
        )
        points, dsp, source = await _state(client, h, api, ch["id"], mic["id"])
        assert [
            (p["device_id"], p["in_port"], p["in_socket"], p["patch_label"]) for p in points
        ] == [(box["id"], "in-xlr3", 5, "In 5")]
        assert dsp == {"device_id": box["id"], "port_id": "in-xlr3", "socket": 5}
        # the mic's cable lands on that socket
        assert (source["dst_device_id"], source["dst_port"]) == (box["id"], "in-xlr3")
        assert source["attributes"]["dst_socket"] == 5

        # moving the socket on the same stagebox moves the hop's socket, not a second hop
        await _soft(
            client, h, api, ch["id"], {"device_id": box["id"], "port_id": "in-xlr3", "socket": 7}
        )
        points, dsp, source = await _state(client, h, api, ch["id"], mic["id"])
        assert [(p["in_socket"], p["patch_label"]) for p in points] == [(7, "In 7")]
        assert source["attributes"]["dst_socket"] == 7

        # moving to another stagebox replaces the hop
        await _soft(
            client, h, api, ch["id"], {"device_id": box2["id"], "port_id": "in-xlr3", "socket": 2}
        )
        points, dsp, source = await _state(client, h, api, ch["id"], mic["id"])
        assert [(p["device_id"], p["in_socket"]) for p in points] == [(box2["id"], 2)]
        assert source["dst_device_id"] == box2["id"]
        assert source["attributes"]["dst_socket"] == 2

        # clearing the soft patch removes the hop it made, and with it the socket
        await _soft(client, h, api, ch["id"], None)
        points, dsp, _ = await _state(client, h, api, ch["id"], mic["id"])
        assert points == [] and dsp is None


@pytest.mark.asyncio
async def test_an_exact_socket_on_a_user_made_strip_hop_is_the_soft_patch(auth_headers):
    """A hop the user made with an exact socket on the strip side *is* the soft patch, and
    clearing the soft patch clears it (the hop holds the old socket, so it goes, as a relabelled
    hop always did). Nothing is left behind that would bring the soft patch back on a sync."""
    h = auth_headers
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        api, _, ch, box, _, mic = await _setup(client, h)
        res = await client.post(
            f"{api}/channels/{ch['id']}/patch-points",
            json={
                "device_id": box["id"],
                "connector": "xlr3",
                "in_port": "in-xlr3",
                "in_socket": 4,
            },
            headers=h,
        )
        assert res.status_code < 300, res.text
        points, dsp, _ = await _state(client, h, api, ch["id"], mic["id"])
        # an exact socket on the strip-side hop *is* the soft patch
        assert dsp == {"device_id": box["id"], "port_id": "in-xlr3", "socket": 4}
        assert "soft_patch" not in points[0]

        await _soft(client, h, api, ch["id"], None)
        points, dsp, source = await _state(client, h, api, ch["id"], mic["id"])
        assert dsp is None
        assert points == []
        # a sync does not bring it back
        res = await client.post(f"{api}/graph/backfill", headers=h)
        assert res.status_code == 200, res.text
        _, dsp, _ = await _state(client, h, api, ch["id"], mic["id"])
        assert dsp is None


@pytest.mark.asyncio
async def test_a_chain_socket_on_the_strip_side_hop_is_the_soft_patch_the_grid_shows(auth_headers):
    h = auth_headers
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        api, lst, ch, box, _, _ = await _setup(client, h)
        res = await client.put(
            f"{api}/graph/channels/{ch['id']}/chain",
            json={
                "steps": [
                    {
                        "device_id": box["id"],
                        "connector": "xlr3",
                        "in_port": "in-xlr3",
                        "in_socket": 11,
                    }
                ]
            },
            headers=h,
        )
        assert res.status_code < 300, res.text
        view = (await client.get(f"{api}/channel-lists/{lst['id']}/soft-patch", headers=h)).json()
        socket = next(
            s
            for s in view["sockets"]
            if s["device_id"] == box["id"] and s["port_id"] == "in-xlr3" and s["socket"] == 11
        )
        assert ch["id"] in (socket.get("dsp_source_channel_ids") or [])


@pytest.mark.asyncio
async def test_relabelling_the_soft_hop_moves_its_socket(auth_headers):
    """A surface that edits only the label ("In 9") still moves the socket; without this the
    stored in_socket would win and the next sync would quietly put the old label back."""
    h = auth_headers
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        api, _, ch, box, _, mic = await _setup(client, h)
        await _soft(
            client, h, api, ch["id"], {"device_id": box["id"], "port_id": "in-xlr3", "socket": 5}
        )
        points, _, _ = await _state(client, h, api, ch["id"], mic["id"])
        res = await client.patch(
            f"{api}/channels/{ch['id']}/patch-points/{points[0]['point_id']}",
            json={"patch_label": "Input 9", "expected_revision": points[0]["revision"]},
            headers=h,
        )
        assert res.status_code == 200, res.text
        points, dsp, source = await _state(client, h, api, ch["id"], mic["id"])
        assert dsp["socket"] == 9
        assert points[0]["in_socket"] == 9
        assert source["attributes"]["dst_socket"] == 9
        # a label that keeps the number but adds a note is left as typed
        res = await client.patch(
            f"{api}/channels/{ch['id']}/patch-points/{points[0]['point_id']}",
            json={"patch_label": "In 9 (kick)", "expected_revision": points[0]["revision"]},
            headers=h,
        )
        assert res.status_code == 200, res.text
        points, dsp, _ = await _state(client, h, api, ch["id"], mic["id"])
        assert points[0]["patch_label"] == "In 9 (kick)"
        assert dsp["socket"] == 9


@pytest.mark.asyncio
async def test_a_soft_hop_saved_before_sockets_existed_heals_on_the_next_sync(auth_headers):
    """Old data: dsp_source plus a hop that only says "In 6". One sync stamps the exact socket on
    the hop (and the edge), with no migration needed for the drawing to be right."""
    h = auth_headers
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        api, _, ch, box, _, mic = await _setup(client, h)
        await _soft(
            client, h, api, ch["id"], {"device_id": box["id"], "port_id": "in-xlr3", "socket": 6}
        )
        # turn the stored hop back into its pre-#263 shape
        async with db_mod.SessionLocal() as db:
            node = await db.get(GraphDevice, uuid.UUID(ch["id"]))
            attrs = dict(node.attributes)
            attrs["points"] = [
                {k: v for k, v in p.items() if k not in ("in_port", "in_socket")}
                for p in attrs["points"]
            ]
            node.attributes = attrs
            await db.commit()
        res = await client.post(f"{api}/graph/backfill", headers=h)
        assert res.status_code == 200, res.text
        points, dsp, source = await _state(client, h, api, ch["id"], mic["id"])
        assert (points[0]["in_port"], points[0]["in_socket"]) == ("in-xlr3", 6)
        assert dsp == {"device_id": box["id"], "port_id": "in-xlr3", "socket": 6}
        assert source["attributes"]["dst_socket"] == 6


@pytest.mark.asyncio
async def test_bus_endpoints_and_chain_out_sockets_agree(auth_headers):
    """A bus soft-patched to a stagebox return puts that exact out socket on its chain hop, and an
    out socket picked on a bus chain step becomes the bus's endpoint."""
    h = auth_headers
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        api, lst, _, box, _, _ = await _setup(client, h)

        async def bus(name):
            res = await client.post(
                f"{api}/channel-lists/{lst['id']}/outputs", json={"name": name}, headers=h
            )
            assert res.status_code < 300, res.text
            return res.json()

        async def bus_node(bus_id):
            return await _node(client, h, api, bus_id)

        mon = await bus("Mon 1")
        res = await client.put(
            f"{api}/outputs/{mon['id']}/soft-patch",
            json={"device_id": box["id"], "port_id": "out-xlr3", "socket": 3},
            headers=h,
        )
        assert res.status_code == 200, res.text
        hop = next(
            p
            for p in (await bus_node(mon["id"]))["attributes"]["points"]
            if p["device_id"] == box["id"]
        )
        assert (hop["out_port"], hop["out_socket"], hop["patch_label"]) == ("out-xlr3", 3, "Out 3")

        mon2 = await bus("Mon 2")
        res = await client.put(
            f"{api}/graph/outputs/{mon2['id']}/chain",
            json={"steps": [{"device_id": box["id"], "out_port": "out-xlr3", "out_socket": 8}]},
            headers=h,
        )
        assert res.status_code < 300, res.text
        endpoints = (await bus_node(mon2["id"]))["attributes"].get("out_endpoints") or []
        assert [r["socket"] for e in endpoints for r in e["refs"]] == [8]
        assert endpoints[0]["refs"][0]["port_id"] == "out-xlr3"
