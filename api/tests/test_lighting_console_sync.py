"""What the lighting console changed goes back into the job (lighting/console_sync.py): all of it or
nothing, never over a change the console has not seen, and as one step to undo."""

from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.auth.models import User
from app.domains.auth.security import create_access_token
from app.main import app

BASE = "/api/v1"
PAR = {
    "manufacturer": "Acme",
    "name": "My par",
    "mode": "4ch",
    "footprint": 4,
    "visual": {
        "channels": [{"offset": 1, "attribute": "dimmer"}, {"offset": 2, "attribute": "red"}]
    },
}


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class Job:
    def __init__(self, client, headers, job_id):
        self.client, self.h, self.url = client, headers, f"{BASE}/jobs/{job_id}"

    async def sync(self, expect=200, **changes):
        res = await self.client.post(
            f"{self.url}/lighting/console-sync", json=changes, headers=self.h
        )
        assert res.status_code == expect, res.text
        return res.json()

    async def nodes(self):
        graph = (await self.client.get(f"{self.url}/graph", headers=self.h)).json()
        return {d["name"]: d for d in graph["devices"]}

    async def patch(self, node, **changes):
        res = await self.client.patch(
            f"{self.url}/graph/devices/{node['id']}",
            json={"expected_revision": node["revision"], **changes},
            headers=self.h,
        )
        assert res.status_code == 200, res.text
        return res.json()


async def _job(client, h) -> Job:
    res = await client.post(f"{BASE}/jobs", json={"title": "Gala"}, headers=h)
    return Job(client, h, res.json()["id"])


def _row(node):
    return {"id": node["attributes"].get("fixture_id", node["id"]), "revision": node["revision"]}


async def test_new_changed_and_deleted_ones_come_in_as_one_step(auth_headers) -> None:
    async with _client() as client:
        job = await _job(client, auth_headers)
        done = await job.sync(
            trusses=[
                {
                    "key": "t",
                    "name": "Back",
                    "trim_height_cm": 450,
                    "points": [[100, 100], [900, 100]],
                }
            ],
            fixtures=[
                {
                    "key": "a",
                    "name": "Par 1",
                    "type": PAR,
                    "universe": 2,
                    "dmx_address": 5,
                    "truss": "t",
                    "canvas_x_cm": 180,
                    "canvas_y_cm": 80,
                },
                {"key": "b", "name": "Par 2", "type": PAR, "universe": 1, "dmx_address": None},
            ],
        )
        nodes = {d["name"]: d for d in done["graph"]["devices"]}
        back, one, two = nodes["Back"], nodes["Par 1"], nodes["Par 2"]
        assert done["ids"] == {
            "t": back["id"],
            "a": one["attributes"]["fixture_id"],
            "b": two["attributes"]["fixture_id"],
        }
        assert back["attributes"]["plot_shape"] == {
            "kind": "line",
            "points": [[100, 100], [900, 100]],
        }
        a = one["attributes"]
        assert (a["universe"], a["dmx_address"], a["footprint"]) == (2, 5, 4)
        assert a["rigging_point_id"] == back["id"] and one["canvas_x_cm"] == 180
        assert "dmx_address" not in two["attributes"], "not patched stays not patched"
        assert [(t["name"], [m["name"] for m in t["modes"]]) for t in done["types"]] == [
            ("My par", ["4ch"])
        ]
        assert done["types"][0]["modes"][0]["visual"]["channels"][1]["attribute"] == "red"

        done = await job.sync(
            fixtures=[
                {**_row(one), "name": "Par SL", "dmx_address": 101, "truss": None},
            ],
            gone_fixtures=[_row(two)],
            gone_trusses=[_row(back)],
        )
        assert [d["name"] for d in done["graph"]["devices"]] == ["Par SL"]
        a = done["graph"]["devices"][0]["attributes"]
        assert (a["universe"], a["dmx_address"]) == (2, 101) and "rigging_point_id" not in a

        assert (await client.post(f"{job.url}/history/undo", headers=auth_headers)).is_success
        nodes = await job.nodes()
        assert sorted(nodes) == ["Back", "Par 1", "Par 2"], "one step takes all of it back"
        assert nodes["Par 1"]["attributes"]["dmx_address"] == 5


