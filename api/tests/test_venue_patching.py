"""A venue's Standard Base Rig patches exactly like a job (issue #267).

The venue routes reuse the job's patching core with a ``VenueScope``: the same socket list, the
same socket rule (409 ``socket_in_use``, or ``move``), the same patch / unpatch operation, and
chain hops drawn as cables by ``backfill_venue``. Nothing done in one venue reaches another
venue or a job.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

BASE = "/api/v1"
BOX_PORTS = [
    {"id": "in-xlr3", "direction": "in", "signal": "audio", "connector": "xlr3", "channels": 16},
    {"id": "out-xlr3", "direction": "out", "signal": "audio", "connector": "xlr3", "channels": 8},
]
MIC_PORTS = [
    {"id": "out-xlr3", "direction": "out", "signal": "audio", "connector": "xlr3", "channels": 1}
]


class Venue:
    """A venue rig with a stagebox, two mics and a channel list with two channels."""

    def __init__(self, client, h):
        self.client, self.h = client, h

    async def setup(self, name="Hall"):
        venue = await self.client.post(f"{BASE}/venues", json={"name": name}, headers=self.h)
        assert venue.status_code == 201, venue.text
        self.id = venue.json()["id"]
        self.g = f"{BASE}/venues/{self.id}/graph"
        self.box = await self.device("Box", "digital_stagebox", BOX_PORTS)
        self.mic1 = await self.device("SM58 A", "microphone", MIC_PORTS)
        self.mic2 = await self.device("SM58 B", "microphone", MIC_PORTS)
        self.lst = await self.post("lists", {"name": "House"})
        self.ch1, self.ch2 = await self.post(
            f"lists/{self.lst['id']}/channels/batch",
            [
                {"source_label": "Lectern", "channel_number": 1},
                {"source_label": "Choir", "channel_number": 2},
            ],
        )
        return self

    async def device(self, name, kind, ports):
        return await self.post(
            "devices", {"name": name, "domain": "audio", "kind": kind, "ports": ports}
        )

    async def post(self, path, body):
        res = await self.client.post(f"{self.g}/{path}", json=body, headers=self.h)
        assert res.status_code in (200, 201), res.text
        return res.json()

    def chain(self, channel, mic, socket, *, move=False):
        steps = [
            {"device_id": mic["id"], "out_port": "out-xlr3"},
            {"device_id": self.box["id"], "in_port": "in-xlr3", "in_socket": socket},
        ]
        return self.client.put(
            f"{self.g}/channels/{channel['id']}/chain",
            json={"steps": steps},
            headers=self.h,
            params={"move": move},
        )

    async def sockets(self):
        res = await self.client.get(f"{self.g}/sockets", headers=self.h)
        assert res.status_code == 200, res.text
        return res.json()

    async def taken(self):
        """Who holds each stagebox socket. A soft-patched input is held twice by its channel (the
        cable hop and the soft patch route), as on a job, so each holder is counted once."""
        return {
            (r["device_name"], r["socket"]): sorted({o["label"] for o in r["occupants"]})
            for r in await self.sockets()
            if r["occupants"] and r["device_id"] == self.box["id"]
        }

    async def edges(self):
        graph = (await self.client.get(f"{BASE}/venues/{self.id}/graph", headers=self.h)).json()
        return graph["edges"]


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_a_venue_chain_takes_its_socket_and_draws_its_cable(auth_headers):
    async with _client() as client:
        venue = await Venue(client, auth_headers).setup()
        res = await venue.chain(venue.ch1, venue.mic1, 5)
        assert res.status_code == 200, res.text

        # the socket list says who holds In 5, as the job's does
        assert await venue.taken() == {("Box", 5): ["Ch 1 Lectern"]}
        # the hop is a cable now, mic -> Box In 5 (the job's derived edge, on the venue)
        cables = [
            (e["src_device_id"], e["dst_device_id"], e["dst_port"])
            for e in await venue.edges()
            if e["signal"] == "audio"
        ]
        assert (venue.mic1["id"], venue.box["id"], "in-xlr3") in cables


@pytest.mark.asyncio
async def test_a_taken_venue_socket_is_a_409_and_move_frees_it(auth_headers):
    async with _client() as client:
        venue = await Venue(client, auth_headers).setup()
        assert (await venue.chain(venue.ch1, venue.mic1, 5)).status_code == 200
        # a different mic onto the same input: refused, with who holds it
        res = await venue.chain(venue.ch2, venue.mic2, 5)
        assert res.status_code == 409, res.text
        detail = res.json()["detail"]
        assert detail["code"] == "socket_in_use"
        assert [s["occupant"]["label"] for s in detail["sockets"]] == ["Ch 1 Lectern"]
        # with move the first channel lets go and the second one takes it
        assert (await venue.chain(venue.ch2, venue.mic2, 5, move=True)).status_code == 200
        assert await venue.taken() == {("Box", 5): ["Ch 2 Choir"]}


@pytest.mark.asyncio
async def test_venue_patch_and_unpatch_routes_follow_the_job_contract(auth_headers):
    async with _client() as client:
        venue = await Venue(client, auth_headers).setup()
        body = {
            "src": {"device_id": venue.mic1["id"], "port_id": "out-xlr3"},
            "dst": {"device_id": venue.box["id"], "port_id": "in-xlr3", "socket": 3},
            "owner": {"kind": "channel", "id": venue.ch1["id"]},
        }
        res = await client.post(f"{venue.g}/patch", json=body, headers=auth_headers)
        assert res.status_code == 200, res.text
        assert await venue.taken() == {("Box", 3): ["Ch 1 Lectern"]}

        res = await client.delete(
            f"{venue.g}/patch",
            params={"device_id": venue.box["id"], "port_id": "in-xlr3", "socket": 3},
            headers=auth_headers,
        )
        assert res.status_code == 200, res.text
        assert await venue.taken() == {}


@pytest.mark.asyncio
async def test_a_venue_cable_onto_a_taken_socket_asks_and_moves(auth_headers):
    async with _client() as client:
        venue = await Venue(client, auth_headers).setup()
        assert (await venue.chain(venue.ch1, venue.mic1, 5)).status_code == 200
        cable = {
            "signal": "audio",
            "src_device_id": venue.mic2["id"],
            "src_port": "out-xlr3",
            "dst_device_id": venue.box["id"],
            "dst_port": "in-xlr3",
            "attributes": {"dst_socket": 5},
        }
        res = await client.post(f"{venue.g}/edges", json=cable, headers=auth_headers)
        assert res.status_code == 409, res.text
        res = await client.post(
            f"{venue.g}/edges", json=cable, headers=auth_headers, params={"move": True}
        )
        assert res.status_code == 201, res.text
        # the channel let go of In 5; the cable holds it
        holders = await venue.taken()
        assert list(holders) == [("Box", 5)]
        assert "Ch 1 Lectern" not in holders[("Box", 5)]


@pytest.mark.asyncio
async def test_venue_patching_stays_in_its_own_venue(auth_headers):
    async with _client() as client:
        hall = await Venue(client, auth_headers).setup("Hall")
        crypt = await Venue(client, auth_headers).setup("Crypt")
        assert (await hall.chain(hall.ch1, hall.mic1, 5)).status_code == 200
        # the same socket number on the other venue's own box is free
        assert (await crypt.chain(crypt.ch1, crypt.mic1, 5)).status_code == 200
        assert await crypt.taken() == {("Box", 5): ["Ch 1 Lectern"]}
        assert {r["device_id"] for r in await crypt.sockets()}.isdisjoint(
            {r["device_id"] for r in await hall.sockets()}
        )


async def _job_for(client, h, venue):
    job = await client.post(f"{BASE}/jobs", json={"title": "Service"}, headers=h)
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]
    res = await client.put(f"{BASE}/jobs/{job_id}/venue", json={"venue_id": venue.id}, headers=h)
    assert res.status_code == 200, res.text
    return job_id


async def _job_taken(client, h, job_id, device_name="Box"):
    rows = (await client.get(f"{BASE}/jobs/{job_id}/graph/sockets", headers=h)).json()
    return {
        r["socket"]: sorted({o["label"] for o in r["occupants"]})
        for r in rows
        if r["occupants"] and r["device_name"] == device_name
    }


@pytest.mark.asyncio
async def test_a_job_inherits_the_venue_lists_with_their_exact_sockets(auth_headers):
    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        assert (await venue.chain(venue.ch1, venue.mic1, 5)).status_code == 200
        job_id = await _job_for(client, h, venue)

        # a real job channel list, with its channels
        lists = (await client.get(f"{BASE}/jobs/{job_id}/channel-lists", headers=h)).json()
        assert [lst["name"] for lst in lists] == ["House"]
        channels = {c["channel_number"]: c for c in lists[0]["channels"]}
        assert set(channels) == {1, 2}

        # the chain sits on the job's own copies of the gear, on the same socket
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()
        names = {d["id"]: d["name"] for d in graph["devices"]}
        venue_ids = {venue.box["id"], venue.mic1["id"], venue.mic2["id"]}
        lectern = next(
            d
            for d in graph["devices"]
            if d["kind"] == "channel" and d["attributes"].get("channel_number") == 1
        )
        hops = [
            (names.get(p["device_id"]), p.get("in_socket")) for p in lectern["attributes"]["points"]
        ]
        assert hops == [("SM58 A", None), ("Box", 5)]
        assert not {p["device_id"] for p in lectern["attributes"]["points"]} & venue_ids
        # the job's socket list and cables read it back as the venue had it
        assert await _job_taken(client, h, job_id) == {5: ["Ch 1 Lectern"]}
        cables = {
            (names.get(e["src_device_id"]), names.get(e["dst_device_id"]))
            for e in graph["edges"]
            if e["signal"] == "audio"
        }
        assert ("SM58 A", "Box") in cables

        # the job builds on it: a free socket patches, the venue's socket is taken (409)
        box = next(d for d in graph["devices"] if d["name"] == "Box")
        mic2 = next(d for d in graph["devices"] if d["name"] == "SM58 B")
        choir = next(c for c in lists[0]["channels"] if c["channel_number"] == 2)

        def patch(socket):
            return client.post(
                f"{BASE}/jobs/{job_id}/graph/patch",
                json={
                    "src": {"device_id": mic2["id"], "port_id": "out-xlr3"},
                    "dst": {"device_id": box["id"], "port_id": "in-xlr3", "socket": socket},
                    "owner": {"kind": "channel", "id": choir["id"]},
                },
                headers=h,
            )

        assert (await patch(5)).status_code == 409
        assert (await patch(6)).status_code == 200
        assert await _job_taken(client, h, job_id) == {5: ["Ch 1 Lectern"], 6: ["Ch 2 Choir"]}


@pytest.mark.asyncio
async def test_update_jobs_keeps_the_job_s_socket_and_reports_the_clash(auth_headers):
    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        job_id = await _job_for(client, h, venue)
        # in the job, Ch 2 takes Box In 7 from SM58 B
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()
        by_name = {d["name"]: d for d in graph["devices"]}
        lists = (await client.get(f"{BASE}/jobs/{job_id}/channel-lists", headers=h)).json()
        choir = next(c for c in lists[0]["channels"] if c["channel_number"] == 2)
        res = await client.post(
            f"{BASE}/jobs/{job_id}/graph/patch",
            json={
                "src": {"device_id": by_name["SM58 B"]["id"], "port_id": "out-xlr3"},
                "dst": {"device_id": by_name["Box"]["id"], "port_id": "in-xlr3", "socket": 7},
                "owner": {"kind": "channel", "id": choir["id"]},
            },
            headers=h,
        )
        assert res.status_code == 200, res.text

        # later the venue gets a new channel on the same socket, from another mic
        (ch3,) = await venue.post(
            f"lists/{venue.lst['id']}/channels/batch",
            [{"source_label": "Organ", "channel_number": 3}],
        )
        assert (await venue.chain(ch3, venue.mic1, 7)).status_code == 200
        res = await client.post(
            f"{BASE}/venues/{venue.id}/propagate", json={"scope": "all"}, headers=h
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["updated"] == 1
        assert [(c["job_id"], c["device"], c["venue"], c["job"]) for c in body["conflicts"]] == [
            (job_id, "Box", "Ch 3 Organ", "Ch 2 Choir")
        ]
        # the job keeps its patch; the organ arrived, its hop without that socket
        assert await _job_taken(client, h, job_id) == {7: ["Ch 2 Choir"]}
        lists = (await client.get(f"{BASE}/jobs/{job_id}/channel-lists", headers=h)).json()
        assert sorted(c["channel_number"] for c in lists[0]["channels"]) == [1, 2, 3]


@pytest.mark.asyncio
async def test_update_jobs_settles_every_clash_not_only_the_first_eight(auth_headers):
    """Regression: the clash loop ran a fixed 8 passes of one clash each, so a ninth clash was left
    double-patched in the job and never reported."""
    h = auth_headers
    sockets = range(3, 13)  # ten clashes
    async with _client() as client:
        venue = await Venue(client, h).setup()
        job_id = await _job_for(client, h, venue)
        jg = f"{BASE}/jobs/{job_id}/graph"
        box = next(
            d for d in (await client.get(jg, headers=h)).json()["devices"] if d["name"] == "Box"
        )
        lists = (await client.get(f"{BASE}/jobs/{job_id}/channel-lists", headers=h)).json()
        for socket in sockets:
            mic = await client.post(
                f"{jg}/devices",
                json={
                    "name": f"Job mic {socket}",
                    "domain": "audio",
                    "kind": "microphone",
                    "ports": MIC_PORTS,
                },
                headers=h,
            )
            ch = await client.post(
                f"{BASE}/jobs/{job_id}/channel-lists/{lists[0]['id']}/channels",
                json={"channel_number": 10 + socket, "source_label": f"Job {socket}"},
                headers=h,
            )
            res = await client.post(
                f"{jg}/patch",
                json={
                    "src": {"device_id": mic.json()["id"], "port_id": "out-xlr3"},
                    "dst": {"device_id": box["id"], "port_id": "in-xlr3", "socket": socket},
                    "owner": {"kind": "channel", "id": ch.json()["id"]},
                },
                headers=h,
            )
            assert res.status_code == 200, res.text
        # the venue later puts its own channels on the same ten sockets
        for socket in sockets:
            mic = await venue.device(f"Venue mic {socket}", "microphone", MIC_PORTS)
            (ch,) = await venue.post(
                f"lists/{venue.lst['id']}/channels/batch",
                [{"source_label": f"Venue {socket}", "channel_number": 30 + socket}],
            )
            assert (await venue.chain(ch, mic, socket)).status_code == 200

        res = await client.post(
            f"{BASE}/venues/{venue.id}/propagate", json={"scope": "all"}, headers=h
        )
        assert res.status_code == 200, res.text
        assert len(res.json()["conflicts"]) == len(sockets)
        taken = await _job_taken(client, h, job_id)
        assert {s: taken[s] for s in sockets} == {s: [f"Ch {10 + s} Job {s}"] for s in sockets}


@pytest.mark.asyncio
async def test_a_rig_saved_whole_keeps_its_lists_readable_for_the_job(auth_headers):
    """Regression: the whole-rig save stamped a ``device:`` ref on list nodes too, which hid the
    channels from the list reader, in the venue and in every job that inherited the rig."""
    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        rig = (await client.get(f"{BASE}/venues/{venue.id}/graph", headers=h)).json()
        res = await client.put(
            f"{BASE}/venues/{venue.id}/graph",
            json={"devices": rig["devices"], "edges": rig["edges"]},
            headers=h,
        )
        assert res.status_code == 200, res.text
        kinds = {d["kind"]: d["legacy_ref"] for d in res.json()["devices"]}
        assert kinds["channel"] is None and kinds["channel_list"] is None
        assert kinds["digital_stagebox"].startswith("device:")

        job_id = await _job_for(client, h, venue)
        lists = (await client.get(f"{BASE}/jobs/{job_id}/channel-lists", headers=h)).json()
        assert sorted(c["channel_number"] for c in lists[0]["channels"]) == [1, 2]


@pytest.mark.asyncio
async def test_a_venue_video_chain_obeys_the_socket_rule(auth_headers):
    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        switcher = await venue.device(
            "ATEM",
            "switcher",
            [
                {
                    "id": "in-sdi",
                    "direction": "in",
                    "signal": "video",
                    "connector": "sdi",
                    "channels": 8,
                }
            ],
        )
        vlist = await venue.post("video-lists", {"name": "Cameras"})
        cam1 = await venue.post(f"video-lists/{vlist['id']}/inputs", {"source_label": "Cam 1"})
        cam2 = await venue.post(f"video-lists/{vlist['id']}/inputs", {"source_label": "Cam 2"})

        def chain(cam, socket, move=False):
            step = {"device_id": switcher["id"], "input_port": "in-sdi", "input_socket": socket}
            return client.put(
                f"{venue.g}/video-inputs/{cam['id']}/chain",
                json={"steps": [step]},
                headers=h,
                params={"move": move},
            )

        assert (await chain(cam1, 3)).status_code == 200
        taken = await chain(cam2, 3)
        assert taken.status_code == 409, taken.text
        assert taken.json()["detail"]["code"] == "socket_in_use"
        assert (await chain(cam2, 3, move=True)).status_code == 200
        rows = [r for r in await venue.sockets() if r["device_id"] == switcher["id"]]
        holders = {
            r["socket"]: {o["label"] for o in r["occupants"]} for r in rows if r["occupants"]
        }
        assert list(holders) == [3] and len(holders[3]) == 1
        assert "Cam 2" in next(iter(holders[3]))


@pytest.mark.asyncio
async def test_the_venue_console_tab_soft_patches_like_a_job(auth_headers):
    """The console tab's routes are served for a venue rig too (``venue_console``): the same
    handlers with a ``VenueScope``, under /venues/{venue_id}/..."""
    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        api = f"{BASE}/venues/{venue.id}"
        # a cable into the box makes it a soft patch target, as on a job
        assert (await venue.chain(venue.ch1, venue.mic1, 2)).status_code == 200

        lists = (await client.get(f"{api}/channel-lists", headers=h)).json()
        assert [lst["name"] for lst in lists] == ["House"]
        console = await client.get(f"{api}/channel-lists/{venue.lst['id']}/console", headers=h)
        assert console.status_code == 200, console.text
        view = (
            await client.get(f"{api}/channel-lists/{venue.lst['id']}/soft-patch", headers=h)
        ).json()
        assert {s["device_name"] for s in view["sockets"] if s["direction"] == "in"} == {"Box"}

        def src(socket):
            return {"device_id": venue.box["id"], "port_id": "in-xlr3", "socket": socket}

        res = await client.put(
            f"{api}/channels/{venue.ch2['id']}/soft-patch", json=src(9), headers=h
        )
        assert res.status_code == 200, res.text
        assert res.json()["dsp_source"]["socket"] == 9
        assert (await venue.taken())[("Box", 9)] == ["Ch 2 Choir"]

        # a bus with a soft-patched output, and a channel renamed from the console tab
        bus = await client.post(
            f"{api}/channel-lists/{venue.lst['id']}/outputs",
            json={"name": "Nave", "mode": "mono"},
            headers=h,
        )
        assert bus.status_code == 201, bus.text
        out = await client.put(
            f"{api}/outputs/{bus.json()['id']}/soft-patch",
            json={"device_id": venue.box["id"], "port_id": "out-xlr3", "socket": 3},
            headers=h,
        )
        assert out.status_code == 200, out.text
        rows = [r for r in await venue.sockets() if r["port_id"] == "out-xlr3" and r["socket"] == 3]
        assert {o["label"] for o in rows[0]["occupants"]} == {"Nave"}
        lists = (await client.get(f"{api}/channel-lists", headers=h)).json()
        choir = next(c for c in lists[0]["channels"] if c["id"] == venue.ch2["id"])
        renamed = await client.patch(
            f"{api}/channels/{venue.ch2['id']}",
            json={"source_label": "Choir L", "expected_revision": choir["revision"]},
            headers=h,
        )
        assert renamed.status_code == 200, renamed.text
        graph = (await client.get(f"{api}/graph", headers=h)).json()
        assert any(
            d["name"].endswith("Choir L") for d in graph["devices"] if d["kind"] == "channel"
        )


@pytest.mark.asyncio
async def test_the_venue_console_routes_stay_in_their_venue(auth_headers):
    h = auth_headers
    async with _client() as client:
        hall = await Venue(client, h).setup("Hall")
        crypt = await Venue(client, h).setup("Crypt")
        # the hall's list read through the crypt is not found
        res = await client.get(
            f"{BASE}/venues/{crypt.id}/channel-lists/{hall.lst['id']}/console", headers=h
        )
        assert res.status_code == 404
        res = await client.put(
            f"{BASE}/venues/{crypt.id}/channels/{hall.ch1['id']}/soft-patch",
            json={"device_id": hall.box["id"], "port_id": "in-xlr3", "socket": 1},
            headers=h,
        )
        assert res.status_code == 404


@pytest.mark.asyncio
async def test_connect_stagebox_works_on_a_venue_rig(auth_headers):
    """The console tab's one-click dSnake link, on the venue rig (the job handler, venue scope)."""
    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        dsnake = {"signal": "data", "connector": "dsnake"}
        mixer = await venue.device(
            "GLD-80", "mixer", [{"id": "ds-in", "direction": "in", **dsnake}]
        )
        box = await venue.device(
            "AR2412", "digital_stagebox", [{"id": "ds-out", "direction": "out", **dsnake}]
        )
        res = await client.post(
            f"{venue.g}/connect-stagebox", json={"stagebox_id": box["id"]}, headers=h
        )
        assert res.status_code == 201, res.text
        edge = res.json()["edge"]
        assert (edge["src_device_id"], edge["dst_device_id"]) == (box["id"], mixer["id"])
        assert edge["id"] in {e["id"] for e in await venue.edges()}


