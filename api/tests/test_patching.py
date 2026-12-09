"""One patch operation and one socket rule for every surface (issue #263, section 3).

Whether a patch is made in the soft patch grid, the chain editor, the inspector (``POST
/graph/patch``) or the drawer (``POST /graph/edges``), it lands on the same chain point and is
checked against the same occupancy:

- an input socket hears one physical source: strips that share it with the same upstream (or none
  of their own) are a split source and allowed; a different upstream is a 409;
- an output socket is driven by one direct out or bus endpoint, and carries one cable;
- a refusal is ``409 {code: "socket_in_use", message, sockets: [{socket, label, occupant}]}``,
  and ``move`` frees the occupant instead.
"""

from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.graph import patching
from app.domains.reports import registry
from app.main import app

BASE = "/api/v1"
PORTS = [
    {"id": "in-xlr3", "direction": "in", "connector": "xlr3", "count": 24},
    {"id": "out-xlr3", "direction": "out", "connector": "xlr3", "count": 24},
]
MIC_PORTS = [{"id": "out-xlr3", "direction": "out", "connector": "xlr3", "count": 1}]


class Job:
    """A job with two wired stageboxes, and helpers to add channels fed by their own mic."""

    def __init__(self, client, h):
        self.client, self.h = client, h

    async def setup(self):
        job = await self.client.post(f"{BASE}/jobs", json={"title": "Patching"}, headers=self.h)
        self.api = f"{BASE}/jobs/{job.json()['id']}"
        self.lst = await self.post("channel-lists", {"name": "FOH"})
        self.box = await self.post(
            "devices", {"name": "AR2412", "device_type": "analog_stagebox", "ports": PORTS}
        )
        self.box2 = await self.post(
            "devices", {"name": "AB168", "device_type": "analog_stagebox", "ports": PORTS}
        )
        # a stagebox is a soft-patch target only once it is wired into the rig
        await self.post(
            "graph/edges",
            {
                "signal": "audio",
                "src_device_id": self.box["id"],
                "src_port": "out-xlr3",
                "dst_device_id": self.box2["id"],
                "dst_port": "in-xlr3",
            },
        )
        return self

    async def post(self, path, body):
        res = await self.client.post(f"{self.api}/{path}", json=body, headers=self.h)
        assert res.status_code < 300, res.text
        return res.json()

    async def graph(self):
        return (await self.client.get(f"{self.api}/graph", headers=self.h)).json()

    async def node(self, node_id):
        return next(d for d in (await self.graph())["devices"] if d["id"] == node_id)

    async def channel(self, number, label, mic=True):
        ch = await self.post(
            f"channel-lists/{self.lst['id']}/channels",
            {"channel_number": number, "source_label": label},
        )
        if not mic:
            return ch, None
        mic_dev = await self.post(
            "devices", {"name": f"Mic {label}", "device_type": "mic", "ports": MIC_PORTS}
        )
        node = await self.node(ch["id"])
        res = await self.client.patch(
            f"{self.api}/graph/devices/{ch['id']}",
            json={
                "attributes": {"source_device_id": mic_dev["id"]},
                "expected_revision": node["revision"],
            },
            headers=self.h,
        )
        assert res.status_code < 300, res.text
        return ch, mic_dev

    def ref(self, socket, box=None, port="in-xlr3"):
        return {"device_id": (box or self.box)["id"], "port_id": port, "socket": socket}

    async def soft(self, ch, ref, move=False):
        return await self.client.put(
            f"{self.api}/channels/{ch['id']}/soft-patch",
            json=ref,
            headers=self.h,
            params={"move": move},
        )

    async def patch(self, body, move=False):
        return await self.client.post(
            f"{self.api}/graph/patch", json={**body, "move": move}, headers=self.h
        )

    async def sockets(self, device):
        res = await self.client.get(
            f"{self.api}/graph/sockets", params={"device_id": device["id"]}, headers=self.h
        )
        assert res.status_code == 200, res.text
        return {(r["port_id"], r["socket"]): r for r in res.json()}


async def _job(client, h):
    return await Job(client, h).setup()


