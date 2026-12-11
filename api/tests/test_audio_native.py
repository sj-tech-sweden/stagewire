"""Channel lists, channels, outputs and patch points on the graph: no legacy tables behind them.

The legacy endpoints and the graph endpoints write the same nodes; the patch edges are drawn from
the points, and the ids other things hold (plot links, a device's sound list) stay valid."""

from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

BASE = "/api/v1"


async def _setup(client, h):
    job_id = (await client.post(f"{BASE}/jobs", json={"title": "Audio"}, headers=h)).json()["id"]
    api = f"{BASE}/jobs/{job_id}"

    async def post(path, body):
        res = await client.post(f"{api}/{path}", json=body, headers=h)
        assert res.status_code == 201, res.text
        return res.json()

    lst = await post("channel-lists", {"name": "FOH"})
    ch = await post(
        f"channel-lists/{lst['id']}/channels", {"channel_number": 1, "source_label": "Vox"}
    )
    box = await post("devices", {"name": "Stagebox", "device_type": "analog_stagebox"})
    desk = await post("devices", {"name": "Desk", "device_type": "mixer"})
    return job_id, api, post, lst, ch, box, desk


async def _graph(client, h, api):
    return (await client.get(f"{api}/graph", headers=h)).json()


@pytest.mark.asyncio
async def test_lists_channels_and_points_are_nodes_and_their_edges_follow_the_points(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        graph = await _graph(client, h, api)
        nodes = {d["id"]: d for d in graph["devices"]}
        # a new row's id is its node id; there is no legacy ref behind the node
        assert nodes[lst["id"]]["kind"] == "channel_list" and nodes[lst["id"]]["legacy_ref"] is None
        node = nodes[ch["id"]]
        assert (node["kind"], node["name"], node["position"], node["legacy_ref"]) == (
            "channel",
            "Vox",
            1,
            None,
        )
        assert node["attributes"]["list_id"] == lst["id"] and node["attributes"]["points"] == []

        first = await post(
            f"channels/{ch['id']}/patch-points", {"device_id": box["id"], "connector": "XLR"}
        )
        second = await post(
            f"channels/{ch['id']}/patch-points", {"device_id": desk["id"], "position": 1}
        )
        edges = [e for e in (await _graph(client, h, api))["edges"] if e["signal"] == "audio"]
        ordered = sorted(edges, key=lambda e: e["attributes"]["position"])
        assert [e["attributes"]["point_id"] for e in ordered] == [
            first["id"],
            second["id"],
        ]
        assert [(e["src_device_id"], e["dst_device_id"]) for e in ordered] == [
            (box["id"], desk["id"]),
            (desk["id"], ch["id"]),
        ]
        # a point edit is the point's own revision; a stale one is a conflict
        res = await client.patch(
            f"{api}/channels/{ch['id']}/patch-points/{first['id']}",
            json={"patch_label": "In 1", "expected_revision": first["revision"]},
            headers=h,
        )
        assert res.status_code == 200 and res.json()["revision"] == first["revision"] + 1
        stale = await client.patch(
            f"{api}/channels/{ch['id']}/patch-points/{first['id']}",
            json={"patch_label": "again", "expected_revision": first["revision"]},
            headers=h,
        )
        assert stale.status_code == 409
        edge = next(
            e
            for e in (await _graph(client, h, api))["edges"]
            if e["attributes"]["point_id"] == first["id"]
        )
        assert edge["attributes"]["patch_label"] == "In 1"

        # a device with patch points cannot be removed; without them it can
        busy = await client.delete(f"{api}/devices/{box['id']}", headers=h)
        assert busy.status_code == 409
        res = await client.delete(
            f"{api}/channels/{ch['id']}/patch-points/{first['id']}",
            params={"expected_revision": 2},
            headers=h,
        )
        assert res.status_code == 204
        assert (await client.delete(f"{api}/devices/{box['id']}", headers=h)).status_code == 204


@pytest.mark.asyncio
async def test_channel_source_and_patch_points_form_one_upstream_path(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        mic = (
            await client.post(
                f"{api}/graph/devices",
                json={
                    "domain": "audio",
                    "kind": "mic",
                    "name": "Mic",
                    "ports": [
                        {
                            "id": "out-xlr3",
                            "direction": "out",
                            "signal": "audio",
                            "connector": "xlr3",
                        }
                    ],
                },
                headers=h,
            )
        ).json()
        old_edge = await client.post(
            f"{api}/graph/edges",
            json={
                "signal": "audio",
                "src_device_id": mic["id"],
                "src_port": "out-xlr3",
                "dst_device_id": ch["id"],
                "dst_port": "in",
                "channels": 1,
            },
            headers=h,
        )
        assert old_edge.status_code == 201, old_edge.text
        channel_node = next(
            node for node in (await _graph(client, h, api))["devices"] if node["id"] == ch["id"]
        )
        updated = await client.patch(
            f"{api}/graph/devices/{ch['id']}",
            json={
                "attributes": {"source_device_id": mic["id"]},
                "expected_revision": channel_node["revision"],
            },
            headers=h,
        )
        assert updated.status_code == 200, updated.text
        await post(
            f"channels/{ch['id']}/patch-points", {"device_id": box["id"], "connector": "XLR"}
        )
        await post(f"channels/{ch['id']}/patch-points", {"device_id": desk["id"], "position": 1})

        edges = (await _graph(client, h, api))["edges"]
        source = next(e for e in edges if e["attributes"].get("channel_source"))
        assert (source["src_device_id"], source["dst_device_id"]) == (mic["id"], box["id"])
        assert not any(
            e["src_device_id"] == mic["id"] and e["dst_device_id"] == ch["id"] for e in edges
        )
        ordered = sorted(
            (e for e in edges if e["attributes"].get("chain") == ch["id"]),
            key=lambda e: e["attributes"]["position"],
        )
        assert [(e["src_device_id"], e["dst_device_id"]) for e in ordered] == [
            (box["id"], desk["id"]),
            (desk["id"], ch["id"]),
        ]


@pytest.mark.asyncio
async def test_two_channels_share_a_stereo_linebox_one_output_each(auth_headers):
    """A stereo DI is one device for two channels: L and R leave from its own outputs, in channel
    order unless a channel picks its output, and another list on the same device (a split) still
    starts from the first output."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        ch2 = await post(
            f"channel-lists/{lst['id']}/channels", {"channel_number": 2, "source_label": "Kb R"}
        )
        mon = await post("channel-lists", {"name": "MON"})
        mon1 = await post(
            f"channel-lists/{mon['id']}/channels", {"channel_number": 1, "source_label": "Kb"}
        )
        xlr = {"direction": "out", "signal": "audio", "connector": "xlr3"}
        linebox = (
            await client.post(
                f"{api}/graph/devices",
                json={
                    "domain": "audio",
                    "kind": "di",
                    "name": "Stereo DI",
                    "ports": [{"id": "out-l", **xlr}, {"id": "out-r", **xlr}],
                },
                headers=h,
            )
        ).json()

        async def link(channel_id, **attrs):
            node = next(
                d for d in (await _graph(client, h, api))["devices"] if d["id"] == channel_id
            )
            res = await client.patch(
                f"{api}/graph/devices/{channel_id}",
                json={
                    "attributes": {"source_device_id": linebox["id"], **attrs},
                    "expected_revision": node["revision"],
                },
                headers=h,
            )
            assert res.status_code == 200, res.text

        async def outputs():
            edges = (await _graph(client, h, api))["edges"]
            return {
                e["attributes"]["channel_id"]: e["src_port"]
                for e in edges
                if e["attributes"].get("channel_source") and e["src_device_id"] == linebox["id"]
            }

        for channel_id in (ch["id"], ch2["id"], mon1["id"]):
            await link(channel_id)
        assert await outputs() == {ch["id"]: "out-l", ch2["id"]: "out-r", mon1["id"]: "out-l"}

        # channel 1 picks R: channel 2 takes the output left over
        await link(ch["id"], source_port="out-r")
        assert await outputs() == {ch["id"]: "out-r", ch2["id"]: "out-l", mon1["id"]: "out-l"}
        # an output the device does not have is ignored
        await link(ch["id"], source_port="gone")
        assert (await outputs())[ch["id"]] == "out-l"


@pytest.mark.asyncio
async def test_one_port_with_two_channels_feeds_two_channels_via_sockets(auth_headers):
    """Regression: a DI "2x XLR out" is stored as ONE port with ``channels: 2``. Both channels must
    leave from it, each on its own socket (``src_socket``), and a non-XLR audio out also counts."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        ch2 = await post(
            f"channel-lists/{lst['id']}/channels", {"channel_number": 2, "source_label": "Kb R"}
        )
        di = (
            await client.post(
                f"{api}/graph/devices",
                json={
                    "domain": "audio",
                    "kind": "di",
                    "name": "DI 2ch",
                    "ports": [
                        {
                            "id": "out-xlr",
                            "direction": "out",
                            "signal": "audio",
                            "connector": "xlr3",
                            "channels": 2,
                        }
                    ],
                },
                headers=h,
            )
        ).json()
        for channel in (ch, ch2):
            node = next(
                d for d in (await _graph(client, h, api))["devices"] if d["id"] == channel["id"]
            )
            res = await client.patch(
                f"{api}/graph/devices/{channel['id']}",
                json={
                    "attributes": {"source_device_id": di["id"]},
                    "expected_revision": node["revision"],
                },
                headers=h,
            )
            assert res.status_code == 200, res.text
        edges = (await _graph(client, h, api))["edges"]
        used = {
            e["attributes"]["channel_id"]: (e["src_port"], e["attributes"].get("src_socket"))
            for e in edges
            if e["attributes"].get("channel_source") and e["src_device_id"] == di["id"]
        }
        assert used == {ch["id"]: ("out-xlr", 1), ch2["id"]: ("out-xlr", 2)}


def test_source_outputs_expand_sockets_and_accept_non_xlr():
    from types import SimpleNamespace

    from app.domains.graph.audio_native import source_outputs

    device = SimpleNamespace(
        ports=[
            {"id": "out-jack", "direction": "out", "connector": "trs", "channels": 2},
            {"id": "out-xlr", "direction": "out", "connector": "xlr3", "channels": 2},
            {"id": "in-x", "direction": "in", "connector": "xlr3"},
            {"id": "out-dmx", "direction": "out", "signal": "dmx"},
        ]
    )
    assert [o["id"] for o in source_outputs(device)] == [
        "out-xlr:1",
        "out-xlr:2",
        "out-jack:1",
        "out-jack:2",
    ]


@pytest.mark.asyncio
async def test_a_channel_is_a_two_way_node_and_a_non_forced_edge_can_end_on_it(auth_headers):
    """A channel is the true endpoint of the signal chain: it exposes both an `in` port (where a
    source such as a mic or a digital stagebox terminates) and the existing `out` port (toward the
    mix). Because the `in` port now exists, a normal (non-forced) audio edge can land on a channel
    node rather than needing the legacy force-bypass used by the mic auto-connect path."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        # a second channel so we can patch one channel's output into another's input
        ch2 = await post(
            f"channel-lists/{lst['id']}/channels",
            {"channel_number": 2, "source_label": "Gtr"},
        )
        nodes = {d["id"]: d for d in (await _graph(client, h, api))["devices"]}
        chan = nodes[ch["id"]]
        # the channel node carries both an input and an output port
        port_ids = {p["id"] for p in chan["ports"]}
        assert {"in", "out"} <= port_ids
        assert {p["direction"] for p in chan["ports"] if p["id"] == "in"} == {"in"}
        assert {p["direction"] for p in chan["ports"] if p["id"] == "out"} == {"out"}

        # a non-forced edge that terminates on the channel node's `in` port is accepted
        res = await client.post(
            f"{api}/graph/edges",
            json={
                "signal": "audio",
                "src_device_id": ch["id"],
                "src_port": "out",
                "dst_device_id": ch2["id"],
                "dst_port": "in",
                "channels": 1,
            },
            headers=h,
        )
        assert res.status_code == 201, res.text
        edge = res.json()
        assert edge["src_device_id"] == ch["id"] and edge["src_port"] == "out"
        assert edge["dst_device_id"] == ch2["id"] and edge["dst_port"] == "in"


@pytest.mark.asyncio
async def test_a_mic_lands_on_one_socket_of_a_stagebox_and_a_socket_takes_one_cable(auth_headers):
    """A multi-channel input port is a row of physical sockets. An edge names the socket it lands
    on (attributes.dst_socket); a socket outside the port, or one already cabled, is refused even
    when the connection is forced."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        stagebox = (
            await client.post(
                f"{api}/devices",
                json={
                    "name": "Stage",
                    "device_type": "analog_stagebox",
                    "ports": [{"direction": "in", "connector": "XLR3", "count": 32}],
                },
                headers=h,
            )
        ).json()
        mic = (
            await client.post(
                f"{api}/devices",
                json={
                    "name": "SM58",
                    "device_type": "other",
                    "ports": [{"direction": "out", "connector": "XLR3", "count": 1}],
                },
                headers=h,
            )
        ).json()
        devices = (await _graph(client, h, api))["devices"]
        mic_node = next(d for d in devices if d["id"] == mic["id"])
        assert mic_node["ports"][0]["id"] == "out-xlr3"

        def cable(socket, force=False):
            return client.post(
                f"{api}/graph/edges",
                json={
                    "signal": "audio",
                    "src_device_id": mic["id"],
                    "src_port": "out-xlr3",
                    "dst_device_id": stagebox["id"],
                    "dst_port": "in-xlr3",
                    "channels": 1,
                    "attributes": {"dst_socket": socket},
                },
                headers=h,
                params={"force": force},
            )

        res = await cable(5)
        assert res.status_code == 201, res.text
        assert res.json()["attributes"]["dst_socket"] == 5

        taken = await cable(5, force=True)
        assert taken.status_code == 422
        assert taken.json()["detail"]["issues"][0]["code"] == "socket_in_use"

        missing = await cable(33, force=True)
        assert missing.status_code == 422
        assert missing.json()["detail"]["issues"][0]["code"] == "socket_range"

        # the mic has one output and is already cabled, so a second socket is refused on the source
        second = await cable(6)
        assert second.status_code == 422
        assert second.json()["detail"]["issues"][0]["code"] == "port_in_use"


