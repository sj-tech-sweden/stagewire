"""Rename selected rows from a pattern and set one column on them (issue #334)."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.domains.audio.bulk_rows import pair_name, pattern_names
from app.main import app

BASE = "/api/v1"


def test_names_count_up_with_padding_and_step():
    assert pattern_names(3, "Tom") == ["Tom 1", "Tom 2", "Tom 3"]
    assert pattern_names(3, "Ch", start=9, pad=2) == ["Ch 09", "Ch 10", "Ch 11"]
    assert pattern_names(3, "Mon", start=2, step=2) == ["Mon 2", "Mon 4", "Mon 6"]
    assert pattern_names(2, "", start=7) == ["7", "8"]
    assert pattern_names(2, "  Vox  ", start=-1) == ["Vox -1", "Vox 0"]
    assert pattern_names(0, "Tom") == []


def test_an_alternation_cycles_and_the_number_moves_on_once_per_cycle():
    assert pattern_names(2, "OH", number=False, alternate=["L", "R"]) == ["OH L", "OH R"]
    assert pattern_names(4, "Tom", alternate=["L", "R"]) == [
        "Tom 1 L",
        "Tom 1 R",
        "Tom 2 L",
        "Tom 2 R",
    ]
    # blank entries are dropped, a cycle of three works the same
    assert pattern_names(3, "Gtr", number=False, alternate=["A", " ", "B", "C"]) == [
        "Gtr A",
        "Gtr B",
        "Gtr C",
    ]
    # no prefix, no number: the suffixes alone
    assert pattern_names(2, number=False, alternate=["L", "R"]) == ["L", "R"]
    # a linked pair's primary is its L leg
    assert [pair_name(n) for n in ("Keys 1", "Pad L", "L")] == ["Keys 1 L", "Pad L", "L"]


@pytest.mark.asyncio
async def test_rename_and_set_a_column_on_selected_channels_and_buses(auth_headers):
    h = auth_headers
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = (await client.post(f"{BASE}/jobs", json={"title": "Bulk"}, headers=h)).json()["id"]
        api = f"{BASE}/jobs/{job}"
        lst = (await client.post(f"{api}/channel-lists", json={"name": "FOH"}, headers=h)).json()
        ids = {}
        for n, label in enumerate(["Kick", "a", "b", "c", "Keys L", "Keys R"], start=1):
            ch = await client.post(
                f"{api}/channel-lists/{lst['id']}/channels",
                json={"channel_number": n, "source_label": label},
                headers=h,
            )
            ids[label] = ch.json()["id"]
        linked = await client.post(
            f"{api}/channel-lists/{lst['id']}/console/link",
            json={"primary_channel_id": ids["Keys L"]},
            headers=h,
        )
        assert linked.status_code == 200, linked.text
        url = f"{api}/channel-lists/{lst['id']}/rows/bulk"

        async def channels():
            rows = (await client.get(f"{api}/channel-lists", headers=h)).json()[0]["channels"]
            return {c["channel_number"]: c for c in rows}

        # ids in any order: rows are named in channel order. A dry run writes nothing
        body = {
            "channel_ids": [ids["c"], ids["a"], ids["b"]],
            "rename": {"prefix": "Tom"},
            "set": {"field": "instrument_group", "value": "drums"},
        }
        dry = await client.post(url, json={**body, "dry_run": True}, headers=h)
        assert dry.status_code == 200, dry.text
        assert [(r["name"], r["new_name"]) for r in dry.json()["rows"]] == [
            ("a", "Tom 1"),
            ("b", "Tom 2"),
            ("c", "Tom 3"),
        ]
        assert dry.json()["applied"] == 0
        assert (await channels())[2]["source_label"] == "a"

        res = await client.post(url, json=body, headers=h)
        assert res.status_code == 200, res.text
        assert res.json()["applied"] == 3
        rows = await channels()
        assert [(rows[n]["source_label"], rows[n]["instrument_group"]) for n in (2, 3, 4)] == [
            ("Tom 1", "drums"),
            ("Tom 2", "drums"),
            ("Tom 3", "drums"),
        ]
        assert rows[1]["source_label"] == "Kick"  # not chosen

        # a stereo pair is one row: its primary is named as the L leg and the secondary follows
        pair = {
            "channel_ids": [ids["Keys L"], ids["Keys R"]],
            "rename": {"prefix": "Pad", "number": False},
            "set": {"field": "phantom_power", "value": True},
        }
        res = await client.post(url, json=pair, headers=h)
        assert res.status_code == 200, res.text
        assert [r["follows_primary"] for r in res.json()["rows"]] == [False, True]
        assert res.json()["applied"] == 2
        rows = await channels()
        assert (rows[5]["source_label"], rows[6]["source_label"]) == ("Pad L", "Pad R")
        assert rows[5]["phantom_power"] and rows[6]["phantom_power"]
        # ... and on its own the secondary is refused, as editing it by hand is
        alone = await client.post(
            url, json={"channel_ids": [ids["Keys R"]], "rename": {"prefix": "X"}}, headers=h
        )
        assert alone.status_code == 409
        # a column of its own (the stand) is fine on the secondary alone
        stand = await client.post(
            url,
            json={"channel_ids": [ids["Keys R"]], "set": {"field": "stand_type", "value": "none"}},
            headers=h,
        )
        assert stand.status_code == 200, stand.text
        # the stand as the stand picker sets it: the Stockwire product and its name
        stand = await client.post(
            url,
            json={
                "channel_ids": [ids["a"], ids["Keys R"]],
                "set": {"field": "stand", "value": {"id": 42, "name": "K&M 210/9"}},
            },
            headers=h,
        )
        assert stand.status_code == 200, stand.text
        picked = [r for r in (await channels()).values() if r["id"] in (ids["a"], ids["Keys R"])]
        assert {
            (r["stand_type"], r["stand_product_id"], r["stand_product_name"]) for r in picked
        } == {("K&M 210/9", "42", "K&M 210/9")}
        cleared = await client.post(
            url,
            json={"channel_ids": [ids["a"]], "set": {"field": "stand", "value": None}},
            headers=h,
        )
        assert cleared.status_code == 200, cleared.text
        row = next(r for r in (await channels()).values() if r["id"] == ids["a"])
        assert (row["stand_type"], row["stand_product_id"]) == ("", None)

        # refusals: an alternation on a pair (it already has L and R), a pattern giving empty
        # names, a column that cannot be bulk-set, a bad value or no value for a group,
        # nothing to do, both kinds
        alternated = {**pair, "rename": {"prefix": "Pad", "alternate": ["L", "R"]}}
        empty = {"channel_ids": [ids["a"]], "rename": {"number": False}}
        for bad in (
            alternated,
            empty,
            {"channel_ids": [ids["a"]], "set": {"field": "instrument_group", "value": None}},
            {"channel_ids": [ids["a"]], "set": {"field": "channel_number", "value": 9}},
            {"channel_ids": [ids["a"]], "set": {"field": "instrument_group", "value": "nope"}},
            {"channel_ids": [ids["a"]]},
            {"channel_ids": [ids["a"]], "bus_ids": [ids["a"]], "rename": {"prefix": "x"}},
        ):
            assert (await client.post(url, json=bad, headers=h)).status_code == 422, bad

        # buses: in the list's order, with a colour
        buses = []
        for name in ("Mon A", "Mon B", "Main"):
            out = await client.post(
                f"{api}/channel-lists/{lst['id']}/outputs", json={"name": name}, headers=h
            )
            buses.append(out.json()["id"])
        res = await client.post(
            url,
            json={
                "bus_ids": buses[:2],
                "rename": {"prefix": "Wedge", "pad": 2},
                "set": {"field": "color_code", "value": "#ff0000"},
            },
            headers=h,
        )
        assert res.status_code == 200, res.text
        outputs = (await client.get(f"{api}/channel-lists", headers=h)).json()[0]["outputs"]
        by_id = {o["id"]: o for o in outputs}
        assert [(by_id[b]["name"], by_id[b]["color_code"]) for b in buses] == [
            ("Wedge 01", "#ff0000"),
            ("Wedge 02", "#ff0000"),
            ("Main", None),
        ]
        # clearing a text column empties it on every row (a bus's colour skips null otherwise)
        res = await client.post(
            url, json={"bus_ids": buses[:2], "set": {"field": "color_code"}}, headers=h
        )
        assert res.status_code == 200, res.text
        assert res.json()["applied"] == 2
        outputs = (await client.get(f"{api}/channel-lists", headers=h)).json()[0]["outputs"]
        assert [o["color_code"] for o in outputs if o["id"] in buses[:2]] == ["", ""]
        # a bus's mode changes the bus budget: not a bulk column
        mode = {"bus_ids": buses[:1], "set": {"field": "mode", "value": "stereo"}}
        assert (await client.post(url, json=mode, headers=h)).status_code == 422