def _in_use(res, label):
    assert res.status_code == 409, res.text
    detail = res.json()["detail"]
    assert detail["code"] == "socket_in_use"
    assert detail["message"]
    assert [s["occupant"]["label"] for s in detail["sockets"]] == [label]
    return detail


async def _read_back(job, ch, mic, socket):
    """The patch as every reader sees it: hop, mic edge, dsp_source, the socket list, the grid."""
    graph = await job.graph()
    node = next(d for d in graph["devices"] if d["id"] == ch["id"])
    hops = [
        (p["device_id"], p.get("in_port"), p.get("in_socket"))
        for p in sorted(node["attributes"]["points"], key=lambda p: p["position"])
    ]
    assert hops == [(job.box["id"], "in-xlr3", socket)]
    assert node["attributes"]["dsp_source"] == job.ref(socket)
    cable = next(
        e
        for e in graph["edges"]
        if e["src_device_id"] == mic["id"] and (e["attributes"] or {}).get("channel_source")
    )
    assert (cable["dst_device_id"], cable["dst_port"]) == (job.box["id"], "in-xlr3")
    assert cable["attributes"]["dst_socket"] == socket
    row = (await job.sockets(job.box))[("in-xlr3", socket)]
    assert {(o["kind"], o["id"]) for o in row["occupants"]} == {("channel", ch["id"])}
    grid = (
        await job.client.get(f"{job.api}/channel-lists/{job.lst['id']}/soft-patch", headers=job.h)
    ).json()
    taken = next(s for s in grid["sockets"] if s["key"] == f"{job.box['id']}:in-xlr3:{socket}")
    assert ch["id"] in taken["dsp_source_channel_ids"]


@pytest.mark.asyncio
@pytest.mark.parametrize("surface", ["soft_patch", "chain", "patch", "auto"])
async def test_the_same_patch_from_every_surface_reads_back_the_same(auth_headers, surface):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        ch, mic = await job.channel(1, "Vox")
        if surface == "soft_patch":
            res = await job.soft(ch, job.ref(3))
        elif surface == "chain":
            res = await client.put(
                f"{job.api}/graph/channels/{ch['id']}/chain",
                json={
                    "steps": [
                        {
                            "device_id": job.box["id"],
                            "in_port": "in-xlr3",
                            "in_socket": 3,
                            "patch_label": "In 3",
                        }
                    ]
                },
                headers=job.h,
            )
        elif surface == "patch":
            res = await job.patch(
                {
                    "src": {"device_id": mic["id"], "port_id": "out-xlr3"},
                    "dst": job.ref(3),
                    "owner": {"kind": "channel", "id": ch["id"]},
                }
            )
        else:
            res = await client.post(
                f"{job.api}/channel-lists/{job.lst['id']}/soft-patch/auto",
                json={
                    "field": "dsp_source",
                    "channel_ids": [ch["id"]],
                    "device_id": job.box["id"],
                    "port_id": "in-xlr3",
                    "start_socket": 3,
                },
                headers=job.h,
            )
        assert res.status_code < 300, res.text
        await _read_back(job, ch, mic, 3)