@pytest.mark.asyncio
async def test_venue_console_stereo_link_and_dsnake_read(auth_headers):
    """The Stereo toggle on a venue list goes through the console link / unlink (as on a job),
    and the console tab's dSnake chain view reads the venue rig."""
    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        base = f"{BASE}/venues/{venue.id}/channel-lists/{venue.lst['id']}/console"
        res = await client.post(
            f"{base}/link",
            json={"primary_channel_id": venue.ch1["id"], "secondary_channel_id": venue.ch2["id"]},
            headers=h,
        )
        assert res.status_code == 200, res.text
        channels = {d["id"]: d for d in (await client.get(venue.g, headers=h)).json()["devices"]}
        assert channels[venue.ch1["id"]]["attributes"]["stereo_partner_id"] == venue.ch2["id"]
        res = await client.post(
            f"{base}/unlink", json={"primary_channel_id": venue.ch1["id"]}, headers=h
        )
        assert res.status_code == 200, res.text

        dsnake = await client.get(f"{venue.g}/dsnake", headers=h)
        assert dsnake.status_code == 200, dsnake.text
        assert dsnake.json()["chains"] == []


@pytest.mark.asyncio
async def test_a_venue_channel_takes_a_performer_name_from_the_console_routes(auth_headers):
    """Regression: the performer sync looked up the channel's job only, and a venue channel has
    none, so a performer name on the venue console routes was a 500."""
    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        api = f"{BASE}/venues/{venue.id}"
        res = await client.post(
            f"{api}/channel-lists/{venue.lst['id']}/channels",
            json={"channel_number": 9, "source_label": "Reader", "performer_name": "Bob"},
            headers=h,
        )
        assert res.status_code == 201, res.text
        res = await client.patch(
            f"{api}/channels/{res.json()['id']}",
            json={"performer_name": "Alice", "expected_revision": res.json()["revision"]},
            headers=h,
        )
        assert res.status_code == 200, res.text
        assert res.json()["performer_name"] == "Alice"


