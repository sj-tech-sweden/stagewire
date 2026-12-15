"""Placing a plot item with its channels, and deleting it with or without them (issue #323)."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

BASE = "/api/v1"

DRUMS = {
    "domain": "audio",
    "kind": "plot_element",
    "name": "Drums",
    "attributes": {"element_type": "drum_kit"},
    "canvas_x_cm": 100,
    "canvas_y_cm": 200,
}
KIT = [
    {"name": "Kick"},
    {"name": "Snare"},
    {"name": "OH", "stereo": True, "phantom_power": True, "mic_name": "KM184"},
    {"name": "Rack", "stereo": True, "input_type": "di"},
    {"name": "Tom"},
]


async def _delete(client, h, api, device_id, query=""):
    """DELETE a graph device at its current revision (``query`` adds e.g. ``&channels=delete``)."""
    graph = (await client.get(f"{api}/graph", headers=h)).json()
    rev = next(d["revision"] for d in graph["devices"] if d["id"] == device_id)
    return await client.delete(
        f"{api}/graph/devices/{device_id}?expected_revision={rev}{query}", headers=h
    )


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _channels(client, h, job) -> dict[int, dict]:
    rows = (await client.get(f"{BASE}/jobs/{job}/channel-lists", headers=h)).json()
    return {c["channel_number"]: c for r in rows for c in r["channels"]}


@pytest.mark.asyncio
async def test_placing_an_item_fills_empty_channels_first_then_adds_and_deletes_with_a_choice(
    auth_headers, monkeypatch
):
    """Covers, on one job loaded like a mixer import:

    - a dry run plans without writing: empty rows (import default names, no name) are reused, a
      named/mic'd row is not, a stereo channel takes the native ST strip and then a new odd pair;
    - the real place writes names/mic/48V, links the new pair as "Rack L/Rack R", and the element
      owns every channel (both legs of the pair) and remembers its template variant;
    - a duplicate gets brand-new channels, never the original's;
    - delete with ``channels=delete`` removes the item's channels in the same request, delete
      with the default (keep) leaves them in the list, unlinked.
    """
    published: list[str] = []

    async def spy(job_id, event_type, payload):
        published.append(event_type)

    monkeypatch.setattr("app.domains.audio.ws.publish_job_event", spy)
    h = auth_headers
    async with _client() as client:
        job = (await client.post(f"{BASE}/jobs", json={"title": "Place"}, headers=h)).json()["id"]
        lst = (
            await client.post(f"{BASE}/jobs/{job}/channel-lists", json={"name": "FOH"}, headers=h)
        ).json()["id"]
        rows = [
            {"channel_number": 1, "source_label": "Ch 1"},
            {"channel_number": 2, "source_label": "Lead Vox"},
            {"channel_number": 3, "source_label": ""},
            {"channel_number": 4, "source_label": "Ch 4", "device": "SM58"},
            {"channel_number": 5, "source_label": "ST 1", "stereo": True},
        ]
        for row in rows:
            res = await client.post(
                f"{BASE}/jobs/{job}/channel-lists/{lst}/channels", json=row, headers=h
            )
            assert res.status_code in (200, 201), res.text
        before = await _channels(client, h, job)
        url = f"{BASE}/jobs/{job}/plot-items"
        body = {
            "element": DRUMS,
            "list_id": lst,
            "channels": KIT,
            "template": {"item_type": "drum_kit", "variant_id": "standard"},
        }

        preview = await client.post(url, json={**body, "dry_run": True}, headers=h)
        assert preview.status_code == 200, preview.text
        plan = preview.json()
        assert plan["applied"] is False and plan["element"] is None
        assert [(c["name"], c["kind"], c["numbers"], c["reused"]) for c in plan["channels"]] == [
            ("Kick", "mono", [1], [True]),
            ("Snare", "mono", [3], [True]),
            ("OH", "native", [5], [True]),
            ("Rack", "pair", [7, 8], [False, False]),  # ST 1 covers 5/6
            ("Tom", "mono", [9], [False]),
        ]
        assert await _channels(client, h, job) == before

        placed = await client.post(url, json=body, headers=h)
        assert placed.status_code == 200, placed.text
        out = placed.json()
        assert out["applied"] is True and out["created_list"] is False
        channels = await _channels(client, h, job)
        assert {n: c["source_label"] for n, c in channels.items()} == {
            1: "Kick",
            2: "Lead Vox",
            3: "Snare",
            4: "Ch 4",
            5: "OH",
            7: "Rack L",
            8: "Rack R",
            9: "Tom",
        }
        assert channels[5]["phantom_power"] is True and channels[5]["device"] == "KM184"
        assert channels[7]["input_type"] == "di" and channels[7]["stereo_link_role"] == "primary"
        assert channels[8]["stereo_partner_id"] == channels[7]["id"]
        element = out["element"]
        owned = {channels[n]["id"] for n in (1, 3, 5, 7, 8, 9)}
        assert set(element["attributes"]["linked_channel_ids"]) == owned
        assert element["attributes"]["channel_template"] == {
            "item_type": "drum_kit",
            "variant_id": "standard",
        }
        assert published  # the element and its channels went out live

        # a duplicate never shares the original's channels: two new ones after the list
        dup = await client.post(
            url, json={**body, "channels": KIT[:2], "template": None}, headers=h
        )
        assert dup.status_code == 200, dup.text
        assert [c["numbers"] for c in dup.json()["channels"]] == [[10], [11]]
        dup_el = dup.json()["element"]
        assert set(dup_el["attributes"]["linked_channel_ids"]).isdisjoint(owned)

        # delete the original with its channels: they go in the same request
        api = f"{BASE}/jobs/{job}"
        gone = await _delete(client, h, api, element["id"], "&channels=delete")
        assert gone.status_code == 204, gone.text
        channels = await _channels(client, h, job)
        assert sorted(channels) == [2, 4, 10, 11]
        # the duplicate is deleted but keeps its channels (the default), now on no item
        kept = await _delete(client, h, api, dup_el["id"])
        assert kept.status_code == 204, kept.text
        channels = await _channels(client, h, job)
        assert (channels[10]["source_label"], channels[11]["source_label"]) == ("Kick", "Snare")
        elements = (await client.get(f"{BASE}/jobs/{job}/plot-elements", headers=h)).json()
        assert elements == []

        # an item that owns only one leg of a pair (linked by hand, issue #322): deleting it with
        # its channels releases the other leg as a plain mono channel, not a half-pair
        pair = []
        for n, label in ((21, "Keys L"), (22, "Keys R")):
            row = await client.post(
                f"{api}/channel-lists/{lst}/channels",
                json={"channel_number": n, "source_label": label},
                headers=h,
            )
            pair.append(row.json()["id"])
        linked = await client.post(
            f"{api}/channel-lists/{lst}/console/link",
            json={"primary_channel_id": pair[0]},
            headers=h,
        )
        assert linked.status_code == 200, linked.text
        keyboard = await client.post(
            f"{api}/plot-elements",
            json={"element_type": "keyboard", "label": "Keys", "linked_channel_id": pair[0]},
            headers=h,
        )
        gone = await _delete(client, h, api, keyboard.json()["id"], "&channels=delete")
        assert gone.status_code == 204, gone.text
        channels = await _channels(client, h, job)
        assert 21 not in channels
        assert channels[22]["is_stereo_linked"] is False
        assert channels[22]["stereo_partner_id"] is None

        keys = (await client.get(f"{api}/graph", headers=h)).json()["devices"]
        keys = next(d for d in keys if d["kind"] == "channel")
        bad = await client.delete(
            f"{api}/graph/devices/{keys['id']}?expected_revision=1&channels=maybe", headers=h
        )
        assert bad.status_code == 422


@pytest.mark.asyncio
async def test_placing_into_a_job_or_venue_with_no_list_makes_one(auth_headers):
    """A job with no channel list gets "Inputs" and channels from 1; the venue twin works too,
    including deleting the item with its channels."""
    h = auth_headers
    async with _client() as client:
        job = (await client.post(f"{BASE}/jobs", json={"title": "Empty"}, headers=h)).json()["id"]
        res = await client.post(
            f"{BASE}/jobs/{job}/plot-items",
            json={"element": DRUMS, "channels": KIT[:2] + [KIT[2]]},
            headers=h,
        )
        assert res.status_code == 200, res.text
        assert res.json()["created_list"] is True
        assert [c["numbers"] for c in res.json()["channels"]] == [[1], [2], [3, 4]]
        lists = (await client.get(f"{BASE}/jobs/{job}/channel-lists", headers=h)).json()
        assert [x["name"] for x in lists] == ["Inputs"]
        assert len(lists[0]["channels"]) == 4

        # only channels, no element (a list must exist or be made all the same)
        res = await client.post(
            f"{BASE}/jobs/{job}/plot-items", json={"channels": [{"name": "Spare"}]}, headers=h
        )
        assert res.status_code == 200 and res.json()["element"] is None
        assert res.json()["created_list"] is False

        missing = await client.post(
            f"{BASE}/jobs/{job}/plot-items",
            json={"channels": [], "list_id": "00000000-0000-0000-0000-000000000001"},
            headers=h,
        )
        assert missing.status_code == 404

        venue = (await client.post(f"{BASE}/venues", json={"name": "Hall P"}, headers=h)).json()
        vapi = f"{BASE}/venues/{venue['id']}"
        res = await client.post(
            f"{vapi}/plot-items", json={"element": DRUMS, "channels": KIT[:2]}, headers=h
        )
        assert res.status_code == 200, res.text
        assert res.json()["created_list"] is True

        async def venue_channels():
            graph = (await client.get(f"{vapi}/graph", headers=h)).json()
            return sorted(
                d["attributes"].get("source_label")
                for d in graph["devices"]
                if d["kind"] == "channel"
            )

        assert await venue_channels() == ["Kick", "Snare"]
        element = res.json()["element"]
        gone = await _delete(client, h, vapi, element["id"], "&channels=delete")
        assert gone.status_code == 204, gone.text
        assert await venue_channels() == []


@pytest.mark.asyncio
async def test_adding_channels_to_an_item_that_exists_appends_them_in_one_write(
    auth_headers, monkeypatch
):
    """Issue #325, "Add channels" in the inspector: ``element_id`` places channels by the same
    rules (an empty row first, then new ones) and appends them after the item's own, publishing
    the item so other clients see its new channels; a missing item is a 404, and an element body
    together with ``element_id`` is refused."""
    published: list[str] = []

    async def spy(job_id, event_type, payload):
        published.append(event_type)

    monkeypatch.setattr("app.domains.audio.ws.publish_job_event", spy)
    h = auth_headers
    async with _client() as client:
        job = (await client.post(f"{BASE}/jobs", json={"title": "Add"}, headers=h)).json()["id"]
        url = f"{BASE}/jobs/{job}/plot-items"
        first = await client.post(url, json={"element": DRUMS, "channels": KIT[:2]}, headers=h)
        assert first.status_code == 200, first.text
        element = first.json()["element"]
        lst = first.json()["list_id"]
        # an empty row at 3 (a mixer import's) is taken before a new one at 4
        await client.post(
            f"{BASE}/jobs/{job}/channel-lists/{lst}/channels",
            json={"channel_number": 3, "source_label": "Ch 3"},
            headers=h,
        )
        own = element["attributes"]["linked_channel_ids"]
        published.clear()
        added = await client.post(
            url,
            json={
                "element_id": element["id"],
                "list_id": lst,
                "channels": [{"name": "Drums 3"}, {"name": "Drums 4"}],
            },
            headers=h,
        )
        assert added.status_code == 200, added.text
        assert [c["numbers"] for c in added.json()["channels"]] == [[3], [4]]
        after = added.json()["element"]["attributes"]["linked_channel_ids"]
        channels = await _channels(client, h, job)
        assert after == [*own, channels[3]["id"], channels[4]["id"]]
        assert channels[3]["source_label"] == "Drums 3"
        assert "graph.device.upsert" in published

        missing = await client.post(
            url,
            json={"element_id": "00000000-0000-0000-0000-000000000001", "channels": KIT[:1]},
            headers=h,
        )
        assert missing.status_code == 404
        both = await client.post(
            url,
            json={"element": DRUMS, "element_id": element["id"], "channels": KIT[:1]},
            headers=h,
        )
        assert both.status_code == 422