@pytest.mark.asyncio
async def test_an_input_hears_one_source_but_may_be_split(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        ch1, _ = await job.channel(1, "Kick")
        ch2, _ = await job.channel(2, "Snare")
        ch3, _ = await job.channel(3, "Kick Mon", mic=False)
        assert (await job.soft(ch1, job.ref(3))).status_code == 200

        # another mic on the same stagebox input: refused, naming who has it
        detail = _in_use(await job.soft(ch2, job.ref(3)), "Ch 1 Kick")
        assert detail["sockets"][0]["socket"] == job.ref(3)
        assert detail["sockets"][0]["occupant"]["kind"] == "channel"
        assert "Ch 2" not in str((await job.node(ch2["id"]))["attributes"].get("dsp_source"))

        # a strip with no source of its own reads the same input: a split source
        split = await job.soft(ch3, job.ref(3))
        assert split.status_code == 200, split.text
        assert [s["channel_id"] for s in split.json()["shared_with"]] == [ch1["id"]]
        assert (await job.sockets(job.box))[("in-xlr3", 3)]["shared"] is True

        # move: Snare takes the input and Kick lets go of it (its hop and soft patch with it)
        moved = await job.soft(ch2, job.ref(3), move=True)
        assert moved.status_code == 200, moved.text
        kick = (await job.node(ch1["id"]))["attributes"]
        assert kick.get("dsp_source") is None
        assert not any(p.get("in_socket") == 3 for p in kick.get("points") or [])
        assert (await job.node(ch2["id"]))["attributes"]["dsp_source"] == job.ref(3)


@pytest.mark.asyncio
async def test_an_output_socket_is_driven_by_one_direct_out_or_bus(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        ch, _ = await job.channel(1, "Vox")
        bus = await job.post(f"channel-lists/{job.lst['id']}/outputs", {"name": "Mon 1"})
        out = job.ref(2, port="out-xlr3")
        res = await client.put(f"{job.api}/channels/{ch['id']}/direct-out", json=out, headers=job.h)
        assert res.status_code == 200, res.text

        taken = await client.put(
            f"{job.api}/outputs/{bus['id']}/soft-patch", json=out, headers=job.h
        )
        detail = _in_use(taken, "Ch 1 Vox")
        assert detail["message"] == "That socket is already used by Vox (Ch 1)"

        moved = await client.put(
            f"{job.api}/outputs/{bus['id']}/soft-patch",
            json=out,
            headers=job.h,
            params={"move": True},
        )
        assert moved.status_code == 200, moved.text
        assert (await job.node(ch["id"]))["attributes"].get("direct_out") is None

        # and the other way round, through the bulk endpoint (the structured 409 survives it)
        bulk = await client.put(
            f"{job.api}/channel-lists/{job.lst['id']}/soft-patch/bulk",
            json={"field": "direct_out", "assignments": [{"channel_id": ch["id"], "ref": out}]},
            headers=job.h,
        )
        detail = _in_use(bulk, "Mon 1")
        assert detail["message"].startswith("That socket is already used by bus Mon 1")


@pytest.mark.asyncio
async def test_a_plain_cable_takes_its_sockets_and_can_be_moved_or_unpatched(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        amp = await job.post(
            "devices",
            {
                "name": "Amp",
                "device_type": "amplifier",
                "ports": [{"id": "in-xlr3", "direction": "in", "connector": "xlr3", "count": 4}],
            },
        )
        cable = {"src": job.ref(4, port="out-xlr3"), "dst": job.ref(1, box=amp)}
        made = await job.patch(cable)
        assert made.status_code == 200, made.text
        edge_id = made.json()["edge_id"]
        edge = next(e for e in (await job.graph())["edges"] if e["id"] == edge_id)
        assert (edge["attributes"]["src_socket"], edge["attributes"]["dst_socket"]) == (4, 1)
        row = (await job.sockets(job.box))[("out-xlr3", 4)]
        assert [o["kind"] for o in row["occupants"]] == ["cable"]
        assert (row["device_name"], row["sockets"], row["direction"]) == ("AR2412", 24, "out")

        # the same output to another amp input: the output already carries a cable
        _in_use(await job.patch({**cable, "dst": job.ref(2, box=amp)}), "AR2412 → Amp")
        # the drawer's edge endpoint answers the same way (only the new rule knows the source
        # side: its own check covers inputs taken by other hand-drawn cables)
        drawn = await client.post(
            f"{job.api}/graph/edges",
            json={
                "signal": "audio",
                "src_device_id": job.box["id"],
                "src_port": "out-xlr3",
                "dst_device_id": amp["id"],
                "dst_port": "in-xlr3",
                "attributes": {"src_socket": 4, "dst_socket": 3},
            },
            headers=job.h,
        )
        _in_use(drawn, "AR2412 → Amp")

        moved = await job.patch({**cable, "dst": job.ref(2, box=amp)}, move=True)
        assert moved.status_code == 200, moved.text
        ids = {e["id"] for e in (await job.graph())["edges"]}
        assert edge_id not in ids and moved.json()["edge_id"] in ids

        gone = await client.delete(
            f"{job.api}/graph/patch",
            params={"device_id": amp["id"], "port_id": "in-xlr3", "socket": 2},
            headers=job.h,
        )
        assert gone.status_code == 200, gone.text
        assert moved.json()["edge_id"] not in {e["id"] for e in (await job.graph())["edges"]}


@pytest.mark.asyncio
async def test_patch_into_a_chain_inserts_the_hop_and_unpatch_frees_the_soft_patch(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        ch, mic = await job.channel(1, "Vox")
        owner = {"kind": "channel", "id": ch["id"]}
        # mic -> AR2412 In 5, then AR2412 Out 5 -> AB168 In 9: two hops, in order
        assert (
            await job.patch(
                {
                    "src": {"device_id": mic["id"], "port_id": "out-xlr3"},
                    "dst": job.ref(5),
                    "owner": owner,
                }
            )
        ).status_code == 200
        res = await job.patch(
            {"src": job.ref(5, port="out-xlr3"), "dst": job.ref(9, box=job.box2), "owner": owner}
        )
        assert res.status_code == 200, res.text
        node = await job.node(ch["id"])
        hops = [
            (p["device_id"], p.get("in_socket"), p.get("out_socket"))
            for p in sorted(node["attributes"]["points"], key=lambda p: p["position"])
        ]
        assert hops == [(job.box["id"], 5, 5), (job.box2["id"], 9, None)]
        # the last hop is the strip's soft patch
        assert node["attributes"]["dsp_source"] == job.ref(9, box=job.box2)
        hop = next(
            e
            for e in (await job.graph())["edges"]
            if e["src_device_id"] == job.box["id"]
            and e["dst_device_id"] == job.box2["id"]
            and (e["attributes"] or {}).get("legacy_ref", "").startswith("channel_patch_points:")
        )
        assert (hop["attributes"]["src_socket"], hop["attributes"]["dst_socket"]) == (5, 9)

        gone = await client.delete(
            f"{job.api}/graph/patch",
            params={"device_id": job.box2["id"], "port_id": "in-xlr3", "socket": 9},
            headers=job.h,
        )
        assert gone.status_code == 200, gone.text
        assert gone.json()["freed"] == [ch["id"]]
        # the hop is gone, so the chain ends at AR2412 In 5 again: that is now the soft patch
        attrs = (await job.node(ch["id"]))["attributes"]
        assert [p["device_id"] for p in attrs["points"]] == [job.box["id"]]
        assert attrs["dsp_source"] == job.ref(5)


@pytest.mark.asyncio
async def test_reports_print_the_same_hop_sockets_as_the_chain(auth_headers):
    """Section 7: the PDF patch sheet and the console sheet read the hop sockets off the chain."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        ch, mic = await job.channel(1, "Vox")
        owner = {"kind": "channel", "id": ch["id"]}
        # mic -> AR2412 In 5, AR2412 Out 2 -> AB168 In 9 (the soft patch)
        for body in (
            {"src": {"device_id": mic["id"], "port_id": "out-xlr3"}, "dst": job.ref(5)},
            {"src": job.ref(2, port="out-xlr3"), "dst": job.ref(9, box=job.box2)},
        ):
            res = await job.patch({**body, "owner": owner})
            assert res.status_code == 200, res.text
        job_id = UUID(job.api.rsplit("/", 1)[1])

    async with db_mod.SessionLocal() as db:
        sheets = (await registry._patch_sheet_context(db, job_id))["patchpoint_sheets"]
        dsp = (await registry._console_dsp_context(db, job_id))["console_dsp"]

    def row(name):
        sheet = next(s for s in sheets if s["name"] == name)
        return next(r for r in sheet["rows"] if r["direction"] == "In")

    # signal order on each hop: where it comes in, then where it leaves
    assert row("AR2412")["patch_label"] == "In 5 → Out 2"
    assert row("AB168")["patch_label"] == "In 9"
    # "From → to" is the cable into each hop: from the mic, then from AR2412's Out 2. The path ends
    # at the soft-patched socket (AB168 In 9): the soft patch to the strip is a separate step
    assert row("AR2412")["patch_assignment"] == "Mic Vox → AR2412 In 5"
    assert row("AB168")["patch_assignment"] == "AR2412 Out 2 → AB168 In 9"
    path = next(r for r in dsp if r["source_label"] == "Vox")["signal_path"]
    assert "AR2412 In 5 → Out 2" in path
    assert "AB168 In 9" in path
    assert path.index("AR2412") < path.index("AB168")


def test_hop_label_keeps_old_labels_and_adds_the_exact_sockets():
    assert patching.hop_in({"in_socket": 4}) == "In 4"
    assert patching.hop_in({"patch_label": "In 4 (kick)", "in_socket": 4}) == "In 4 (kick)"
    assert patching.hop_out({"out_socket": 2}) == "Out 2"
    assert patching.hop_in(None) == patching.hop_out(None) == ""
    assert patching.hop_label({}) == ""
    assert patching.hop_label({"patch_label": "In 5 (kick)"}) == "In 5 (kick)"
    assert patching.hop_label({"in_socket": 3}) == "In 3"
    assert patching.hop_label({"in_socket": 3, "out_socket": 4}) == "In 3 → Out 4"
    assert patching.hop_label({"patch_label": "In 3", "out_socket": 4}) == "In 3 → Out 4"
    assert patching.hop_label({"patch_label": "Out 4", "out_socket": 4}) == "Out 4"


@pytest.mark.asyncio
async def test_a_chain_save_obeys_the_socket_rule(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        ch1, _ = await job.channel(1, "Kick")
        ch2, _ = await job.channel(2, "Snare")
        assert (await job.soft(ch1, job.ref(3))).status_code == 200
        steps = {"steps": [{"device_id": job.box["id"], "in_port": "in-xlr3", "in_socket": 3}]}
        url = f"{job.api}/graph/channels/{ch2['id']}/chain"
        _in_use(await client.put(url, json=steps, headers=job.h), "Ch 1 Kick")
        # nothing was saved
        assert not (await job.node(ch2["id"]))["attributes"].get("points")
        moved = await client.put(url, json=steps, headers=job.h, params={"move": True})
        assert moved.status_code == 200, moved.text
        assert (await job.node(ch1["id"]))["attributes"].get("dsp_source") is None
        assert (await job.node(ch2["id"]))["attributes"]["dsp_source"] == job.ref(3)


@pytest.mark.asyncio
async def test_a_patch_names_a_real_socket(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        for body in (
            {"src": job.ref(1, port="out-xlr3"), "dst": job.ref(25, box=job.box2)},  # no In 25
            {"src": job.ref(1), "dst": job.ref(1, box=job.box2)},  # an input as the source
            {"src": job.ref(1, port="out-xlr3"), "dst": job.ref(1, port="nope", box=job.box2)},
        ):
            assert (await job.patch(body)).status_code == 422


@pytest.mark.asyncio
async def test_video_chains_share_the_rule_and_are_published(auth_headers, monkeypatch):
    """Two video outputs may not leave one router socket; a chain save is sent to open views."""
    from app.domains.graph import lists

    sent = []

    async def capture(job_id, kind, payload):
        sent.append(kind)

    from app.domains.audio import ws

    monkeypatch.setattr(lists, "publish_job_event", capture)
    monkeypatch.setattr(ws, "publish_job_event", capture)  # node upserts import it late
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        video = {"signal": "video", "connector": "bnc", "channels": 16}
        router = await job.post(
            "graph/devices",
            {
                "domain": "video",
                "kind": "router",
                "name": "Router",
                "ports": [
                    {"id": "sdi-in", "direction": "in", **video},
                    {"id": "sdi-out", "direction": "out", **video},
                ],
            },
        )
        screens = [
            await job.post(
                "graph/devices",
                {
                    "domain": "video",
                    "kind": "display",
                    "name": name,
                    "ports": [{"id": "sdi-in", "direction": "in", "signal": "video"}],
                },
            )
            for name in ("Left", "Right")
        ]
        vlist = await job.post("graph/video-lists", {"name": "Video"})

        async def chain(screen, move=False):
            out = await job.post(
                f"graph/video-lists/{vlist['id']}/outputs", {"destination_label": screen["name"]}
            )
            return await client.put(
                f"{job.api}/graph/video-outputs/{out['id']}/chain",
                json={
                    "steps": [
                        {"device_id": router["id"]},
                        {
                            "device_id": screen["id"],
                            "source_port": "sdi-out",
                            "source_socket": 5,
                            "input_port": "sdi-in",
                            "parent_index": 0,
                        },
                    ]
                },
                headers=job.h,
                params={"move": move},
            )

        first = await chain(screens[0])
        assert first.status_code == 200, first.text
        assert "graph.edge.upsert" in sent and "graph.device.upsert" in sent
        _in_use(await chain(screens[1]), "Left")
        assert (await chain(screens[1], move=True)).status_code == 200
        row = (await job.sockets(router))[("sdi-out", 5)]
        assert [o["label"] for o in row["occupants"]] == ["Right"]


def test_old_soft_patches_are_copied_onto_their_hops_once():
    """The migration's copy (section 4): missing sockets filled, existing ones kept, idempotent."""
    from app.domains.graph import patching

    box, desk = "box-1", "desk-1"
    channel = {
        "dsp_source": {"device_id": box, "port_id": "in-xlr3", "socket": 5},
        "points": [
            {"point_id": "a", "position": 0, "device_id": box, "patch_label": "In 5"},
            {"point_id": "b", "position": 1, "device_id": desk},
        ],
    }
    copied = patching.sockets_from_soft_patch("channel", channel)
    assert copied["points"][0] == {
        "point_id": "a",
        "position": 0,
        "device_id": box,
        "patch_label": "In 5",
        "in_port": "in-xlr3",
        "in_socket": 5,
    }
    assert "in_port" not in copied["points"][1]
    assert patching.sockets_from_soft_patch("channel", copied) is None  # a second run: nothing

    # a hop that already names a socket is not overwritten
    chosen = {**channel, "points": [{**channel["points"][0], "in_port": "in-xlr3", "in_socket": 7}]}
    assert patching.sockets_from_soft_patch("channel", chosen) is None

    bus = {
        "out_endpoints": [
            {"id": "e", "refs": [{"device_id": box, "port_id": "out-xlr3", "socket": 3}]}
        ],
        "points": [
            {"point_id": "root", "position": 0, "device_id": desk},
            {
                "point_id": "hop",
                "position": 1,
                "device_id": box,
                "parent_id": "root",
                "soft_patch": True,
            },
        ],
    }
    copied = patching.sockets_from_soft_patch("output", bus)
    hop = copied["points"][1]
    assert (hop["out_port"], hop["out_socket"]) == ("out-xlr3", 3)
    assert patching.sockets_from_soft_patch("output", copied) is None


@pytest.mark.asyncio
async def test_validate_reports_sockets_old_data_uses_twice(auth_headers):
    """Data saved before the rule may hold a clash: it is reported, never silently dropped."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await _job(client, auth_headers)
        clean = (await client.get(f"{job.api}/graph/validate", headers=job.h)).json()
        assert not [i for i in clean if i["code"] == "socket_conflict"]
        ch1, _ = await job.channel(1, "Kick")
        ch2, _ = await job.channel(2, "Snare")
        hop = {
            "point_id": None,
            "position": 0,
            "device_id": job.box["id"],
            "in_port": "in-xlr3",
            "in_socket": 3,
        }
        # a raw attribute write (as old data or an old client would have left it)
        for i, ch in enumerate((ch1, ch2)):
            node = await job.node(ch["id"])
            res = await client.patch(
                f"{job.api}/graph/devices/{ch['id']}",
                json={
                    "attributes": {
                        "points": [{**hop, "point_id": f"00000000-0000-0000-0000-00000000000{i}"}]
                    },
                    "expected_revision": node["revision"],
                },
                headers=job.h,
            )
            assert res.status_code < 300, res.text
        issues = (await client.get(f"{job.api}/graph/validate", headers=job.h)).json()
        conflicts = [i for i in issues if i["code"] == "socket_conflict"]
        # one per edge into the socket (each mic's cable), so the drawer shows it on both rows
        graph = await job.graph()
        into = {
            e["id"]
            for e in graph["edges"]
            if e["dst_device_id"] == job.box["id"] and e["attributes"].get("dst_socket") == 3
        }
        assert len(into) == 2 and {i["edge_id"] for i in conflicts} == into
        for issue in conflicts:
            assert issue["device_id"] == job.box["id"]
            assert "Ch 1 Kick" in issue["message"] and "Ch 2 Snare" in issue["message"]