async def test_nothing_is_written_over_what_the_console_has_not_seen(auth_headers) -> None:
    async with _client() as client:
        job = await _job(client, auth_headers)
        done = await job.sync(
            fixtures=[{"key": k, "name": k, "type": PAR, "dmx_address": 1} for k in ("One", "Two")]
        )
        one, two = done["graph"]["devices"]
        changed = await job.patch(two, attributes={"dmx_address": 50})
        assert changed["name"] == "Two", "a new address is no reason for another name"
        changed = await job.patch(changed, attributes={"fixture_type": "Other par"})
        assert changed["name"] == "Two", "nor is another type, when somebody typed the name"
        body = {"fixtures": [{**_row(one), "name": "X"}, {**_row(two), "name": "Y"}]}
        refused = await job.sync(409, **body)
        assert refused["detail"]["code"] == "console_outdated"
        assert sorted(await job.nodes()) == ["One", "Two"], "not even the one that was still right"

        res = await client.delete(
            f"{job.url}/graph/devices/{two['id']}",
            params={"expected_revision": changed["revision"]},
            headers=auth_headers,
        )
        assert res.status_code == 204
        await job.sync(409, gone_fixtures=[_row(two)])
        # nonsense is refused before anything is written
        await job.sync(422, fixtures=[{"name": "No id and no key"}])
        await job.sync(422, fixtures=[{"key": "n", "name": "N", "truss": "nowhere"}])
        await job.sync(422, fixtures=[_row(one)], gone_fixtures=[_row(one)])
        # a key names one new row, truss or fixture: the answer's ids hold both kinds
        await job.sync(
            422,
            trusses=[{"key": "a", "name": "T", "points": [[0, 0], [100, 0]]}],
            fixtures=[{"key": "a", "name": "F", "truss": "a"}],
        )
        # a universe that no protocol has
        await job.sync(422, fixtures=[{"key": "u", "name": "U", "universe": 64000}])
        assert sorted(await job.nodes()) == ["One"]


async def test_types_land_on_the_ones_of_the_job(auth_headers) -> None:
    async with _client() as client:
        job = await _job(client, auth_headers)
        types = f"{job.url}/fixture-types"
        mine = (await client.post(types, json={"name": "MY PAR"}, headers=auth_headers)).json()
        await client.post(
            f"{types}/{mine['id']}/modes",
            json={"name": "4CH", "footprint": 4},
            headers=auth_headers,
        )

        async def put(key, **more):
            done = await job.sync(fixtures=[{"key": key, "name": key, "type": {**PAR, **more}}])
            node = next(d for d in done["graph"]["devices"] if d["name"] == key)
            return node["attributes"], done["types"]

        a, found = await put("a")
        assert a["fixture_type_id"] == mine["id"] and a["channel_mode"] == "4CH"
        assert found[0]["manufacturer"] == "Acme"
        layout = found[0]["modes"][0]["visual"]["channels"]
        assert [c["attribute"] for c in layout] == ["dimmer", "red"]

        # the console's library does not replace a layout that is there, somebody's own type does
        other = {"channels": [{"offset": 1, "attribute": "blue"}]}
        _, found = await put("b", visual=other)
        assert found[0]["modes"][0]["visual"]["channels"] == layout
        _, found = await put("c", visual=other, own=True)
        assert found[0]["modes"][0]["visual"]["channels"][0]["attribute"] == "blue"

        # only the layout, for the mode a fixture has already, whatever that is called
        res = await client.post(
            f"{types}/{mine['id']}/modes",
            json={"name": "Mine", "footprint": 4},
            headers=auth_headers,
        )
        bare = res.json()["id"]
        for sent, kept in ((PAR["visual"], "dimmer"), (other, "dimmer")):
            g, found = await put(f"g{kept}{len(sent['channels'])}", visual=sent, mode_id=bare)
            assert g["fixture_mode_id"] == bare and len(found[0]["modes"]) == 2
            mode = next(m for m in found[0]["modes"] if m["id"] == bare)
            assert mode["visual"]["channels"][0]["attribute"] == kept, "never replaced"

        # another channel count is another mode, and another maker another type
        d, found = await put("d", footprint=6)
        assert (d["channel_mode"], d["footprint"]) == ("4ch (6 ch)", 6)
        assert (await put("e", footprint=6))[0]["fixture_mode_id"] == d["fixture_mode_id"]
        f, found = await put("f", manufacturer="Other")
        assert f["fixture_type_id"] != mine["id"] and len(found) == 2


async def test_gear_that_is_more_than_a_fixture_stays(auth_headers) -> None:
    async with _client() as client:
        job = await _job(client, auth_headers)
        for i, purpose in enumerate(("Left half", "Right half")):
            res = await client.post(
                f"{job.url}/graph/fixtures",
                json={"device_name": "Bar", "fixture_type": "Bar", "purpose": purpose},
                headers=auth_headers,
            )
            assert res.status_code == 201, (i, res.text)
        nodes = await job.nodes()
        await job.sync(gone_fixtures=[_row(nodes["Bar"])])
        nodes = await job.nodes()
        assert "fixture_id" not in nodes["Bar"]["attributes"], "the other half is still on it"
        await job.sync(gone_fixtures=[_row(nodes["Right half"])])
        assert sorted(await job.nodes()) == ["Bar"]


async def test_a_viewer_may_not(auth_headers) -> None:
    async with _client() as client:
        job = await _job(client, auth_headers)
        async with db_mod.SessionLocal() as db:
            viewer = User(email="viewer3@test.local", role="viewer", is_active=True)
            db.add(viewer)
            await db.commit()
            await db.refresh(viewer)
        token = create_access_token(viewer.id, viewer.email, "viewer")
        job.h = {"Authorization": f"Bearer {token}"}
        await job.sync(403, fixtures=[{"key": "n", "name": "N"}])