@pytest.mark.asyncio
async def test_connect_anyway_cannot_save_an_edge_to_a_port_the_device_does_not_have(auth_headers):
    """A forced edge may bypass a connector or capacity mismatch, but never a port the device does
    not have: that cable would show in the signal flow under a port name that is not on the device
    (the "Ch 2 out-xlr3" case). The same forced edge to a real port is still accepted."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        ch2 = await post(
            f"channel-lists/{lst['id']}/channels",
            {"channel_number": 2, "source_label": "Gtr"},
        )
        bogus = {
            "signal": "audio",
            "src_device_id": ch2["id"],
            "src_port": "out-xlr3",
            "dst_device_id": ch["id"],
            "dst_port": "in",
            "channels": 1,
        }
        res = await client.post(f"{api}/graph/edges", json=bogus, headers=h, params={"force": True})
        assert res.status_code == 422, res.text
        assert res.json()["detail"]["issues"][0]["code"] == "unknown_port"

        real = {**bogus, "src_port": "out"}
        res = await client.post(f"{api}/graph/edges", json=real, headers=h, params={"force": True})
        assert res.status_code == 201, res.text


@pytest.mark.asyncio
async def test_a_legacy_channel_missing_the_in_port_is_normalised_and_still_accepts_an_edge(
    auth_headers,
):
    """Channels created before the `in` port was introduced only stored an `out` port. The `in`
    port must be derived at read/validation time (not trusted from the stored column), so such a
    channel still validates as a connection endpoint and shows both ports in the graph."""
    from app.core import db as db_mod
    from app.domains.graph.models import GraphDevice

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        # a second channel (fresh, has both ports) to use as the source of the edge
        ch2 = await post(
            f"channel-lists/{lst['id']}/channels",
            {"channel_number": 2, "source_label": "Gtr"},
        )
        # simulate legacy data: strip the channel's stored `in` port
        async with db_mod.SessionLocal() as db:
            node = await db.get(GraphDevice, UUID(ch["id"]))
            node.ports = [p for p in node.ports if p["id"] != "in"]
            await db.commit()

        # the graph read derives the missing `in` port
        nodes = {d["id"]: d for d in (await _graph(client, h, api))["devices"]}
        assert {p["id"] for p in nodes[ch["id"]]["ports"]} == {"in", "out"}

        # and a non-forced edge into the channel's `in` is accepted despite the stale storage
        res = await client.post(
            f"{api}/graph/edges",
            json={
                "signal": "audio",
                "src_device_id": ch2["id"],
                "src_port": "out",
                "dst_device_id": ch["id"],
                "dst_port": "in",
                "channels": 1,
            },
            headers=h,
        )
        assert res.status_code == 201, res.text


@pytest.mark.asyncio
async def test_an_output_chain_branches_and_deleting_a_point_hands_its_children_up(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, console, amp = await _setup(client, h)
        await post("devices", {"name": "Spk", "device_type": "speaker"})
        out = await post(f"channel-lists/{lst['id']}/outputs", {"name": "Mon 1"})
        g = f"{api}/graph"
        nodes = {d["name"]: d for d in (await _graph(client, h, api))["devices"]}
        res = await client.put(
            f"{g}/outputs/{out['id']}/chain",
            json={
                "steps": [
                    {"device_id": nodes["Desk"]["id"]},
                    {"device_id": nodes["Stagebox"]["id"], "parent_index": 0},
                    {"device_id": nodes["Spk"]["id"], "parent_index": 1, "parallel": True},
                ]
            },
            headers=h,
        )
        assert res.status_code == 200, res.text
        edges = (await _graph(client, h, api))["edges"]
        names = {d["id"]: d["name"] for d in (await _graph(client, h, api))["devices"]}
        path = {(names[e["src_device_id"]], names[e["dst_device_id"]]) for e in edges}
        assert path == {("Desk", "Mon 1"), ("Mon 1", "Stagebox"), ("Stagebox", "Spk")}
        legacy = (await client.get(f"{api}/channel-lists", headers=h)).json()[0]["outputs"][0]
        assert [p["parallel"] for p in legacy["points"]] == [False, False, True]
        assert legacy["points"][2]["parent_id"] == legacy["points"][1]["id"]

        # deleting the middle edge removes its point; the speaker moves up to the bus
        middle = next(e for e in edges if names[e["dst_device_id"]] == "Stagebox")
        res = await client.delete(
            f"{g}/edges/{middle['id']}", params={"expected_revision": middle["revision"]}, headers=h
        )
        assert res.status_code == 204
        legacy = (await client.get(f"{api}/channel-lists", headers=h)).json()[0]["outputs"][0]
        assert len(legacy["points"]) == 2
        assert legacy["points"][1]["parent_id"] == legacy["points"][0]["id"]


@pytest.mark.asyncio
async def test_deleting_a_list_takes_its_rows_and_clears_what_pointed_at_it(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        await post(f"channels/{ch['id']}/patch-points", {"device_id": box["id"]})
        await post(f"channel-lists/{lst['id']}/outputs", {"name": "Main"})
        res = await client.patch(
            f"{api}/devices/{desk['id']}", json={"sound_list_id": lst["id"]}, headers=h
        )
        assert res.status_code == 200, res.text
        el = (
            await client.post(
                f"{api}/plot-elements",
                json={"element_type": "microphone", "linked_channel_id": ch["id"]},
                headers=h,
            )
        ).json()

        # the element's link goes when the channel does (what the foreign key's SET NULL did)
        fresh = (await client.get(f"{api}/channel-lists", headers=h)).json()[0]["channels"][0]
        res = await client.delete(
            f"{api}/channels/{ch['id']}", params={"expected_revision": fresh["revision"]}, headers=h
        )
        assert res.status_code == 204, res.text
        rows = (await client.get(f"{api}/plot-elements", headers=h)).json()
        assert next(r for r in rows if r["id"] == el["id"])["linked_channel_id"] is None

        assert (
            await client.delete(f"{api}/channel-lists/{lst['id']}", headers=h)
        ).status_code == 204
        graph = await _graph(client, h, api)
        assert not [
            d for d in graph["devices"] if d["kind"] in ("channel_list", "channel", "output")
        ]
        assert not [e for e in graph["edges"] if e["signal"] == "audio"]
        devices = (await client.get(f"{api}/devices", headers=h)).json()
        assert next(d for d in devices if d["id"] == desk["id"])["sound_list_id"] is None


@pytest.mark.asyncio
async def test_a_graph_rename_is_the_label_and_a_position_is_the_number(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)
        node = {d["id"]: d for d in (await _graph(client, h, api))["devices"]}[ch["id"]]
        res = await client.patch(
            f"{api}/graph/devices/{node['id']}",
            json={
                "name": "Lead vox",
                "position": 7,
                "attributes": {"phantom_power": None},
                "expected_revision": node["revision"],
            },
            headers=h,
        )
        assert res.status_code == 200, res.text
        row = (await client.get(f"{api}/channel-lists", headers=h)).json()[0]["channels"][0]
        assert (row["source_label"], row["channel_number"], row["phantom_power"]) == (
            "Lead vox",
            7,
            False,  # a null keeps the old column's default
        )
        assert res.json()["name"] == "Lead vox" and res.json()["position"] == 7


@pytest.mark.asyncio
async def test_channel_reads_show_the_defaults_that_writes_store(auth_headers):
    # The client merges a stale edit against the row it last read. If the read omitted a default
    # that the write stores, a concurrent edit to that key would look like a conflict.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, api, post, lst, ch, box, desk = await _setup(client, h)

        node = {d["id"]: d for d in (await _graph(client, h, api))["devices"]}[ch["id"]]
        assert node["attributes"]["instrument_group"] == "other"
        assert node["attributes"]["phantom_power"] is False

        res = await client.patch(
            f"{api}/graph/devices/{ch['id']}",
            json={"attributes": {"performer_name": "Anna"}, "expected_revision": node["revision"]},
            headers=h,
        )
        assert res.status_code == 200, res.text
        assert res.json()["attributes"]["instrument_group"] == "other"
        node = {d["id"]: d for d in (await _graph(client, h, api))["devices"]}[ch["id"]]
        assert node["attributes"]["instrument_group"] == "other"
        assert node["attributes"]["performer_name"] == "Anna"
