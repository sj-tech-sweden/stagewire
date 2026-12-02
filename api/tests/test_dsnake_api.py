"""dSnake over the API: the chain report, blocking invalid cables, and socket numbering."""

import pytest
from audio_seed import seed_list
from httpx import ASGITransport, AsyncClient

from app.core import db as db_mod
from app.domains.audio.models import ProductionJob
from app.main import app

BASE = "/api/v1"


def _ports(ins=0, outs=0, *, uplink=True, expander=True):
    ports = []
    if ins:
        ports.append(
            {
                "id": "xlr-in",
                "direction": "in",
                "signal": "audio",
                "connector": "xlr3",
                "channels": ins,
            }
        )
    if outs:
        ports.append(
            {
                "id": "xlr-out",
                "direction": "out",
                "signal": "audio",
                "connector": "xlr3",
                "channels": outs,
            }
        )
    if uplink:
        ports.append(
            {"id": "dsnake-out", "direction": "out", "signal": "data", "connector": "dsnake"}
        )
    if expander:
        ports.append(
            {
                "id": "dsnake-in",
                "direction": "in",
                "signal": "data",
                "connector": "dsnake",
                "label": "dSnake Expander",
            }
        )
    return ports


async def _device(client, h, job_id, name, kind, ports, attributes=None):
    res = await client.post(
        f"{BASE}/jobs/{job_id}/graph/devices",
        json={
            "name": name,
            "domain": "audio",
            "kind": kind,
            "attributes": {"device_type": kind, **(attributes or {})},
            "ports": ports,
        },
        headers=h,
    )
    assert res.status_code == 201, res.text
    return res.json()


async def _rig(client, h, *, list_id=None):
    job = await client.post(f"{BASE}/jobs", json={"title": "dSnake"}, headers=h)
    job_id = job.json()["id"]
    console_ports = [
        {
            "id": "dsnake-in",
            "direction": "in",
            "signal": "data",
            "connector": "dsnake",
            "label": "dSnake",
        }
    ]
    desk = await _device(
        client,
        h,
        job_id,
        "GLD-80",
        "mixer",
        console_ports,
        {"sound_list_id": list_id} if list_id else None,
    )
    ar2412 = await _device(client, h, job_id, "AR2412", "digital_stagebox", _ports(24, 12))
    ab168 = await _device(client, h, job_id, "AB168", "digital_stagebox", _ports(16, 8))
    return job_id, desk, ar2412, ab168


async def _connect(client, h, job_id, box, target=None, **extra):
    body = {"stagebox_id": box["id"], **({"target_id": target["id"]} if target else {}), **extra}
    return await client.post(f"{BASE}/jobs/{job_id}/graph/connect-stagebox", json=body, headers=h)