@pytest.mark.asyncio
async def test_overlapping_venue_syncs_draw_each_cable_once(auth_headers):
    """Regression: venue syncs took no lock, so two overlapping ones (two console writes at once)
    both missed a cable and both drew it."""
    import asyncio
    from uuid import UUID

    from sqlalchemy import delete

    from app.core import db as db_mod
    from app.domains.audio.venue_console import sync_venue_patch
    from app.domains.graph.models import ConnectionEdge

    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        assert (await venue.chain(venue.ch1, venue.mic1, 4)).status_code == 200

        def mic_to_box(edges):
            return [
                e
                for e in edges
                if (e["src_device_id"], e["dst_device_id"]) == (venue.mic1["id"], venue.box["id"])
            ]

        cables = mic_to_box(await venue.edges())
        assert len(cables) == 1
        # the cable is gone, as if never drawn: every sync below wants to draw it
        async with db_mod.SessionLocal() as db:
            await db.execute(
                delete(ConnectionEdge).where(ConnectionEdge.id == UUID(cables[0]["id"]))
            )
            await db.commit()
        await asyncio.gather(*[sync_venue_patch(UUID(venue.id)) for _ in range(6)])
        assert len(mic_to_box(await venue.edges())) == 1


@pytest.mark.asyncio
async def test_old_venue_lists_with_a_device_ref_come_back_after_the_fix_up(auth_headers):
    """Rigs saved whole before #267 have ``device:`` refs on their list nodes, which hide the lists;
    the migration's fix-up (``stale_native_refs``) clears them, and only them."""
    from uuid import UUID

    from sqlalchemy import update

    from app.core import db as db_mod
    from app.domains.graph.models import GraphDevice
    from app.domains.venues.base_rig import stale_native_refs

    h = auth_headers
    async with _client() as client:
        venue = await Venue(client, h).setup()
        api = f"{BASE}/venues/{venue.id}"
        ids = [venue.lst["id"], venue.ch1["id"], venue.ch2["id"]]
        async with db_mod.SessionLocal() as db:
            for node_id in [*ids, venue.box["id"]]:  # what the old whole-rig save left behind
                await db.execute(
                    update(GraphDevice)
                    .where(GraphDevice.id == UUID(node_id))
                    .values(legacy_ref=f"device:{node_id}")
                )
            await db.commit()
        assert (await client.get(f"{api}/channel-lists", headers=h)).json() == []

        async with db_mod.SessionLocal() as db:
            await db.execute(stale_native_refs())
            await db.commit()
        lists = (await client.get(f"{api}/channel-lists", headers=h)).json()
        assert [len(lst["channels"]) for lst in lists] == [2]
        # gear keeps its identity ref
        async with db_mod.SessionLocal() as db:
            box = await db.get(GraphDevice, UUID(venue.box["id"]))
        assert box.legacy_ref == f"device:{venue.box['id']}"


@pytest.mark.asyncio
async def test_the_venue_socket_routes_404_for_an_unknown_venue(auth_headers):
    from uuid import uuid4

    h = auth_headers
    g = f"{BASE}/venues/{uuid4()}/graph"
    async with _client() as client:
        assert (await client.get(f"{g}/sockets", headers=h)).status_code == 404
        res = await client.delete(
            f"{g}/patch", params={"device_id": str(uuid4()), "port_id": "in-xlr3"}, headers=h
        )
        assert res.status_code == 404