async def _report(client, h, job_id):
    res = await client.get(f"{BASE}/jobs/{job_id}/graph/dsnake", headers=h)
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.asyncio
async def test_the_chain_report_orders_the_boxes_and_numbers_their_sockets(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, desk, ar2412, ab168 = await _rig(client, h)
        assert (await _connect(client, h, job_id, ar2412)).status_code == 201
        assert (await _connect(client, h, job_id, ab168, target=ar2412)).status_code == 201

        report = await _report(client, h, job_id)
        (chain,) = report["chains"]
        assert [x["name"] for x in chain["hops"]] == ["AR2412", "AB168"]
        # the second box continues where the first ended: 24 inputs, so it is dSnake 25..40
        assert chain["hops"][1]["in_range"] == {"from": 25, "to": 40}
        assert chain["hops"][1]["out_range"] == {"from": 13, "to": 20}
        assert (chain["total_in"], chain["total_out"]) == (40, 20)
        # exactly at the default 40/20: no capacity warning
        assert not [i for i in report["issues"] if i["code"].startswith("dsnake_capacity")]
        assert report["limits"][desk["id"]] == {"max_in": 40, "max_out": 20, "source": "default"}


@pytest.mark.asyncio
async def test_a_second_cable_on_a_point_to_point_port_is_refused(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, desk, ar2412, ab168 = await _rig(client, h)
        assert (await _connect(client, h, job_id, ar2412)).status_code == 201
        res = await _connect(client, h, job_id, ab168)  # also straight into the console's one port
        assert res.status_code == 422
        codes = {i["code"] for i in res.json()["detail"]["issues"]}
        assert codes & {"dsnake_port_in_use", "port_in_use"}


@pytest.mark.asyncio
async def test_a_loop_is_refused(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, desk, ar2412, ab168 = await _rig(client, h)
        assert (await _connect(client, h, job_id, ar2412)).status_code == 201
        assert (await _connect(client, h, job_id, ab168, target=ar2412)).status_code == 201
        # AR2412 behind AB168 would close the ring
        res = await _connect(client, h, job_id, ar2412, target=ab168)
        assert res.status_code == 422


@pytest.mark.asyncio
async def test_a_switch_in_the_dsnake_path_is_refused_even_with_connect_anyway(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, desk, ar2412, ab168 = await _rig(client, h)
        switch = await _device(
            client,
            h,
            job_id,
            "Core switch",
            "network",
            [{"id": "p1", "direction": "in", "signal": "data", "connector": "dsnake"}],
        )
        res = await client.post(
            f"{BASE}/jobs/{job_id}/graph/edges",
            params={"force": "true"},
            json={
                "signal": "data",
                "src_device_id": ar2412["id"],
                "src_port": "dsnake-out",
                "dst_device_id": switch["id"],
                "dst_port": "p1",
            },
            headers=h,
        )
        assert res.status_code == 422
        assert "dsnake_inline_switch" in {i["code"] for i in res.json()["detail"]["issues"]}


@pytest.mark.asyncio
async def test_over_capacity_and_long_cables_warn_but_the_cable_is_saved(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, desk, ar2412, ab168 = await _rig(client, h)
        big = await _device(client, h, job_id, "Big box", "digital_stagebox", _ports(24, 12))
        assert (await _connect(client, h, job_id, ar2412)).status_code == 201
        assert (await _connect(client, h, job_id, ab168, target=ar2412)).status_code == 201
        # a third box takes the chain to 64 inputs: over the default 40, but allowed
        assert (await _connect(client, h, job_id, big, target=ab168)).status_code == 201
        edge = next(
            e
            for e in (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()["edges"]
            if e["src_device_id"] == big["id"]
        )
        patched = await client.patch(
            f"{BASE}/jobs/{job_id}/graph/edges/{edge['id']}",
            json={"attributes": {"length_m": 140}, "expected_revision": edge["revision"]},
            headers=h,
        )
        assert patched.status_code == 200, patched.text
        issues = {i["code"]: i for i in (await _report(client, h, job_id))["issues"]}
        assert issues["dsnake_capacity_in"]["severity"] == "warning"
        assert issues["dsnake_cable_length"]["severity"] == "warning"
        assert issues["dsnake_cable_length"]["edge_id"] == edge["id"]


@pytest.mark.asyncio
async def test_a_console_profile_with_its_own_dsnake_limit_is_used(auth_headers):
    async with db_mod.SessionLocal() as db:
        job = ProductionJob(title="Console limit")
        db.add(job)
        await db.flush()
        lst = await seed_list(db, job.id, name="FOH")
        await db.commit()
        job_id, list_id = str(job.id), str(lst.id)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        # a console with its own dSnake limit (the GLD-80 preset: 48 in / 24 out)
        picked = await client.put(
            f"{BASE}/jobs/{job_id}/channel-lists/{list_id}/console-profile",
            json={"preset": "gld-80"},
            headers=h,
        )
        assert picked.status_code == 200, picked.text
        desk = await _device(
            client,
            h,
            job_id,
            "GLD-80",
            "mixer",
            [{"id": "dsnake-in", "direction": "in", "signal": "data", "connector": "dsnake"}],
            {"sound_list_id": list_id},
        )
        first = await _device(client, h, job_id, "AR2412", "digital_stagebox", _ports(24, 12))
        second = await _device(client, h, job_id, "AB168", "digital_stagebox", _ports(24, 12))
        assert (await _connect(client, h, job_id, first)).status_code == 201
        assert (await _connect(client, h, job_id, second, target=first)).status_code == 201
        report = await _report(client, h, job_id)
        # 48 in / 24 out is this console's own limit, so exactly full is fine
        assert report["limits"][desk["id"]] == {"max_in": 48, "max_out": 24, "source": "console"}
        assert not [i for i in report["issues"] if i["code"].startswith("dsnake_capacity")]


@pytest.mark.asyncio
async def test_soft_patch_sockets_carry_their_dsnake_channel_number(auth_headers):
    async with db_mod.SessionLocal() as db:
        job = ProductionJob(title="Soft patch numbers")
        db.add(job)
        await db.flush()
        lst = await seed_list(db, job.id, name="FOH")
        await db.commit()
        job_id, list_id = str(job.id), str(lst.id)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        await _device(
            client,
            h,
            job_id,
            "GLD-80",
            "mixer",
            [{"id": "dsnake-in", "direction": "in", "signal": "data", "connector": "dsnake"}],
            {"sound_list_id": list_id},
        )
        first = await _device(client, h, job_id, "AR2412", "digital_stagebox", _ports(24, 12))
        second = await _device(client, h, job_id, "AB168", "digital_stagebox", _ports(16, 8))
        assert (await _connect(client, h, job_id, first)).status_code == 201
        assert (await _connect(client, h, job_id, second, target=first)).status_code == 201
        res = await client.get(
            f"{BASE}/jobs/{job_id}/channel-lists/{list_id}/soft-patch", headers=h
        )
        assert res.status_code == 200, res.text
        sockets = res.json()["sockets"]

        def number(device, port, socket):
            s = next(
                s
                for s in sockets
                if s["device_id"] == device["id"] and s["port_id"] == port and s["socket"] == socket
            )
            return s.get("dsnake_index")

        assert number(first, "xlr-in", 5) == 5
        assert number(second, "xlr-in", 3) == 27  # 24 inputs on the first box + 3
        assert number(second, "xlr-out", 1) == 13  # returns are numbered the same way, apart


@pytest.mark.asyncio
async def test_a_typed_cable_length_must_be_a_number_of_metres_and_null_clears_it(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, desk, ar2412, ab168 = await _rig(client, h)
        assert (await _connect(client, h, job_id, ar2412)).status_code == 201
        edge = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()["edges"][0]
        url = f"{BASE}/jobs/{job_id}/graph/edges/{edge['id']}"

        async def patch(value, revision):
            return await client.patch(
                url,
                json={"attributes": {"length_m": value}, "expected_revision": revision},
                headers=h,
            )

        for bad in ("long", -5, 5000, True):
            res = await patch(bad, edge["revision"])
            assert res.status_code == 422, (bad, res.text)
        ok = await patch(80, edge["revision"])
        assert ok.status_code == 200, ok.text
        assert ok.json()["attributes"]["length_m"] == 80
        cleared = await patch(None, ok.json()["revision"])
        assert cleared.status_code == 200
        report = await _report(client, h, job_id)
        assert report["chains"][0]["hops"][0]["length_m"] is None


@pytest.mark.asyncio
async def test_link_gets_the_chain_offset_of_a_box_behind_another_box(auth_headers):
    """The Mixing Station utility's per-channel ``patch_base`` follows the real cable order."""
    from audio_seed import seed_channel

    from app.domains.graph.models import GraphDevice
    from app.domains.sync.service import build_snapshot

    async with db_mod.SessionLocal() as db:
        job = ProductionJob(title="Snapshot offsets")
        db.add(job)
        await db.flush()
        lst = await seed_list(db, job.id, name="FOH")
        job_id, list_id = job.id, lst.id
        channel = await seed_channel(db, lst, channel_number=1, source_label="Kick")
        channel_id = channel.id
        await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        await _device(
            client,
            h,
            str(job_id),
            "GLD-80",
            "mixer",
            [{"id": "dsnake-in", "direction": "in", "signal": "data", "connector": "dsnake"}],
        )
        first = await _device(client, h, str(job_id), "AR2412", "digital_stagebox", _ports(24, 12))
        second = await _device(client, h, str(job_id), "AB168", "digital_stagebox", _ports(16, 8))
        assert (await _connect(client, h, str(job_id), first)).status_code == 201
        assert (await _connect(client, h, str(job_id), second, target=first)).status_code == 201
    # channel 1 is patched to a socket on the second box
    async with db_mod.SessionLocal() as db:
        node = await db.get(GraphDevice, channel_id)
        node.attributes = {
            **(node.attributes or {}),
            "points": [
                {"point_id": "p1", "position": 0, "device_id": second["id"], "connector": "xlr3"}
            ],
        }
        await db.commit()
        snapshot = await build_snapshot(db, job_id=job_id, list_id=list_id, revision=1)
    assert snapshot is not None
    assert snapshot.channels[0].patch_device == "AB168"
    assert snapshot.channels[0].patch_base == 24  # after the 24 inputs of the AR2412 before it


@pytest.mark.asyncio
async def test_a_port_role_is_stored_when_given_rejected_when_unknown_and_absent_otherwise(
    auth_headers,
):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id = (await client.post(f"{BASE}/jobs", json={"title": "Roles"}, headers=h)).json()[
            "id"
        ]
        ports = [
            {
                "id": "a",
                "direction": "out",
                "signal": "data",
                "connector": "dsnake",
                "role": "uplink",
            },
            {"id": "b", "direction": "in", "signal": "data", "connector": "dsnake"},
        ]
        box = await _device(client, h, job_id, "Box", "digital_stagebox", ports)
        assert box["ports"][0]["role"] == "uplink"
        assert "role" not in box["ports"][1]  # unset stays absent: no "role": null on old shapes
        bad = await client.post(
            f"{BASE}/jobs/{job_id}/graph/devices",
            json={
                "name": "Bad",
                "domain": "audio",
                "kind": "digital_stagebox",
                "ports": [{"id": "a", "direction": "out", "role": "boss"}],
            },
            headers=h,
        )
        assert bad.status_code == 422


# --- capabilities from the Stockwire catalog ------------------------------------------------


def test_catalog_digital_links_carry_role_and_cable_limit_into_connector_groups():
    from app.domains.audio.device_specs import product_connector_groups, product_io_specs

    product = {
        "specs": {
            "device_class": "stagebox",
            "stagebox": {
                "digital_io": [
                    {
                        "protocol": "dsnake",
                        "channels_in": 24,
                        "channels_out": 12,
                        "name": "dSnake",
                        "role": "uplink",
                        "max_cable_m": 100,
                    },
                    {
                        "protocol": "dsnake",
                        "channels_in": 8,
                        "name": "Expander",
                        "role": "downlink",
                    },
                    {
                        "protocol": "dsnake",
                        "name": "Bad",
                        "channels_in": 1,
                        "role": "boss",
                        "max_cable_m": -3,
                    },
                ]
            },
        }
    }
    groups = product_connector_groups(product)
    uplink = [g for g in groups if g["name"] == "dSnake"]
    assert {g["direction"] for g in uplink} == {"in", "out"}  # both sides share the link's role
    assert all(g["role"] == "uplink" and g["max_cable_m"] == 100.0 for g in uplink)
    expander = next(g for g in groups if g["name"] == "Expander")
    assert expander["role"] == "downlink" and "max_cable_m" not in expander
    bad = next(g for g in groups if g["name"] == "Bad")
    assert "role" not in bad and "max_cable_m" not in bad  # unknown values dropped, port kept
    assert product_io_specs(product)["device_class"] == "stagebox"
    assert product_io_specs({"specs": {"device_class": "toaster"}})["device_class"] is None


@pytest.mark.asyncio
async def test_a_device_made_from_a_catalog_product_keeps_its_link_roles(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id = (await client.post(f"{BASE}/jobs", json={"title": "Legacy"}, headers=h)).json()[
            "id"
        ]
        res = await client.post(
            f"{BASE}/jobs/{job_id}/devices",
            json={
                "name": "AR2412",
                "device_type": "digital_stagebox",
                "kind": "digital_stagebox",
                "ports": [
                    {
                        "direction": "out",
                        "connector": "dsnake",
                        "count": 0,
                        "label": "dSnake",
                        "signal": "data",
                        "role": "uplink",
                        "max_cable_m": 100,
                    }
                ],
            },
            headers=h,
        )
        assert res.status_code in (200, 201), res.text
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()
        port = next(d for d in graph["devices"] if d["name"] == "AR2412")["ports"][0]
        assert (port["role"], port["max_cable_m"], port["label"], port["signal"]) == (
            "uplink",
            100.0,
            "dSnake",
            "data",
        )


@pytest.mark.asyncio
async def test_quick_connect_picks_the_uplink_and_the_downlink_by_role_not_by_order(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id = (await client.post(f"{BASE}/jobs", json={"title": "Roles"}, headers=h)).json()[
            "id"
        ]
        await _device(
            client,
            h,
            job_id,
            "GLD-80",
            "mixer",
            [
                {
                    "id": "dsnake-in",
                    "direction": "in",
                    "signal": "data",
                    "connector": "dsnake",
                    "role": "downlink",
                }
            ],
        )

        def link(pid, direction, role):
            return {
                "id": pid,
                "direction": direction,
                "signal": "data",
                "connector": "dsnake",
                "role": role,
            }

        # the expander is listed FIRST, so picking by order would use it as the uplink
        first = await _device(
            client,
            h,
            job_id,
            "AR2412",
            "digital_stagebox",
            [
                link("exp-out", "out", "downlink"),
                link("up-out", "out", "uplink"),
                link("exp-in", "in", "downlink"),
            ],
        )
        second = await _device(
            client,
            h,
            job_id,
            "AB168",
            "digital_stagebox",
            [link("up-out", "out", "uplink"), link("exp-in", "in", "downlink")],
        )
        res = await _connect(client, h, job_id, first)
        assert res.status_code == 201, res.text
        assert res.json()["edge"]["src_port"] == "up-out"
        res = await _connect(client, h, job_id, second, target=first)
        assert res.status_code == 201, res.text
        assert res.json()["edge"]["dst_port"] == "exp-in"


@pytest.mark.asyncio
async def test_a_hop_over_a_ports_own_cable_limit_warns_even_under_100_metres(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job_id, desk, ar2412, ab168 = await _rig(client, h)
        assert (await _connect(client, h, job_id, ar2412)).status_code == 201
        edge = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()["edges"][0]
        # the box's own port says 50 m is the most it takes
        graph = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()
        box = next(d for d in graph["devices"] if d["id"] == ar2412["id"])
        ports = [{**p, "max_cable_m": 50.0} if p["id"] == "dsnake-out" else p for p in box["ports"]]
        patched = await client.patch(
            f"{BASE}/jobs/{job_id}/graph/devices/{ar2412['id']}",
            json={"ports": ports, "expected_revision": box["revision"]},
            headers=h,
        )
        assert patched.status_code == 200, patched.text
        await client.patch(
            f"{BASE}/jobs/{job_id}/graph/edges/{edge['id']}",
            json={"attributes": {"length_m": 70}, "expected_revision": edge["revision"]},
            headers=h,
        )
        issues = {i["code"]: i for i in (await _report(client, h, job_id))["issues"]}
        assert "the limit for this hop is 50 m" in issues["dsnake_cable_length"]["message"]


@pytest.mark.asyncio
async def test_refresh_from_stockwire_fills_blank_roles_and_never_overwrites_hand_edits(
    auth_headers,
):
    from app.domains.graph.router import get_stockwire_client

    class Fake:
        async def get_product(self, product_id):
            return {
                "id": product_id,
                "specs": {
                    "stagebox": {
                        "digital_io": [
                            {
                                "protocol": "dsnake",
                                "channels_in": 24,
                                "name": "dSnake",
                                "role": "uplink",
                                "max_cable_m": 100,
                            },
                            {
                                "protocol": "dsnake",
                                "channels_in": 8,
                                "name": "Expander",
                                "role": "downlink",
                            },
                        ]
                    }
                },
            }

    app.dependency_overrides[get_stockwire_client] = lambda: Fake()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            h = auth_headers
            job_id = (
                await client.post(f"{BASE}/jobs", json={"title": "Refresh"}, headers=h)
            ).json()["id"]
            created = await client.post(
                f"{BASE}/jobs/{job_id}/graph/devices",
                json={
                    "name": "AR2412",
                    "domain": "audio",
                    "kind": "digital_stagebox",
                    "stockwire_product_id": "77",
                    "ports": [
                        {
                            "id": "up",
                            "direction": "in",
                            "signal": "data",
                            "connector": "dsnake",
                            "channels": 24,
                            "label": "dSnake",
                        },
                        # a role somebody set by hand: must survive the refresh
                        {
                            "id": "exp",
                            "direction": "in",
                            "signal": "data",
                            "connector": "dsnake",
                            "channels": 8,
                            "label": "Expander",
                            "role": "monitor",
                        },
                    ],
                },
                headers=h,
            )
            assert created.status_code == 201, created.text
            plain = await client.post(
                f"{BASE}/jobs/{job_id}/graph/devices",
                json={
                    "name": "Hand-made box",
                    "domain": "audio",
                    "kind": "digital_stagebox",
                    "ports": [],
                },
                headers=h,
            )
            assert plain.status_code == 201

            res = await client.post(
                f"{BASE}/jobs/{job_id}/graph/dsnake/refresh-from-stockwire", headers=h
            )
            assert res.status_code == 200, res.text
            assert res.json()["updated"] == [
                created.json()["id"]
            ]  # the hand-made box has no product
            graph = (await client.get(f"{BASE}/jobs/{job_id}/graph", headers=h)).json()
            ports = {
                p["id"]: p
                for p in next(d for d in graph["devices"] if d["name"] == "AR2412")["ports"]
            }
            assert ports["up"]["role"] == "uplink" and ports["up"]["max_cable_m"] == 100.0
            assert ports["exp"]["role"] == "monitor"  # not overwritten by the catalog's "downlink"
            # nothing left to fill: a second refresh changes nothing
            again = await client.post(
                f"{BASE}/jobs/{job_id}/graph/dsnake/refresh-from-stockwire", headers=h
            )
            assert again.json()["updated"] == [] and again.json()["unchanged"] == 1
    finally:
        app.dependency_overrides.pop(get_stockwire_client, None)
